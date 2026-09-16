from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, tzinfo
from typing import Any


@dataclass(frozen=True)
class PlanDefinition:
    plan_id: str | None
    plan_name: str
    equipment_name: str
    parameters: tuple[str, ...]
    sampling_interval_seconds: float
    events: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanStatus:
    equipment_name: str
    plan_id: str
    state: str
    observed_at: datetime


@dataclass(frozen=True)
class ParameterValue:
    equipment_name: str
    parameter_name: str
    value: float | int | str | bool | None
    unit: str | None
    observed_at: datetime
    quality: str = "good"


@dataclass(frozen=True)
class PerformanceStatus:
    equipment_name: str
    is_below_threshold: bool
    active_plans: list[str]
    active_jobs: list[dict[str, Any]]
    affected_systems: list[dict[str, Any]]
    sampled_at: datetime
    description: str = ""


@dataclass(frozen=True)
class DataRecord:
    equipment_name: str
    plan_id: str
    parameter_name: str
    value: float | str | bool | None       # typed value; most sensors yield float
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]
    record_id: str = ""                    # stable identity (Phase 3)
    quality: str = "good"                  # "good", "replayed", "dropped" (Phase 3)
    persisted_at: datetime | None = None   # set when written to SQLite (Phase 3)
    received_at: datetime | None = None    # wall-clock time when consumer received this record
    unit: str | None = None                # measurement unit, e.g. "N", "°C"
    locator: str | None = None             # equipment tree node locator (Phase 2)
    node_id: str | None = None             # equipment tree stable node ID (Phase 2)
    equipment_id: str = ""                 # equipment-reported identity (data contract §8.3)
    source_profile: str = ""               # compatibility profile that produced the record
    session_id_hash: str | None = None     # session correlation identifier
    replayed_at: datetime | None = None    # time replayed from durable queue


@dataclass(frozen=True)
class EventRecord:
    equipment_name: str
    plan_id: str | None
    event_name: str
    description: str
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]
    record_id: str = ""                    # stable identity (Phase 3)
    quality: str = "good"                  # "good", "replayed", "dropped" (Phase 3)
    persisted_at: datetime | None = None   # set when written to SQLite (Phase 3)
    received_at: datetime | None = None    # wall-clock time when consumer received this record
    equipment_id: str = ""                 # equipment-reported identity (data contract §8.3)
    source_profile: str = ""               # compatibility profile that produced the record
    session_id_hash: str | None = None     # session correlation identifier
    replayed_at: datetime | None = None    # time replayed from durable queue


@dataclass(frozen=True)
class ExceptionRecord:
    equipment_name: str
    plan_id: str | None
    exception_name: str
    severity: str
    state: str
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]
    record_id: str = ""                    # stable identity (Phase 3)
    quality: str = "good"                  # "good", "replayed", "dropped" (Phase 3)
    persisted_at: datetime | None = None   # set when written to SQLite (Phase 3)
    received_at: datetime | None = None    # wall-clock time when consumer received this record
    equipment_id: str = ""                 # equipment-reported identity (data contract §8.3)
    source_profile: str = ""               # compatibility profile that produced the record
    session_id_hash: str | None = None     # session correlation identifier
    replayed_at: datetime | None = None    # time replayed from durable queue


@dataclass(frozen=True)
class NotificationRecord:
    equipment_name: str
    plan_id: str | None
    notification_type: str
    message: str
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]
    record_id: str = ""                    # stable identity (Phase 3)
    quality: str = "good"                  # "good", "replayed", "dropped" (Phase 3)
    persisted_at: datetime | None = None   # set when written to SQLite (Phase 3)
    received_at: datetime | None = None    # wall-clock time when consumer received this record
    equipment_id: str = ""                 # equipment-reported identity (data contract §8.3)
    source_profile: str = ""               # compatibility profile that produced the record
    session_id_hash: str | None = None     # session correlation identifier
    replayed_at: datetime | None = None    # time replayed from durable queue


@dataclass(frozen=True)
class TimeRange:
    start: datetime | None = None
    end: datetime | None = None

    def contains(self, value: datetime) -> bool:
        if self.start is not None and value < self.start:
            return False
        if self.end is not None and value > self.end:
            return False
        return True


@dataclass(frozen=True)
class DataQuery:
    equipment_name: str | None = None
    plan_id: str | None = None
    parameter_names: tuple[str, ...] = ()
    time_range: TimeRange = TimeRange()
    time_basis: str = "equipment_time"   # Phase 2 addition
    limit: int | None = None              # Phase 2 addition
    quality: str | None = None            # Phase 2 addition
    locator: str | None = None            # Phase 2 addition
    node_id: str | None = None            # Phase 2 addition


@dataclass(frozen=True)
class EventQuery:
    equipment_name: str | None = None
    event_name: str | None = None
    time_range: TimeRange = TimeRange()
    time_basis: str = "equipment_time"   # Phase 2 addition
    limit: int | None = None              # Phase 2 addition
    quality: str | None = None            # Phase 2 addition


@dataclass(frozen=True)
class ExceptionQuery:
    equipment_name: str | None = None
    severity: str | None = None
    state: str | None = None              # Phase 2 addition (set/cleared)
    time_range: TimeRange = TimeRange()
    time_basis: str = "equipment_time"   # Phase 2 addition
    limit: int | None = None              # Phase 2 addition
    quality: str | None = None            # Phase 2 addition


@dataclass(frozen=True)
class NotificationQuery:
    equipment_name: str | None = None
    notification_type: str | None = None
    plan_id: str | None = None            # Phase 2 addition
    time_range: TimeRange = TimeRange()
    time_basis: str = "equipment_time"   # Phase 2 addition
    limit: int | None = None              # Phase 2 addition


@dataclass(frozen=True)
class ConsumerStatus:
    connected: bool
    receiving: bool
    equipment_name: str | None
    data_records: int
    event_records: int
    exception_records: int
    notification_records: int
    in_memory_only: bool = True
    persistence_mode: str = "in_memory"    # "in_memory" or "sqlite" (Phase 3)
    queue_depth: int = 0                   # pending unread records in SQLite queue (Phase 3)


@dataclass(frozen=True)
class QueryResultMetadata:
    """Metadata attached to query results."""

    total_count: int
    returned_count: int
    time_basis: str
    retention_limited: bool = False
    truncated: bool = False


@dataclass(frozen=True)
class HealthStatus:
    """Result of a health_check() call."""

    equipment_name: str
    alive: bool
    connected: bool
    session_id: str | None = None
    latency_ms: float | None = None


def record_to_dict(record: object, tz: tzinfo | None = None) -> dict[str, Any]:
    """Flatten a record dataclass to JSON-friendly values.

    Datetimes are rendered as ISO 8601. Pass *tz* to render aware datetimes in
    that timezone instead of the one they carry: the same instant with a
    different offset, which is still the unambiguous form SEMI E125 asks for.
    Which timezone to *present* is the caller's choice, so the default leaves
    the values exactly as stored (UTC).
    """
    data = asdict(record)  # type: ignore[call-overload]
    for key, value in list(data.items()):
        if isinstance(value, datetime):
            if tz is not None and value.tzinfo is not None:
                value = value.astimezone(tz)
            data[key] = value.isoformat()
    return data
