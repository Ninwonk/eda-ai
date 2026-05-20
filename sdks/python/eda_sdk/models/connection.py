from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ConnectionState(Enum):
    CONNECTING = "CONNECTING"
    ESTABLISHED = "ESTABLISHED"
    DEGRADED_READ_ONLY = "DEGRADED_READ_ONLY"
    RECONCILING = "RECONCILING"
    DISCONNECTED = "DISCONNECTED"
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
    confidence: float  # 0.0 - 1.0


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
