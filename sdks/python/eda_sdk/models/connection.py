from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from eda_sdk.security.credentials import CredentialProvider


class ConnectionState(Enum):
    CONNECTING = "CONNECTING"
    ESTABLISHED = "ESTABLISHED"
    DEGRADED_READ_ONLY = "DEGRADED_READ_ONLY"
    RECONCILING = "RECONCILING"
    DISCONNECTED = "DISCONNECTED"
    FROZEN = "FROZEN"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"


@dataclass
class PlanStateProjection:
    plan_id: str
    projected_state: str  # "DEFINED", "ACTIVE", "DEACTIVATED", "UNKNOWN"
    definition_revision: str | None
    source: str  # "local", "reconciled", "notification"
    source_event_id: str | None
    sequence_number: int | None
    equipment_time: str | None
    observed_at: str
    confidence: str  # "authoritative" | "derived" | "stale" (runtime contract §7.4.2)


@dataclass
class RuntimeStatus:
    equipment_name: str
    state: ConnectionState
    session_id: str | None
    connected_at: str | None
    degraded_at: str | None
    last_error: str | None
    local_only: bool  # True when in DEGRADED_READ_ONLY


@dataclass
class ConnectionStatus:
    equipment_name: str
    connected: bool
    state: ConnectionState
    session_id: str | None = None
    transport: str = "grpc"
    last_error: str | None = None


@dataclass
class StreamStatus:
    equipment_name: str
    stream_state: str  # "starting", "healthy", "degraded", "replaying", "stopped"
    last_message_at: str | None
    last_sequence_number: int | None
    gap_detected: bool
    replay_count: int
    dropped_count: int


@dataclass
class ClockDriftInfo:
    equipment_name: str
    drift_seconds: float  # equipment_time - received_at (average)
    sample_count: int
    max_drift_seconds: float
    warning_threshold_seconds: float


@dataclass
class EquipmentConnection:
    """Per-equipment connection configuration.

    Each connected equipment has its own gRPC channel, E132 session, and TLS
    profile.  Callers build a list of these and pass them to
    ``EdaService(connections=[...])``.

    Credential resolution for ``connect()`` uses ``credential_ref`` on this
    object and resolves it through ``credential_provider``. Callers do not pass
    plaintext passwords to the facade.
    """

    name: str
    """Logical equipment name / equipment_id used in SDK method calls."""

    host: str
    """Hostname or IP address of the equipment E132/E134 gRPC server."""

    port: int
    """gRPC port of the equipment server (E132 and E134 share the same port)."""

    client_id: str = "eda-sdk-client"
    """E132 principal / client identity sent in EstablishSession."""

    equipment_id: str = ""
    """E132 equipment_id value; defaults to ``name`` when empty."""

    compatibility_profile: str = "local_dev"
    """Compatibility profile: ``local_dev``, ``simulator_extended``, ``production``."""

    hash_algorithm: str = "pbkdf2-hmac-sha256-100000"
    """E132 password/challenge hash algorithm for this equipment connection."""

    tls_enabled: bool = False
    """Enable TLS on the gRPC channel.  Required for production."""

    tls_mtls: bool = False
    """Require mutual TLS (mTLS).  Implies ``tls_enabled=True``."""

    tls_ca_cert: str | None = None
    """Path to CA certificate bundle used to verify the server certificate."""

    tls_client_cert: str | None = None
    """Path to client certificate for mTLS."""

    tls_client_key: str | None = None
    """Path to client private key for mTLS."""

    tls_server_name: str | None = None
    """Expected server name / SAN override (for IP-based endpoints)."""

    tls_expected_peer_identity: str | None = None
    """Expected inbound equipment TLS peer identity for Consumer mTLS.

    Defaults to ``equipment_id`` (or ``name``) when unset.
    """

    consumer_tls_server_cert: str | None = None
    """Server certificate used by the SDK-hosted Consumer endpoint."""

    consumer_tls_server_key: str | None = None
    """Private key used by the SDK-hosted Consumer endpoint."""

    credential_provider: CredentialProvider | None = None
    """Provider used to resolve ``credential_ref``.  Defaults to
    ``PlaintextCredentialProvider`` when ``None`` and a ``credential_ref`` is
    supplied (local-dev only)."""

    credential_ref: str | None = None
    """Provider-specific reference to the ACL password/secret.  When set,
    ``connect()`` resolves this via ``credential_provider`` rather than
    accepting a plaintext password from the caller."""

    ping_interval_seconds: float = 30.0
    """Interval between ``SessionUsageStream`` keepalive pings."""

    auto_connect: bool = False
    """Automatically call ``connect()`` on the first Facade method invocation."""

    e134_endpoint: str | None = None
    """Override E134 endpoint when it differs from ``host:port``."""

    operational_destination: str = "CONSUMER"
    """E132 operational destination selection."""

    notification_destination: str = "CONSUMER"
    """E132 notification destination selection."""

    @property
    def grpc_endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    @property
    def resolved_equipment_id(self) -> str:
        return self.equipment_id or self.name
