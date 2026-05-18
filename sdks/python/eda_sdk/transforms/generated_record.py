from __future__ import annotations

from datetime import datetime

from simulator.persistence.ports import GeneratedRecord

from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord, NotificationRecord


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def to_sdk_record(record: GeneratedRecord) -> DataRecord | EventRecord | ExceptionRecord | NotificationRecord:
    equipment_time = parse_time(record.equipment_time)
    if record.kind == "data":
        return DataRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id or "",
            parameter_name=record.name,
            value=float(record.value),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=dict(record.attributes),
        )
    if record.kind == "event":
        return EventRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            event_name=record.name,
            description=str(record.attributes.get("description", record.value or "")),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=dict(record.attributes),
        )
    if record.kind == "exception":
        return ExceptionRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            exception_name=record.name,
            severity=str(record.attributes.get("severity", "info")),
            state=str(record.attributes.get("state", "set")),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=dict(record.attributes),
        )
    if record.kind == "notification":
        return NotificationRecord(
            equipment_name=record.equipment_name,
            plan_id=record.plan_id,
            notification_type=record.name,
            message=str(record.value or record.name),
            equipment_time=equipment_time,
            sequence=record.sequence,
            attributes=dict(record.attributes),
        )
    raise ValueError(f"unsupported generated record kind: {record.kind}")
