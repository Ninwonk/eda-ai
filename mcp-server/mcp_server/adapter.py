from __future__ import annotations

from datetime import datetime
from typing import Any

from eda_sdk.models.records import (
    DataQuery,
    EventQuery,
    ExceptionQuery,
    NotificationQuery,
    TimeRange,
    record_to_dict,
)
from eda_sdk.service import EdaService


class EdaMcpAdapter:
    def __init__(self, sdk: EdaService) -> None:
        self._sdk = sdk

    async def eda_list_connections(self) -> dict[str, Any]:
        return {"connections": await self._sdk.list_connections()}

    async def eda_get_consumer_status(self, equipment_name: str | None = None) -> dict[str, Any]:
        return {"status": record_to_dict(self._sdk.get_consumer_status(equipment_name))}

    async def eda_query_collected_data(
        self,
        equipment_name: str | None = None,
        plan_id: str | None = None,
        parameter_names: list[str] | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        records = await self._sdk.query_collected_data(
            DataQuery(
                equipment_name=equipment_name,
                plan_id=plan_id,
                parameter_names=tuple(parameter_names or ()),
                time_range=_time_range(start_time, end_time),
            )
        )
        return {
            "records": [record_to_dict(record) for record in records],
            "summary": _summarize_data(records),
            "retention_limited": False,
        }

    async def eda_query_events(
        self,
        equipment_name: str | None = None,
        event_name: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        records = await self._sdk.query_events(
            EventQuery(equipment_name=equipment_name, event_name=event_name, time_range=_time_range(start_time, end_time))
        )
        return {"records": [record_to_dict(record) for record in records], "retention_limited": False}

    async def eda_query_exceptions(
        self,
        equipment_name: str | None = None,
        severity: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        records = await self._sdk.query_exceptions(
            ExceptionQuery(equipment_name=equipment_name, severity=severity, time_range=_time_range(start_time, end_time))
        )
        return {"records": [record_to_dict(record) for record in records], "retention_limited": False}

    async def eda_query_notifications(
        self,
        equipment_name: str | None = None,
        notification_type: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        records = await self._sdk.query_notifications(
            NotificationQuery(
                equipment_name=equipment_name,
                notification_type=notification_type,
                time_range=_time_range(start_time, end_time),
            )
        )
        return {"records": [record_to_dict(record) for record in records], "retention_limited": False}

    def tool_registry(self) -> dict[str, Any]:
        return {
            "eda_list_connections": self.eda_list_connections,
            "eda_get_consumer_status": self.eda_get_consumer_status,
            "eda_query_collected_data": self.eda_query_collected_data,
            "eda_query_events": self.eda_query_events,
            "eda_query_exceptions": self.eda_query_exceptions,
            "eda_query_notifications": self.eda_query_notifications,
        }


def _time_range(start_time: str | None, end_time: str | None) -> TimeRange:
    return TimeRange(start=_parse_time(start_time), end=_parse_time(end_time))


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _summarize_data(records: list[Any]) -> dict[str, Any]:
    by_parameter: dict[str, list[float]] = {}
    for record in records:
        by_parameter.setdefault(record.parameter_name, []).append(record.value)
    return {
        parameter_name: {
            "count": len(values),
            "min": min(values),
            "max": max(values),
            "latest": values[-1],
        }
        for parameter_name, values in by_parameter.items()
    }
