from __future__ import annotations

from datetime import UTC, datetime

from simulator.persistence.ports import GeneratedRecord

from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord, NotificationRecord


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _received_at() -> str:
    return datetime.now(UTC).isoformat()


def to_sdk_record(record: GeneratedRecord) -> DataRecord | EventRecord | ExceptionRecord | NotificationRecord:
    equipment_time = parse_time(record.equipment_time)
    if record.kind == "data":
        attrs = dict(record.attributes)
        attrs.setdefault("raw_type", "simulator_extension_data")
        attrs["received_at"] = _received_at()
        record_id = str(attrs.pop("record_id", ""))
        quality = str(attrs.pop("quality", "good"))
        return DataRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id or "",
            parameter_name=record.name,
            value=float(record.value),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=attrs,
            record_id=record_id,
            quality=quality,
        )
    if record.kind == "event":
        attrs = dict(record.attributes)
        attrs["raw_type"] = "simulator_extension_event"
        attrs["source_profile"] = "simulator_extended"
        attrs["received_at"] = _received_at()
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
        )
    if record.kind == "exception":
        attrs = dict(record.attributes)
        attrs["raw_type"] = "simulator_extension_exception"
        attrs["source_profile"] = "simulator_extended"
        attrs["received_at"] = _received_at()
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
        )
    if record.kind == "notification":
        attrs = dict(record.attributes)
        attrs.setdefault("raw_type", "simulator_extension_notification")
        attrs["received_at"] = _received_at()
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
        )
    raise ValueError(f"unsupported generated record kind: {record.kind}")
