from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GeneratedRecord:
    kind: str
    equipment_name: str
    plan_id: str | None
    name: str
    value: float | str | bool | None
    equipment_time: str
    sequence: int
    attributes: dict[str, object]


class SimulatorPersistencePort(Protocol):
    async def save_generated_record(self, record: GeneratedRecord) -> None: ...
    async def query_generated_records(self) -> list[GeneratedRecord]: ...


class InMemorySimulatorPersistence:
    def __init__(self) -> None:
        self._records: list[GeneratedRecord] = []

    async def save_generated_record(self, record: GeneratedRecord) -> None:
        self._records.append(record)

    async def query_generated_records(self) -> list[GeneratedRecord]:
        return list(self._records)


class NoopSimulatorPersistence:
    async def save_generated_record(self, record: GeneratedRecord) -> None:
        return None

    async def query_generated_records(self) -> list[GeneratedRecord]:
        return []
