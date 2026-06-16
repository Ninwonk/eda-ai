from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from eda_sdk.client.e125_grpc_client import E125GrpcClient
from eda_sdk.client.e132_grpc_client import E132GrpcClient
from eda_sdk.client.e134_grpc_client import E134GrpcClient
from eda_sdk.config.defaults import DEFAULT_PASSWORD
from eda_sdk.consumer.e134_grpc_receiver import E134ConsumerGrpcServer
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.models.connection import (
    EquipmentConnection,
    PlanStateProjection,
    StreamStatus,
)
from eda_sdk.models.records import PlanDefinition
from eda_sdk.runtime.connection_registry import ConnectionRegistry
from eda_sdk.security.credentials import CredentialProvider, PlaintextCredentialProvider
from eda_sdk.security.hashing import LEGACY_E132_SHA256_HASH_ALGORITHM, normalize_hash_algorithm
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort


@dataclass(frozen=True)
class FallbackSignal:
    operation: str
    equipment_name: str
    source: str
    reason: str
    observed_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class ConnectionManager:
    def __init__(
        self,
        *,
        e132_endpoint: str | None = None,
        e134_endpoint: str | None = None,
        connections: list[EquipmentConnection] | None = None,
        credential_provider: CredentialProvider | None = None,
    ) -> None:
        self.default_e132_endpoint = e132_endpoint
        self.default_e134_endpoint = e134_endpoint or e132_endpoint
        self.equipment_connections: dict[str, EquipmentConnection] = {
            conn.name: conn for conn in (connections or [])
        }
        self.credential_provider: CredentialProvider = (
            credential_provider or PlaintextCredentialProvider()
        )
        self.e132_clients: dict[str, E132GrpcClient] = {}
        self.e125_clients: dict[str, E125GrpcClient] = {}

    def get_e132_client(self, equipment_name: str) -> E132GrpcClient:
        if equipment_name not in self.e132_clients:
            eq_conn = self.equipment_connections.get(equipment_name)
            if eq_conn is not None:
                self.e132_clients[equipment_name] = E132GrpcClient(
                    eq_conn.grpc_endpoint,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    ca_cert=eq_conn.tls_ca_cert,
                    client_cert=eq_conn.tls_client_cert,
                    client_key=eq_conn.tls_client_key,
                    server_name=eq_conn.tls_server_name,
                    hash_algorithm=eq_conn.hash_algorithm,
                )
            elif self.default_e132_endpoint:
                self.e132_clients[equipment_name] = E132GrpcClient(self.default_e132_endpoint)
            else:
                raise RuntimeError(
                    f"No E132 endpoint configured for equipment '{equipment_name}'. "
                    "Pass e132_endpoint to EdaService() or provide an EquipmentConnection."
                )
        return self.e132_clients[equipment_name]

    def get_e125_client(self, equipment_name: str) -> E125GrpcClient:
        if equipment_name not in self.e125_clients:
            eq_conn = self.equipment_connections.get(equipment_name)
            if eq_conn is not None:
                self.e125_clients[equipment_name] = E125GrpcClient(
                    eq_conn.grpc_endpoint,
                    tls_enabled=eq_conn.tls_enabled or eq_conn.tls_mtls,
                    tls_mtls=eq_conn.tls_mtls,
                    tls_ca_cert=eq_conn.tls_ca_cert,
                    tls_client_cert=eq_conn.tls_client_cert,
                    tls_client_key=eq_conn.tls_client_key,
                    tls_server_name=eq_conn.tls_server_name,
                    include_legacy_session_id_metadata=(
                        normalize_hash_algorithm(eq_conn.hash_algorithm)
                        == LEGACY_E132_SHA256_HASH_ALGORITHM
                    ),
                )
            elif self.default_e132_endpoint:
                self.e125_clients[equipment_name] = E125GrpcClient(self.default_e132_endpoint)
            else:
                raise RuntimeError(f"No E125 endpoint configured for equipment '{equipment_name}'.")
        return self.e125_clients[equipment_name]

    def resolve_password(
        self,
        equipment_name: str,
        *,
        credential_ref: str | None = None,
    ) -> str:
        eq_conn = self.equipment_connections.get(equipment_name)

        if credential_ref is not None:
            provider = (
                (eq_conn.credential_provider if eq_conn else None)
                or self.credential_provider
            )
            return provider.get_password(credential_ref)

        if eq_conn is not None and eq_conn.credential_ref is not None:
            provider = eq_conn.credential_provider or self.credential_provider
            return provider.get_password(eq_conn.credential_ref)

        if eq_conn is None and self.default_e132_endpoint is not None:
            return DEFAULT_PASSWORD

        raise RuntimeError(
            f"No credential_ref configured for equipment '{equipment_name}'. "
            "Configure EquipmentConnection.credential_ref and a credential provider."
        )

    def close_clients(self) -> None:
        for client in self.e132_clients.values():
            try:
                client.close()
            except Exception:
                pass
        self.e132_clients.clear()
        for client in self.e125_clients.values():
            try:
                client.close()
            except Exception:
                pass
        self.e125_clients.clear()


class SessionManager:
    def __init__(self) -> None:
        self.sessions: dict[str, str] = {}
        self.connections: dict[str, dict[str, object]] = {}
        self.registry = ConnectionRegistry()
        self.closing = False
        self.reconnect_stop = threading.Event()
        self.reconnect_threads: dict[str, threading.Thread] = {}


class ConsumerManager:
    def __init__(self, store: SdkPersistencePort | None = None) -> None:
        self.store = store or InMemorySdkPersistence()
        self.consumer = EdaConsumer(self.store)
        self.consumer_servers: dict[str, E134ConsumerGrpcServer] = {}
        self.stream_statuses: dict[str, StreamStatus] = {}
        self.clock_drift_data: dict[str, list[float]] = {}

    def attach_service(self, service: Any) -> None:
        self.consumer.attach_service(service)


class DcpManager:
    def __init__(self) -> None:
        self.e134_clients: dict[str, E134GrpcClient] = {}
        self.active_plans: dict[str, PlanDefinition | None] = {}
        self.plan_projections: dict[str, dict[str, PlanStateProjection]] = {}


class HistoryService:
    def __init__(self, store: SdkPersistencePort) -> None:
        self.store = store
        self._fallback_signals: list[FallbackSignal] = []

    def record_fallback(
        self,
        *,
        operation: str,
        equipment_name: str,
        source: str,
        reason: str,
    ) -> FallbackSignal:
        signal = FallbackSignal(
            operation=operation,
            equipment_name=equipment_name,
            source=source,
            reason=reason,
        )
        self._fallback_signals.append(signal)
        return signal

    def fallback_signals(self, limit: int | None = None) -> list[FallbackSignal]:
        if limit is None:
            return list(self._fallback_signals)
        return list(self._fallback_signals[-limit:])

    def clear_fallback_signals(self) -> None:
        self._fallback_signals.clear()


class RuntimeDiagnostics:
    def __init__(
        self,
        *,
        registry: ConnectionRegistry,
        stream_statuses: dict[str, StreamStatus],
        clock_drift_data: dict[str, list[float]],
        plan_projections: dict[str, dict[str, PlanStateProjection]],
    ) -> None:
        self.registry = registry
        self.stream_statuses = stream_statuses
        self.clock_drift_data = clock_drift_data
        self.plan_projections = plan_projections
