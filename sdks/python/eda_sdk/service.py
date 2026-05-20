from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from eda_sdk.client.e125_grpc_client import E125GrpcClient
from eda_sdk.client.e132_grpc_client import E132GrpcClient
from eda_sdk.client.e134_grpc_client import E134GrpcClient
from eda_sdk.config.defaults import (
    DEFAULT_EQUIPMENT_NAME,
    DEFAULT_PARAMETERS,
    DEFAULT_PASSWORD,
    DEFAULT_PLAN_NAME,
    DEFAULT_PRINCIPAL_ID,
)
from eda_sdk.consumer.e134_grpc_receiver import E134ConsumerGrpcServer
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.errors import EdaAmbiguousEquipmentError, EdaRecoveryInProgressError
from eda_sdk.models.connection import (
    ClockDriftInfo,
    ConnectionState,
    PlanStateProjection,
    RuntimeStatus,
    StreamStatus,
)
from eda_sdk.models.records import (
    ConsumerStatus,
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    ExceptionRecord,
    NotificationQuery,
    NotificationRecord,
    PlanDefinition,
)
from eda_sdk.models.metadata import (
    EquipmentMetadata,
    EquipmentNode,
    EventDef,
    ExceptionDef,
    MetadataRevisionStatus,
    NodeDescription,
    ParameterDef,
    SemiObjectTypeDef,
    StateMachineDef,
    TypeDef,
    UnitDef,
)
from eda_sdk.runtime.connection_registry import ConnectionRegistry
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort

logger = logging.getLogger(__name__)

_CLOCK_DRIFT_WARNING_THRESHOLD_SECONDS = 5.0


class EdaService:
    def __init__(
        self,
        e132_endpoint: str,
        e134_endpoint: str | None = None,
        store: SdkPersistencePort | None = None,
    ) -> None:
        self._e132_endpoint = e132_endpoint
        self._e134_endpoint = e134_endpoint or e132_endpoint
        self._store = store or InMemorySdkPersistence()
        self._consumer = EdaConsumer(self._store)
        self._consumer.attach_service(self)
        self._e125_client = E125GrpcClient(e132_endpoint)
        self._e132_client = E132GrpcClient(e132_endpoint)
        self._e134_client: E134GrpcClient | None = None
        self._e134_consumer_server: E134ConsumerGrpcServer | None = None
        self._connections: dict[str, dict[str, object]] = {}
        self._active_plan: PlanDefinition | None = None
        self._session_id: str | None = None

        # Phase 4 runtime state
        self._registry = ConnectionRegistry()
        self._plan_projections: dict[str, dict[str, PlanStateProjection]] = {}
        self._stream_statuses: dict[str, StreamStatus] = {}
        self._clock_drift_data: dict[str, list[float]] = {}

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    async def connect(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        principal_id: str = DEFAULT_PRINCIPAL_ID,
        password: str = DEFAULT_PASSWORD,
    ) -> None:
        self._registry.register(equipment_name)
        # Initialise stream status
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="starting",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )
        self._clock_drift_data.setdefault(equipment_name, [])

        await self._store.initialize()
        await self._consumer.start(equipment_name)
        self._e134_consumer_server = E134ConsumerGrpcServer(self._consumer, equipment_name=equipment_name)
        self._e134_consumer_server.start()
        try:
            session = self._e132_client.establish_session(
                equipment_name,
                principal_id,
                password,
                self.e134_consumer_endpoint,
            )
            self._session_id = session.session_id
            self._e134_client = E134GrpcClient(self._e134_endpoint, session.session_id)
            logger.info("Connected to equipment %s, session_id=%s", equipment_name, self._session_id)
        except Exception as exc:
            logger.error("Failed to connect to equipment %s: %s", equipment_name, exc)
            self._registry.update_state(
                equipment_name,
                ConnectionState.DISCONNECTED,
                error=str(exc),
            )
            if self._e134_consumer_server is not None:
                self._e134_consumer_server.stop()
                self._e134_consumer_server = None
            raise
        self._connections[equipment_name] = {
            "equipment_name": equipment_name,
            "session_id": session.session_id,
            "principal_id": principal_id,
            "connected": True,
            "transport": "grpc",
        }
        self._registry.update_state(equipment_name, ConnectionState.ESTABLISHED)
        # Initialise stream as healthy once session is up
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )

    async def disconnect(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        self._registry.update_state(equipment_name, ConnectionState.CLOSING)
        logger.info("Disconnected from equipment %s", equipment_name)
        if self._session_id is not None:
            self._e132_client.close_session(self._session_id)
            self._session_id = None
        if equipment_name in self._connections:
            self._connections[equipment_name]["connected"] = False
        if self._e134_consumer_server is not None:
            self._e134_consumer_server.stop()
            self._e134_consumer_server = None
        if self._e134_client is not None:
            self._e134_client.close()
            self._e134_client = None
        self._registry.update_state(equipment_name, ConnectionState.CLOSED)
        if equipment_name in self._stream_statuses:
            ss = self._stream_statuses[equipment_name]
            self._stream_statuses[equipment_name] = StreamStatus(
                equipment_name=ss.equipment_name,
                stream_state="stopped",
                last_message_at=ss.last_message_at,
                last_sequence_number=ss.last_sequence_number,
                gap_detected=ss.gap_detected,
                replay_count=ss.replay_count,
                dropped_count=ss.dropped_count,
            )

    def close(self) -> None:
        self._e125_client.close()
        self._e132_client.close()
        if self._e134_client is not None:
            self._e134_client.close()

    @property
    def e134_consumer_endpoint(self) -> str | None:
        return self._e134_consumer_server.endpoint if self._e134_consumer_server else None

    # ------------------------------------------------------------------
    # Phase 4: Runtime status APIs
    # ------------------------------------------------------------------

    def _require_single_equipment(self, equipment_name: str | None) -> str:
        """Resolve equipment name; raise EdaAmbiguousEquipmentError if ambiguous."""
        if equipment_name is not None:
            return equipment_name
        connections = list(self._connections.keys())
        if len(connections) == 1:
            return connections[0]
        if len(connections) == 0:
            return DEFAULT_EQUIPMENT_NAME
        raise EdaAmbiguousEquipmentError(connections)

    def _is_degraded(self, equipment_name: str) -> bool:
        return self._registry.get_state(equipment_name) == ConnectionState.DEGRADED_READ_ONLY

    def _assert_not_degraded(self, equipment_name: str, operation: str) -> None:
        if self._is_degraded(equipment_name):
            raise EdaRecoveryInProgressError(equipment_name)

    async def get_runtime_status(
        self, equipment_name: str | None = None
    ) -> RuntimeStatus | list[RuntimeStatus]:
        """Return connection runtime status for one or all equipment."""
        all_states = self._registry.get_all_states()
        if not all_states and equipment_name is None:
            return []

        if equipment_name is not None:
            return self._build_runtime_status(equipment_name)

        # If only one equipment registered, return single object for convenience
        if len(all_states) == 1:
            name = next(iter(all_states))
            return self._build_runtime_status(name)

        return [self._build_runtime_status(name) for name in all_states]

    def _build_runtime_status(self, equipment_name: str) -> RuntimeStatus:
        state = self._registry.get_state(equipment_name)
        meta = self._registry.get_metadata(equipment_name)
        conn = self._connections.get(equipment_name, {})
        return RuntimeStatus(
            equipment_name=equipment_name,
            state=state,
            session_id=str(conn.get("session_id", "")) or None,
            connected_at=meta.get("connected_at"),
            degraded_at=meta.get("degraded_at"),
            last_error=meta.get("last_error"),
            local_only=(state == ConnectionState.DEGRADED_READ_ONLY),
        )

    async def get_plan_projection(
        self,
        equipment_name: str,
        plan_id: str | None = None,
    ) -> PlanStateProjection | list[PlanStateProjection]:
        """Return the projected plan state for the named equipment."""
        projections = self._plan_projections.get(equipment_name, {})
        if plan_id is not None:
            if plan_id in projections:
                return projections[plan_id]
            # Return an UNKNOWN projection rather than raising
            return PlanStateProjection(
                plan_id=plan_id,
                projected_state="UNKNOWN",
                definition_revision=None,
                source="local",
                source_event_id=None,
                sequence_number=None,
                equipment_time=None,
                observed_at=datetime.now(UTC).isoformat(),
                confidence=0.0,
            )
        return list(projections.values())

    async def reconcile(
        self,
        equipment_name: str,
        scope: str | None = None,
    ) -> dict[str, object]:
        """Re-synchronise projected state with the equipment.

        Queries the live E134 plan list and updates plan projections.
        Returns a summary of what changed.
        """
        self._registry.update_state(equipment_name, ConnectionState.RECONCILING)
        changes: list[str] = []
        try:
            if self._e134_client is not None and (scope is None or scope == "plans"):
                defined_ids = self._e134_client.list_defined_plans()
                active_ids = self._e134_client.list_active_plans()
                now_iso = datetime.now(UTC).isoformat()
                for pid in defined_ids:
                    projected_state = "ACTIVE" if pid in active_ids else "DEFINED"
                    projection = PlanStateProjection(
                        plan_id=pid,
                        projected_state=projected_state,
                        definition_revision=None,
                        source="reconciled",
                        source_event_id=None,
                        sequence_number=None,
                        equipment_time=None,
                        observed_at=now_iso,
                        confidence=1.0,
                    )
                    self._plan_projections.setdefault(equipment_name, {})[pid] = projection
                    changes.append(f"plan:{pid}={projected_state}")
        finally:
            # Return to ESTABLISHED if we were reconciling from a connected state;
            # otherwise back to DEGRADED or DISCONNECTED.
            conn = self._connections.get(equipment_name, {})
            if conn.get("connected"):
                self._registry.update_state(equipment_name, ConnectionState.ESTABLISHED)
            else:
                self._registry.update_state(equipment_name, ConnectionState.DISCONNECTED)

        return {
            "equipment_name": equipment_name,
            "scope": scope or "all",
            "changes": changes,
            "reconciled_at": datetime.now(UTC).isoformat(),
        }

    async def get_stream_status(
        self, equipment_name: str | None = None
    ) -> StreamStatus | list[StreamStatus]:
        """Return Consumer stream status for one or all equipment."""
        if equipment_name is not None:
            return self._stream_statuses.get(
                equipment_name,
                StreamStatus(
                    equipment_name=equipment_name,
                    stream_state="stopped",
                    last_message_at=None,
                    last_sequence_number=None,
                    gap_detected=False,
                    replay_count=0,
                    dropped_count=0,
                ),
            )
        statuses = list(self._stream_statuses.values())
        if len(statuses) == 1:
            return statuses[0]
        return statuses

    async def get_clock_drift(
        self, equipment_name: str | None = None
    ) -> ClockDriftInfo | list[ClockDriftInfo]:
        """Return clock drift diagnostics for one or all equipment."""
        if equipment_name is not None:
            return self._build_clock_drift(equipment_name)
        names = list(self._clock_drift_data.keys())
        if len(names) == 1:
            return self._build_clock_drift(names[0])
        return [self._build_clock_drift(n) for n in names]

    def _build_clock_drift(self, equipment_name: str) -> ClockDriftInfo:
        samples = self._clock_drift_data.get(equipment_name, [])
        if samples:
            avg = sum(samples) / len(samples)
            max_drift = max(abs(s) for s in samples)
        else:
            avg = 0.0
            max_drift = 0.0
        return ClockDriftInfo(
            equipment_name=equipment_name,
            drift_seconds=avg,
            sample_count=len(samples),
            max_drift_seconds=max_drift,
            warning_threshold_seconds=_CLOCK_DRIFT_WARNING_THRESHOLD_SECONDS,
        )

    def record_clock_drift_sample(self, equipment_name: str, drift_seconds: float) -> None:
        """Record a single clock drift sample (called by consumer on receive)."""
        samples = self._clock_drift_data.setdefault(equipment_name, [])
        samples.append(drift_seconds)
        # Keep only the last 1000 samples to bound memory
        if len(samples) > 1000:
            self._clock_drift_data[equipment_name] = samples[-1000:]

    def update_stream_on_receive(self, equipment_name: str, sequence_number: int) -> None:
        """Update stream status when a record is received (called by consumer)."""
        existing = self._stream_statuses.get(equipment_name)
        if existing is None:
            return
        prev_seq = existing.last_sequence_number
        gap_detected = existing.gap_detected
        if prev_seq is not None and sequence_number > prev_seq + 1:
            gap_detected = True
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="healthy",
            last_message_at=datetime.now(UTC).isoformat(),
            last_sequence_number=sequence_number,
            gap_detected=gap_detected,
            replay_count=existing.replay_count,
            dropped_count=existing.dropped_count,
        )

    # ------------------------------------------------------------------
    # Existing public APIs (unchanged, Phase 1/2/3 compatible)
    # ------------------------------------------------------------------

    async def health_check(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        return {"equipment_name": equipment_name, "alive": True, "connected": equipment_name in self._connections}

    async def discover_interfaces(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> list[str]:
        return self._e132_client.discover_interfaces()

    async def get_e132_security_snapshot(self) -> dict[str, object]:
        return {
            "defined_privileges": self._e132_client.list_defined_privileges(),
            "acl": self._e132_client.list_acl(),
            "active_sessions": self._e132_client.list_active_sessions(),
            "transport": "grpc-e132",
        }

    async def get_equipment_metadata(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        return self._e125_client.get_metadata(equipment_name, session_id=self._session_id)

    async def list_connections(self) -> list[dict[str, object]]:
        return list(self._connections.values())

    async def start_phase1_default_collection(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        sampling_interval_seconds: float = 1.0,
    ) -> PlanDefinition:
        if equipment_name not in self._connections:
            await self.connect(equipment_name)
        self._assert_not_degraded(equipment_name, "start_phase1_default_collection")
        client = self._require_e134_client()
        plan = client.define_plan(
            equipment_name=equipment_name,
            plan_name=DEFAULT_PLAN_NAME,
            parameters=DEFAULT_PARAMETERS,
            sampling_interval_seconds=sampling_interval_seconds,
        )
        self._active_plan = client.activate_plan(
            plan.plan_id or "",
            equipment_name=equipment_name,
            plan_name=plan.plan_name,
            parameters=plan.parameters,
        )
        self._update_plan_projection(equipment_name, self._active_plan, "ACTIVE")
        return self._active_plan

    async def stop_phase1_default_collection(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        self._assert_not_degraded(equipment_name, "stop_phase1_default_collection")
        if self._active_plan and self._active_plan.plan_id:
            self._require_e134_client().deactivate_plan(self._active_plan.plan_id)
            self._update_plan_projection(equipment_name, self._active_plan, "DEACTIVATED")
            self._active_plan = None

    async def define_plan(
        self,
        plan_name: str,
        parameters: tuple[str, ...],
        sampling_interval_seconds: float,
    ) -> PlanDefinition:
        eq = DEFAULT_EQUIPMENT_NAME
        self._assert_not_degraded(eq, "define_plan")
        plan = self._require_e134_client().define_plan(
            eq,
            plan_name,
            parameters,
            sampling_interval_seconds,
        )
        self._update_plan_projection(eq, plan, "DEFINED")
        return plan

    async def activate_plan(self, plan_id: str) -> PlanDefinition:
        eq = DEFAULT_EQUIPMENT_NAME
        self._assert_not_degraded(eq, "activate_plan")
        logger.info("Activating plan %s", plan_id)
        plan = self._require_e134_client().get_plan_definition(plan_id, eq)
        activated = self._require_e134_client().activate_plan(
            plan_id,
            eq,
            plan.plan_name,
            plan.parameters,
        )
        self._update_plan_projection(eq, activated, "ACTIVE")
        return activated

    async def deactivate_plan(self, plan_id: str) -> None:
        eq = DEFAULT_EQUIPMENT_NAME
        self._assert_not_degraded(eq, "deactivate_plan")
        self._require_e134_client().deactivate_plan(plan_id)
        # Update projection to DEACTIVATED
        projections = self._plan_projections.setdefault(eq, {})
        if plan_id in projections:
            existing = projections[plan_id]
            projections[plan_id] = PlanStateProjection(
                plan_id=existing.plan_id,
                projected_state="DEACTIVATED",
                definition_revision=existing.definition_revision,
                source="local",
                source_event_id=None,
                sequence_number=existing.sequence_number,
                equipment_time=None,
                observed_at=datetime.now(UTC).isoformat(),
                confidence=0.9,
            )

    async def delete_plan(self, plan_id: str) -> None:
        eq = DEFAULT_EQUIPMENT_NAME
        self._assert_not_degraded(eq, "delete_plan")
        self._require_e134_client().delete_plan(plan_id)
        projections = self._plan_projections.get(eq, {})
        projections.pop(plan_id, None)

    async def list_defined_plans(self) -> list[str]:
        return self._require_e134_client().list_defined_plans()

    async def list_active_plans(self) -> list[str]:
        return self._require_e134_client().list_active_plans()

    async def get_plan_definition(self, plan_id: str) -> PlanDefinition:
        return self._require_e134_client().get_plan_definition(plan_id, DEFAULT_EQUIPMENT_NAME)

    async def wait_for_records(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        min_records: int = 1,
        timeout_seconds: float = 10.0,
    ) -> ConsumerStatus:
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            status = self.get_consumer_status(equipment_name)
            if status.data_records >= min_records:
                return status
            await asyncio.sleep(0.05)
        raise TimeoutError(f"timed out waiting for {min_records} data records")

    def get_consumer_status(self, equipment_name: str | None = None) -> ConsumerStatus:
        return self._consumer.status()

    async def query_collected_data(self, query: DataQuery) -> list[DataRecord]:
        return await self._store.query_data(query)

    async def query_events(self, query: EventQuery) -> list[EventRecord]:
        return await self._store.query_events(query)

    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]:
        return await self._store.query_exceptions(query)

    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]:
        return await self._store.query_notifications(query)

    # ------------------------------------------------------------------
    # Phase 2: E125 metadata methods (typed domain objects)
    # ------------------------------------------------------------------

    async def get_equipment_structure(
        self, equipment_name: str | None = None
    ) -> EquipmentNode:
        return self._e125_client.get_equipment_structure(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
    ) -> list[NodeDescription]:
        return self._e125_client.get_node_descriptions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
            node_ids=node_ids,
        )

    async def get_parameters_metadata(
        self, equipment_name: str | None = None
    ) -> list[ParameterDef]:
        return self._e125_client.get_parameters(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_events_metadata(
        self, equipment_name: str | None = None
    ) -> list[EventDef]:
        return self._e125_client.get_events(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_exceptions_metadata(
        self, equipment_name: str | None = None
    ) -> list[ExceptionDef]:
        return self._e125_client.get_exceptions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_type_definitions(
        self, equipment_name: str | None = None
    ) -> list[TypeDef]:
        return self._e125_client.get_type_definitions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_units(
        self, equipment_name: str | None = None
    ) -> list[UnitDef]:
        return self._e125_client.get_units(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_semi_object_types(
        self, equipment_name: str | None = None
    ) -> list[SemiObjectTypeDef]:
        return self._e125_client.get_semi_object_types(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_latest_metadata_revision(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        return self._e125_client.get_latest_metadata_revision(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_metadata_status(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        return await self.get_latest_metadata_revision(equipment_name)

    async def get_full_metadata(
        self, equipment_name: str | None = None
    ) -> EquipmentMetadata:
        return self._e125_client.get_full_metadata(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _require_e134_client(self) -> E134GrpcClient:
        if self._e134_client is None:
            raise RuntimeError("SDK is not connected to E134")
        return self._e134_client

    def _update_plan_projection(
        self,
        equipment_name: str,
        plan: PlanDefinition,
        projected_state: str,
    ) -> None:
        """Update the local plan projection after a write operation."""
        if plan.plan_id is None:
            return
        projections = self._plan_projections.setdefault(equipment_name, {})
        projections[plan.plan_id] = PlanStateProjection(
            plan_id=plan.plan_id,
            projected_state=projected_state,
            definition_revision=None,
            source="local",
            source_event_id=None,
            sequence_number=None,
            equipment_time=None,
            observed_at=datetime.now(UTC).isoformat(),
            confidence=0.9,
        )
