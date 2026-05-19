from __future__ import annotations

from collections import deque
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


@dataclass(frozen=True)
class SessionSnapshot:
    session_id: str
    principal_id: str
    equipment_name: str


@dataclass(frozen=True)
class PlanSnapshot:
    plan_id: str
    plan_name: str
    equipment_name: str
    active: bool


class SimulatorRecordQuery:
    def __init__(
        self,
        equipment_name: str | None = None,
        kind: str | None = None,
        plan_id: str | None = None,
        limit: int | None = None,
    ) -> None:
        self.equipment_name = equipment_name
        self.kind = kind
        self.plan_id = plan_id
        self.limit = limit


class SimulatorPersistencePort(Protocol):
    async def save_generated_record(self, record: GeneratedRecord) -> None: ...
    async def save_session_snapshot(self, snapshot: SessionSnapshot) -> None: ...
    async def save_plan_snapshot(self, snapshot: PlanSnapshot) -> None: ...
    async def query_generated_records(self, query: SimulatorRecordQuery | None = None) -> list[GeneratedRecord]: ...


_DEFAULT_MAX_RECORDS = 10_000


class InMemorySimulatorPersistence:
    def __init__(self, max_records: int = _DEFAULT_MAX_RECORDS) -> None:
        self._records: deque[GeneratedRecord] = deque(maxlen=max_records)
        self._sessions: dict[str, SessionSnapshot] = {}
        self._plans: dict[str, PlanSnapshot] = {}

    async def save_generated_record(self, record: GeneratedRecord) -> None:
        self._records.append(record)

    async def save_session_snapshot(self, snapshot: SessionSnapshot) -> None:
        self._sessions[snapshot.session_id] = snapshot

    async def save_plan_snapshot(self, snapshot: PlanSnapshot) -> None:
        self._plans[snapshot.plan_id] = snapshot

    async def query_generated_records(self, query: SimulatorRecordQuery | None = None) -> list[GeneratedRecord]:
        records = list(self._records)
        if query is None:
            return records
        if query.equipment_name is not None:
            records = [r for r in records if r.equipment_name == query.equipment_name]
        if query.kind is not None:
            records = [r for r in records if r.kind == query.kind]
        if query.plan_id is not None:
            records = [r for r in records if r.plan_id == query.plan_id]
        if query.limit is not None:
            records = records[-query.limit:]
        return records


class NoopSimulatorPersistence:
    async def save_generated_record(self, record: GeneratedRecord) -> None:
        return None

    async def save_session_snapshot(self, snapshot: SessionSnapshot) -> None:
        return None

    async def save_plan_snapshot(self, snapshot: PlanSnapshot) -> None:
        return None

    async def query_generated_records(self, query: SimulatorRecordQuery | None = None) -> list[GeneratedRecord]:
        return []
