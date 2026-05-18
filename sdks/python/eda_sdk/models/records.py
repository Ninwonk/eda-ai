from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class PlanDefinition:
    plan_id: str | None
    plan_name: str
    equipment_name: str
    parameters: tuple[str, ...]
    sampling_interval_seconds: float


@dataclass(frozen=True)
class DataRecord:
    equipment_name: str
    plan_id: str
    parameter_name: str
    value: float
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]


@dataclass(frozen=True)
class EventRecord:
    equipment_name: str
    plan_id: str | None
    event_name: str
    description: str
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]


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


@dataclass(frozen=True)
class NotificationRecord:
    equipment_name: str
    plan_id: str | None
    notification_type: str
    message: str
    equipment_time: datetime
    sequence: int
    attributes: dict[str, Any]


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


@dataclass(frozen=True)
class EventQuery:
    equipment_name: str | None = None
    event_name: str | None = None
    time_range: TimeRange = TimeRange()


@dataclass(frozen=True)
class ExceptionQuery:
    equipment_name: str | None = None
    severity: str | None = None
    time_range: TimeRange = TimeRange()


@dataclass(frozen=True)
class NotificationQuery:
    equipment_name: str | None = None
    notification_type: str | None = None
    time_range: TimeRange = TimeRange()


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


def record_to_dict(record: object) -> dict[str, Any]:
    data = asdict(record)
    for key, value in list(data.items()):
        if isinstance(value, datetime):
            data[key] = value.isoformat()
    return data
