"""Phase 4 runtime reliability tests for EdaService.

Tests cover:
- Connection state machine transitions (CONNECTING -> ESTABLISHED -> CLOSED)
- DEGRADED_READ_ONLY blocks write operations with EdaRecoveryInProgressError
- DEGRADED_READ_ONLY allows local reads (queries succeed from local store)
- Multi-equipment ambiguity raises EdaAmbiguousEquipmentError
- get_runtime_status() returns correct RuntimeStatus
- get_plan_projection() returns PlanStateProjection
- get_clock_drift() returns ClockDriftInfo
- get_stream_status() reflects stream health
- reconcile() updates plan projections from live equipment
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from eda_sdk.config.defaults import (
    DEFAULT_EQUIPMENT_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_PLAN_NAME,
    DEFAULT_PARAMETERS,
    DEFAULT_PRINCIPAL_ID,
)
from eda_sdk.errors import (
    EdaAmbiguousEquipmentError,
    EdaConsumerStreamError,
    EdaMutationOutcomeUnknownError,
    EdaProjectionUnknownError,
    EdaRecoveryInProgressError,
)
from eda_sdk.models.connection import (
    ClockDriftInfo,
    ConnectionState,
    PlanStateProjection,
    RuntimeStatus,
    StreamStatus,
)
from eda_sdk.models.records import (
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    NotificationQuery,
    PlanDefinition,
    TimeRange,
)
from eda_sdk.runtime.connection_registry import ConnectionRegistry
from eda_sdk.service import EdaService
from eda_sdk.store.persistence import InMemorySdkPersistence


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_plan(plan_id: str = "plan-001", plan_name: str = "TestPlan") -> PlanDefinition:
    return PlanDefinition(
        plan_id=plan_id,
        plan_name=plan_name,
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        parameters=("BondForce",),
        sampling_interval_seconds=1.0,
    )


def _make_data_record(
    equipment_name: str = DEFAULT_EQUIPMENT_NAME,
    sequence: int = 1,
) -> DataRecord:
    return DataRecord(
        equipment_name=equipment_name,
        plan_id="plan-001",
        parameter_name="BondForce",
        value=42.0,
        equipment_time=datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC),
        sequence=sequence,
        attributes={},
    )


def _make_service_with_mock_clients() -> EdaService:
    """Create an EdaService with mocked gRPC clients so no real network needed."""
    svc = EdaService.__new__(EdaService)
    store = InMemorySdkPersistence()

    from eda_sdk.consumer.receiver import EdaConsumer
    from eda_sdk.runtime.connection_registry import ConnectionRegistry
    from eda_sdk.security.credentials import PlaintextCredentialProvider

    mock_consumer_server = MagicMock()
    mock_consumer_server.endpoint = "localhost:50099"

    # New multi-equipment API attributes
    svc._default_e132_endpoint = "localhost:50051"
    svc._default_e134_endpoint = "localhost:50051"
    svc._equipment_connections = {}
    svc._credential_provider = PlaintextCredentialProvider()
    svc._store = store
    svc._consumer = EdaConsumer(store)
    svc._consumer.attach_service(svc)
    svc._e132_clients = {DEFAULT_EQUIPMENT_NAME: MagicMock()}
    svc._e125_clients = {DEFAULT_EQUIPMENT_NAME: MagicMock()}
    # Per-equipment state
    svc._sessions = {}
    svc._e134_clients = {DEFAULT_EQUIPMENT_NAME: MagicMock()}
    svc._consumer_servers = {DEFAULT_EQUIPMENT_NAME: mock_consumer_server}
    svc._active_plans = {}
    svc._connections = {}
    svc._registry = ConnectionRegistry()
    svc._plan_projections = {}
    svc._stream_statuses = {}
    svc._clock_drift_data = {}
    svc._closing = False
    svc._reconnect_stop = threading.Event()
    svc._reconnect_threads = {}
    svc._session_closed_by_equipment = {}
    svc._desired_active_plans = {}
    return svc


# ---------------------------------------------------------------------------
# ConnectionRegistry unit tests
# ---------------------------------------------------------------------------

class TestConnectionRegistry:
    def test_register_initial_state_is_connecting(self) -> None:
        reg = ConnectionRegistry()
        state = reg.register("EQ-A")
        assert state == ConnectionState.CONNECTING
        assert reg.get_state("EQ-A") == ConnectionState.CONNECTING

    def test_update_state_transitions(self) -> None:
        reg = ConnectionRegistry()
        reg.register("EQ-A")
        reg.update_state("EQ-A", ConnectionState.ESTABLISHED)
        assert reg.get_state("EQ-A") == ConnectionState.ESTABLISHED

        reg.update_state("EQ-A", ConnectionState.DEGRADED_READ_ONLY, error="stream lost")
        assert reg.get_state("EQ-A") == ConnectionState.DEGRADED_READ_ONLY
        meta = reg.get_metadata("EQ-A")
        assert meta["last_error"] == "stream lost"
        assert meta["degraded_at"] is not None

        reg.update_state("EQ-A", ConnectionState.CLOSING)
        reg.update_state("EQ-A", ConnectionState.CLOSED)
        assert reg.get_state("EQ-A") == ConnectionState.CLOSED

    def test_get_all_states(self) -> None:
        reg = ConnectionRegistry()
        reg.register("EQ-A")
        reg.register("EQ-B")
        reg.update_state("EQ-A", ConnectionState.ESTABLISHED)
        states = reg.get_all_states()
        assert states["EQ-A"] == ConnectionState.ESTABLISHED
        assert states["EQ-B"] == ConnectionState.CONNECTING

    def test_require_single_equipment_no_ambiguity(self) -> None:
        reg = ConnectionRegistry()
        reg.register("EQ-A")
        result = reg.require_single_equipment(None)
        assert result == "EQ-A"

    def test_require_single_equipment_explicit(self) -> None:
        reg = ConnectionRegistry()
        reg.register("EQ-A")
        reg.register("EQ-B")
        # Explicit name always works
        assert reg.require_single_equipment("EQ-A") == "EQ-A"

    def test_require_single_equipment_ambiguous(self) -> None:
        reg = ConnectionRegistry()
        reg.register("EQ-A")
        reg.register("EQ-B")
        with pytest.raises(EdaAmbiguousEquipmentError) as exc_info:
            reg.require_single_equipment(None)
        assert "EQ-A" in exc_info.value.connected_equipment
        assert "EQ-B" in exc_info.value.connected_equipment

    def test_confirm_connection_marks_registry_established(self) -> None:
        from eda_sdk.consumer.e134_grpc_receiver import E132SessionConsumerServicer

        reg = ConnectionRegistry()
        reg.register("EQ-A")
        context = MagicMock()
        context.auth_context.return_value = {}
        servicer = E132SessionConsumerServicer("EQ-A", connection_registry=reg)

        servicer.ConfirmConnection(object(), context)

        assert reg.get_state("EQ-A") == ConnectionState.ESTABLISHED


# ---------------------------------------------------------------------------
# Error class tests
# ---------------------------------------------------------------------------

class TestErrorClasses:
    def test_recovery_in_progress_error(self) -> None:
        err = EdaRecoveryInProgressError("EQ-X")
        assert "EQ-X" in str(err)
        assert err.equipment_name == "EQ-X"
        assert err.state == "DEGRADED_READ_ONLY"

    def test_projection_unknown_error(self) -> None:
        err = EdaProjectionUnknownError("EQ-X", "plan-99")
        assert "plan-99" in str(err)
        assert err.equipment_name == "EQ-X"
        assert err.plan_id == "plan-99"

    def test_ambiguous_equipment_error(self) -> None:
        err = EdaAmbiguousEquipmentError(["EQ-A", "EQ-B"])
        assert "EQ-A" in str(err)
        assert err.connected_equipment == ["EQ-A", "EQ-B"]

    def test_consumer_stream_error(self) -> None:
        err = EdaConsumerStreamError("EQ-X", "timeout")
        assert "timeout" in str(err)

    def test_mutation_outcome_unknown_error(self) -> None:
        err = EdaMutationOutcomeUnknownError("EQ-X", "activate_plan")
        assert "activate_plan" in str(err)


# ---------------------------------------------------------------------------
# EdaService state machine tests (no real gRPC)
# ---------------------------------------------------------------------------

class TestEdaServiceStateMachine:
    def test_initial_state_no_connections(self) -> None:
        svc = _make_service_with_mock_clients()
        states = svc._registry.get_all_states()
        assert states == {}

    @pytest.mark.asyncio
    async def test_connect_transitions_to_established(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME

        # Mock E132 session establish
        mock_session = MagicMock()
        mock_session.session_id = "session-abc"
        svc._e132_clients[DEFAULT_EQUIPMENT_NAME].establish_session.return_value = mock_session

        # Patch E134GrpcClient and E134ConsumerGrpcServer to avoid real network
        mock_csrv = MagicMock()
        mock_csrv.endpoint = "localhost:50099"
        with patch("eda_sdk.service.E134GrpcClient") as mock_e134_cls, \
             patch("eda_sdk.service.E134ConsumerGrpcServer", return_value=mock_csrv):
            mock_e134_cls.return_value = MagicMock()
            await svc.connect(eq, DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)

        assert svc._registry.get_state(eq) == ConnectionState.ESTABLISHED
        assert eq in svc._connections
        assert svc._connections[eq]["connected"] is True

    @pytest.mark.asyncio
    async def test_connect_then_disconnect_state_transitions(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME

        mock_session = MagicMock()
        mock_session.session_id = "session-xyz"
        svc._e132_clients[DEFAULT_EQUIPMENT_NAME].establish_session.return_value = mock_session

        mock_csrv = MagicMock()
        mock_csrv.endpoint = "localhost:50099"
        with patch("eda_sdk.service.E134GrpcClient"), \
             patch("eda_sdk.service.E134ConsumerGrpcServer", return_value=mock_csrv):
            await svc.connect(eq, DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)

        assert svc._registry.get_state(eq) == ConnectionState.ESTABLISHED

        await svc.disconnect(eq)

        assert svc._registry.get_state(eq) == ConnectionState.CLOSED

    @pytest.mark.asyncio
    async def test_stream_status_transitions_on_connect_disconnect(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME

        mock_session = MagicMock()
        mock_session.session_id = "session-xyz"
        svc._e132_clients[DEFAULT_EQUIPMENT_NAME].establish_session.return_value = mock_session

        mock_csrv = MagicMock()
        mock_csrv.endpoint = "localhost:50099"
        with patch("eda_sdk.service.E134GrpcClient"), \
             patch("eda_sdk.service.E134ConsumerGrpcServer", return_value=mock_csrv):
            await svc.connect(eq, DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)

        stream = svc._stream_statuses.get(eq)
        assert stream is not None
        assert stream.stream_state == "healthy"

        await svc.disconnect(eq)

        stream_after = svc._stream_statuses.get(eq)
        assert stream_after is not None
        assert stream_after.stream_state == "stopped"

    def test_close_suppresses_keepalive_reconnect_race(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._sessions[eq] = "session-xyz"
        svc._connections[eq] = {"equipment_name": eq, "session_id": "session-xyz", "connected": True}

        svc.close()
        svc._on_session_keepalive_failure("session-xyz", RuntimeError("stream closed"))

        assert svc._registry.get_state(eq) == ConnectionState.CLOSED
        assert svc._reconnect_threads == {}

    @pytest.mark.asyncio
    async def test_connect_failure_transitions_to_disconnected(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME

        svc._e132_clients[DEFAULT_EQUIPMENT_NAME].establish_session.side_effect = RuntimeError("auth failed")

        mock_csrv = MagicMock()
        mock_csrv.endpoint = "localhost:50099"
        with pytest.raises(RuntimeError, match="auth failed"), \
             patch("eda_sdk.service.E134ConsumerGrpcServer", return_value=mock_csrv):
            await svc.connect(eq, DEFAULT_PRINCIPAL_ID, "wrong-password")

        assert svc._registry.get_state(eq) == ConnectionState.DISCONNECTED
        meta = svc._registry.get_metadata(eq)
        assert "auth failed" in (meta.get("last_error") or "")


# ---------------------------------------------------------------------------
# DEGRADED_READ_ONLY state tests
# ---------------------------------------------------------------------------

class TestDegradedReadOnlyState:
    def _setup_degraded_service(self) -> EdaService:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._registry.update_state(eq, ConnectionState.DEGRADED_READ_ONLY, error="stream lost")
        svc._connections[eq] = {
            "equipment_name": eq,
            "session_id": "s-1",
            "connected": True,
        }
        return svc

    @pytest.mark.asyncio
    async def test_define_plan_blocked_in_degraded(self) -> None:
        svc = self._setup_degraded_service()
        with pytest.raises(EdaRecoveryInProgressError) as exc_info:
            await svc.define_plan("NewPlan", ("BondForce",), 1.0)
        assert DEFAULT_EQUIPMENT_NAME in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_activate_plan_blocked_in_degraded(self) -> None:
        svc = self._setup_degraded_service()
        with pytest.raises(EdaRecoveryInProgressError):
            await svc.activate_plan("plan-001")

    @pytest.mark.asyncio
    async def test_deactivate_plan_blocked_in_degraded(self) -> None:
        svc = self._setup_degraded_service()
        with pytest.raises(EdaRecoveryInProgressError):
            await svc.deactivate_plan("plan-001")

    @pytest.mark.asyncio
    async def test_delete_plan_blocked_in_degraded(self) -> None:
        svc = self._setup_degraded_service()
        with pytest.raises(EdaRecoveryInProgressError):
            await svc.delete_plan("plan-001")

    @pytest.mark.asyncio
    async def test_local_read_succeeds_in_degraded(self) -> None:
        """Query methods must still work against local store in DEGRADED state."""
        svc = self._setup_degraded_service()
        eq = DEFAULT_EQUIPMENT_NAME

        # Pre-populate local store
        rec = _make_data_record(equipment_name=eq)
        await svc._store.append_data(rec)

        results = await svc.query_collected_data(DataQuery(equipment_name=eq))
        assert len(results) >= 1
        assert results[0].equipment_name == eq

    @pytest.mark.asyncio
    async def test_query_events_succeeds_in_degraded(self) -> None:
        svc = self._setup_degraded_service()
        # Just verify it doesn't raise
        results = await svc.query_events(EventQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))
        assert isinstance(results, list)

    @pytest.mark.asyncio
    async def test_runtime_status_reflects_degraded(self) -> None:
        svc = self._setup_degraded_service()
        status = await svc.get_runtime_status(DEFAULT_EQUIPMENT_NAME)
        assert isinstance(status, RuntimeStatus)
        assert status.state == ConnectionState.DEGRADED_READ_ONLY
        assert status.local_only is True
        assert status.degraded_at is not None


# ---------------------------------------------------------------------------
# Multi-equipment ambiguity tests
# ---------------------------------------------------------------------------

class TestMultiEquipmentAmbiguity:
    @pytest.mark.asyncio
    async def test_get_runtime_status_multi_equipment_returns_list(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._registry.register("EQ-A")
        svc._registry.update_state("EQ-A", ConnectionState.ESTABLISHED)
        svc._connections["EQ-A"] = {"equipment_name": "EQ-A", "session_id": "s-1", "connected": True}
        svc._registry.register("EQ-B")
        svc._registry.update_state("EQ-B", ConnectionState.ESTABLISHED)
        svc._connections["EQ-B"] = {"equipment_name": "EQ-B", "session_id": "s-2", "connected": True}

        result = await svc.get_runtime_status()
        assert isinstance(result, list)
        assert len(result) == 2
        names = {s.equipment_name for s in result}
        assert names == {"EQ-A", "EQ-B"}

    def test_require_single_equipment_raises_for_multiple(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._connections["EQ-A"] = {}
        svc._connections["EQ-B"] = {}
        with pytest.raises(EdaAmbiguousEquipmentError):
            svc._require_single_equipment(None)

    def test_require_single_equipment_resolves_single(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._connections["EQ-A"] = {}
        result = svc._require_single_equipment(None)
        assert result == "EQ-A"

    def test_require_single_equipment_explicit_name_always_works(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._connections["EQ-A"] = {}
        svc._connections["EQ-B"] = {}
        result = svc._require_single_equipment("EQ-B")
        assert result == "EQ-B"


# ---------------------------------------------------------------------------
# get_runtime_status tests
# ---------------------------------------------------------------------------

class TestGetRuntimeStatus:
    @pytest.mark.asyncio
    async def test_no_connections_returns_empty_list(self) -> None:
        svc = _make_service_with_mock_clients()
        result = await svc.get_runtime_status()
        assert result == []

    @pytest.mark.asyncio
    async def test_single_connection_returns_runtime_status(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._connections[eq] = {"session_id": "s-1", "connected": True}

        result = await svc.get_runtime_status(eq)
        assert isinstance(result, RuntimeStatus)
        assert result.equipment_name == eq
        assert result.state == ConnectionState.ESTABLISHED
        assert result.local_only is False

    @pytest.mark.asyncio
    async def test_explicit_equipment_name_returns_single(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._registry.register("EQ-A")
        svc._registry.update_state("EQ-A", ConnectionState.ESTABLISHED)
        svc._connections["EQ-A"] = {"session_id": "s-1", "connected": True}
        svc._registry.register("EQ-B")
        svc._registry.update_state("EQ-B", ConnectionState.DISCONNECTED)

        result = await svc.get_runtime_status("EQ-A")
        assert isinstance(result, RuntimeStatus)
        assert result.equipment_name == "EQ-A"


# ---------------------------------------------------------------------------
# get_plan_projection tests
# ---------------------------------------------------------------------------

class TestGetPlanProjection:
    @pytest.mark.asyncio
    async def test_no_projection_returns_unknown(self) -> None:
        svc = _make_service_with_mock_clients()
        result = await svc.get_plan_projection(DEFAULT_EQUIPMENT_NAME, "plan-999")
        assert isinstance(result, PlanStateProjection)
        assert result.projected_state == "UNKNOWN"
        assert result.confidence == "stale"

    @pytest.mark.asyncio
    async def test_projection_after_define_plan(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        plan = _make_plan("plan-001")
        svc._update_plan_projection(eq, plan, "DEFINED")

        result = await svc.get_plan_projection(eq, "plan-001")
        assert isinstance(result, PlanStateProjection)
        assert result.plan_id == "plan-001"
        assert result.projected_state == "DEFINED"
        assert result.source == "local"
        assert result.confidence == "derived"

    @pytest.mark.asyncio
    async def test_all_projections_for_equipment(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._update_plan_projection(eq, _make_plan("plan-001"), "DEFINED")
        svc._update_plan_projection(eq, _make_plan("plan-002"), "ACTIVE")

        result = await svc.get_plan_projection(eq)
        assert isinstance(result, list)
        assert len(result) == 2
        states = {p.plan_id: p.projected_state for p in result}
        assert states["plan-001"] == "DEFINED"
        assert states["plan-002"] == "ACTIVE"

    @pytest.mark.asyncio
    async def test_projection_updated_after_activate(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        plan = _make_plan("plan-001")
        svc._update_plan_projection(eq, plan, "DEFINED")
        svc._update_plan_projection(eq, plan, "ACTIVE")

        result = await svc.get_plan_projection(eq, "plan-001")
        assert isinstance(result, PlanStateProjection)
        assert result.projected_state == "ACTIVE"


# ---------------------------------------------------------------------------
# get_clock_drift tests
# ---------------------------------------------------------------------------

class TestGetClockDrift:
    @pytest.mark.asyncio
    async def test_no_samples_returns_zero_drift(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._clock_drift_data[eq] = []

        result = await svc.get_clock_drift(eq)
        assert isinstance(result, ClockDriftInfo)
        assert result.drift_seconds == 0.0
        assert result.sample_count == 0

    @pytest.mark.asyncio
    async def test_drift_calculated_correctly(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._clock_drift_data[eq] = [1.0, 2.0, 3.0]

        result = await svc.get_clock_drift(eq)
        assert isinstance(result, ClockDriftInfo)
        assert result.drift_seconds == pytest.approx(2.0)
        assert result.sample_count == 3
        assert result.max_drift_seconds == pytest.approx(3.0)

    def test_record_clock_drift_sample(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc.record_clock_drift_sample(eq, 0.5)
        svc.record_clock_drift_sample(eq, -0.3)
        assert len(svc._clock_drift_data[eq]) == 2

    def test_drift_samples_bounded_to_1000(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        for i in range(1100):
            svc.record_clock_drift_sample(eq, float(i))
        assert len(svc._clock_drift_data[eq]) == 1000

    @pytest.mark.asyncio
    async def test_multi_equipment_returns_list(self) -> None:
        svc = _make_service_with_mock_clients()
        svc._clock_drift_data["EQ-A"] = [0.1, 0.2]
        svc._clock_drift_data["EQ-B"] = [1.0]

        result = await svc.get_clock_drift()
        assert isinstance(result, list)
        assert len(result) == 2


# ---------------------------------------------------------------------------
# get_stream_status tests
# ---------------------------------------------------------------------------

class TestGetStreamStatus:
    @pytest.mark.asyncio
    async def test_no_stream_returns_stopped(self) -> None:
        svc = _make_service_with_mock_clients()
        result = await svc.get_stream_status("EQ-X")
        assert isinstance(result, StreamStatus)
        assert result.stream_state == "stopped"

    @pytest.mark.asyncio
    async def test_stream_status_after_connect(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._stream_statuses[eq] = StreamStatus(
            equipment_name=eq,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )
        result = await svc.get_stream_status(eq)
        assert isinstance(result, StreamStatus)
        assert result.stream_state == "healthy"

    def test_update_stream_on_receive_tracks_sequence(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._stream_statuses[eq] = StreamStatus(
            equipment_name=eq,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )
        svc.update_stream_on_receive(eq, 1)
        svc.update_stream_on_receive(eq, 2)
        svc.update_stream_on_receive(eq, 3)

        ss = svc._stream_statuses[eq]
        assert ss.last_sequence_number == 3
        assert ss.gap_detected is False

    def test_update_stream_detects_gap(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._stream_statuses[eq] = StreamStatus(
            equipment_name=eq,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=5,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )
        # Jump from 5 to 8 => gap
        svc.update_stream_on_receive(eq, 8)
        ss = svc._stream_statuses[eq]
        assert ss.gap_detected is True


# ---------------------------------------------------------------------------
# reconcile tests
# ---------------------------------------------------------------------------

class TestReconcile:
    @pytest.mark.asyncio
    async def test_reconcile_updates_plan_projections(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._connections[eq] = {"equipment_name": eq, "session_id": "s-1", "connected": True}

        # Mock E134 client plan lists
        svc._e134_clients[eq].list_defined_plans.return_value = ["plan-001", "plan-002"]
        svc._e134_clients[eq].list_active_plans.return_value = ["plan-002"]

        result = await svc.reconcile(eq)
        assert result["equipment_name"] == eq
        assert "plan:plan-001=DEFINED" in result["changes"]
        assert "plan:plan-002=ACTIVE" in result["changes"]

        proj_001 = await svc.get_plan_projection(eq, "plan-001")
        assert isinstance(proj_001, PlanStateProjection)
        assert proj_001.projected_state == "DEFINED"
        assert proj_001.source == "reconciled"
        assert proj_001.confidence == "authoritative"

        proj_002 = await svc.get_plan_projection(eq, "plan-002")
        assert isinstance(proj_002, PlanStateProjection)
        assert proj_002.projected_state == "ACTIVE"

    @pytest.mark.asyncio
    async def test_reconcile_returns_established_after(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._connections[eq] = {"equipment_name": eq, "session_id": "s-1", "connected": True}
        svc._e134_clients[eq].list_defined_plans.return_value = []
        svc._e134_clients[eq].list_active_plans.return_value = []

        await svc.reconcile(eq)
        assert svc._registry.get_state(eq) == ConnectionState.ESTABLISHED

    @pytest.mark.asyncio
    async def test_reconcile_scope_plans_only(self) -> None:
        svc = _make_service_with_mock_clients()
        eq = DEFAULT_EQUIPMENT_NAME
        svc._registry.register(eq)
        svc._registry.update_state(eq, ConnectionState.ESTABLISHED)
        svc._connections[eq] = {"equipment_name": eq, "session_id": "s-1", "connected": True}
        svc._e134_clients[eq].list_defined_plans.return_value = ["plan-X"]
        svc._e134_clients[eq].list_active_plans.return_value = ["plan-X"]

        result = await svc.reconcile(eq, scope="plans")
        assert result["scope"] == "plans"
        assert "plan:plan-X=ACTIVE" in result["changes"]


# ---------------------------------------------------------------------------
# Consumer clock drift integration test
# ---------------------------------------------------------------------------

class TestConsumerClockDriftIntegration:
    @pytest.mark.asyncio
    async def test_receive_records_drift_in_service(self) -> None:
        """Consumer.receive() should feed drift samples back to EdaService."""
        from eda_sdk.models.wire import GeneratedRecord
        from eda_sdk.consumer.receiver import EdaConsumer

        store = InMemorySdkPersistence()
        svc = _make_service_with_mock_clients()

        eq = DEFAULT_EQUIPMENT_NAME
        now_iso = datetime.now(UTC).isoformat()

        record = GeneratedRecord(
            kind="data",
            equipment_name=eq,
            plan_id="plan-001",
            name="BondForce",
            value="100.0",
            equipment_time=now_iso,
            sequence=1,
            attributes={"record_id": "r-1", "quality": "good"},
        )

        await svc._consumer.receive(record)

        drift_info = await svc.get_clock_drift(eq)
        assert isinstance(drift_info, ClockDriftInfo)
        # At least one sample was recorded
        assert drift_info.sample_count >= 1

    @pytest.mark.asyncio
    async def test_receive_updates_stream_sequence(self) -> None:
        """Consumer.receive() should update stream last_sequence_number."""
        from simulator.persistence.ports import GeneratedRecord

        eq = DEFAULT_EQUIPMENT_NAME
        svc = _make_service_with_mock_clients()
        svc._stream_statuses[eq] = StreamStatus(
            equipment_name=eq,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )

        now_iso = datetime.now(UTC).isoformat()
        record = GeneratedRecord(
            kind="data",
            equipment_name=eq,
            plan_id="plan-001",
            name="BondForce",
            value="42.0",
            equipment_time=now_iso,
            sequence=7,
            attributes={"record_id": "r-7", "quality": "good"},
        )

        await svc._consumer.receive(record)

        ss = svc._stream_statuses[eq]
        assert ss.last_sequence_number == 7
