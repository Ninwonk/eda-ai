"""Phase 3 durable persistence tests for SqliteSdkPersistence."""
from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime

import pytest
import pytest_asyncio

from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.models.records import (
    ConsumerStatus,
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
)
from eda_sdk.store.sqlite_persistence import SqliteSdkPersistence


def _make_data_record(
    record_id: str = "rec-001",
    equipment_name: str = "EQ1",
    quality: str = "good",
    sequence: int = 1,
    plan_id: str = "P1",
    parameter_name: str = "Temp",
    value: float = 100.0,
) -> DataRecord:
    return DataRecord(
        record_id=record_id,
        equipment_name=equipment_name,
        plan_id=plan_id,
        parameter_name=parameter_name,
        value=value,
        equipment_time=datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC),
        sequence=sequence,
        attributes={"source": "test"},
        quality=quality,
    )


def _make_event_record(
    record_id: str = "evt-001",
    equipment_name: str = "EQ1",
) -> EventRecord:
    return EventRecord(
        record_id=record_id,
        equipment_name=equipment_name,
        plan_id=None,
        event_name="StateChange",
        description="Changed to IDLE",
        equipment_time=datetime(2025, 1, 1, 0, 0, 1, tzinfo=UTC),
        sequence=1,
        attributes={},
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def db() -> SqliteSdkPersistence:  # type: ignore[misc]
    store = SqliteSdkPersistence(db_path=":memory:")
    await store.initialize()
    yield store  # type: ignore[misc]
    await store.close()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_initialize_creates_tables(db: SqliteSdkPersistence) -> None:
    """Fixture setup must complete without error (tables created)."""
    counts = db.counts()
    assert "data_records" in counts
    assert "event_records" in counts
    assert "exception_records" in counts
    assert "notification_records" in counts


@pytest.mark.asyncio
async def test_append_and_query_data_record(db: SqliteSdkPersistence) -> None:
    record = _make_data_record(record_id="rec-001")
    await db.append_data(record)

    results = await db.query_data(DataQuery())
    assert len(results) == 1
    assert results[0].record_id == "rec-001"


@pytest.mark.asyncio
async def test_deduplication_by_record_id(db: SqliteSdkPersistence) -> None:
    record = _make_data_record(record_id="rec-dup")
    await db.append_data(record)
    await db.append_data(record)  # second insert should be ignored

    results = await db.query_data(DataQuery())
    assert len(results) == 1


@pytest.mark.asyncio
async def test_quality_field_preserved(db: SqliteSdkPersistence) -> None:
    record = _make_data_record(record_id="rec-q", quality="replayed")
    await db.append_data(record)

    results = await db.query_data(DataQuery())
    assert len(results) == 1
    assert results[0].quality == "replayed"


@pytest.mark.asyncio
async def test_counts_after_insert(db: SqliteSdkPersistence) -> None:
    await db.append_data(_make_data_record(record_id="d1"))
    await db.append_data(_make_data_record(record_id="d2", sequence=2))
    await db.append_event(_make_event_record(record_id="e1"))

    counts = db.counts()
    assert counts["data_records"] == 2
    assert counts["event_records"] == 1
    assert counts["exception_records"] == 0
    assert counts["notification_records"] == 0


@pytest.mark.asyncio
async def test_consumer_status_shows_sqlite_mode() -> None:
    store = SqliteSdkPersistence(db_path=":memory:")
    await store.initialize()
    consumer = EdaConsumer(store=store)  # type: ignore[arg-type]
    status = consumer.status()
    assert status.persistence_mode == "sqlite"
    assert status.in_memory_only is False
    await store.close()


@pytest.mark.asyncio
async def test_record_id_carried_from_attributes() -> None:
    from simulator.persistence.ports import GeneratedRecord

    from eda_sdk.transforms.generated_record import to_sdk_record

    gen = GeneratedRecord(
        kind="data",
        equipment_name="EQ1",
        plan_id="P1",
        name="Temp",
        value="42.0",
        equipment_time=datetime(2025, 1, 1, tzinfo=UTC).isoformat(),
        sequence=1,
        attributes={"record_id": "test-id-123", "plan_name": "P1"},
    )
    result = to_sdk_record(gen)
    assert result.record_id == "test-id-123"


@pytest.mark.asyncio
async def test_query_filter_by_equipment(db: SqliteSdkPersistence) -> None:
    await db.append_data(_make_data_record(record_id="eq1-r1", equipment_name="EQ1"))
    await db.append_data(_make_data_record(record_id="eq2-r1", equipment_name="EQ2", sequence=2))

    results = await db.query_data(DataQuery(equipment_name="EQ1"))
    assert len(results) == 1
    assert results[0].equipment_name == "EQ1"


@pytest.mark.asyncio
async def test_persistence_survives_reinit() -> None:
    db_path = tempfile.mktemp(suffix=".db")
    try:
        # Write a record and close
        store1 = SqliteSdkPersistence(db_path=db_path)
        await store1.initialize()
        await store1.append_data(_make_data_record(record_id="survive-001"))
        await store1.close()

        # Reopen and query
        store2 = SqliteSdkPersistence(db_path=db_path)
        await store2.initialize()
        results = await store2.query_data(DataQuery())
        await store2.close()

        assert len(results) == 1
        assert results[0].record_id == "survive-001"
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)
