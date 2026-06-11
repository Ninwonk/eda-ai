from __future__ import annotations

from typing import Protocol

from eda_sdk.models.connection import ConnectionStatus, RuntimeStatus
from eda_sdk.models.records import (
    ConsumerStatus,
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    ExceptionRecord,
    HealthStatus,
    NotificationQuery,
    NotificationRecord,
    PlanDefinition,
)
from eda_sdk.models.session import SessionInfo


class PublicEdaService(Protocol):
    async def connect(
        self,
        equipment_name: str = ...,
        principal_id: str | None = ...,
        password: str | None = ...,
    ) -> SessionInfo: ...

    async def disconnect(self, equipment_name: str = ...) -> None: ...

    async def health_check(self, equipment_name: str = ...) -> HealthStatus: ...

    async def list_connections(self) -> list[ConnectionStatus]: ...

    async def start_default_collection(
        self,
        equipment_name: str = ...,
        sampling_interval_seconds: float = ...,
    ) -> PlanDefinition: ...

    async def stop_default_collection(self, equipment_name: str = ...) -> None: ...

    async def query_collected_data(
        self,
        equipment_name: str | DataQuery,
        plan_id: str | None = ...,
    ) -> list[DataRecord]: ...

    async def query_events(self, equipment_name: str | EventQuery) -> list[EventRecord]: ...

    async def query_exceptions(
        self,
        equipment_name: str | ExceptionQuery,
    ) -> list[ExceptionRecord]: ...

    async def query_notifications(
        self,
        equipment_name: str | NotificationQuery,
    ) -> list[NotificationRecord]: ...

    async def get_consumer_status(self, equipment_name: str | None = ...) -> ConsumerStatus: ...

    async def get_runtime_status(
        self,
        equipment_name: str | None = ...,
    ) -> RuntimeStatus | list[RuntimeStatus]: ...
