"""Persistence for alert policies, triggers and decisions.

Kept apart from ``SdkPersistencePort`` on purpose: policies are configuration,
not collected history, and the bounded in-memory history store must not be
the thing that decides whether a policy survives a restart.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Protocol

from eda_sdk.alerting.models import (
    AlertDecision,
    AlertDecisionQuery,
    AlertPolicy,
    AlertTrigger,
    decision_from_dict,
    decision_to_dict,
    policy_from_dict,
    policy_to_dict,
    trigger_from_dict,
    trigger_to_dict,
)


class AlertStorePort(Protocol):
    async def initialize(self) -> None: ...
    async def close(self) -> None: ...

    # policies
    async def upsert_policy(self, policy: AlertPolicy) -> None: ...
    async def get_policy(self, policy_id: str) -> AlertPolicy | None: ...
    async def list_policies(self, equipment_name: str | None = None, enabled_only: bool = False) -> list[AlertPolicy]: ...
    async def delete_policy(self, policy_id: str) -> bool: ...

    # triggers
    async def append_trigger(self, trigger: AlertTrigger) -> AlertTrigger: ...
    async def poll_triggers(self, after_sequence: int, limit: int, equipment_name: str | None = None) -> list[AlertTrigger]: ...
    async def ack_triggers(self, trigger_ids: list[str]) -> int: ...
    async def latest_trigger_sequence(self) -> int: ...

    # decisions
    async def append_decision(self, decision: AlertDecision) -> None: ...
    async def query_decisions(self, query: AlertDecisionQuery) -> list[AlertDecision]: ...


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _decision_matches(decision: AlertDecision, query: AlertDecisionQuery) -> bool:
    if query.equipment_name and decision.equipment_name != query.equipment_name:
        return False
    if query.policy_id and decision.policy_id != query.policy_id:
        return False
    if query.notify_only and not decision.notify:
        return False
    at = _aware(decision.decided_at)
    start = _aware(query.start)
    end = _aware(query.end)
    if at is not None:
        if start is not None and at < start:
            return False
        if end is not None and at > end:
            return False
    return True


class InMemoryAlertStore:
    """Dictionary-backed store for tests and throwaway runs."""

    def __init__(self, max_triggers: int = 10_000, max_decisions: int = 10_000) -> None:
        self._policies: dict[str, AlertPolicy] = {}
        self._triggers: deque[AlertTrigger] = deque(maxlen=max_triggers)
        self._decisions: deque[AlertDecision] = deque(maxlen=max_decisions)
        self._sequence = 0

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def upsert_policy(self, policy: AlertPolicy) -> None:
        self._policies[policy.policy_id] = policy

    async def get_policy(self, policy_id: str) -> AlertPolicy | None:
        return self._policies.get(policy_id)

    async def list_policies(self, equipment_name: str | None = None, enabled_only: bool = False) -> list[AlertPolicy]:
        items = list(self._policies.values())
        if equipment_name:
            items = [p for p in items if p.equipment_name == equipment_name]
        if enabled_only:
            items = [p for p in items if p.enabled]
        return sorted(items, key=lambda p: (p.created_at or datetime.min.replace(tzinfo=UTC), p.policy_id))

    async def delete_policy(self, policy_id: str) -> bool:
        return self._policies.pop(policy_id, None) is not None

    async def append_trigger(self, trigger: AlertTrigger) -> AlertTrigger:
        self._sequence += 1
        stored = replace(trigger, sequence=self._sequence)
        self._triggers.append(stored)
        return stored

    async def poll_triggers(self, after_sequence: int, limit: int, equipment_name: str | None = None) -> list[AlertTrigger]:
        out: list[AlertTrigger] = []
        for trigger in self._triggers:
            if trigger.sequence <= after_sequence:
                continue
            if equipment_name and trigger.equipment_name != equipment_name:
                continue
            out.append(trigger)
            if len(out) >= limit:
                break
        return out

    async def ack_triggers(self, trigger_ids: list[str]) -> int:
        wanted = set(trigger_ids)
        count = 0
        for index, trigger in enumerate(self._triggers):
            if trigger.trigger_id in wanted and trigger.state != "acked":
                self._triggers[index] = replace(trigger, state="acked")
                count += 1
        return count

    async def latest_trigger_sequence(self) -> int:
        return self._sequence

    async def append_decision(self, decision: AlertDecision) -> None:
        self._decisions.append(decision)

    async def query_decisions(self, query: AlertDecisionQuery) -> list[AlertDecision]:
        items = [d for d in self._decisions if _decision_matches(d, query)]
        items.sort(key=lambda d: _aware(d.decided_at) or datetime.min.replace(tzinfo=UTC))
        if query.limit is not None:
            items = items[-query.limit :]
        return items


_CREATE_POLICIES = """
CREATE TABLE IF NOT EXISTS alert_policies (
    policy_id TEXT PRIMARY KEY,
    equipment_name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT,
    payload TEXT NOT NULL
)
"""

_CREATE_TRIGGERS = """
CREATE TABLE IF NOT EXISTS alert_triggers (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_id TEXT NOT NULL UNIQUE,
    policy_id TEXT NOT NULL,
    equipment_name TEXT NOT NULL,
    matched_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending',
    payload TEXT NOT NULL
)
"""

_CREATE_DECISIONS = """
CREATE TABLE IF NOT EXISTS alert_decisions (
    decision_id TEXT PRIMARY KEY,
    trigger_id TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    equipment_name TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    notify INTEGER NOT NULL,
    payload TEXT NOT NULL
)
"""

_CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_alert_triggers_eq_seq ON alert_triggers(equipment_name, sequence)",
    "CREATE INDEX IF NOT EXISTS idx_alert_decisions_eq_time ON alert_decisions(equipment_name, decided_at)",
    "CREATE INDEX IF NOT EXISTS idx_alert_decisions_policy ON alert_decisions(policy_id, decided_at)",
)


class SqliteAlertStore:
    """aiosqlite-backed store. Rows carry a JSON payload plus indexed columns."""

    def __init__(self, db_path: str = ":memory:", *, max_trigger_rows: int | None = 50_000) -> None:
        self._db_path = db_path
        self._db: Any = None
        self._max_trigger_rows = max_trigger_rows
        self._appends_since_prune = 0

    async def initialize(self) -> None:
        if self._db is not None:
            return
        import aiosqlite

        self._db = await aiosqlite.connect(self._db_path)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA synchronous=NORMAL")
        await self._db.execute(_CREATE_POLICIES)
        await self._db.execute(_CREATE_TRIGGERS)
        await self._db.execute(_CREATE_DECISIONS)
        for statement in _CREATE_INDEXES:
            await self._db.execute(statement)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    def _conn(self) -> Any:
        if self._db is None:
            raise RuntimeError("SqliteAlertStore is not initialized; call initialize() first")
        return self._db

    # -- policies -----------------------------------------------------------

    async def upsert_policy(self, policy: AlertPolicy) -> None:
        db = self._conn()
        await db.execute(
            "INSERT INTO alert_policies(policy_id, equipment_name, enabled, created_at, payload) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(policy_id) DO UPDATE SET "
            "equipment_name=excluded.equipment_name, enabled=excluded.enabled, payload=excluded.payload",
            (
                policy.policy_id,
                policy.equipment_name,
                1 if policy.enabled else 0,
                policy.created_at.isoformat() if policy.created_at else None,
                json.dumps(policy_to_dict(policy)),
            ),
        )
        await db.commit()

    async def get_policy(self, policy_id: str) -> AlertPolicy | None:
        db = self._conn()
        async with db.execute("SELECT payload FROM alert_policies WHERE policy_id = ?", (policy_id,)) as cur:
            row = await cur.fetchone()
        return policy_from_dict(json.loads(row[0])) if row else None

    async def list_policies(self, equipment_name: str | None = None, enabled_only: bool = False) -> list[AlertPolicy]:
        db = self._conn()
        sql = "SELECT payload FROM alert_policies WHERE 1=1"
        params: list[Any] = []
        if equipment_name:
            sql += " AND equipment_name = ?"
            params.append(equipment_name)
        if enabled_only:
            sql += " AND enabled = 1"
        sql += " ORDER BY created_at, policy_id"
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [policy_from_dict(json.loads(row[0])) for row in rows]

    async def delete_policy(self, policy_id: str) -> bool:
        db = self._conn()
        cur = await db.execute("DELETE FROM alert_policies WHERE policy_id = ?", (policy_id,))
        await db.commit()
        return (cur.rowcount or 0) > 0

    # -- triggers -----------------------------------------------------------

    async def append_trigger(self, trigger: AlertTrigger) -> AlertTrigger:
        db = self._conn()
        payload = trigger_to_dict(trigger)
        cur = await db.execute(
            "INSERT INTO alert_triggers(trigger_id, policy_id, equipment_name, matched_at, state, payload) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                trigger.trigger_id,
                trigger.policy_id,
                trigger.equipment_name,
                trigger.matched_at.isoformat(),
                trigger.state,
                json.dumps(payload),
            ),
        )
        sequence = int(cur.lastrowid or 0)
        payload["sequence"] = sequence
        await db.execute("UPDATE alert_triggers SET payload = ? WHERE sequence = ?", (json.dumps(payload), sequence))
        await db.commit()
        self._appends_since_prune += 1
        if self._appends_since_prune >= 500:
            await self._prune_triggers()
        return trigger_from_dict(payload)

    async def _prune_triggers(self) -> None:
        self._appends_since_prune = 0
        if self._max_trigger_rows is None:
            return
        db = self._conn()
        await db.execute(
            "DELETE FROM alert_triggers WHERE sequence <= "
            "(SELECT COALESCE(MAX(sequence), 0) - ? FROM alert_triggers)",
            (self._max_trigger_rows,),
        )
        await db.commit()

    async def poll_triggers(self, after_sequence: int, limit: int, equipment_name: str | None = None) -> list[AlertTrigger]:
        db = self._conn()
        sql = "SELECT payload, state FROM alert_triggers WHERE sequence > ?"
        params: list[Any] = [int(after_sequence)]
        if equipment_name:
            sql += " AND equipment_name = ?"
            params.append(equipment_name)
        sql += " ORDER BY sequence LIMIT ?"
        params.append(int(limit))
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
        out: list[AlertTrigger] = []
        for payload, state in rows:
            data = json.loads(payload)
            data["state"] = state
            out.append(trigger_from_dict(data))
        return out

    async def ack_triggers(self, trigger_ids: list[str]) -> int:
        if not trigger_ids:
            return 0
        db = self._conn()
        placeholders = ",".join("?" for _ in trigger_ids)
        cur = await db.execute(
            f"UPDATE alert_triggers SET state = 'acked' WHERE state != 'acked' AND trigger_id IN ({placeholders})",
            list(trigger_ids),
        )
        await db.commit()
        return int(cur.rowcount or 0)

    async def latest_trigger_sequence(self) -> int:
        db = self._conn()
        async with db.execute("SELECT COALESCE(MAX(sequence), 0) FROM alert_triggers") as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    # -- decisions ----------------------------------------------------------

    async def append_decision(self, decision: AlertDecision) -> None:
        db = self._conn()
        await db.execute(
            "INSERT OR REPLACE INTO alert_decisions(decision_id, trigger_id, policy_id, equipment_name, decided_at, notify, payload) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                decision.decision_id,
                decision.trigger_id,
                decision.policy_id,
                decision.equipment_name,
                decision.decided_at.isoformat(),
                1 if decision.notify else 0,
                json.dumps(decision_to_dict(decision)),
            ),
        )
        await db.commit()

    async def query_decisions(self, query: AlertDecisionQuery) -> list[AlertDecision]:
        db = self._conn()
        sql = "SELECT payload FROM alert_decisions WHERE 1=1"
        params: list[Any] = []
        if query.equipment_name:
            sql += " AND equipment_name = ?"
            params.append(query.equipment_name)
        if query.policy_id:
            sql += " AND policy_id = ?"
            params.append(query.policy_id)
        if query.notify_only:
            sql += " AND notify = 1"
        start = _aware(query.start)
        end = _aware(query.end)
        if start is not None:
            sql += " AND decided_at >= ?"
            params.append(start.isoformat())
        if end is not None:
            sql += " AND decided_at <= ?"
            params.append(end.isoformat())
        if query.limit is not None:
            sql += " ORDER BY decided_at DESC LIMIT ?"
            params.append(int(query.limit))
        else:
            sql += " ORDER BY decided_at"
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
        items = [decision_from_dict(json.loads(row[0])) for row in rows]
        if query.limit is not None:
            items.reverse()
        return items
