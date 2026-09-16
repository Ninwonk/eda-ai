from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import aiosqlite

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

_CREATE_DATA = """
CREATE TABLE IF NOT EXISTS data_records (
    record_id TEXT PRIMARY KEY,
    equipment_name TEXT,
    plan_id TEXT,
    parameter_name TEXT,
    value TEXT,
    equipment_time TEXT,
    sequence INTEGER,
    quality TEXT DEFAULT 'good',
    persisted_at TEXT,
    received_at TEXT,
    unit TEXT,
    locator TEXT,
    node_id TEXT,
    equipment_id TEXT DEFAULT '',
    source_profile TEXT DEFAULT '',
    session_id_hash TEXT,
    replayed_at TEXT,
    attributes TEXT
)
"""

_CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS event_records (
    record_id TEXT PRIMARY KEY,
    equipment_name TEXT,
    plan_id TEXT,
    event_name TEXT,
    description TEXT,
    equipment_time TEXT,
    sequence INTEGER,
    quality TEXT DEFAULT 'good',
    persisted_at TEXT,
    received_at TEXT,
    equipment_id TEXT DEFAULT '',
    source_profile TEXT DEFAULT '',
    session_id_hash TEXT,
    replayed_at TEXT,
    attributes TEXT
)
"""

_CREATE_EXCEPTIONS = """
CREATE TABLE IF NOT EXISTS exception_records (
    record_id TEXT PRIMARY KEY,
    equipment_name TEXT,
    plan_id TEXT,
    exception_name TEXT,
    severity TEXT,
    state TEXT,
    equipment_time TEXT,
    sequence INTEGER,
    quality TEXT DEFAULT 'good',
    persisted_at TEXT,
    received_at TEXT,
    equipment_id TEXT DEFAULT '',
    source_profile TEXT DEFAULT '',
    session_id_hash TEXT,
    replayed_at TEXT,
    attributes TEXT
)
"""

_CREATE_NOTIFICATIONS = """
CREATE TABLE IF NOT EXISTS notification_records (
    record_id TEXT PRIMARY KEY,
    equipment_name TEXT,
    plan_id TEXT,
    notification_type TEXT,
    message TEXT,
    equipment_time TEXT,
    sequence INTEGER,
    quality TEXT DEFAULT 'good',
    persisted_at TEXT,
    received_at TEXT,
    equipment_id TEXT DEFAULT '',
    source_profile TEXT DEFAULT '',
    session_id_hash TEXT,
    replayed_at TEXT,
    attributes TEXT
)
"""

# Query paths always filter by equipment and order by time; without these the
# live-stream poll degenerates into a full table scan on every request.
_CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_data_eq_time ON data_records (equipment_name, equipment_time)",
    "CREATE INDEX IF NOT EXISTS idx_data_recv ON data_records (equipment_name, received_at)",
    "CREATE INDEX IF NOT EXISTS idx_event_eq_time ON event_records (equipment_name, equipment_time)",
    "CREATE INDEX IF NOT EXISTS idx_event_recv ON event_records (equipment_name, received_at)",
    "CREATE INDEX IF NOT EXISTS idx_exception_eq_time ON exception_records (equipment_name, equipment_time)",
    "CREATE INDEX IF NOT EXISTS idx_exception_recv ON exception_records (equipment_name, received_at)",
    "CREATE INDEX IF NOT EXISTS idx_notification_eq_time ON notification_records (equipment_name, equipment_time)",
    "CREATE INDEX IF NOT EXISTS idx_notification_recv ON notification_records (equipment_name, received_at)",
)


# How many appends may pass between prunes. Pruning is O(log n) but still a
# write transaction, so it is amortised rather than run per record.
_PRUNE_EVERY_N_APPENDS = 2000


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


class SqliteSdkPersistence:
    """SQLite-backed persistence for SDK records. Satisfies SdkPersistencePort protocol."""

    def __init__(
        self,
        db_path: str = ":memory:",
        max_rows_per_table: int | None = None,
    ) -> None:
        self._db_path = db_path
        self._db: aiosqlite.Connection | None = None
        # Optional bound on retained history. ``None`` keeps every record (the
        # original behaviour); demos set a cap so the file does not grow without
        # limit across runs. Mirrors InMemorySdkPersistence's ``maxlen``, except
        # that pruning is amortised: a table holds at most
        # ``max_rows_per_table + _PRUNE_EVERY_N_APPENDS`` rows between prunes.
        self._max_rows_per_table = max_rows_per_table
        self._appends_since_prune = 0
        # In-memory counters updated on insert for fast counts()
        self._counts: dict[str, int] = {
            "data_records": 0,
            "event_records": 0,
            "exception_records": 0,
            "notification_records": 0,
        }

    async def initialize(self) -> None:
        self._db = await aiosqlite.connect(self._db_path)
        # WAL keeps per-record commits cheap and lets readers run concurrently
        # with the consumer's writes instead of serialising behind them.
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA synchronous=NORMAL")
        await self._db.execute(_CREATE_DATA)
        await self._db.execute(_CREATE_EVENTS)
        await self._db.execute(_CREATE_EXCEPTIONS)
        await self._db.execute(_CREATE_NOTIFICATIONS)
        await self._ensure_column("event_records", "received_at", "TEXT")
        await self._ensure_column("exception_records", "received_at", "TEXT")
        await self._ensure_column("notification_records", "received_at", "TEXT")
        await self._ensure_column("data_records", "received_at", "TEXT")
        await self._ensure_column("data_records", "unit", "TEXT")
        await self._ensure_column("data_records", "locator", "TEXT")
        await self._ensure_column("data_records", "node_id", "TEXT")
        await self._ensure_column("data_records", "attributes", "TEXT")
        for table in ("data_records", "event_records", "exception_records", "notification_records"):
            await self._ensure_column(table, "equipment_id", "TEXT DEFAULT ''")
            await self._ensure_column(table, "source_profile", "TEXT DEFAULT ''")
            await self._ensure_column(table, "session_id_hash", "TEXT")
            await self._ensure_column(table, "replayed_at", "TEXT")
        for statement in _CREATE_INDEXES:
            await self._db.execute(statement)
        await self._db.commit()
        # Sync counters from DB once at startup; appends keep them up to date
        # incrementally afterwards (a COUNT(*) per record is O(table size)).
        await self._sync_counts()
        if self._max_rows_per_table is not None:
            deleted = await self.prune()
            if any(deleted.values()):
                # Reclaim the pages freed by a large startup prune; without this
                # an already-bloated file keeps its size forever.
                await self._db.execute("VACUUM")

    async def _ensure_column(self, table: str, column: str, column_type: str) -> None:
        assert self._db is not None
        async with self._db.execute(f"PRAGMA table_info({table})") as cur:  # noqa: S608
            columns = {row[1] async for row in cur}
        if column not in columns:
            await self._db.execute(
                f"ALTER TABLE {table} ADD COLUMN {column} {column_type}"  # noqa: S608
            )

    async def prune(self) -> dict[str, int]:
        """Trim each table to ``max_rows_per_table`` newest rows.

        Rows are cut by ``rowid`` (insertion order), which is the table's own
        b-tree, so finding the cutoff and deleting below it needs no extra
        index. Returns the number of rows deleted per table.
        """
        assert self._db is not None
        deleted: dict[str, int] = {}
        cap = self._max_rows_per_table
        if cap is None:
            return deleted
        for table in ("data_records", "event_records", "exception_records", "notification_records"):
            async with self._db.execute(
                f"SELECT rowid FROM {table} ORDER BY rowid DESC LIMIT 1 OFFSET ?",  # noqa: S608
                (cap,),
            ) as cur:
                row = await cur.fetchone()
            if row is None:  # fewer rows than the cap
                deleted[table] = 0
                continue
            cursor = await self._db.execute(
                f"DELETE FROM {table} WHERE rowid <= ?", (row[0],)  # noqa: S608
            )
            n = cursor.rowcount or 0
            deleted[table] = n
            self._counts[table] = max(0, self._counts[table] - n)
        await self._db.commit()
        self._appends_since_prune = 0
        return deleted

    async def _maybe_prune(self) -> None:
        """Prune on an amortised schedule so a long run stays bounded too."""
        if self._max_rows_per_table is None:
            return
        self._appends_since_prune += 1
        if self._appends_since_prune >= _PRUNE_EVERY_N_APPENDS:
            await self.prune()

    def _bump_count(self, table: str, cursor) -> None:
        """Increment the cached row counter when the INSERT actually wrote a row.

        ``INSERT OR IGNORE`` is a no-op for duplicate ``record_id`` values, so
        the counter must follow ``rowcount`` rather than call count.
        """
        if getattr(cursor, "rowcount", 1) != 0:
            self._counts[table] += 1

    async def _sync_counts(self) -> None:
        assert self._db is not None
        for table in ("data_records", "event_records", "exception_records", "notification_records"):
            async with self._db.execute(f"SELECT COUNT(*) FROM {table}") as cur:  # noqa: S608
                row = await cur.fetchone()
                self._counts[table] = row[0] if row else 0

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    # ---------------------------------------------------------------------------
    # append helpers
    # ---------------------------------------------------------------------------

    async def append_data(self, record: DataRecord) -> None:
        assert self._db is not None
        record_id = record.record_id or str(uuid.uuid4())
        value_text = json.dumps(record.value)  # preserves float/str/bool/None
        cursor = await self._db.execute(
            """
            INSERT OR IGNORE INTO data_records
            (record_id, equipment_name, plan_id, parameter_name, value,
             equipment_time, sequence, quality, persisted_at, received_at, unit, locator, node_id,
             equipment_id, source_profile, session_id_hash, replayed_at, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                record.equipment_name,
                record.plan_id,
                record.parameter_name,
                value_text,
                record.equipment_time.isoformat(),
                record.sequence,
                record.quality,
                _now_iso(),
                record.received_at.isoformat() if record.received_at else None,
                record.unit,
                record.locator,
                record.node_id,
                record.equipment_id,
                record.source_profile,
                record.session_id_hash,
                record.replayed_at.isoformat() if record.replayed_at else None,
                json.dumps(record.attributes),
            ),
        )
        await self._db.commit()
        self._bump_count("data_records", cursor)
        await self._maybe_prune()

    async def append_event(self, record: EventRecord) -> None:
        assert self._db is not None
        record_id = record.record_id or str(uuid.uuid4())
        cursor = await self._db.execute(
            """
            INSERT OR IGNORE INTO event_records
            (record_id, equipment_name, plan_id, event_name, description,
             equipment_time, sequence, quality, persisted_at, received_at,
             equipment_id, source_profile, session_id_hash, replayed_at, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                record.equipment_name,
                record.plan_id,
                record.event_name,
                record.description,
                record.equipment_time.isoformat(),
                record.sequence,
                record.quality,
                _now_iso(),
                record.received_at.isoformat() if record.received_at else None,
                record.equipment_id,
                record.source_profile,
                record.session_id_hash,
                record.replayed_at.isoformat() if record.replayed_at else None,
                json.dumps(record.attributes),
            ),
        )
        await self._db.commit()
        self._bump_count("event_records", cursor)
        await self._maybe_prune()

    async def append_exception(self, record: ExceptionRecord) -> None:
        assert self._db is not None
        record_id = record.record_id or str(uuid.uuid4())
        cursor = await self._db.execute(
            """
            INSERT OR IGNORE INTO exception_records
            (record_id, equipment_name, plan_id, exception_name, severity, state,
             equipment_time, sequence, quality, persisted_at, received_at,
             equipment_id, source_profile, session_id_hash, replayed_at, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                record.equipment_name,
                record.plan_id,
                record.exception_name,
                record.severity,
                record.state,
                record.equipment_time.isoformat(),
                record.sequence,
                record.quality,
                _now_iso(),
                record.received_at.isoformat() if record.received_at else None,
                record.equipment_id,
                record.source_profile,
                record.session_id_hash,
                record.replayed_at.isoformat() if record.replayed_at else None,
                json.dumps(record.attributes),
            ),
        )
        await self._db.commit()
        self._bump_count("exception_records", cursor)
        await self._maybe_prune()

    async def append_notification(self, record: NotificationRecord) -> None:
        assert self._db is not None
        record_id = record.record_id or str(uuid.uuid4())
        cursor = await self._db.execute(
            """
            INSERT OR IGNORE INTO notification_records
            (record_id, equipment_name, plan_id, notification_type, message,
             equipment_time, sequence, quality, persisted_at, received_at,
             equipment_id, source_profile, session_id_hash, replayed_at, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                record.equipment_name,
                record.plan_id,
                record.notification_type,
                record.message,
                record.equipment_time.isoformat(),
                record.sequence,
                record.quality,
                _now_iso(),
                record.received_at.isoformat() if record.received_at else None,
                record.equipment_id,
                record.source_profile,
                record.session_id_hash,
                record.replayed_at.isoformat() if record.replayed_at else None,
                json.dumps(record.attributes),
            ),
        )
        await self._db.commit()
        self._bump_count("notification_records", cursor)
        await self._maybe_prune()

    # ---------------------------------------------------------------------------
    # query helpers
    # ---------------------------------------------------------------------------

    async def query_data(self, query: DataQuery) -> list[DataRecord]:
        assert self._db is not None
        time_col = "received_at" if query.time_basis == "received_at" else "equipment_time"
        sql = (
            "SELECT record_id, equipment_name, plan_id, parameter_name, value, "
            "equipment_time, sequence, quality, persisted_at, received_at, unit, locator, node_id, "
            "equipment_id, source_profile, session_id_hash, replayed_at, attributes "
            "FROM data_records WHERE 1=1"
        )
        params: list[object] = []
        if query.equipment_name is not None:
            sql += " AND equipment_name = ?"
            params.append(query.equipment_name)
        if query.plan_id is not None:
            sql += " AND plan_id = ?"
            params.append(query.plan_id)
        if query.parameter_names:
            placeholders = ",".join("?" * len(query.parameter_names))
            sql += f" AND parameter_name IN ({placeholders})"
            params.extend(query.parameter_names)
        if query.quality is not None:
            sql += " AND quality = ?"
            params.append(query.quality)
        if query.locator is not None:
            sql += " AND locator LIKE ?"
            params.append(query.locator + "%")
        if query.node_id is not None:
            sql += " AND node_id = ?"
            params.append(query.node_id)
        if query.time_range.start is not None:
            sql += f" AND {time_col} >= ?"
            params.append(query.time_range.start.isoformat())
        if query.time_range.end is not None:
            sql += f" AND {time_col} <= ?"
            params.append(query.time_range.end.isoformat())
        if query.limit is not None:
            # Newest-N in SQL: without this the whole table is materialised and
            # parsed in Python on every poll, blocking the consumer's event loop.
            sql += f" ORDER BY {time_col} DESC LIMIT ?"
            params.append(int(query.limit))
        else:
            sql += f" ORDER BY {time_col}"
        records: list[DataRecord] = []
        async with self._db.execute(sql, params) as cur:
            async for row in cur:
                raw_val = row[4]
                if raw_val is None:
                    raw_value = None
                elif isinstance(raw_val, str):
                    raw_value = json.loads(raw_val)
                else:
                    # SQLite may return numeric values directly
                    raw_value = raw_val
                records.append(
                    DataRecord(
                        record_id=row[0],
                        equipment_name=row[1],
                        plan_id=row[2],
                        parameter_name=row[3],
                        value=raw_value,
                        equipment_time=_parse_time(row[5]),
                        sequence=row[6],
                        quality=row[7],
                        persisted_at=_parse_time(row[8]) if row[8] else None,
                        received_at=_parse_time(row[9]) if row[9] else None,
                        unit=row[10],
                        locator=row[11],
                        node_id=row[12],
                        equipment_id=row[13] or "",
                        source_profile=row[14] or "",
                        session_id_hash=row[15],
                        replayed_at=_parse_time(row[16]) if row[16] else None,
                        attributes=json.loads(row[17]) if row[17] else {},
                    )
                )
        if query.limit is not None:
            records.reverse()  # DESC fetch -> ascending (oldest-first) result
        return records

    async def query_events(self, query: EventQuery) -> list[EventRecord]:
        assert self._db is not None
        time_col = "received_at" if query.time_basis == "received_at" else "equipment_time"
        sql = "SELECT record_id, equipment_name, plan_id, event_name, description, equipment_time, sequence, quality, persisted_at, received_at, equipment_id, source_profile, session_id_hash, replayed_at, attributes FROM event_records WHERE 1=1"
        params: list[object] = []
        if query.equipment_name is not None:
            sql += " AND equipment_name = ?"
            params.append(query.equipment_name)
        if query.event_name is not None:
            sql += " AND event_name = ?"
            params.append(query.event_name)
        if query.quality is not None:
            sql += " AND quality = ?"
            params.append(query.quality)
        if query.time_range.start is not None:
            sql += f" AND {time_col} >= ?"
            params.append(query.time_range.start.isoformat())
        if query.time_range.end is not None:
            sql += f" AND {time_col} <= ?"
            params.append(query.time_range.end.isoformat())
        if query.limit is not None:
            # Newest-N in SQL: without this the whole table is materialised and
            # parsed in Python on every poll, blocking the consumer's event loop.
            sql += f" ORDER BY {time_col} DESC LIMIT ?"
            params.append(int(query.limit))
        else:
            sql += f" ORDER BY {time_col}"
        records: list[EventRecord] = []
        async with self._db.execute(sql, params) as cur:
            async for row in cur:
                records.append(
                    EventRecord(
                        record_id=row[0],
                        equipment_name=row[1],
                        plan_id=row[2],
                        event_name=row[3],
                        description=row[4],
                        equipment_time=_parse_time(row[5]),
                        sequence=row[6],
                        quality=row[7],
                        persisted_at=_parse_time(row[8]) if row[8] else None,
                        received_at=_parse_time(row[9]) if row[9] else None,
                        equipment_id=row[10] or "",
                        source_profile=row[11] or "",
                        session_id_hash=row[12],
                        replayed_at=_parse_time(row[13]) if row[13] else None,
                        attributes=json.loads(row[14]) if row[14] else {},
                    )
                )
        if query.limit is not None:
            records.reverse()  # DESC fetch -> ascending (oldest-first) result
        return records

    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]:
        assert self._db is not None
        time_col = "received_at" if query.time_basis == "received_at" else "equipment_time"
        sql = "SELECT record_id, equipment_name, plan_id, exception_name, severity, state, equipment_time, sequence, quality, persisted_at, received_at, equipment_id, source_profile, session_id_hash, replayed_at, attributes FROM exception_records WHERE 1=1"
        params: list[object] = []
        if query.equipment_name is not None:
            sql += " AND equipment_name = ?"
            params.append(query.equipment_name)
        if query.severity is not None:
            sql += " AND severity = ?"
            params.append(query.severity)
        if query.state is not None:
            sql += " AND state = ?"
            params.append(query.state)
        if getattr(query, 'quality', None) is not None:
            sql += " AND quality = ?"
            params.append(query.quality)
        if query.time_range.start is not None:
            sql += f" AND {time_col} >= ?"
            params.append(query.time_range.start.isoformat())
        if query.time_range.end is not None:
            sql += f" AND {time_col} <= ?"
            params.append(query.time_range.end.isoformat())
        if query.limit is not None:
            # Newest-N in SQL: without this the whole table is materialised and
            # parsed in Python on every poll, blocking the consumer's event loop.
            sql += f" ORDER BY {time_col} DESC LIMIT ?"
            params.append(int(query.limit))
        else:
            sql += f" ORDER BY {time_col}"
        records: list[ExceptionRecord] = []
        async with self._db.execute(sql, params) as cur:
            async for row in cur:
                records.append(
                    ExceptionRecord(
                        record_id=row[0],
                        equipment_name=row[1],
                        plan_id=row[2],
                        exception_name=row[3],
                        severity=row[4],
                        state=row[5],
                        equipment_time=_parse_time(row[6]),
                        sequence=row[7],
                        quality=row[8],
                        persisted_at=_parse_time(row[9]) if row[9] else None,
                        received_at=_parse_time(row[10]) if row[10] else None,
                        equipment_id=row[11] or "",
                        source_profile=row[12] or "",
                        session_id_hash=row[13],
                        replayed_at=_parse_time(row[14]) if row[14] else None,
                        attributes=json.loads(row[15]) if row[15] else {},
                    )
                )
        if query.limit is not None:
            records.reverse()  # DESC fetch -> ascending (oldest-first) result
        return records

    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]:
        assert self._db is not None
        time_col = "received_at" if query.time_basis == "received_at" else "equipment_time"
        sql = "SELECT record_id, equipment_name, plan_id, notification_type, message, equipment_time, sequence, quality, persisted_at, received_at, equipment_id, source_profile, session_id_hash, replayed_at, attributes FROM notification_records WHERE 1=1"
        params: list[object] = []
        if query.equipment_name is not None:
            sql += " AND equipment_name = ?"
            params.append(query.equipment_name)
        if query.notification_type is not None:
            sql += " AND notification_type = ?"
            params.append(query.notification_type)
        if query.plan_id is not None:
            sql += " AND plan_id = ?"
            params.append(query.plan_id)
        if query.time_range.start is not None:
            sql += f" AND {time_col} >= ?"
            params.append(query.time_range.start.isoformat())
        if query.time_range.end is not None:
            sql += f" AND {time_col} <= ?"
            params.append(query.time_range.end.isoformat())
        if query.limit is not None:
            # Newest-N in SQL: without this the whole table is materialised and
            # parsed in Python on every poll, blocking the consumer's event loop.
            sql += f" ORDER BY {time_col} DESC LIMIT ?"
            params.append(int(query.limit))
        else:
            sql += f" ORDER BY {time_col}"
        records: list[NotificationRecord] = []
        async with self._db.execute(sql, params) as cur:
            async for row in cur:
                records.append(
                    NotificationRecord(
                        record_id=row[0],
                        equipment_name=row[1],
                        plan_id=row[2],
                        notification_type=row[3],
                        message=row[4],
                        equipment_time=_parse_time(row[5]),
                        sequence=row[6],
                        quality=row[7],
                        persisted_at=_parse_time(row[8]) if row[8] else None,
                        received_at=_parse_time(row[9]) if row[9] else None,
                        equipment_id=row[10] or "",
                        source_profile=row[11] or "",
                        session_id_hash=row[12],
                        replayed_at=_parse_time(row[13]) if row[13] else None,
                        attributes=json.loads(row[14]) if row[14] else {},
                    )
                )
        if query.limit is not None:
            records.reverse()  # DESC fetch -> ascending (oldest-first) result
        return records

    def counts(self) -> dict[str, int]:
        """Return cached record counts per class."""
        return dict(self._counts)
