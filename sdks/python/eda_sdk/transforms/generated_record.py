from __future__ import annotations

from datetime import UTC, datetime

from eda_sdk.models.wire import GeneratedRecord
from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord, NotificationRecord


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def to_sdk_record(record: GeneratedRecord) -> DataRecord | EventRecord | ExceptionRecord | NotificationRecord:
    equipment_time = parse_time(record.equipment_time)
    received_at = datetime.now(UTC)
    if record.kind == "data":
        attrs = dict(record.attributes)
        attrs.setdefault("raw_type", "simulator_extension_data")
        record_id = str(attrs.pop("record_id", ""))
        quality = str(attrs.pop("quality", "good"))
        unit = str(attrs.pop("unit", "")) or None
        locator = str(attrs.pop("locator", "")) or None
        node_id = str(attrs.pop("node_id", "")) or None
        try:
            value: float | str | bool | None = float(record.value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            value = record.value
        return DataRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id or "",
            parameter_name=record.name,
            value=value,
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=attrs,
            record_id=record_id,
            quality=quality,
            received_at=received_at,
            unit=unit,
            locator=locator,
            node_id=node_id,
        )
    if record.kind == "event":
        attrs = dict(record.attributes)
        attrs["raw_type"] = "simulator_extension_event"
        attrs["source_profile"] = "simulator_extended"
        record_id = str(attrs.pop("record_id", ""))
        quality = str(attrs.pop("quality", "good"))
        return EventRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            event_name=record.name,
            description=str(attrs.get("description", record.value or "")),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=attrs,
            record_id=record_id,
            quality=quality,
            received_at=received_at,
        )
    if record.kind == "exception":
        attrs = dict(record.attributes)
        attrs["raw_type"] = "simulator_extension_exception"
        attrs["source_profile"] = "simulator_extended"
        record_id = str(attrs.pop("record_id", ""))
        quality = str(attrs.pop("quality", "good"))
        return ExceptionRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            exception_name=record.name,
            severity=str(attrs.get("severity", "info")),
            state=str(attrs.get("state", "set")),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=attrs,
            record_id=record_id,
            quality=quality,
            received_at=received_at,
        )
    if record.kind == "notification":
        attrs = dict(record.attributes)
        attrs.setdefault("raw_type", "simulator_extension_notification")
        record_id = str(attrs.pop("record_id", ""))
        quality = str(attrs.pop("quality", "good"))
        return NotificationRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            notification_type=record.name,
            message=str(record.value or record.name),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=attrs,
            record_id=record_id,
            quality=quality,
            received_at=received_at,
        )
    raise ValueError(f"unsupported generated record kind: {record.kind}")
