from __future__ import annotations

# Requires: aiosqlite>=0.19  (add to pyproject.toml dependencies)
# Already added to pyproject.toml

import json
from datetime import UTC, datetime
from typing import Any

import aiosqlite

from simulator.persistence.ports import (
    AuditRecord,
    GeneratedRecord,
    PlanSnapshot,
    SessionSnapshot,
    SimulatorRecordQuery,
)

_DDL = [
    """
    CREATE TABLE IF NOT EXISTS principals (
        principal_id   TEXT PRIMARY KEY,
        password_hash  TEXT,
        salt           TEXT,
        failed_attempts INT DEFAULT 0,
        locked_out     INT DEFAULT 0,
        privileges     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        session_id        TEXT PRIMARY KEY,
        principal_id      TEXT,
        equipment_name    TEXT,
        status            TEXT DEFAULT 'active',
        created_at        TEXT,
        consumer_endpoint TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS plans (
        plan_id          TEXT PRIMARY KEY,
        plan_name        TEXT,
        equipment_name   TEXT,
        parameters       TEXT,
        sampling_interval REAL,
        owner_session_id TEXT,
        active           INT DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS generated_records (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        kind           TEXT,
        equipment_name TEXT,
        plan_id        TEXT,
        name           TEXT,
        value          TEXT,
        equipment_time TEXT,
        sequence       INT,
        attributes     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_records (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        category     TEXT,
        action       TEXT,
        principal_id TEXT,
        details      TEXT,
        created_at   TEXT
    )
    """,
]


_DDL_MIGRATIONS = [
    "ALTER TABLE sessions ADD COLUMN consumer_endpoint TEXT",
]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SqliteSimulatorPersistence:
    """Durable SQLite-backed persistence for the Phase 2 simulator.

    Pass ``db_path=":memory:"`` (the default) for an ephemeral in-process
    database during tests, or a file path for a truly durable store.
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        self._db: aiosqlite.Connection | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Open the database connection and create tables if absent."""
        self._db = await aiosqlite.connect(self._db_path)
        self._db.row_factory = aiosqlite.Row
        for ddl in _DDL:
            await self._db.execute(ddl)
        await self._db.commit()
        for migration_sql in _DDL_MIGRATIONS:
            try:
                await self._db.execute(migration_sql)
                await self._db.commit()
            except Exception:
                pass  # Column already exists in an existing database

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    # Internal helper — raises if not initialized.
    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("SqliteSimulatorPersistence not initialized; call await initialize() first")
        return self._db

    # ------------------------------------------------------------------
    # SimulatorPersistencePort interface
    # ------------------------------------------------------------------

    async def save_generated_record(self, record: GeneratedRecord) -> None:
        await self._conn().execute(
            """
            INSERT INTO generated_records
                (kind, equipment_name, plan_id, name, value, equipment_time, sequence, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.kind,
                record.equipment_name,
                record.plan_id,
                record.name,
                json.dumps(record.value),
                record.equipment_time,
                record.sequence,
                json.dumps(record.attributes),
            ),
        )
        await self._conn().commit()

    async def save_session_snapshot(self, snapshot: SessionSnapshot) -> None:
        await self._conn().execute(
            """
            INSERT INTO sessions
                (session_id, principal_id, equipment_name, status, created_at, consumer_endpoint)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                status            = excluded.status,
                created_at        = excluded.created_at,
                consumer_endpoint = excluded.consumer_endpoint
            """,
            (
                snapshot.session_id,
                snapshot.principal_id,
                snapshot.equipment_name,
                snapshot.status or "active",
                snapshot.created_at or _now_iso(),
                snapshot.consumer_endpoint,
            ),
        )
        await self._conn().commit()

    async def save_plan_snapshot(self, snapshot: PlanSnapshot) -> None:
        await self._conn().execute(
            """
            INSERT INTO plans
                (plan_id, plan_name, equipment_name, parameters, sampling_interval,
                 owner_session_id, active)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(plan_id) DO UPDATE SET
                plan_name        = excluded.plan_name,
                equipment_name   = excluded.equipment_name,
                parameters       = excluded.parameters,
                sampling_interval = excluded.sampling_interval,
                owner_session_id = excluded.owner_session_id,
                active           = excluded.active
            """,
            (
                snapshot.plan_id,
                snapshot.plan_name,
                snapshot.equipment_name,
                snapshot.parameters or "",
                snapshot.sampling_interval or 1.0,
                snapshot.owner_session_id or "",
                1 if snapshot.active else 0,
            ),
        )
        await self._conn().commit()

    async def query_generated_records(
        self, query: SimulatorRecordQuery | None = None
    ) -> list[GeneratedRecord]:
        sql = "SELECT * FROM generated_records WHERE 1=1"
        params: list[Any] = []
        if query is not None:
            if query.equipment_name is not None:
                sql += " AND equipment_name = ?"
                params.append(query.equipment_name)
            if query.kind is not None:
                sql += " AND kind = ?"
                params.append(query.kind)
            if query.plan_id is not None:
                sql += " AND plan_id = ?"
                params.append(query.plan_id)
        sql += " ORDER BY sequence ASC"
        if query is not None and query.limit is not None:
            # Return the *last* N records in ascending order
            inner = f"SELECT * FROM ({sql}) ORDER BY sequence DESC LIMIT ?"
            params.append(query.limit)
            sql = f"SELECT * FROM ({inner}) ORDER BY sequence ASC"

        async with self._conn().execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [
            GeneratedRecord(
                kind=row["kind"],
                equipment_name=row["equipment_name"],
                plan_id=row["plan_id"],
                name=row["name"],
                value=json.loads(row["value"]),
                equipment_time=row["equipment_time"],
                sequence=row["sequence"],
                attributes=json.loads(row["attributes"]),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Audit
    # ------------------------------------------------------------------

    async def save_audit_record(
        self,
        category: str,
        action: str,
        principal_id: str | None,
        details: dict[str, object],
    ) -> None:
        await self._conn().execute(
            """
            INSERT INTO audit_records (category, action, principal_id, details, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (category, action, principal_id, json.dumps(details), _now_iso()),
        )
        await self._conn().commit()

    async def query_audit_records(
        self,
        category: str | None = None,
        principal_id: str | None = None,
        limit: int | None = None,
    ) -> list[AuditRecord]:
        sql = "SELECT * FROM audit_records WHERE 1=1"
        params: list[Any] = []
        if category is not None:
            sql += " AND category = ?"
            params.append(category)
        if principal_id is not None:
            sql += " AND principal_id = ?"
            params.append(principal_id)
        sql += " ORDER BY id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)

        async with self._conn().execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [
            AuditRecord(
                category=row["category"],
                action=row["action"],
                principal_id=row["principal_id"],
                details=json.loads(row["details"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Session helpers
    # ------------------------------------------------------------------

    async def query_sessions(self, status: str | None = None) -> list[SessionSnapshot]:
        sql = "SELECT * FROM sessions WHERE 1=1"
        params: list[Any] = []
        if status is not None:
            sql += " AND status = ?"
            params.append(status)

        async with self._conn().execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [
            SessionSnapshot(
                session_id=row["session_id"],
                principal_id=row["principal_id"],
                equipment_name=row["equipment_name"],
                status=row["status"],
                created_at=row["created_at"],
                consumer_endpoint=row["consumer_endpoint"],
            )
            for row in rows
        ]

    async def mark_session_frozen(self, session_id: str) -> None:
        await self._conn().execute(
            "UPDATE sessions SET status = 'frozen' WHERE session_id = ?",
            (session_id,),
        )
        await self._conn().commit()

    async def restore_sessions(self) -> list[tuple[SessionSnapshot, str]]:
        """Return all sessions with their stored status for restart recovery."""
        async with self._conn().execute("SELECT * FROM sessions") as cursor:
            rows = await cursor.fetchall()
        return [
            (
                SessionSnapshot(
                    session_id=row["session_id"],
                    principal_id=row["principal_id"],
                    equipment_name=row["equipment_name"],
                    status=row["status"],
                    created_at=row["created_at"],
                    consumer_endpoint=row["consumer_endpoint"],
                ),
                row["status"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Plan helpers
    # ------------------------------------------------------------------

    async def query_plans(self, active: bool | None = None) -> list[PlanSnapshot]:
        sql = "SELECT * FROM plans WHERE 1=1"
        params: list[Any] = []
        if active is not None:
            sql += " AND active = ?"
            params.append(1 if active else 0)

        async with self._conn().execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [
            PlanSnapshot(
                plan_id=row["plan_id"],
                plan_name=row["plan_name"],
                equipment_name=row["equipment_name"],
                active=bool(row["active"]),
                parameters=row["parameters"] or "",
                sampling_interval=row["sampling_interval"] or 1.0,
                owner_session_id=row["owner_session_id"] or "",
            )
            for row in rows
        ]

    async def restore_plans(self) -> list[tuple[PlanSnapshot, bool]]:
        """Return all plans with their active flag for restart recovery."""
        async with self._conn().execute("SELECT * FROM plans") as cursor:
            rows = await cursor.fetchall()
        return [
            (
                PlanSnapshot(
                    plan_id=row["plan_id"],
                    plan_name=row["plan_name"],
                    equipment_name=row["equipment_name"],
                    active=bool(row["active"]),
                    parameters=row["parameters"] or "",
                    sampling_interval=row["sampling_interval"] or 1.0,
                    owner_session_id=row["owner_session_id"] or "",
                ),
                bool(row["active"]),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Principal helpers (durable ACL management)
    # ------------------------------------------------------------------

    async def save_principal(
        self,
        principal_id: str,
        password_hash: str,
        salt: str,
        privileges: frozenset[str],
        failed_attempts: int = 0,
        locked_out: bool = False,
    ) -> None:
        await self._conn().execute(
            """
            INSERT INTO principals
                (principal_id, password_hash, salt, failed_attempts, locked_out, privileges)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(principal_id) DO UPDATE SET
                password_hash   = excluded.password_hash,
                salt            = excluded.salt,
                failed_attempts = excluded.failed_attempts,
                locked_out      = excluded.locked_out,
                privileges      = excluded.privileges
            """,
            (
                principal_id,
                password_hash,
                salt,
                failed_attempts,
                1 if locked_out else 0,
                json.dumps(sorted(privileges)),
            ),
        )
        await self._conn().commit()

    async def increment_failed_attempts(self, principal_id: str) -> int:
        await self._conn().execute(
            "UPDATE principals SET failed_attempts = failed_attempts + 1 WHERE principal_id = ?",
            (principal_id,),
        )
        await self._conn().commit()
        async with self._conn().execute(
            "SELECT failed_attempts FROM principals WHERE principal_id = ?",
            (principal_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return row["failed_attempts"] if row else 0

    async def set_locked_out(self, principal_id: str, locked: bool) -> None:
        await self._conn().execute(
            "UPDATE principals SET locked_out = ? WHERE principal_id = ?",
            (1 if locked else 0, principal_id),
        )
        await self._conn().commit()

    async def reset_failed_attempts(self, principal_id: str) -> None:
        await self._conn().execute(
            "UPDATE principals SET failed_attempts = 0 WHERE principal_id = ?",
            (principal_id,),
        )
        await self._conn().commit()

    async def restore_principals(self) -> list[dict]:
        """Load all persisted principals for restoring AuthService state on startup."""
        async with self._conn().execute(
            "SELECT principal_id, password_hash, salt, failed_attempts, locked_out, privileges FROM principals"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "principal_id": row["principal_id"],
                "password_hash": row["password_hash"] or "",
                "salt": bytes.fromhex(row["salt"]) if row["salt"] else b"",
                "privileges": frozenset(json.loads(row["privileges"] or "[]")),
                "failed_attempts": row["failed_attempts"] or 0,
                "locked_out": bool(row["locked_out"]),
            }
            for row in rows
        ]
