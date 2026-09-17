from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import replace
from datetime import UTC, datetime

from eda_sdk.alerting.engine import AlertEngine
from eda_sdk.alerting.models import (
    AlertDecision,
    AlertDecisionQuery,
    AlertPolicy,
    AlertTrigger,
    apply_policy_changes,
)
from eda_sdk.alerting.store import AlertStorePort, InMemoryAlertStore
from eda_sdk.alerting.validator import MetadataCatalogue, ValidationResult, validate_policy
from eda_sdk.client.e125_grpc_client import E125GrpcClient
from eda_sdk.client.e132_grpc_client import E132GrpcClient
from eda_sdk.client.e134_grpc_client import E134GrpcClient
from eda_sdk.config.defaults import (
    DEFAULT_EQUIPMENT_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_PLAN_NAME,
    DEFAULT_PRINCIPAL_ID,
)
from eda_sdk.consumer.e134_grpc_receiver import E134ConsumerGrpcServer
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.errors import (
    EdaAmbiguousEquipmentError,
    EdaRecoveryInProgressError,
    EdaSessionClosedByEquipmentError,
)
from eda_sdk.models.connection import (
    ClockDriftInfo,
    ConnectionStatus,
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
    ParameterValue,
    PerformanceStatus,
    NotificationQuery,
    NotificationRecord,
    PlanDefinition,
    PlanStatus,
    TimeRange,
)
from eda_sdk.models.metadata import (
    EquipmentMetadata,
    EquipmentNode,
    EventDef,
    ExceptionDef,
    InterfaceInfo,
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
from eda_sdk.runtime.managers import (
    ConnectionManager,
    ConsumerManager,
    DcpManager,
    FallbackSignal,
    HistoryService,
    RuntimeDiagnostics,
    SessionManager,
)
from eda_sdk.security.credentials import (
    CredentialProvider,
    EnvCredentialProvider,
    FileCredentialProvider,
    PlaintextCredentialProvider,
)
from eda_sdk.security.hashing import (
    LEGACY_E132_SHA256_HASH_ALGORITHM,
    normalize_hash_algorithm,
)
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort

logger = logging.getLogger(__name__)

_CLOCK_DRIFT_WARNING_THRESHOLD_SECONDS = 5.0


def _parse_sdk_config(
    config: dict[str, object],
) -> tuple[list[EquipmentConnection], CredentialProvider | None]:
    sdk_config = config.get("eda_sdk", config)
    if not isinstance(sdk_config, dict):
        raise TypeError("eda_sdk config must be a mapping")

    provider = _build_credential_provider(sdk_config.get("credential_provider"))
    connections: list[EquipmentConnection] = []
    raw_connections = sdk_config.get("equipment_connections", [])
    if not isinstance(raw_connections, list):
        raise TypeError("eda_sdk.equipment_connections must be a list")

    for item in raw_connections:
        if not isinstance(item, dict):
            raise TypeError("equipment connection entries must be mappings")
        tls = item.get("tls") if isinstance(item.get("tls"), dict) else {}
        credential = item.get("credential_provider")
        per_connection_provider = _build_credential_provider(credential) or provider
        credential_ref = None
        if isinstance(credential, dict):
            credential_ref = credential.get("ref")
        credential_ref = item.get("credential_ref", credential_ref)
        session = item.get("session") if isinstance(item.get("session"), dict) else {}
        consumer = sdk_config.get("consumer") if isinstance(sdk_config.get("consumer"), dict) else {}
        grpc_server = consumer.get("grpc_server") if isinstance(consumer.get("grpc_server"), dict) else {} # type: ignore
        consumer_tls = grpc_server.get("tls") if isinstance(grpc_server.get("tls"), dict) else {} # type: ignore
        connections.append(
            EquipmentConnection(
                name=str(item["name"]),
                equipment_id=str(item.get("equipment_id", item["name"])),
                compatibility_profile=str(item.get("compatibility_profile", "local_dev")),
                hash_algorithm=str(
                    item.get("hash_algorithm", "pbkdf2-hmac-sha256-100000")
                ),
                host=str(item.get("host", "localhost")),
                port=int(item["port"]),
                client_id=str(item.get("client_id", DEFAULT_PRINCIPAL_ID)),
                tls_enabled=bool(tls.get("enabled", False)), # type: ignore
                tls_mtls=bool(tls.get("mtls", False)), # type: ignore
                tls_ca_cert=tls.get("ca_cert"), # type: ignore
                tls_client_cert=tls.get("client_cert"), # type: ignore
                tls_client_key=tls.get("client_key"), # type: ignore
                tls_server_name=tls.get("server_name"), # type: ignore
                tls_expected_peer_identity=tls.get("expected_peer_identity"), # type: ignore
                consumer_tls_server_cert=consumer_tls.get("server_cert"), # type: ignore
                consumer_tls_server_key=consumer_tls.get("server_key"), # type: ignore
                credential_provider=per_connection_provider,
                credential_ref=credential_ref,
                ping_interval_seconds=float(session.get("ping_interval_seconds", 30.0)), # type: ignore
                auto_connect=bool(item.get("auto_connect", False)),
                e134_endpoint=item.get("e134_endpoint"),
                operational_destination=str(session.get("operational_destination", "CONSUMER")), # type: ignore
                notification_destination=str(session.get("notification_destination", "CONSUMER")), # type: ignore
            )
        )
    return connections, provider


def _build_credential_provider(raw: object) -> CredentialProvider | None:
    if raw is None:
        return None
    if isinstance(raw, CredentialProvider):
        return raw
    if not isinstance(raw, dict):
        raise TypeError("credential_provider must be a mapping or provider object")
    provider_type = str(raw.get("type", "env")).lower()
    if provider_type == "env":
        return EnvCredentialProvider()
    if provider_type == "file":
        return FileCredentialProvider()
    if provider_type in {"plaintext", "local_dev"}:
        return PlaintextCredentialProvider()
    if provider_type == "vault":
        raise NotImplementedError("vault credential provider is not implemented")
    raise ValueError(f"unknown credential_provider type {provider_type!r}")


class EdaService:
    def __init__(
        self,
        e132_endpoint: str | None = None,
        e134_endpoint: str | None = None,
        store: SdkPersistencePort | None = None,
        connections: list[EquipmentConnection] | None = None,
        credential_provider: CredentialProvider | None = None,
        config: dict[str, object] | None = None,
        alert_store: AlertStorePort | None = None,
    ) -> None:
        if config is not None:
            parsed_connections, parsed_provider = _parse_sdk_config(config)
            connections = connections or parsed_connections
            credential_provider = credential_provider or parsed_provider

        # Alert policies: matched against every stored record by the engine,
        # which connect() registers as a consumer observer.
        self._alert_store: AlertStorePort = alert_store or InMemoryAlertStore()
        self._alert_engine = AlertEngine(self._alert_store)
        self._alert_store_ready = False

        self.connection_manager = ConnectionManager(
            e132_endpoint=e132_endpoint,
            e134_endpoint=e134_endpoint,
            connections=connections,
            credential_provider=credential_provider,
        )
        self.session_manager = SessionManager()
        self.consumer_manager = ConsumerManager(store)
        self.dcp_manager = DcpManager()
        self.history_service = HistoryService(self.consumer_manager.store)
        self.runtime_diagnostics = RuntimeDiagnostics(
            registry=self.session_manager.registry,
            stream_statuses=self.consumer_manager.stream_statuses,
            clock_drift_data=self.consumer_manager.clock_drift_data,
            plan_projections=self.dcp_manager.plan_projections,
        )

        # Backward-compatible internal aliases; manager instances own the data.
        self._default_e132_endpoint = self.connection_manager.default_e132_endpoint
        self._default_e134_endpoint = self.connection_manager.default_e134_endpoint
        self._equipment_connections = self.connection_manager.equipment_connections
        self._credential_provider = self.connection_manager.credential_provider
        self._e132_clients = self.connection_manager.e132_clients
        self._e125_clients = self.connection_manager.e125_clients
        self._store = self.consumer_manager.store
        self._consumer = self.consumer_manager.consumer
        self.consumer_manager.attach_service(self)
        self._sessions = self.session_manager.sessions
        self._connections = self.session_manager.connections
        self._registry = self.session_manager.registry
        self._closing = self.session_manager.closing
        self._reconnect_stop = self.session_manager.reconnect_stop
        self._reconnect_threads = self.session_manager.reconnect_threads
        self._e134_clients = self.dcp_manager.e134_clients
        self._consumer_servers = self.consumer_manager.consumer_servers
        self._active_plans = self.dcp_manager.active_plans
        self._plan_projections = self.dcp_manager.plan_projections
        self._stream_statuses = self.consumer_manager.stream_statuses
        self._clock_drift_data = self.consumer_manager.clock_drift_data
        # equipment_name -> the error recorded when the equipment closed our
        # session on purpose. Blocks auto-reconnect until connect() is called
        # explicitly, so two clients sharing a principal cannot ping-pong.
        self._session_closed_by_equipment: dict[str, EdaSessionClosedByEquipmentError] = {}
        # equipment_name -> plan ids this SDK activated and still wants active.
        # Used to restore collection after a reconnect; reconciliation alone
        # only records what the equipment reports, it does not resume anything.
        self._desired_active_plans: dict[str, set[str]] = {}

    # ------------------------------------------------------------------
    # Internal helpers — per-equipment client resolution
    # ------------------------------------------------------------------

    def _get_e132_client(self, equipment_name: str) -> E132GrpcClient:
        """Return (creating if needed) the E132GrpcClient for *equipment_name*."""
        if not hasattr(self, "connection_manager"):
            if equipment_name in self._e132_clients:
                return self._e132_clients[equipment_name]
            if self._default_e132_endpoint:
                self._e132_clients[equipment_name] = E132GrpcClient(self._default_e132_endpoint)
                return self._e132_clients[equipment_name]
            raise RuntimeError(
                f"No E132 endpoint configured for equipment '{equipment_name}'. "
                "Pass e132_endpoint to EdaService() or provide an EquipmentConnection."
            )
        return self.connection_manager.get_e132_client(equipment_name)

    def _get_e125_client(self, equipment_name: str) -> E125GrpcClient:
        """Return (creating if needed) the E125GrpcClient for *equipment_name*."""
        if not hasattr(self, "connection_manager"):
            if equipment_name in self._e125_clients:
                return self._e125_clients[equipment_name]
            if self._default_e132_endpoint:
                self._e125_clients[equipment_name] = E125GrpcClient(self._default_e132_endpoint)
                return self._e125_clients[equipment_name]
            raise RuntimeError(f"No E125 endpoint configured for equipment '{equipment_name}'.")
        return self.connection_manager.get_e125_client(equipment_name)

    def _connection_client_id(self, equipment_name: str) -> str:
        conn = self._connections.get(equipment_name, {})
        value = str(conn.get("principal_id", ""))
        if value:
            return value
        eq_conn = self._equipment_connections.get(equipment_name)
        return eq_conn.client_id if eq_conn else DEFAULT_PRINCIPAL_ID

    def _include_legacy_session_metadata(self, equipment_name: str) -> bool:
        eq_conn = self._equipment_connections.get(equipment_name)
        if eq_conn is None:
            return False
        return (
            normalize_hash_algorithm(eq_conn.hash_algorithm)
            == LEGACY_E132_SHA256_HASH_ALGORITHM
        )

    def _resolve_password(
        self,
        equipment_name: str,
        *,
        credential_ref: str | None = None,
    ) -> str:
        """Resolve the ACL password using the configured credential provider.

        Production callers configure ``credential_ref`` on the equipment
        connection. Passing a reference directly is kept for administrative
        flows such as password rotation, not for plaintext passwords.
        """
        if not hasattr(self, "connection_manager"):
            eq_conn = self._equipment_connections.get(equipment_name)
            if credential_ref is not None:
                provider = (
                    (eq_conn.credential_provider if eq_conn else None)
                    or self._credential_provider
                )
                return provider.get_password(credential_ref)
            if eq_conn is not None and eq_conn.credential_ref is not None:
                provider = eq_conn.credential_provider or self._credential_provider
                return provider.get_password(eq_conn.credential_ref)
            if eq_conn is None and self._default_e132_endpoint is not None:
                return DEFAULT_PASSWORD
            raise RuntimeError(
                f"No credential_ref configured for equipment '{equipment_name}'. "
                "Configure EquipmentConnection.credential_ref and a credential provider."
            )
        return self.connection_manager.resolve_password(
            equipment_name,
            credential_ref=credential_ref,
        )

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    async def connect(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        principal_id: str | None = None,
        password: str | None = None,
    ) -> SessionInfo:
        self._registry.register(equipment_name)
        # An explicit connect() is the caller's decision to take the session
        # back, so clear any recorded equipment-side close.
        self._session_closed_by_equipment.pop(equipment_name, None)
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
        resolved_principal_id = principal_id or (eq_conn.client_id if eq_conn else DEFAULT_PRINCIPAL_ID)

        resolved_password = password if password is not None else self._resolve_password(equipment_name)

        await self._store.initialize()
        await self._ensure_alert_store()
        self._consumer.add_observer(self._alert_engine.on_record)
        await self._consumer.start(equipment_name)

        # Build consumer server with TLS configuration from EquipmentConnection
        consumer_tls_kwargs: dict[str, object] = {}
        if eq_conn is not None and (eq_conn.tls_enabled or eq_conn.tls_mtls):
            consumer_tls_kwargs = {
                "tls_enabled": eq_conn.tls_enabled or eq_conn.tls_mtls,
                "tls_mtls": eq_conn.tls_mtls,
                "tls_ca_cert": eq_conn.tls_ca_cert,
                "tls_server_cert": eq_conn.consumer_tls_server_cert,
                "tls_server_key": eq_conn.consumer_tls_server_key,
            }
            if eq_conn.tls_expected_peer_identity is not None:
                consumer_tls_kwargs["expected_peer_identity"] = (
                    eq_conn.tls_expected_peer_identity
                )
            elif eq_conn.tls_mtls:
                # In mTLS mode, require peer identity unless caller overrides it.
                consumer_tls_kwargs["expected_peer_identity"] = (
                    eq_conn.resolved_equipment_id
                )
        consumer_server = E134ConsumerGrpcServer(
            self._consumer,
            equipment_name=equipment_name,
            client_id=resolved_principal_id,
            connection_registry=self._registry,
            **consumer_tls_kwargs, # type: ignore
        )
        consumer_server.start()
        self._consumer_servers[equipment_name] = consumer_server

        e132_client = self._get_e132_client(equipment_name)
        try:
            session = e132_client.establish_session(
                eq_conn.resolved_equipment_id if eq_conn else equipment_name,
                resolved_principal_id,
                resolved_password,
                consumer_server.endpoint,
                operational_destination=(
                    eq_conn.operational_destination if eq_conn else "CONSUMER"
                ),
                notification_destination=(
                    eq_conn.notification_destination if eq_conn else "CONSUMER"
                ),
            )
            self._sessions[equipment_name] = session.session_id
            self._consumer.set_equipment_context(
                equipment_name,
                equipment_id=eq_conn.resolved_equipment_id if eq_conn else equipment_name,
                source_profile=eq_conn.compatibility_profile if eq_conn else "local_dev",
                session_id=session.session_id,
            )

            # Determine E134 endpoint and TLS config for this equipment
            if eq_conn is not None:
                e134_ep = eq_conn.e134_endpoint or eq_conn.grpc_endpoint
                self._e134_clients[equipment_name] = E134GrpcClient(
                    e134_ep,
                    session.session_id,
                    client_id=resolved_principal_id,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    tls_ca_cert=eq_conn.tls_ca_cert,
                    tls_client_cert=eq_conn.tls_client_cert,
                    tls_client_key=eq_conn.tls_client_key,
                    tls_server_name=eq_conn.tls_server_name,
                    include_legacy_session_id_metadata=self._include_legacy_session_metadata(
                        equipment_name
                    ),
                )
            else:
                e134_ep = self._default_e134_endpoint or self._default_e132_endpoint
                if e134_ep is None:
                    raise RuntimeError(f"No E134 endpoint for equipment '{equipment_name}'")
                self._e134_clients[equipment_name] = E134GrpcClient(
                    e134_ep,
                    session.session_id,
                    client_id=resolved_principal_id,
                )

            # Start session keepalive (SessionUsageStream ping)
            ping_interval = (
                eq_conn.ping_interval_seconds
                if eq_conn is not None
                else 30.0
            )
            e132_client.start_session_keepalive(
                session.session_id,
                resolved_principal_id,
                ping_interval_seconds=ping_interval,
                on_failure=self._on_session_keepalive_failure,
                on_session_closed=self._on_session_closed_by_equipment,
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
                e132_client.close_session(
                    session_id,
                    client_id=self._connection_client_id(equipment_name),
                )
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
        self._desired_active_plans.pop(equipment_name, None)
        self._session_closed_by_equipment.pop(equipment_name, None)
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
        self._closing = True
        if hasattr(self, "session_manager"):
            self.session_manager.closing = True
        self._reconnect_stop.set()
        equipment_names = set(self._sessions) | set(self._connections)
        for equipment_name in equipment_names:
            self._registry.update_state(equipment_name, ConnectionState.CLOSING)
        for equipment_name, session_id in list(self._sessions.items()):
            e132_client = self._e132_clients.get(equipment_name)
            if e132_client is not None:
                try:
                    e132_client.stop_session_keepalive(session_id)
                    e132_client.close_session(
                        session_id,
                        client_id=self._connection_client_id(equipment_name),
                    )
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
        for thread in list(self._reconnect_threads.values()):
            if thread.is_alive():
                thread.join(timeout=2.0)
        self._reconnect_threads.clear()
        for equipment_name in equipment_names:
            self._registry.update_state(equipment_name, ConnectionState.CLOSED)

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
                confidence="stale",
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
                        confidence="authoritative",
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
        if self._closing or self._reconnect_stop.is_set():
            return
        equipment_name: str | None = None
        for eq_name, sid in self._sessions.items():
            if sid == session_id:
                equipment_name = eq_name
                break
        if equipment_name is None:
            return
        if self._registry.get_state(equipment_name) in (ConnectionState.CLOSED, ConnectionState.CLOSING):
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

        existing = self._reconnect_threads.get(equipment_name)
        if existing is not None and existing.is_alive():
            return
        t = threading.Thread(
            target=self._reconnect_with_backoff,
            args=(equipment_name,),
            name=f"eda-reconnect-{equipment_name}",
            daemon=True,
        )
        self._reconnect_threads[equipment_name] = t
        t.start()

    def _restore_desired_plans(self, equipment_name: str) -> str | None:
        """Re-activate the plans this SDK had active before the session dropped.

        Reconciliation records what the equipment reports; it does not resume
        anything. Without this step a reconnect leaves every plan DEFINED and
        no records ever arrive again. Returns a message when some plan could
        not be restored, else ``None``.
        """
        desired = set(self._desired_active_plans.get(equipment_name, ()))
        if not desired:
            return None
        client = self._e134_clients.get(equipment_name)
        if client is None:
            return "no E134 client available to restore data collection"

        try:
            # Ask the equipment rather than trusting the local projection: the
            # projection may predate the drop.
            already_active = set(client.list_active_plans())
        except Exception as exc:
            return f"could not list active plans to restore data collection: {exc}"

        failures: list[str] = []
        for plan_id in sorted(desired):
            if plan_id in already_active:
                continue  # equipment kept it active across the drop
            try:
                plan = client.get_plan_definition(plan_id, equipment_name)
                activated = client.activate_plan(
                    plan_id,
                    equipment_name,
                    plan.plan_name,
                    plan.parameters,
                    events=plan.events,
                    exceptions=plan.exceptions,
                )
                self._update_plan_projection(equipment_name, activated, "ACTIVE")
                self._consumer.remember_plan_parameters(
                    equipment_name, activated.plan_id, activated.parameters
                )
                logger.info(
                    "Restored data collection for plan %s on '%s' after reconnect",
                    plan_id, equipment_name,
                )
            except Exception as exc:
                # The plan may have been deleted, or taken over by another
                # client, while we were disconnected. Stop asking for it.
                self._desired_active_plans.get(equipment_name, set()).discard(plan_id)
                failures.append(f"{plan_id}: {exc}")
                logger.warning(
                    "Could not restore plan %s on '%s' after reconnect: %s",
                    plan_id, equipment_name, exc,
                )
        if failures:
            return "data collection not restored for " + "; ".join(failures)
        return None

    def _on_session_closed_by_equipment(self, session_id: str) -> None:
        """Callback invoked when the equipment sends a SessionClosedNotification.

        This is a deliberate server-side close — typically another client
        established a session for the same principal and superseded this one.
        Reconnecting would just supersede *them* and start a ping-pong, so the
        connection goes to a terminal state and the reason is recorded for the
        caller instead.
        """
        if self._closing or self._reconnect_stop.is_set():
            return
        equipment_name: str | None = None
        for eq_name, sid in self._sessions.items():
            if sid == session_id:
                equipment_name = eq_name
                break
        if equipment_name is None:
            return

        error = EdaSessionClosedByEquipmentError(equipment_name, session_id)
        logger.error(
            "Equipment '%s' closed session %s (superseded or closed administratively). "
            "Not reconnecting automatically — call connect() again, or give this "
            "client its own principal.",
            equipment_name, session_id,
        )
        self._registry.update_state(
            equipment_name,
            ConnectionState.DISCONNECTED,
            error=str(error),
        )
        self._session_closed_by_equipment[equipment_name] = error
        self._sessions.pop(equipment_name, None)
        connection = self._connections.get(equipment_name)
        if connection is not None:
            connection["connected"] = False
            connection["session_id"] = None
        existing = self._stream_statuses.get(equipment_name)
        self._stream_statuses[equipment_name] = StreamStatus(
            equipment_name=equipment_name,
            stream_state="closed",
            last_message_at=existing.last_message_at if existing else None,
            last_sequence_number=existing.last_sequence_number if existing else None,
            gap_detected=False,
            replay_count=0,
            dropped_count=0,
        )

    def _reconnect_with_backoff(self, equipment_name: str) -> None:
        """Attempt to re-establish a session with exponential backoff.

        After reconnection, reconciles DCP projections before allowing writes.
        """
        max_attempts = 10
        base_delay = 1.0
        max_delay = 60.0

        try:
            for attempt in range(max_attempts):
                delay = min(base_delay * (2 ** attempt), max_delay)
                if self._reconnect_stop.wait(delay):
                    return

                state = self._registry.get_state(equipment_name)
                if self._closing or state in (ConnectionState.CLOSED, ConnectionState.CLOSING):
                    logger.info("Reconnection aborted for '%s': state is %s", equipment_name, state)
                    return
                if equipment_name in self._session_closed_by_equipment:
                    logger.info(
                        "Reconnection aborted for '%s': the equipment closed the session "
                        "deliberately; reconnecting would supersede the client that took over.",
                        equipment_name,
                    )
                    return

                logger.info(
                    "Reconnection attempt %d/%d for equipment '%s'",
                    attempt + 1, max_attempts, equipment_name,
                )

                try:
                    eq_conn = self._equipment_connections.get(equipment_name)
                    principal_id = self._connection_client_id(equipment_name)
                    resolved_password = self._resolve_password(equipment_name)

                    e132_client = self._get_e132_client(equipment_name)
                    consumer_ep = self.get_consumer_endpoint(equipment_name)

                    session = e132_client.establish_session(
                        eq_conn.resolved_equipment_id if eq_conn else equipment_name,
                        principal_id,
                        resolved_password,
                        consumer_ep,
                        operational_destination=(
                            eq_conn.operational_destination if eq_conn else "CONSUMER"
                        ),
                        notification_destination=(
                            eq_conn.notification_destination if eq_conn else "CONSUMER"
                        ),
                    )
                    self._sessions[equipment_name] = session.session_id
                    self._consumer.set_equipment_context(
                        equipment_name,
                        equipment_id=eq_conn.resolved_equipment_id if eq_conn else equipment_name,
                        source_profile=eq_conn.compatibility_profile if eq_conn else "local_dev",
                        session_id=session.session_id,
                    )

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
                            client_id=principal_id,
                            tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                            tls_mtls=eq_conn.tls_mtls,
                            tls_ca_cert=eq_conn.tls_ca_cert,
                            tls_client_cert=eq_conn.tls_client_cert,
                            tls_client_key=eq_conn.tls_client_key,
                            tls_server_name=eq_conn.tls_server_name,
                            include_legacy_session_id_metadata=self._include_legacy_session_metadata(
                                equipment_name
                            ),
                        )
                    else:
                        e134_ep = self._default_e134_endpoint or self._default_e132_endpoint
                        if e134_ep:
                            self._e134_clients[equipment_name] = E134GrpcClient(
                                e134_ep,
                                session.session_id,
                                client_id=principal_id,
                            )

                    ping_interval = eq_conn.ping_interval_seconds if eq_conn else 30.0
                    e132_client.start_session_keepalive(
                        session.session_id,
                        principal_id,
                        ping_interval_seconds=ping_interval,
                        on_failure=self._on_session_keepalive_failure,
                        on_session_closed=self._on_session_closed_by_equipment,
                    )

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
                                    confidence="authoritative",
                                )
                    except Exception as reconcile_exc:
                        logger.warning("DCP reconciliation failed for '%s': %s", equipment_name, reconcile_exc)
                        self._registry.update_state(
                            equipment_name,
                            ConnectionState.DEGRADED_READ_ONLY,
                            error=f"DCP reconciliation failed: {reconcile_exc}",
                        )
                        self._connections[equipment_name]["session_id"] = session.session_id
                        self._connections[equipment_name]["connected"] = True
                        self._stream_statuses[equipment_name] = StreamStatus(
                            equipment_name=equipment_name,
                            stream_state="degraded",
                            last_message_at=None,
                            last_sequence_number=None,
                            gap_detected=False,
                            replay_count=0,
                            dropped_count=0,
                        )
                        logger.info(
                            "Reconnected to equipment '%s' in DEGRADED_READ_ONLY mode "
                            "(reconciliation failed), session=%s",
                            equipment_name, session.session_id,
                        )
                        return

                    restore_error = self._restore_desired_plans(equipment_name)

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
                    if restore_error is not None:
                        # Reconnected, but collection is not what the caller
                        # asked for — surface it instead of looking healthy.
                        self._registry.update_state(
                            equipment_name,
                            ConnectionState.ESTABLISHED,
                            error=restore_error,
                        )
                    logger.info(
                        "Successfully reconnected to equipment '%s', session=%s%s",
                        equipment_name,
                        session.session_id,
                        f" ({restore_error})" if restore_error else "",
                    )
                    return

                except Exception as reconnect_exc:
                    logger.warning(
                        "Reconnection attempt %d failed for '%s': %s",
                        attempt + 1, equipment_name, reconnect_exc,
                    )

            logger.error("All reconnection attempts exhausted for equipment '%s'", equipment_name)
            self._registry.update_state(
                equipment_name,
                ConnectionState.DISCONNECTED,
                error="All reconnection attempts exhausted",
            )
        finally:
            current = threading.current_thread()
            if self._reconnect_threads.get(equipment_name) is current:
                self._reconnect_threads.pop(equipment_name, None)

    async def _ensure_connected(self, equipment_name: str) -> None:
        """Auto-connect on first call if the equipment has auto_connect=True.

        This implements the 'first-call auto-connect' pattern from the design doc.
        """
        if equipment_name in self._sessions:
            return  # already connected

        closed_by_equipment = self._session_closed_by_equipment.get(equipment_name)
        if closed_by_equipment is not None:
            # Auto-connecting here would supersede whoever took the session
            # over, which is how the ping-pong starts. Make the caller decide.
            raise closed_by_equipment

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
        if not session_id:
            return HealthStatus(
                equipment_name=equipment_name,
                alive=False,
                connected=connected,
                session_id=session_id,
                latency_ms=None,
            )
        try:
            import time as _t
            t0 = _t.monotonic()
            alive = self._get_e132_client(equipment_name).is_alive(
                session_id,
                self._connection_client_id(equipment_name),
            )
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

    async def discover_interfaces(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> list[InterfaceInfo]:
        return self._get_e132_client(equipment_name).discover_interfaces()

    async def get_e132_security_snapshot(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        e132_client = self._get_e132_client(equipment_name)
        sid = self._sessions.get(equipment_name)
        client_id = self._connection_client_id(equipment_name)
        return {
            "defined_privileges": e132_client.list_defined_privileges(session_id=sid, client_id=client_id),
            "acl": e132_client.list_acl(session_id=sid, client_id=client_id),
            "active_sessions": e132_client.list_active_sessions(session_id=sid, client_id=client_id),
            "active_session_details": e132_client.list_active_session_details(session_id=sid, client_id=client_id),
            "max_sessions": e132_client.get_max_sessions(session_id=sid, client_id=client_id),
            "session_ping_settings": e132_client.get_session_ping_settings(session_id=sid, client_id=client_id),
            "transport": "grpc-e132",
        }

    async def get_e132_max_sessions(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, int]:
        e132_client = self._get_e132_client(equipment_name)
        return e132_client.get_max_sessions(
            session_id=self._sessions.get(equipment_name),
            client_id=self._connection_client_id(equipment_name),
        )

    async def set_e132_max_sessions(
        self,
        max_sessions: int,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
    ) -> dict[str, int]:
        e132_client = self._get_e132_client(equipment_name)
        return e132_client.set_max_sessions(
            max_sessions,
            session_id=self._sessions.get(equipment_name),
            client_id=self._connection_client_id(equipment_name),
        )

    async def get_e132_session_ping_settings(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
    ) -> dict[str, int]:
        e132_client = self._get_e132_client(equipment_name)
        return e132_client.get_session_ping_settings(
            session_id=self._sessions.get(equipment_name),
            client_id=self._connection_client_id(equipment_name),
        )

    async def set_e132_session_ping_settings(
        self,
        *,
        ping_interval: int,
        ping_response_timeout: int,
        ping_maximum_failures: int,
        ping_retry_interval: int,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
    ) -> None:
        e132_client = self._get_e132_client(equipment_name)
        e132_client.set_session_ping_settings(
            ping_interval=ping_interval,
            ping_response_timeout=ping_response_timeout,
            ping_maximum_failures=ping_maximum_failures,
            ping_retry_interval=ping_retry_interval,
            session_id=self._sessions.get(equipment_name),
            client_id=self._connection_client_id(equipment_name),
        )

    async def initiate_change_session_endpoint(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        consumer_endpoint: str | None = None,
    ) -> dict[str, object]:
        endpoint = consumer_endpoint or self.get_consumer_endpoint(equipment_name)
        if endpoint is None:
            raise RuntimeError(f"No Consumer endpoint is active for equipment '{equipment_name}'.")
        e132_client = self._get_e132_client(equipment_name)
        return e132_client.initiate_change_session_endpoint(
            endpoint,
            session_id=self._sessions.get(equipment_name),
            client_id=self._connection_client_id(equipment_name),
        )

    async def get_equipment_metadata(self, equipment_name: str | None = None) -> dict[str, object]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        session_id = self._sessions.get(eq)
        return self._get_e125_client(eq).get_metadata(
            eq,
            session_id=session_id,
            client_id=self._connection_client_id(eq),
        )

    async def list_connections(self) -> list[ConnectionStatus]:
        statuses: list[ConnectionStatus] = []
        names = set(self._equipment_connections) | set(self._connections) | set(self._registry.get_all_states())
        for name in sorted(names):
            conn = self._connections.get(name, {})
            meta = self._registry.get_metadata(name)
            state = self._registry.get_state(name)
            statuses.append(
                ConnectionStatus(
                    equipment_name=name,
                    connected=bool(conn.get("connected", False)),
                    state=state,
                    session_id=str(conn.get("session_id", "")) or None,
                    transport=str(conn.get("transport", "grpc")),
                    last_error=meta.get("last_error"),
                )
            )
        return statuses

    async def _default_collection_parameters(self, equipment_name: str) -> tuple[str, ...]:
        parameters = await self.get_parameters_metadata(equipment_name)
        parameter_names = tuple(
            parameter.parameter_id
            for parameter in parameters
            if parameter.parameter_id
        )
        if not parameter_names:
            raise RuntimeError(
                f"No parameters returned by server for equipment '{equipment_name}'."
            )
        return parameter_names[:1]

    async def _start_default_collection(
        self,
        equipment_name: str,
        sampling_interval_seconds: float,
        *,
        operation_name: str,
        include_legacy_reports: bool,
    ) -> PlanDefinition:
        if equipment_name not in self._connections:
            await self.connect(equipment_name)
        self._assert_not_degraded(equipment_name, operation_name)
        client = self._require_e134_client(equipment_name)
        default_parameters = await self._default_collection_parameters(equipment_name)
        default_events = ("CycleCompleted",) if include_legacy_reports else ()
        default_exceptions = ("HeadTemperatureHigh",) if include_legacy_reports else ()
        plan = client.define_plan(
            equipment_name=equipment_name,
            plan_name=DEFAULT_PLAN_NAME,
            parameters=default_parameters,
            sampling_interval_seconds=sampling_interval_seconds,
            events=default_events,
            exceptions=default_exceptions,
        )
        active = client.activate_plan(
            plan.plan_id or "",
            equipment_name=equipment_name,
            plan_name=plan.plan_name,
            parameters=plan.parameters,
            events=plan.events,
            exceptions=plan.exceptions,
        )
        self._active_plans[equipment_name] = active
        if active.plan_id:
            self._desired_active_plans.setdefault(equipment_name, set()).add(active.plan_id)
        self._consumer.remember_plan_parameters(
            equipment_name,
            active.plan_id,
            active.parameters,
        )
        self._update_plan_projection(equipment_name, active, "ACTIVE")
        return active

    async def start_default_collection(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        sampling_interval_seconds: float = 1.0,
    ) -> PlanDefinition:
        """Start the default data collection plan using server metadata."""
        return await self._start_default_collection(
            equipment_name=equipment_name,
            sampling_interval_seconds=sampling_interval_seconds,
            operation_name="start_default_collection",
            include_legacy_reports=False,
        )

    async def stop_default_collection(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        """Stop the default data collection plan."""
        self._assert_not_degraded(equipment_name, "stop_default_collection")
        active = self._active_plans.get(equipment_name)
        if active and active.plan_id:
            self._require_e134_client(equipment_name).deactivate_plan(active.plan_id)
            self._update_plan_projection(equipment_name, active, "DEACTIVATED")
            self._desired_active_plans.get(equipment_name, set()).discard(active.plan_id)
            self._active_plans[equipment_name] = None

    # ------------------------------------------------------------------
    # Backward-compatible aliases. The phase1_ prefix is historical; new code
    # should use start_default_collection / stop_default_collection.
    # ------------------------------------------------------------------

    async def start_phase1_default_collection(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        sampling_interval_seconds: float = 1.0,
    ) -> PlanDefinition:
        """Backward-compatible legacy default collection helper."""
        return await self._start_default_collection(
            equipment_name=equipment_name,
            sampling_interval_seconds=sampling_interval_seconds,
            operation_name="start_phase1_default_collection",
            include_legacy_reports=True,
        )

    async def stop_phase1_default_collection(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        """Backward-compatible alias for :meth:`stop_default_collection`."""
        return await self.stop_default_collection(equipment_name=equipment_name)

    async def define_plan(
        self,
        equipment_name_or_plan_name: str | None = None,
        plan_def: PlanDefinition | tuple[str, ...] | list[str] | None = None,
        sampling_interval_seconds: float | None = None,
        *,
        plan_name: str | None = None,
        parameters: tuple[str, ...] | list[str] | None = None,
        equipment_name: str | None = None,
        plan_id: str | None = None,
        events: tuple[str, ...] | list[str] | None = None,
        exceptions: tuple[str, ...] | list[str] | None = None,
    ) -> str:
        """Define a new data collection plan and return the equipment plan id."""
        # Support keyword-only form: define_plan(plan_name=..., parameters=..., ...)
        if plan_name is not None and parameters is not None:
            eq = self._require_single_equipment(equipment_name)
            resolved_plan = PlanDefinition(
                plan_id=plan_id,
                plan_name=plan_name,
                equipment_name=eq,
                parameters=tuple(parameters),
                sampling_interval_seconds=sampling_interval_seconds or 1.0,
                events=tuple(events) if events else (),
                exceptions=tuple(exceptions) if exceptions else (),
            )
        elif isinstance(plan_def, PlanDefinition):
            eq = self._require_single_equipment(equipment_name_or_plan_name)
            resolved_plan = plan_def
        else:
            eq = self._require_single_equipment(equipment_name)
            resolved_plan = PlanDefinition(
                plan_id=plan_id,
                plan_name=equipment_name_or_plan_name, # type: ignore
                equipment_name=eq,
                parameters=tuple(plan_def) if plan_def is not None else (),
                sampling_interval_seconds=sampling_interval_seconds or 1.0,
                events=tuple(events) if events else (),
                exceptions=tuple(exceptions) if exceptions else (),
            )
        await self._ensure_connected(eq)
        self._assert_not_degraded(eq, "define_plan")
        plan = self._require_e134_client(eq).define_plan(
            eq,
            resolved_plan.plan_name,
            resolved_plan.parameters,
            resolved_plan.sampling_interval_seconds,
            events=resolved_plan.events,
            exceptions=resolved_plan.exceptions,
        )
        self._update_plan_projection(eq, plan, "DEFINED")
        self._consumer.remember_plan_parameters(eq, plan.plan_id, plan.parameters)
        if plan.plan_id is None:
            raise RuntimeError(f"Equipment '{eq}' returned an empty plan id")
        return plan.plan_id

    async def activate_plan(self, equipment_name: str, plan_id: str | None = None) -> PlanStatus:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._require_single_equipment(None)
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        self._assert_not_degraded(eq, "activate_plan")
        logger.info("Activating plan %s", plan_id)
        client = self._require_e134_client(eq)
        plan = client.get_plan_definition(plan_id, eq)
        activated = client.activate_plan(
            plan_id,
            eq,
            plan.plan_name,
            plan.parameters,
            events=plan.events,
            exceptions=plan.exceptions,
        )
        self._update_plan_projection(eq, activated, "ACTIVE")
        self._consumer.remember_plan_parameters(eq, activated.plan_id, activated.parameters)
        self._desired_active_plans.setdefault(eq, set()).add(plan_id)
        return PlanStatus(eq, plan_id, "ACTIVE", datetime.now(UTC))

    async def deactivate_plan(self, equipment_name: str, plan_id: str | None = None) -> PlanStatus:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._require_single_equipment(None)
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        self._assert_not_degraded(eq, "deactivate_plan")
        self._require_e134_client(eq).deactivate_plan(plan_id)
        self._desired_active_plans.get(eq, set()).discard(plan_id)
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
                confidence="derived",
            )
        return PlanStatus(eq, plan_id, "DEACTIVATED", datetime.now(UTC))

    async def delete_plan(self, equipment_name: str, plan_id: str | None = None) -> None:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._require_single_equipment(None)
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        self._assert_not_degraded(eq, "delete_plan")
        self._require_e134_client(eq).delete_plan(plan_id)
        self._desired_active_plans.get(eq, set()).discard(plan_id)
        projections = self._plan_projections.get(eq, {})
        projections.pop(plan_id, None)

    async def list_defined_plans(self, equipment_name: str | None = None) -> list[str]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._require_e134_client(eq).list_defined_plans()

    async def list_active_plans(self, equipment_name: str | None = None) -> list[str]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._require_e134_client(eq).list_active_plans()

    async def get_plan_definition(self, equipment_name: str, plan_id: str) -> PlanDefinition:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._require_e134_client(eq).get_plan_definition(plan_id, eq)

    async def wait_for_records(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        min_records: int = 1,
        timeout_seconds: float = 10.0,
    ) -> ConsumerStatus:
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            status = await self.get_consumer_status(equipment_name)
            if status.data_records >= min_records:
                return status
            await asyncio.sleep(0.05)
        raise TimeoutError(f"timed out waiting for {min_records} data records")

    async def query_collected_data(
        self,
        equipment_name: str | DataQuery,
        plan_id: str | None = None,
        time_range: TimeRange | None = None,
        param_names: tuple[str, ...] | list[str] | None = None,
        limit: int | None = None,
        locator: str | None = None,
        node_id: str | None = None,
    ) -> list[DataRecord]:
        if isinstance(equipment_name, DataQuery):
            return await self._store.query_data(equipment_name)
        eq = self._require_single_equipment(equipment_name)
        query = DataQuery(
            equipment_name=eq,
            plan_id=plan_id,
            parameter_names=tuple(param_names) if param_names else (),
            time_range=time_range or TimeRange(),
            limit=limit,
            locator=locator,
            node_id=node_id,
        )
        return await self._store.query_data(query)

    async def query_events(
        self,
        equipment_name: str | EventQuery,
        time_range: TimeRange | None = None,
        event_name: str | None = None,
        limit: int | None = None,
    ) -> list[EventRecord]:
        if isinstance(equipment_name, EventQuery):
            return await self._store.query_events(equipment_name)
        eq = self._require_single_equipment(equipment_name)
        query = EventQuery(
            equipment_name=eq,
            event_name=event_name,
            time_range=time_range or TimeRange(),
            limit=limit,
        )
        return await self._store.query_events(query)

    async def query_exceptions(
        self,
        equipment_name: str | ExceptionQuery,
        time_range: TimeRange | None = None,
        severity: str | None = None,
        limit: int | None = None,
    ) -> list[ExceptionRecord]:
        if isinstance(equipment_name, ExceptionQuery):
            return await self._store.query_exceptions(equipment_name)
        eq = self._require_single_equipment(equipment_name)
        query = ExceptionQuery(
            equipment_name=eq,
            severity=severity,
            time_range=time_range or TimeRange(),
            limit=limit,
        )
        return await self._store.query_exceptions(query)

    async def query_notifications(
        self,
        equipment_name: str | NotificationQuery,
        time_range: TimeRange | None = None,
        notification_type: str | None = None,
        limit: int | None = None,
    ) -> list[NotificationRecord]:
        if isinstance(equipment_name, NotificationQuery):
            return await self._store.query_notifications(equipment_name)
        eq = self._require_single_equipment(equipment_name)
        query = NotificationQuery(
            equipment_name=eq,
            notification_type=notification_type,
            time_range=time_range or TimeRange(),
            limit=limit,
        )
        return await self._store.query_notifications(query)

    # ------------------------------------------------------------------
    # Alert policies
    # ------------------------------------------------------------------

    @property
    def alert_engine(self) -> AlertEngine:
        self._ensure_alert_attributes()
        return self._alert_engine

    def _ensure_alert_attributes(self) -> None:
        # Tests build partially-initialised services (object.__new__ + a few
        # attributes); give them a working in-memory alert store on demand.
        if not hasattr(self, "_alert_store"):
            self._alert_store = InMemoryAlertStore()
            self._alert_engine = AlertEngine(self._alert_store)
            self._alert_store_ready = False

    async def _ensure_alert_store(self) -> None:
        self._ensure_alert_attributes()
        if not self._alert_store_ready:
            await self._alert_store.initialize()
            self._alert_store_ready = True
            await self._alert_engine.reload()

    async def close_alert_store(self) -> None:
        self._ensure_alert_attributes()
        if self._alert_store_ready:
            self._alert_store_ready = False
            await self._alert_store.close()

    async def _alert_catalogue(self, equipment_name: str) -> MetadataCatalogue:
        """Names the equipment declares, for validation warnings. Best effort."""
        try:
            events = {e.event_id for e in await self.get_events_metadata(equipment_name) if e.event_id}
            exceptions = {
                x.exception_id for x in await self.get_exceptions_metadata(equipment_name) if x.exception_id
            }
            parameters = {
                p.parameter_id for p in await self.get_parameters_metadata(equipment_name) if p.parameter_id
            }
        except Exception:
            return MetadataCatalogue()
        return MetadataCatalogue(
            events=frozenset(events), exceptions=frozenset(exceptions), parameters=frozenset(parameters)
        )

    async def validate_alert_policy(self, policy: AlertPolicy) -> ValidationResult:
        catalogue = await self._alert_catalogue(policy.equipment_name)
        return validate_policy(policy, catalogue)

    async def create_alert_policy(
        self, policy: AlertPolicy, *, created_by: str = ""
    ) -> tuple[AlertPolicy, ValidationResult]:
        """Validate and store a policy. Raises ValueError when validation fails."""
        await self._ensure_alert_store()
        result = await self.validate_alert_policy(policy)
        if not result.ok:
            raise ValueError("invalid alert policy: " + "; ".join(result.errors))
        now = datetime.now(UTC)
        stored = replace(
            policy,
            created_by=created_by or policy.created_by,
            created_at=policy.created_at or now,
            updated_at=now,
            version=1,
        )
        await self._alert_store.upsert_policy(stored)
        await self._alert_engine.reload()
        return stored, result

    async def update_alert_policy(
        self, policy_id: str, changes: dict[str, object]
    ) -> tuple[AlertPolicy, ValidationResult]:
        await self._ensure_alert_store()
        current = await self._alert_store.get_policy(policy_id)
        if current is None:
            raise KeyError(policy_id)
        updated = apply_policy_changes(current, changes)  # type: ignore[arg-type]
        result = await self.validate_alert_policy(updated)
        if not result.ok:
            raise ValueError("invalid alert policy: " + "; ".join(result.errors))
        stored = replace(updated, updated_at=datetime.now(UTC), version=current.version + 1)
        await self._alert_store.upsert_policy(stored)
        await self._alert_engine.reload()
        return stored, result

    async def set_alert_policy_enabled(self, policy_id: str, enabled: bool) -> AlertPolicy:
        await self._ensure_alert_store()
        current = await self._alert_store.get_policy(policy_id)
        if current is None:
            raise KeyError(policy_id)
        stored = replace(current, enabled=enabled, updated_at=datetime.now(UTC), version=current.version + 1)
        await self._alert_store.upsert_policy(stored)
        await self._alert_engine.reload()
        return stored

    async def delete_alert_policy(self, policy_id: str) -> bool:
        await self._ensure_alert_store()
        deleted = await self._alert_store.delete_policy(policy_id)
        if deleted:
            await self._alert_engine.reload()
        return deleted

    async def get_alert_policy(self, policy_id: str) -> AlertPolicy | None:
        await self._ensure_alert_store()
        return await self._alert_store.get_policy(policy_id)

    async def list_alert_policies(
        self, equipment_name: str | None = None, enabled_only: bool = False
    ) -> list[AlertPolicy]:
        await self._ensure_alert_store()
        return await self._alert_store.list_policies(equipment_name, enabled_only)

    async def test_alert_policy(
        self, policy: AlertPolicy, time_range: TimeRange | None = None, *, limit: int | None = None
    ) -> tuple[list[AlertTrigger], ValidationResult]:
        """Replay *policy* over stored history without persisting anything."""
        result = await self.validate_alert_policy(policy)
        if not result.ok:
            raise ValueError("invalid alert policy: " + "; ".join(result.errors))
        window = time_range or TimeRange()
        kind = policy.trigger.kind
        records: list[DataRecord | EventRecord | ExceptionRecord]
        if kind == "event":
            records = list(
                await self._store.query_events(
                    EventQuery(equipment_name=policy.equipment_name, event_name=policy.trigger.event_name,
                               time_range=window, limit=limit)
                )
            )
        elif kind == "exception":
            records = list(
                await self._store.query_exceptions(
                    ExceptionQuery(equipment_name=policy.equipment_name, time_range=window, limit=limit)
                )
            )
        else:
            names = (policy.trigger.parameter_name,) if policy.trigger.parameter_name else ()
            records = list(
                await self._store.query_data(
                    DataQuery(equipment_name=policy.equipment_name, parameter_names=names,
                              time_range=window, limit=limit)
                )
            )
        triggers = await self._alert_engine.replay(policy, records)
        return triggers, result

    async def poll_alert_triggers(
        self, after_sequence: int = 0, limit: int = 100, equipment_name: str | None = None
    ) -> list[AlertTrigger]:
        await self._ensure_alert_store()
        return await self._alert_store.poll_triggers(after_sequence, limit, equipment_name)

    async def ack_alert_triggers(self, trigger_ids: list[str]) -> int:
        await self._ensure_alert_store()
        return await self._alert_store.ack_triggers(list(trigger_ids))

    async def latest_alert_trigger_sequence(self) -> int:
        await self._ensure_alert_store()
        return await self._alert_store.latest_trigger_sequence()

    async def record_alert_decision(self, decision: AlertDecision) -> AlertDecision:
        await self._ensure_alert_store()
        await self._alert_store.append_decision(decision)
        return decision

    async def query_alert_decisions(
        self,
        equipment_name: str | None = None,
        policy_id: str | None = None,
        time_range: TimeRange | None = None,
        notify_only: bool = False,
        limit: int | None = None,
    ) -> list[AlertDecision]:
        await self._ensure_alert_store()
        window = time_range or TimeRange()
        return await self._alert_store.query_decisions(
            AlertDecisionQuery(
                equipment_name=equipment_name,
                policy_id=policy_id,
                start=window.start,
                end=window.end,
                notify_only=notify_only,
                limit=limit,
            )
        )

    # ------------------------------------------------------------------
    # Phase 2: E125 metadata methods (typed domain objects)
    # ------------------------------------------------------------------

    async def get_equipment_structure(
        self, equipment_name: str | None = None
    ) -> EquipmentNode:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_equipment_structure(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
        filter_mask: int = 0,
    ) -> list[NodeDescription]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_node_descriptions(
            eq,
            session_id=self._sessions.get(eq),
            node_ids=node_ids,
            client_id=self._connection_client_id(eq),
            filter_mask=filter_mask,
        )

    async def get_parameters_metadata(
        self, equipment_name: str | None = None
    ) -> list[ParameterDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_parameters(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_events_metadata(
        self, equipment_name: str | None = None
    ) -> list[EventDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_events(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_exceptions_metadata(
        self, equipment_name: str | None = None
    ) -> list[ExceptionDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_exceptions(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_type_definitions(
        self, equipment_name: str | None = None
    ) -> list[TypeDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_type_definitions(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_units(
        self, equipment_name: str | None = None
    ) -> list[UnitDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_units(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_semi_object_types(
        self, equipment_name: str | None = None
    ) -> list[SemiObjectTypeDef]:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_semi_object_types(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def get_latest_metadata_revision(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        return self._get_e125_client(eq).get_latest_metadata_revision(
            eq,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
        )

    async def notify_on_metadata_revisions(
        self,
        enabled: bool = True,
        equipment_name: str | None = None,
    ) -> None:
        eq = self._require_single_equipment(equipment_name)
        await self._ensure_connected(eq)
        self._get_e125_client(eq).notify_on_revisions(
            enabled,
            session_id=self._sessions.get(eq),
            client_id=self._connection_client_id(eq),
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
            client_id=self._connection_client_id(eq),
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
            client_id=self._connection_client_id(eq),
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
        eq_conn = self._equipment_connections.get(eq)
        equipment_id = eq_conn.resolved_equipment_id if eq_conn else eq
        conn = self._connections.get(eq, {})
        principal_id = str(conn.get("principal_id", DEFAULT_PRINCIPAL_ID))
        return self._get_e132_client(eq).get_equipment_info(equipment_id, principal_id)

    async def rotate_acl_password(
        self,
        equipment_name: str,
        credential_ref: str,
        principal_id: str = DEFAULT_PRINCIPAL_ID,
    ) -> None:
        """Change the ACL password for a principal via E132 ChangeACLPassword.

        The new password is resolved through the configured credential provider.
        """
        eq = self._require_single_equipment(equipment_name)
        session_id = self._sessions.get(eq)
        resolved = self._resolve_password(eq, credential_ref=credential_ref)
        self._get_e132_client(eq).change_acl_password(principal_id, resolved, session_id=session_id)

    # ------------------------------------------------------------------
    # Live equipment state
    # ------------------------------------------------------------------

    async def read_parameters(
        self,
        equipment_name: str | None = None,
        param_names: list[str] | None = None,
    ) -> list[ParameterValue]:
        """Return the current parameter values via E134 GetParameterValues.

        When ``param_names`` is ``None``, the method auto-fetches the equipment's
        parameter list from E125 metadata so that a well-formed request is sent
        instead of an empty ``ParameterRequestType``.

        Falls back to the most-recent collected values from the history store
        when the equipment does not support GetParameterValues.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        fallback_reason: str | None = None

        # Auto-populate param_names from E125 metadata when not provided.
        resolved_names = param_names
        if resolved_names is None:
            try:
                session_id = self._sessions.get(eq)
                param_defs = self._get_e125_client(eq).get_parameters(
                    eq,
                    session_id=session_id,
                    client_id=self._connection_client_id(eq),
                )
                if param_defs:
                    resolved_names = [p.parameter_id for p in param_defs]
            except Exception:
                logger.debug(
                    "Could not auto-fetch parameter names for %s from E125; "
                    "falling back to empty GetParameterValues request",
                    eq,
                    exc_info=True,
                )

        e134_client = self._e134_clients.get(eq)
        if e134_client is not None:
            try:
                live_values = e134_client.get_parameter_values(eq, resolved_names)
                if live_values:
                    results: list[ParameterValue] = []
                    for v in live_values:
                        results.append(ParameterValue(
                            equipment_name=eq,
                            parameter_name=v["name"],
                            value=v["value"],
                            unit=v.get("unit", ""),
                            observed_at=datetime.now(UTC),
                            quality="good",
                        ))
                    return results
            except Exception as exc:
                fallback_reason = type(exc).__name__
                logger.debug("GetParameterValues failed for %s, falling back to store", eq, exc_info=True)
        else:
            fallback_reason = "no_e134_client"

        # Fall back to store: most-recent value per parameter
        self.history_service.record_fallback(
            operation="read_parameters",
            equipment_name=eq,
            source="history_fallback",
            reason=fallback_reason or "empty_live_response",
        )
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
        return [
            ParameterValue(
                equipment_name=r.equipment_name,
                parameter_name=r.parameter_name,
                value=r.value,
                unit=r.unit,
                observed_at=r.equipment_time,
                quality=r.quality,
            )
            for r in latest.values()
        ]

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
    ) -> PerformanceStatus:
        """Return DCP performance status via E134 GetCurrentPerformanceStatus.

        Falls back to a local projection summary when the equipment returns
        UNIMPLEMENTED.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        e134_client = self._e134_clients.get(eq)
        fallback_reason: str | None = None
        if e134_client is not None:
            try:
                live = e134_client.get_current_performance_status()
                if live is not None:
                    return PerformanceStatus(
                        equipment_name=eq,
                        is_below_threshold=bool(live.get("is_below_threshold", False)),
                        description=str(live.get("description", "")),
                        active_plans=list(live.get("active_plans", [])),
                        active_jobs=list(live.get("active_jobs", [])),
                        affected_systems=list(live.get("affected_systems", [])),
                        sampled_at=datetime.now(UTC),
                    )
            except Exception as exc:
                fallback_reason = type(exc).__name__
                logger.debug("GetCurrentPerformanceStatus failed for %s, using projection", eq, exc_info=True)
        else:
            fallback_reason = "no_e134_client"

        # Fallback: local projection + consumer counts
        self.history_service.record_fallback(
            operation="get_current_performance_status",
            equipment_name=eq,
            source="projection_fallback",
            reason=fallback_reason or "empty_live_response",
        )
        projections = self._plan_projections.get(eq, {})
        consumer_status = await self.get_consumer_status(eq)
        return PerformanceStatus(
            equipment_name=eq,
            is_below_threshold=False,
            description="local projection fallback",
            active_plans=[pid for pid, p in projections.items() if p.projected_state == "ACTIVE"],
            active_jobs=[],
            affected_systems=[],
            sampled_at=datetime.now(UTC),
        )

    async def get_equipment_time(
        self, equipment_name: str | None = None
    ) -> datetime:
        """Return the equipment clock via E134 GetCurrentDateTime.

        Falls back to the most recently observed equipment timestamp from the
        history store when the RPC is unavailable.
        """
        eq = equipment_name or DEFAULT_EQUIPMENT_NAME
        e134_client = self._e134_clients.get(eq)
        fallback_reason: str | None = None
        if e134_client is not None:
            try:
                dt = e134_client.get_current_datetime()
                if dt is not None:
                    return dt
            except Exception as exc:
                fallback_reason = type(exc).__name__
                logger.debug("GetCurrentDateTime failed for %s, using store fallback", eq, exc_info=True)
        else:
            fallback_reason = "no_e134_client"

        # Fallback: most recent data record timestamp
        self.history_service.record_fallback(
            operation="get_equipment_time",
            equipment_name=eq,
            source="history_fallback",
            reason=fallback_reason or "empty_live_response",
        )
        records = await self._store.query_data(DataQuery(equipment_name=eq, limit=1))
        if records:
            return records[-1].equipment_time
        return datetime.now(UTC)

    # ------------------------------------------------------------------
    # Consumer status
    # ------------------------------------------------------------------

    async def get_consumer_status(self, equipment_name: str | None = None) -> ConsumerStatus:
        """Return ``ConsumerStatus`` for *equipment_name* (or aggregate if None)."""
        if equipment_name is not None:
            return self._consumer.status_for_equipment(equipment_name)
        # Aggregate across all connected equipment
        return self._consumer.status()

    def get_fallback_signals(self, limit: int | None = None) -> list[FallbackSignal]:
        """Return observable live-to-history/projection fallback signals."""
        return self.history_service.fallback_signals(limit)

    def clear_fallback_signals(self) -> None:
        self.history_service.clear_fallback_signals()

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
            confidence="derived",
        )
