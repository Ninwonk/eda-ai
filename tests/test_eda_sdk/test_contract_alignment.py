"""Tests for data/runtime/governance contract alignment fixes.

Covers:
- docs/06 §8.3 record identity fields (equipment_id, source_profile,
  session_id_hash, replayed_at)
- docs/05 §7.4.2 PlanStateProjection confidence enum
- docs/05 §7.3.2 FROZEN connection state
- docs/07 §9.9 AuditEvent sdk_result_summary / error_summary
- async get_consumer_status signature
- governed wrappers for fallback signal diagnostics
"""
from __future__ import annotations

import inspect
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.governance import (
    CallerIdentity,
    GovernancePolicy,
    GovernedEdaService,
)
from eda_sdk.models.connection import ConnectionState, PlanStateProjection
from eda_sdk.models.records import (
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    ExceptionRecord,
    NotificationQuery,
    NotificationRecord,
)
from eda_sdk.models.wire import GeneratedRecord
from eda_sdk.runtime.connection_registry import ConnectionRegistry
from eda_sdk.service import EdaService
from eda_sdk.store.persistence import InMemorySdkPersistence
from eda_sdk.store.sqlite_persistence import SqliteSdkPersistence
from eda_sdk.transforms.generated_record import to_sdk_record

NOW_ISO = datetime.now(UTC).isoformat()


def _wire(kind: str, name: str = "BondForce", value: float | str = 1.5) -> GeneratedRecord:
    return GeneratedRecord(
        kind=kind,
        equipment_name="HB-C2W-9000-A",
        plan_id="plan-1",
        name=name,
        value=value,
        equipment_time=NOW_ISO,
        sequence=1,
        attributes={},
    )


# ---------------------------------------------------------------------------
# Data contract §8.3 identity fields
# ---------------------------------------------------------------------------


def test_record_models_expose_contract_identity_fields() -> None:
    for cls in (DataRecord, EventRecord, ExceptionRecord, NotificationRecord):
        fields = {f for f in cls.__dataclass_fields__}
        assert {"equipment_id", "source_profile", "session_id_hash", "replayed_at"} <= fields, (
            f"{cls.__name__} is missing data-contract identity fields"
        )


@pytest.mark.parametrize("kind", ["data", "event", "exception", "notification"])
def test_to_sdk_record_populates_identity_defaults(kind: str) -> None:
    record = to_sdk_record(_wire(kind))
    assert record.equipment_id == "HB-C2W-9000-A"
    assert record.source_profile == "simulator_extended"
    assert record.session_id_hash is None
    assert record.replayed_at is None


@pytest.mark.asyncio
async def test_consumer_stamps_equipment_context_on_records() -> None:
    store = InMemorySdkPersistence()
    await store.initialize()
    consumer = EdaConsumer(store)
    await consumer.start("HB-C2W-9000-A")
    consumer.set_equipment_context(
        "HB-C2W-9000-A",
        equipment_id="EQ-9000",
        source_profile="vendor_compat",
        session_id="session-abc",
    )

    await consumer.receive(_wire("data"))

    records = await store.query_data(DataQuery(equipment_name="HB-C2W-9000-A"))
    assert len(records) == 1
    assert records[0].equipment_id == "EQ-9000"
    assert records[0].source_profile == "vendor_compat"
    assert records[0].session_id_hash is not None
    assert len(records[0].session_id_hash) == 16
    assert "session-abc" not in records[0].session_id_hash


@pytest.mark.asyncio
async def test_sqlite_round_trips_identity_fields() -> None:
    store = SqliteSdkPersistence(":memory:")
    await store.initialize()
    try:
        base = {
            "equipment_name": "HB-C2W-9000-A",
            "plan_id": "plan-1",
            "equipment_time": datetime.now(UTC),
            "sequence": 7,
            "attributes": {},
            "equipment_id": "EQ-9000",
            "source_profile": "strict_standard",
            "session_id_hash": "abcd1234abcd1234",
            "replayed_at": datetime.now(UTC),
        }
        await store.append_data(
            DataRecord(parameter_name="BondForce", value=1.0, **base)
        )
        await store.append_event(
            EventRecord(event_name="ProcessStart", description="d", **base)
        )
        await store.append_exception(
            ExceptionRecord(exception_name="Alarm", severity="warning", state="set", **base)
        )
        await store.append_notification(
            NotificationRecord(notification_type="dcp", message="m", **base)
        )

        data = await store.query_data(DataQuery(equipment_name="HB-C2W-9000-A"))
        events = await store.query_events(EventQuery(equipment_name="HB-C2W-9000-A"))
        exceptions = await store.query_exceptions(ExceptionQuery(equipment_name="HB-C2W-9000-A"))
        notifications = await store.query_notifications(
            NotificationQuery(equipment_name="HB-C2W-9000-A")
        )
        for records in (data, events, exceptions, notifications):
            assert len(records) == 1
            record = records[0]
            assert record.equipment_id == "EQ-9000"
            assert record.source_profile == "strict_standard"
            assert record.session_id_hash == "abcd1234abcd1234"
            assert record.replayed_at is not None
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# Runtime contract §7.4.2 projection confidence enum
# ---------------------------------------------------------------------------


def test_plan_state_projection_confidence_is_string_enum() -> None:
    annotation = PlanStateProjection.__dataclass_fields__["confidence"].type
    assert "str" in str(annotation)


@pytest.mark.asyncio
async def test_unknown_projection_reports_stale_confidence() -> None:
    svc = EdaService(e132_endpoint="localhost:1", e134_endpoint="localhost:1")
    projection = await svc.get_plan_projection("HB-C2W-9000-A", "missing-plan")
    assert isinstance(projection, PlanStateProjection)
    assert projection.projected_state == "UNKNOWN"
    assert projection.confidence == "stale"


# ---------------------------------------------------------------------------
# Runtime contract §7.3.2 FROZEN state
# ---------------------------------------------------------------------------


def test_connection_state_includes_frozen() -> None:
    assert ConnectionState.FROZEN.value == "FROZEN"


def test_registry_records_frozen_metadata() -> None:
    registry = ConnectionRegistry()
    registry.register("EQ-1")
    registry.update_state("EQ-1", ConnectionState.FROZEN, error="equipment restart detected")
    assert registry.get_state("EQ-1") == ConnectionState.FROZEN
    meta = registry.get_metadata("EQ-1")
    assert meta["frozen_at"] is not None
    assert meta["last_error"] == "equipment restart detected"


# ---------------------------------------------------------------------------
# Async get_consumer_status signature (SDK contract consistency)
# ---------------------------------------------------------------------------


def test_get_consumer_status_is_async_on_both_layers() -> None:
    assert inspect.iscoroutinefunction(EdaService.get_consumer_status)
    assert inspect.iscoroutinefunction(GovernedEdaService.get_consumer_status)


# ---------------------------------------------------------------------------
# Governance contract §9.9 audit summaries + fallback signal wrappers
# ---------------------------------------------------------------------------


def _make_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.get_fallback_signals = MagicMock(return_value=[])
    sdk.clear_fallback_signals = MagicMock()
    sdk._registry = ConnectionRegistry()
    return sdk


@pytest.mark.asyncio
async def test_audit_event_carries_sdk_result_summary() -> None:
    sdk = _make_sdk()
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(),
        caller=CallerIdentity(caller_id="user-1"),
    )
    await governed.query_collected_data("HB-C2W-9000-A")
    event = governed.get_audit_events()[-1]
    assert event.decision == "allow"
    assert event.sdk_result_summary is not None
    assert event.error_summary is None


@pytest.mark.asyncio
async def test_audit_event_carries_error_summary_on_sdk_error() -> None:
    sdk = _make_sdk()
    sdk.query_collected_data = AsyncMock(side_effect=RuntimeError("boom"))
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(),
        caller=CallerIdentity(caller_id="user-1"),
    )
    with pytest.raises(RuntimeError):
        await governed.query_collected_data("HB-C2W-9000-A")
    event = governed.get_audit_events()[-1]
    assert event.decision == "sdk_error"
    assert event.error_summary is not None
    assert event.error_summary.get("error_type") == "RuntimeError"
    assert event.sdk_result_summary is None


@pytest.mark.asyncio
async def test_fallback_signal_wrappers_are_governed_and_audited() -> None:
    sdk = _make_sdk()
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(),
        caller=CallerIdentity(caller_id="user-1"),
    )

    signals = await governed.get_fallback_signals(limit=5)
    assert signals == []
    sdk.get_fallback_signals.assert_called_once_with(5)
    assert governed.get_audit_events()[-1].operation == "get_fallback_signals"

    await governed.clear_fallback_signals()
    sdk.clear_fallback_signals.assert_called_once()
    assert governed.get_audit_events()[-1].operation == "clear_fallback_signals"
