from __future__ import annotations

from collections import deque
from typing import Protocol

from eda_sdk.models.records import (
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    ExceptionRecord,
    NotificationQuery,
    NotificationRecord,
)


class SdkPersistencePort(Protocol):
    async def initialize(self) -> None: ...
    async def append_data(self, record: DataRecord) -> None: ...
    async def append_event(self, record: EventRecord) -> None: ...
    async def append_exception(self, record: ExceptionRecord) -> None: ...
    async def append_notification(self, record: NotificationRecord) -> None: ...
    async def query_data(self, query: DataQuery) -> list[DataRecord]: ...
    async def query_events(self, query: EventQuery) -> list[EventRecord]: ...
    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]: ...
    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]: ...


class InMemorySdkPersistence:
    def __init__(self, max_records_per_class: int = 10_000) -> None:
        self._data: deque[DataRecord] = deque(maxlen=max_records_per_class)
        self._events: deque[EventRecord] = deque(maxlen=max_records_per_class)
        self._exceptions: deque[ExceptionRecord] = deque(maxlen=max_records_per_class)
        self._notifications: deque[NotificationRecord] = deque(maxlen=max_records_per_class)

    async def initialize(self) -> None:
        pass

    async def append_data(self, record: DataRecord) -> None:
        self._data.append(record)

    async def append_event(self, record: EventRecord) -> None:
        self._events.append(record)

    async def append_exception(self, record: ExceptionRecord) -> None:
        self._exceptions.append(record)

    async def append_notification(self, record: NotificationRecord) -> None:
        self._notifications.append(record)

    async def query_data(self, query: DataQuery) -> list[DataRecord]:
        def _time_key(record: DataRecord):
            if query.time_basis == "received_at" and record.received_at is not None:
                return record.received_at
            return record.equipment_time

        def _time_in_range(record: DataRecord) -> bool:
            t = _time_key(record)
            return query.time_range.contains(t)

        records = sorted(
            [
                record
                for record in self._data
                if (query.equipment_name is None or record.equipment_name == query.equipment_name)
                and (query.plan_id is None or record.plan_id == query.plan_id)
                and (not query.parameter_names or record.parameter_name in query.parameter_names)
                and (query.quality is None or record.quality == query.quality)
                and (query.locator is None or (record.locator is not None and record.locator.startswith(query.locator)))
                and (query.node_id is None or record.node_id == query.node_id)
                and _time_in_range(record)
            ],
            key=_time_key,
        )
        if query.limit is not None:
            records = records[-query.limit:]
        return records

    async def query_events(self, query: EventQuery) -> list[EventRecord]:
        def _time_key(record: EventRecord):
            if query.time_basis == "received_at" and record.received_at is not None:
                return record.received_at
            return record.equipment_time

        def _time_in_range(record: EventRecord) -> bool:
            t = _time_key(record)
            return query.time_range.contains(t)

        records = sorted(
            [
                record
                for record in self._events
                if (query.equipment_name is None or record.equipment_name == query.equipment_name)
                and (query.event_name is None or record.event_name == query.event_name)
                and (query.quality is None or record.quality == query.quality)
                and _time_in_range(record)
            ],
            key=_time_key,
        )
        if query.limit is not None:
            records = records[-query.limit:]
        return records

    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]:
        def _time_key(record: ExceptionRecord):
            if query.time_basis == "received_at" and record.received_at is not None:
                return record.received_at
            return record.equipment_time

        def _time_in_range(record: ExceptionRecord) -> bool:
            t = _time_key(record)
            return query.time_range.contains(t)

        records = sorted(
            [
                record
                for record in self._exceptions
                if (query.equipment_name is None or record.equipment_name == query.equipment_name)
                and (query.severity is None or record.severity == query.severity)
                and (query.state is None or record.state == query.state)
                and (getattr(query, 'quality', None) is None or record.quality == query.quality)
                and _time_in_range(record)
            ],
            key=_time_key,
        )
        if query.limit is not None:
            records = records[-query.limit:]
        return records

    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]:
        def _time_key(record: NotificationRecord):
            if query.time_basis == "received_at" and record.received_at is not None:
                return record.received_at
            return record.equipment_time

        def _time_in_range(record: NotificationRecord) -> bool:
            t = _time_key(record)
            return query.time_range.contains(t)

        records = sorted(
            [
                record
                for record in self._notifications
                if (query.equipment_name is None or record.equipment_name == query.equipment_name)
                and (query.notification_type is None or record.notification_type == query.notification_type)
                and (query.plan_id is None or record.plan_id == query.plan_id)
                and _time_in_range(record)
            ],
            key=_time_key,
        )
        if query.limit is not None:
            records = records[-query.limit:]
        return records

    def counts(self) -> dict[str, int]:
        return {
            "data_records": len(self._data),
            "event_records": len(self._events),
            "exception_records": len(self._exceptions),
            "notification_records": len(self._notifications),
        }
