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
    EquipmentConnection,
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
    HealthStatus,
    NotificationQuery,
    NotificationRecord,
    PlanDefinition,
    TimeRange,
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
from eda_sdk.models.session import EquipmentInfo, SessionInfo  # noqa: F401
from eda_sdk.runtime.connection_registry import ConnectionRegistry
from eda_sdk.security.credentials import CredentialProvider, PlaintextCredentialProvider
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort

logger = logging.getLogger(__name__)

_CLOCK_DRIFT_WARNING_THRESHOLD_SECONDS = 5.0


class EdaService:
    def __init__(
        self,
        e132_endpoint: str | None = None,
        e134_endpoint: str | None = None,
        store: SdkPersistencePort | None = None,
        connections: list[EquipmentConnection] | None = None,
        credential_provider: CredentialProvider | None = None,
    ) -> None:
        # Legacy single-endpoint mode (backward compat)
        self._default_e132_endpoint: str | None = e132_endpoint
        self._default_e134_endpoint: str | None = e134_endpoint or e132_endpoint

        # Per-equipment connection configuration objects (optional)
        self._equipment_connections: dict[str, EquipmentConnection] = {}
        if connections:
            for conn in connections:
                self._equipment_connections[conn.name] = conn

        # Global credential provider fallback (used when EquipmentConnection
        # has no per-equipment provider configured)
        self._credential_provider: CredentialProvider = (
            credential_provider or PlaintextCredentialProvider()
        )

        self._store = store or InMemorySdkPersistence()
        self._consumer = EdaConsumer(self._store)
        self._consumer.attach_service(self)

        # Per-equipment E132 and E125 clients (one per distinct equipment/endpoint)
        self._e132_clients: dict[str, E132GrpcClient] = {}
        self._e125_clients: dict[str, E125GrpcClient] = {}

        # Per-equipment state (keyed by equipment_name)
        self._sessions: dict[str, str] = {}              # equipment_name -> session_id
        self._e134_clients: dict[str, E134GrpcClient] = {}
        self._consumer_servers: dict[str, E134ConsumerGrpcServer] = {}
        self._active_plans: dict[str, PlanDefinition | None] = {}
        self._connections: dict[str, dict[str, object]] = {}

        # Phase 4 runtime state
        self._registry = ConnectionRegistry()
        self._plan_projections: dict[str, dict[str, PlanStateProjection]] = {}
        self._stream_statuses: dict[str, StreamStatus] = {}
        self._clock_drift_data: dict[str, list[float]] = {}

    # ------------------------------------------------------------------
    # Internal helpers — per-equipment client resolution
    # ------------------------------------------------------------------

    def _get_e132_client(self, equipment_name: str) -> E132GrpcClient:
        """Return (creating if needed) the E132GrpcClient for *equipment_name*."""
        if equipment_name not in self._e132_clients:
            eq_conn = self._equipment_connections.get(equipment_name)
            if eq_conn is not None:
                endpoint = eq_conn.grpc_endpoint
                self._e132_clients[equipment_name] = E132GrpcClient(
                    endpoint,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    ca_cert=eq_conn.tls_ca_cert,
                    client_cert=eq_conn.tls_client_cert,
                    client_key=eq_conn.tls_client_key,
                    server_name=eq_conn.tls_server_name,
                )
            elif self._default_e132_endpoint:
                self._e132_clients[equipment_name] = E132GrpcClient(self._default_e132_endpoint)
            else:
                raise RuntimeError(
                    f"No E132 endpoint configured for equipment '{equipment_name}'. "
                    "Pass e132_endpoint to EdaService() or provide an EquipmentConnection."
                )
        return self._e132_clients[equipment_name]

    def _get_e125_client(self, equipment_name: str) -> E125GrpcClient:
        """Return (creating if needed) the E125GrpcClient for *equipment_name*."""
        if equipment_name not in self._e125_clients:
            eq_conn = self._equipment_connections.get(equipment_name)
            if eq_conn is not None:
                endpoint = eq_conn.grpc_endpoint
                self._e125_clients[equipment_name] = E125GrpcClient(
                    endpoint,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    tls_ca_cert=eq_conn.tls_ca_cert,
                    tls_client_cert=eq_conn.tls_client_cert,
                    tls_client_key=eq_conn.tls_client_key,
                    tls_server_name=eq_conn.tls_server_name,
                )
            elif self._default_e132_endpoint:
                endpoint = self._default_e132_endpoint
                self._e125_clients[equipment_name] = E125GrpcClient(endpoint)
            else:
                raise RuntimeError(
                    f"No E125 endpoint configured for equipment '{equipment_name}'."
                )
        return self._e125_clients[equipment_name]

    def _resolve_password(
        self,
        equipment_name: str,
        *,
        credential_ref: str | None,
        password: str | None,
    ) -> str:
        """Resolve the ACL password using the configured credential provider.

        Resolution order:
        1. ``credential_ref`` argument → ``equipment_connection.credential_provider``
           (or global provider).
        2. ``password`` argument (local-dev / test path — plaintext).
        3. ``EquipmentConnection.credential_ref`` on the registered connection.
        4. ``DEFAULT_PASSWORD`` fallback (local-dev / test only).
        """
        eq_conn = self._equipment_connections.get(equipment_name)

        if credential_ref is not None:
            provider = (
                (eq_conn.credential_provider if eq_conn else None)
                or self._credential_provider
            )
            return provider.get_password(credential_ref)

        if password is not None:
            return password

        if eq_conn is not None and eq_conn.credential_ref is not None:
            provider = eq_conn.credential_provider or self._credential_provider
            return provider.get_password(eq_conn.credential_ref)

        return DEFAULT_PASSWORD  # fallback for local-dev / tests

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    async def connect(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        principal_id: str | None = None,
        password: str | None = None,
        credential_ref: str | None = None,
    ) -> SessionInfo:
        self._registry.register(equipment_name)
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

        # Resolve principal_id from EquipmentConnection.client_id if not provided
        eq_conn = self._equipment_connections.get(equipment_name)
        resolved_principal_id = principal_id or (
            eq_conn.client_id if eq_conn else DEFAULT_PRINCIPAL_ID
        )

        resolved_password = self._resolve_password(
            equipment_name,
            credential_ref=credential_ref,
            password=password,
        )

        await self._store.initialize()
        await self._consumer.start(equipment_name)

        # Build consumer server with TLS configuration from EquipmentConnection
        consumer_tls_kwargs: dict[str, object] = {}
        if eq_conn is not None and (eq_conn.tls_enabled or eq_conn.tls_mtls):
            consumer_tls_kwargs = {
                "tls_enabled": eq_conn.tls_enabled or eq_conn.tls_mtls,
                "tls_mtls": eq_conn.tls_mtls,
                "tls_ca_cert": eq_conn.tls_ca_cert,
                "tls_server_cert": eq_conn.tls_client_cert,  # consumer uses client cert as server cert
                "tls_server_key": eq_conn.tls_client_key,
            }
        consumer_server = E134ConsumerGrpcServer(
            self._consumer,
            equipment_name=equipment_name,
            connection_registry=self._registry,
            **consumer_tls_kwargs,
        )
        consumer_server.start()
        self._consumer_servers[equipment_name] = consumer_server

        e132_client = self._get_e132_client(equipment_name)
        try:
            session = e132_client.establish_session(
                equipment_name,
                resolved_principal_id,
                resolved_password,
                consumer_server.endpoint,
            )
            self._sessions[equipment_name] = session.session_id

            # Determine E134 endpoint and TLS config for this equipment
            if eq_conn is not None:
                e134_ep = eq_conn.e134_endpoint or eq_conn.grpc_endpoint
                self._e134_clients[equipment_name] = E134GrpcClient(
                    e134_ep,
                    session.session_id,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    tls_ca_cert=eq_conn.tls_ca_cert,
                    tls_client_cert=eq_conn.tls_client_cert,
                    tls_client_key=eq_conn.tls_client_key,
                    tls_server_name=eq_conn.tls_server_name,
                )
            else:
                e134_ep = self._default_e134_endpoint or self._default_e132_endpoint
                if e134_ep is None:
                    raise RuntimeError(f"No E134 endpoint for equipment '{equipment_name}'")
                self._e134_clients[equipment_name] = E134GrpcClient(e134_ep, session.session_id)

            # Start session keepalive (SessionUsageStream ping)
            ping_interval = (
                eq_conn.ping_interval_seconds
                if eq_conn is not None
                else 30.0
            )
            e132_client.start_session_keepalive(
                session.session_id,
                ping_interval_seconds=ping_interval,
                on_failure=self._on_session_keepalive_failure,
            )

            logger.info("Connected to equipment %s, session_id=%s", equipment_name, session.session_id)
        except Exception as exc:
            logger.error("Failed to connect to equipment %s: %s", equipment_name, exc)
            self._registry.update_state(
                equipment_name,
                ConnectionState.DISCONNECTED,
                error=str(exc),
            )
            consumer_server.stop()
            self._consumer_servers.pop(equipment_name, None)
            raise
        self._connections[equipment_name] = {
            "equipment_name": equipment_name,
            "session_id": session.session_id,
            "principal_id": resolved_principal_id,
            "connected": True,
            "transport": "grpc",
        }
        self._registry.update_state(equipment_name, ConnectionState.ESTABLISHED)
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="healthy",
            last_message_at=None,
            last_sequence_number=None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )
        return session

    async def disconnect(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        self._registry.update_state(equipment_name, ConnectionState.CLOSING)
        logger.info("Disconnected from equipment %s", equipment_name)
        session_id = self._sessions.pop(equipment_name, None)
        e132_client = self._e132_clients.get(equipment_name)
        if session_id is not None and e132_client is not None:
            try:
                e132_client.stop_session_keepalive(session_id)
                e132_client.close_session(session_id)
            except Exception:
                logger.exception("Failed to close E132 session for %s", equipment_name)
        if equipment_name in self._connections:
            self._connections[equipment_name]["connected"] = False
        consumer_server = self._consumer_servers.pop(equipment_name, None)
        if consumer_server is not None:
            consumer_server.stop()
        e134_client = self._e134_clients.pop(equipment_name, None)
        if e134_client is not None:
            e134_client.close()
        self._active_plans.pop(equipment_name, None)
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
        for equipment_name, session_id in list(self._sessions.items()):
            e132_client = self._e132_clients.get(equipment_name)
            if e132_client is not None:
                try:
                    e132_client.stop_session_keepalive(session_id)
                    e132_client.close_session(session_id)
                except Exception:
                    logger.exception("Failed to close E132 session for %s during service close", equipment_name)
        self._sessions.clear()
        for server in self._consumer_servers.values():
            try:
                server.stop()
            except Exception:
                pass
        self._consumer_servers.clear()
        for client in self._e134_clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._e134_clients.clear()
        for client in self._e132_clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._e132_clients.clear()
        for client in self._e125_clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._e125_clients.clear()

    def get_consumer_endpoint(self, equipment_name: str) -> str | None:
        server = self._consumer_servers.get(equipment_name)
        return server.endpoint if server else None

    @property
    def e134_consumer_endpoint(self) -> str | None:
        """Backward-compat: return endpoint of the most recently started consumer."""
        if self._consumer_servers:
            return next(iter(self._consumer_servers.values())).endpoint
        return None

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
            e134_client = self._e134_clients.get(equipment_name)
            if e134_client is not None and (scope is None or scope == "plans"):
                defined_ids = e134_client.list_defined_plans()
                active_ids = e134_client.list_active_plans()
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
    # Session recovery / auto-reconnect (P0)
    # ------------------------------------------------------------------

    def _on_session_keepalive_failure(self, session_id: str, exc: Exception) -> None:
        """Callback invoked by E132 keepalive thread when the stream breaks.

        Transitions the equipment to DEGRADED_READ_ONLY and spawns a
        background reconnection task with exponential backoff.
        """
        # Find the equipment name for this session
        equipment_name: str | None = None
        for eq_name, sid in self._sessions.items():
            if sid == session_id:
                equipment_name = eq_name
                break
        if equipment_name is None:
            return

        logger.warning(
            "Session keepalive failed for equipment '%s' (session=%s): %s. "
            "Entering DEGRADED_READ_ONLY state.",
            equipment_name, session_id, exc,
        )
        self._registry.update_state(
            equipment_name,
            ConnectionState.DEGRADED_READ_ONLY,
            error=str(exc),
        )
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="degraded",
            last_message_at=self._stream_statuses.get(equipment_name, StreamStatus(
                equipment_name=equipment_name, stream_state="degraded",
                last_message_at=None, last_sequence_number=None,
                gap_detected=False, replay_count=0, dropped_count=0,
            )).last_message_at,
            last_sequence_number=self._stream_statuses.get(equipment_name, StreamStatus(
                equipment_name=equipment_name, stream_state="degraded",
                last_message_at=None, last_sequence_number=None,
                gap_detected=False, replay_count=0, dropped_count=0,
            )).last_sequence_number,
            gap_detected=True,
            replay_count=0,
            dropped_count=0,
        )

        # Spawn background reconnection
        import threading
        t = threading.Thread(
            target=self._reconnect_with_backoff,
            args=(equipment_name,),
            name=f"eda-reconnect-{equipment_name}",
            daemon=True,
        )
        t.start()

    def _reconnect_with_backoff(self, equipment_name: str) -> None:
        """Attempt to re-establish a session with exponential backoff.

        After reconnection, reconciles DCP projections before allowing writes.
        """
        import time as _time

        max_attempts = 10
        base_delay = 1.0
        max_delay = 60.0

        for attempt in range(max_attempts):
            delay = min(base_delay * (2 ** attempt), max_delay)
            _time.sleep(delay)

            state = self._registry.get_state(equipment_name)
            if state in (ConnectionState.CLOSED, ConnectionState.CLOSING):
                logger.info("Reconnection aborted for '%s': state is %s", equipment_name, state)
                return

            logger.info(
                "Reconnection attempt %d/%d for equipment '%s'",
                attempt + 1, max_attempts, equipment_name,
            )

            try:
                # Re-establish the E132 session
                eq_conn = self._equipment_connections.get(equipment_name)
                conn_data = self._connections.get(equipment_name, {})
                principal_id = str(conn_data.get("principal_id", DEFAULT_PRINCIPAL_ID))
                resolved_password = self._resolve_password(
                    equipment_name, credential_ref=None, password=None
                )

                e132_client = self._get_e132_client(equipment_name)
                consumer_ep = self.get_consumer_endpoint(equipment_name)

                session = e132_client.establish_session(
                    equipment_name,
                    principal_id,
                    resolved_password,
                    consumer_ep,
                )
                self._sessions[equipment_name] = session.session_id

                # Update E134 client with new session
                old_e134 = self._e134_clients.pop(equipment_name, None)
                if old_e134:
                    try:
                        old_e134.close()
                    except Exception:
                        pass
                if eq_conn is not None:
                    e134_ep = eq_conn.e134_endpoint or eq_conn.grpc_endpoint
                    self._e134_clients[equipment_name] = E134GrpcClient(
                        e134_ep,
                        session.session_id,
                        tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                        tls_mtls=eq_conn.tls_mtls,
                        tls_ca_cert=eq_conn.tls_ca_cert,
                        tls_client_cert=eq_conn.tls_client_cert,
                        tls_client_key=eq_conn.tls_client_key,
                        tls_server_name=eq_conn.tls_server_name,
                    )
                else:
                    e134_ep = self._default_e134_endpoint or self._default_e132_endpoint
                    if e134_ep:
                        self._e134_clients[equipment_name] = E134GrpcClient(e134_ep, session.session_id)

                # Restart keepalive
                ping_interval = eq_conn.ping_interval_seconds if eq_conn else 30.0
                e132_client.start_session_keepalive(
                    session.session_id,
                    ping_interval_seconds=ping_interval,
                    on_failure=self._on_session_keepalive_failure,
                )

                # Reconcile DCP projections
                self._registry.update_state(equipment_name, ConnectionState.RECONCILING)
                try:
                    e134_client = self._e134_clients.get(equipment_name)
                    if e134_client is not None:
                        defined_ids = e134_client.list_defined_plans()
                        active_ids = e134_client.list_active_plans()
                        now_iso = datetime.now(UTC).isoformat()
                        projections = self._plan_projections.setdefault(equipment_name, {})
                        projections.clear()
                        for pid in defined_ids:
                            projected_state = "ACTIVE" if pid in active_ids else "DEFINED"
                            projections[pid] = PlanStateProjection(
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
                except Exception as reconcile_exc:
                    logger.warning("DCP reconciliation failed for '%s': %s", equipment_name, reconcile_exc)

                # Mark as re-established
                self._registry.update_state(equipment_name, ConnectionState.ESTABLISHED)
                self._connections[equipment_name]["session_id"] = session.session_id
                self._connections[equipment_name]["connected"] = True
                self._stream_statuses[equipment_name] = StreamStatus(
                    equipment_name=equipment_name,
                    stream_state="healthy",
                    last_message_at=None,
                    last_sequence_number=None,
                    gap_detected=False,
                    replay_count=0,
                    dropped_count=0,
                )
                logger.info(
                    "Successfully reconnected to equipment '%s', session=%s",
                    equipment_name, session.session_id,
                )
                return

            except Exception as reconnect_exc:
                logger.warning(
                    "Reconnection attempt %d failed for '%s': %s",
                    attempt + 1, equipment_name, reconnect_exc,
                )

        # All attempts exhausted
        logger.error("All reconnection attempts exhausted for equipment '%s'", equipment_name)
        self._registry.update_state(
            equipment_name,
            ConnectionState.DISCONNECTED,
            error="All reconnection attempts exhausted",
        )

    async def _ensure_connected(self, equipment_name: str) -> None:
        """Auto-connect on first call if the equipment has auto_connect=True.

        This implements the 'first-call auto-connect' pattern from the design doc.
        """
        if equipment_name in self._sessions:
            return  # already connected

        eq_conn = self._equipment_connections.get(equipment_name)
        if eq_conn is not None and eq_conn.auto_connect:
            logger.info("Auto-connecting to equipment '%s' on first call", equipment_name)
            await self.connect(equipment_name)
        elif equipment_name not in self._connections:
            # Not connected and not configured for auto-connect
            raise RuntimeError(
                f"Not connected to equipment '{equipment_name}'. "
                "Call connect() first or set auto_connect=True in the connection config."
            )

    # ------------------------------------------------------------------
    # Existing public APIs (unchanged, Phase 1/2/3 compatible)
    # ------------------------------------------------------------------

    async def health_check(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> HealthStatus:
        connected = equipment_name in self._connections
        session_id = self._sessions.get(equipment_name)
        try:
            import time as _t
            t0 = _t.monotonic()
            alive = self._get_e132_client(equipment_name).is_alive()
            latency_ms = (_t.monotonic() - t0) * 1000
        except Exception:
            alive = False
            latency_ms = None
        return HealthStatus(
            equipment_name=equipment_name,
            alive=alive,
            connected=connected,
            session_id=session_id,
            latency_ms=latency_ms,
        )

    async def discover_interfaces(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> list[str]:
        return self._get_e132_client(equipment_name).discover_interfaces()

    async def get_e132_security_snapshot(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        e132_client = self._get_e132_client(equipment_name)
        sid = self._sessions.get(equipment_name)
        return {
            "defined_privileges": e132_client.list_defined_privileges(session_id=sid),
            "acl": e132_client.list_acl(session_id=sid),
            "active_sessions": e132_client.list_active_sessions(session_id=sid),
            "transport": "grpc-e132",
        }

    async def get_equipment_metadata(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        session_id = self._sessions.get(equipment_name)
        return self._get_e125_client(equipment_name).get_metadata(equipment_name, session_id=session_id)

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
        client = self._require_e134_client(equipment_name)
        plan = client.define_plan(
            equipment_name=equipment_name,
            plan_name=DEFAULT_PLAN_NAME,
            parameters=DEFAULT_PARAMETERS,
            sampling_interval_seconds=sampling_interval_seconds,
        )
        active = client.activate_plan(
            plan.plan_id or "",
            equipment_name=equipment_name,
            plan_name=plan.plan_name,
            parameters=plan.parameters,
        )
        self._active_plans[equipment_name] = active
        self._update_plan_projection(equipment_name, active, "ACTIVE")
        return active

    async def stop_phase1_default_collection(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        self._assert_not_degraded(equipment_name, "stop_phase1_default_collection")
        active = self._active_plans.get(equipment_name)
        if active and active.plan_id:
            self._require_e134_client(equipment_name).deactivate_plan(active.plan_id)
            self._update_plan_projection(equipment_name, active, "DEACTIVATED")
            self._active_plans[equipment_name] = None

    async def define_plan(
        self,
        plan_name: str | None = None,
        parameters: tuple[str, ...] | list[str] | None = None,
        sampling_interval_seconds: float = 1.0,
        equipment_name: str | None = None,
        *,
        plan_def: PlanDefinition | None = None,
    ) -> PlanDefinition:
        """Define a new data collection plan.

        Supports both the legacy positional signature and the contract-aligned form:
        - Legacy: ``define_plan(plan_name, parameters, sampling_interval, equipment_name)``
        - Contract: ``define_plan(equipment_name=..., plan_def=PlanDefinition(...))``
        """
        if plan_def is not None:
            # Contract-aligned path
            eq = equipment_name or plan_def.equipment_name or self._require_single_equipment(None)
            pn = plan_def.plan_name
            params = plan_def.parameters
            interval = plan_def.sampling_interval_seconds
        else:
            eq = self._require_single_equipment(equipment_name)
            pn = plan_name or DEFAULT_PLAN_NAME
            params = tuple(parameters) if parameters else DEFAULT_PARAMETERS
            interval = sampling_interval_seconds
        await self._ensure_connected(eq)
        self._assert_not_degraded(eq, "define_plan")
        plan = self._require_e134_client(eq).define_plan(
            eq,
            pn,
            params,
            interval,
        )
        self._update_plan_projection(eq, plan, "DEFINED")
        return plan

    async def activate_plan(self, plan_id: str, equipment_name: str | None = None) -> PlanDefinition:
        eq = self._require_single_equipment(equipment_name)
        self._assert_not_degraded(eq, "activate_plan")
        logger.info("Activating plan %s", plan_id)
        client = self._require_e134_client(eq)
        plan = client.get_plan_definition(plan_id, eq)
        activated = client.activate_plan(
            plan_id,
            eq,
            plan.plan_name,
            plan.parameters,
        )
        self._update_plan_projection(eq, activated, "ACTIVE")
        return activated

    async def deactivate_plan(self, plan_id: str, equipment_name: str | None = None) -> None:
        eq = self._require_single_equipment(equipment_name)
        self._assert_not_degraded(eq, "deactivate_plan")
        self._require_e134_client(eq).deactivate_plan(plan_id)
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

    async def delete_plan(self, plan_id: str, equipment_name: str | None = None) -> None:
        eq = self._require_single_equipment(equipment_name)
        self._assert_not_degraded(eq, "delete_plan")
        self._require_e134_client(eq).delete_plan(plan_id)
        projections = self._plan_projections.get(eq, {})
        projections.pop(plan_id, None)

    async def list_defined_plans(self, equipment_name: str | None = None) -> list[str]:
        eq = self._require_single_equipment(equipment_name)
        return self._require_e134_client(eq).list_defined_plans()

    async def list_active_plans(self, equipment_name: str | None = None) -> list[str]:
        eq = self._require_single_equipment(equipment_name)
        return self._require_e134_client(eq).list_active_plans()

    async def get_plan_definition(self, plan_id: str, equipment_name: str | None = None) -> PlanDefinition:
        eq = self._require_single_equipment(equipment_name)
        return self._require_e134_client(eq).get_plan_definition(plan_id, eq)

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

    async def query_collected_data(
        self,
        query: DataQuery | None = None,
        *,
        equipment_name: str | None = None,
        plan_id: str | None = None,
        time_range: TimeRange | None = None,
        param_names: tuple[str, ...] | list[str] | None = None,
        limit: int | None = None,
    ) -> list[DataRecord]:
        """Query collected data records.

        Accepts either a ``DataQuery`` object (backward compat) or keyword arguments
        matching the document contract: ``query_collected_data(equipment_name, plan_id?, time_range?, param_names?)``.
        """
        if query is None:
            eq = equipment_name or self._require_single_equipment(None)
            query = DataQuery(
                equipment_name=eq,
                plan_id=plan_id,
                parameter_names=tuple(param_names) if param_names else (),
                time_range=time_range or TimeRange(),
                limit=limit,
            )
        return await self._store.query_data(query)

    async def query_events(
        self,
        query: EventQuery | None = None,
        *,
        equipment_name: str | None = None,
        time_range: TimeRange | None = None,
        event_name: str | None = None,
        limit: int | None = None,
    ) -> list[EventRecord]:
        """Query event records.

        Accepts either an ``EventQuery`` object (backward compat) or keyword arguments.
        """
        if query is None:
            eq = equipment_name or self._require_single_equipment(None)
            query = EventQuery(
                equipment_name=eq,
                event_name=event_name,
                time_range=time_range or TimeRange(),
                limit=limit,
            )
        return await self._store.query_events(query)

    async def query_exceptions(
        self,
        query: ExceptionQuery | None = None,
        *,
        equipment_name: str | None = None,
        time_range: TimeRange | None = None,
        severity: str | None = None,
        limit: int | None = None,
    ) -> list[ExceptionRecord]:
        """Query exception records.

        Accepts either an ``ExceptionQuery`` object (backward compat) or keyword arguments.
        """
        if query is None:
            eq = equipment_name or self._require_single_equipment(None)
            query = ExceptionQuery(
                equipment_name=eq,
                severity=severity,
                time_range=time_range or TimeRange(),
                limit=limit,
            )
        return await self._store.query_exceptions(query)

    async def query_notifications(
        self,
        query: NotificationQuery | None = None,
        *,
        equipment_name: str | None = None,
        time_range: TimeRange | None = None,
        notification_type: str | None = None,
        limit: int | None = None,
    ) -> list[NotificationRecord]:
        """Query notification records.

        Accepts either a ``NotificationQuery`` object (backward compat) or keyword arguments.
        """
        if query is None:
            eq = equipment_name or self._require_single_equipment(None)
            query = NotificationQuery(
                equipment_name=eq,
                notification_type=notification_type,
                time_range=time_range or TimeRange(),
                limit=limit,
            )
        return await self._store.query_notifications(query)

    # ------------------------------------------------------------------
    # Phase 2: E125 metadata methods (typed domain objects)
    # ------------------------------------------------------------------

    async def get_equipment_structure(
        self, equipment_name: str | None = None
    ) -> EquipmentNode:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_equipment_structure(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
    ) -> list[NodeDescription]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_node_descriptions(
            eq,
            session_id=self._sessions.get(eq),
            node_ids=node_ids,
        )

    async def get_parameters_metadata(
        self, equipment_name: str | None = None
    ) -> list[ParameterDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_parameters(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_events_metadata(
        self, equipment_name: str | None = None
    ) -> list[EventDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_events(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_exceptions_metadata(
        self, equipment_name: str | None = None
    ) -> list[ExceptionDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_exceptions(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_type_definitions(
        self, equipment_name: str | None = None
    ) -> list[TypeDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_type_definitions(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_units(
        self, equipment_name: str | None = None
    ) -> list[UnitDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_units(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_semi_object_types(
        self, equipment_name: str | None = None
    ) -> list[SemiObjectTypeDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_semi_object_types(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_latest_metadata_revision(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_latest_metadata_revision(
            eq,
            session_id=self._sessions.get(eq),
        )

    async def get_metadata_status(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        return await self.get_latest_metadata_revision(equipment_name)

    async def get_full_metadata(
        self, equipment_name: str | None = None
    ) -> EquipmentMetadata:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        return self._get_e125_client(eq).get_full_metadata(
            eq,
            session_id=self._sessions.get(eq),
        )

    # ------------------------------------------------------------------
    # Canonical aliases (contract-aligned names)
    # ------------------------------------------------------------------

    async def get_parameters(
        self, equipment_name: str | None = None, locator: str | None = None
    ) -> list[ParameterDef]:
        result = await self.get_parameters_metadata(equipment_name)
        if locator:
            result = [p for p in result if getattr(p, 'locator', None) == locator or
                      getattr(p, 'source_id', None) == locator]
        return result

    async def get_state_machines(
        self, equipment_name: str | None = None, locator: str | None = None
    ) -> list[StateMachineDef]:
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        await self._ensure_connected(eq)
        result = self._get_e125_client(eq).get_state_machines(
            eq,
            session_id=self._sessions.get(eq),
        )
        if locator:
            result = [s for s in result if getattr(s, 'locator', None) == locator]
        return result

    async def get_events(
        self, equipment_name: str | None = None, locator: str | None = None
    ) -> list[EventDef]:
        result = await self.get_events_metadata(equipment_name)
        if locator:
            result = [e for e in result if getattr(e, 'locator', None) == locator or
                      getattr(e, 'source_id', None) == locator]
        return result

    async def get_exceptions(
        self, equipment_name: str | None = None, locator: str | None = None
    ) -> list[ExceptionDef]:
        result = await self.get_exceptions_metadata(equipment_name)
        if locator:
            result = [e for e in result if getattr(e, 'locator', None) == locator or
                      getattr(e, 'source_id', None) == locator]
        return result

    # ------------------------------------------------------------------
    # Equipment identity & security operations
    # ------------------------------------------------------------------

    async def get_equipment_info(
        self, equipment_name: str | None = None
    ) -> EquipmentInfo:
        """Return equipment identity via E132 GetEquipmentInformation."""
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        conn = self._connections.get(eq, {})
        principal_id = str(conn.get("principal_id", DEFAULT_PRINCIPAL_ID))
        return self._get_e132_client(eq).get_equipment_info(eq, principal_id)

    async def rotate_acl_password(
        self,
        new_password: str | None = None,
        equipment_name: str | None = None,
        principal_id: str = DEFAULT_PRINCIPAL_ID,
        credential_ref: str | None = None,
    ) -> None:
        """Change the ACL password for a principal via E132 ChangeACLPassword.

        Pass *credential_ref* to resolve the new password through the configured
        credential provider (production path).  Pass *new_password* for local-dev
        and test use only.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        session_id = self._sessions.get(eq)
        resolved = self._resolve_password(
            eq, credential_ref=credential_ref, password=new_password
        )
        self._get_e132_client(eq).change_acl_password(principal_id, resolved, session_id=session_id)

    # ------------------------------------------------------------------
    # Live equipment state
    # ------------------------------------------------------------------

    async def read_parameters(
        self,
        equipment_name: str | None = None,
        param_names: list[str] | None = None,
    ) -> list[DataRecord]:
        """Return the current parameter values via E134 GetParameterValues.

        Falls back to the most-recent collected values from the history store
        when the equipment does not support GetParameterValues.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        e134_client = self._e134_clients.get(eq)
        if e134_client is not None:
            try:
                live_values = e134_client.get_parameter_values(eq, param_names)
                if live_values:
                    now_iso = datetime.now(UTC).isoformat()
                    from eda_sdk.models.records import DataRecord as DR
                    results = []
                    for v in live_values:
                        results.append(DR(
                            equipment_name=eq,
                            plan_id="live",
                            parameter_name=v["name"],
                            value=v["value"],
                            unit=v.get("unit", ""),
                            equipment_time=datetime.now(UTC),
                            received_at=datetime.now(UTC),
                            quality="good",
                            record_id=f"live:{eq}:{v['name']}",
                            sequence=0,
                            attributes={"source": "live"},
                        ))
                    return results
            except Exception:
                logger.debug("GetParameterValues failed for %s, falling back to store", eq, exc_info=True)

        # Fall back to store: most-recent value per parameter
        records = await self._store.query_data(
            DataQuery(
                equipment_name=eq,
                parameter_names=tuple(param_names) if param_names else (),
            )
        )
        latest: dict[str, DataRecord] = {}
        for r in records:
            if r.parameter_name not in latest or r.equipment_time > latest[r.parameter_name].equipment_time:
                latest[r.parameter_name] = r
        return list(latest.values())

    async def get_current_exceptions(
        self, equipment_name: str | None = None
    ) -> list[ExceptionRecord]:
        """Return exceptions currently in the 'set' state (not yet cleared)."""
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        all_ex = await self._store.query_exceptions(ExceptionQuery(equipment_name=eq))
        latest: dict[str, ExceptionRecord] = {}
        for ex in all_ex:
            if ex.exception_name not in latest or ex.equipment_time > latest[ex.exception_name].equipment_time:
                latest[ex.exception_name] = ex
        return [ex for ex in latest.values() if ex.state == "set"]

    async def get_current_performance_status(
        self, equipment_name: str | None = None
    ) -> dict[str, object]:
        """Return DCP performance status via E134 GetCurrentPerformanceStatus.

        Falls back to a local projection summary when the equipment returns
        UNIMPLEMENTED.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        e134_client = self._e134_clients.get(eq)
        if e134_client is not None:
            try:
                live = e134_client.get_current_performance_status()
                if live is not None:
                    live["equipment_name"] = eq
                    live["sampled_at"] = datetime.now(UTC).isoformat()
                    return live
            except Exception:
                logger.debug("GetCurrentPerformanceStatus failed for %s, using projection", eq, exc_info=True)

        # Fallback: local projection + consumer counts
        projections = self._plan_projections.get(eq, {})
        consumer_status = self.get_consumer_status(eq)
        return {
            "equipment_name": eq,
            "active_plans": [pid for pid, p in projections.items() if p.projected_state == "ACTIVE"],
            "total_data_records": consumer_status.data_records,
            "total_event_records": consumer_status.event_records,
            "total_exception_records": consumer_status.exception_records,
            "sampled_at": datetime.now(UTC).isoformat(),
        }

    async def get_equipment_time(
        self, equipment_name: str | None = None
    ) -> datetime | None:
        """Return the equipment clock via E134 GetCurrentDateTime.

        Falls back to the most recently observed equipment timestamp from the
        history store when the RPC is unavailable.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        e134_client = self._e134_clients.get(eq)
        if e134_client is not None:
            try:
                dt = e134_client.get_current_datetime()
                if dt is not None:
                    return dt
            except Exception:
                logger.debug("GetCurrentDateTime failed for %s, using store fallback", eq, exc_info=True)

        # Fallback: most recent data record timestamp
        records = await self._store.query_data(DataQuery(equipment_name=eq, limit=1))
        if records:
            return records[-1].equipment_time
        return None

    # ------------------------------------------------------------------
    # Consumer status
    # ------------------------------------------------------------------

    def get_consumer_status(self, equipment_name: str | None = None) -> ConsumerStatus:
        """Return ``ConsumerStatus`` for *equipment_name* (or aggregate if None)."""
        if equipment_name is not None:
            return self._consumer.status_for_equipment(equipment_name)
        # Aggregate across all connected equipment
        return self._consumer.status()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _require_e134_client(self, equipment_name: str | None = None) -> E134GrpcClient:
        eq = equipment_name or self._require_single_equipment(None)
        client = self._e134_clients.get(eq)
        if client is None:
            raise RuntimeError(f"SDK is not connected to E134 for equipment '{eq}'")
        return client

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
