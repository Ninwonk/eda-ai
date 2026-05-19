from __future__ import annotations

import pytest
import pytest_asyncio

from simulator.persistence.ports import AuditRecord, GeneratedRecord, PlanSnapshot, SessionSnapshot
from simulator.persistence.sqlite_persistence import SqliteSimulatorPersistence


@pytest.fixture
async def db() -> SqliteSimulatorPersistence:
    persistence = SqliteSimulatorPersistence(db_path=":memory:")
    await persistence.initialize()
    yield persistence
    await persistence.close()


@pytest.mark.asyncio
async def test_initialize_creates_tables(db: SqliteSimulatorPersistence) -> None:
    # Should not raise - tables already created by fixture
    sessions = await db.query_sessions()
    assert sessions == []


@pytest.mark.asyncio
async def test_save_and_query_session(db: SqliteSimulatorPersistence) -> None:
    snapshot = SessionSnapshot(
        session_id="sess-001",
        principal_id="ADMIN",
        equipment_name="HB-C2W-9000-A",
        status="active",
        created_at="2026-01-01T00:00:00Z",
    )
    await db.save_session_snapshot(snapshot)
    sessions = await db.query_sessions()
    assert len(sessions) == 1
    assert sessions[0].session_id == "sess-001"
    assert sessions[0].principal_id == "ADMIN"


@pytest.mark.asyncio
async def test_session_status_filter(db: SqliteSimulatorPersistence) -> None:
    for i, status in enumerate(("active", "frozen", "active")):
        await db.save_session_snapshot(
            SessionSnapshot(
                session_id=f"sess-{status}-{i}",
                principal_id="ADMIN",
                equipment_name="EQ",
                status=status,
                created_at="",
            )
        )
    active = await db.query_sessions(status="active")
    assert len(active) == 2
    frozen = await db.query_sessions(status="frozen")
    assert len(frozen) == 1


@pytest.mark.asyncio
async def test_mark_session_frozen(db: SqliteSimulatorPersistence) -> None:
    await db.save_session_snapshot(
        SessionSnapshot(session_id="s1", principal_id="ADMIN", equipment_name="EQ")
    )
    await db.mark_session_frozen("s1")
    sessions = await db.query_sessions(status="frozen")
    assert len(sessions) == 1
    assert sessions[0].session_id == "s1"


@pytest.mark.asyncio
async def test_save_and_query_plan(db: SqliteSimulatorPersistence) -> None:
    snapshot = PlanSnapshot(
        plan_id="plan-001",
        plan_name="DefaultPlan",
        equipment_name="HB-C2W-9000-A",
        active=True,
        parameters="BondForce,HeadTemperature",
        sampling_interval=1.0,
        owner_session_id="sess-001",
    )
    await db.save_plan_snapshot(snapshot)
    plans = await db.query_plans()
    assert len(plans) == 1
    assert plans[0].plan_id == "plan-001"
    assert plans[0].active is True


@pytest.mark.asyncio
async def test_plan_active_filter(db: SqliteSimulatorPersistence) -> None:
    for i, active in enumerate([True, False, True]):
        await db.save_plan_snapshot(
            PlanSnapshot(plan_id=f"plan-{i}", plan_name=f"P{i}", equipment_name="EQ", active=active)
        )
    active_plans = await db.query_plans(active=True)
    assert len(active_plans) == 2
    inactive_plans = await db.query_plans(active=False)
    assert len(inactive_plans) == 1


@pytest.mark.asyncio
async def test_save_and_query_generated_record(db: SqliteSimulatorPersistence) -> None:
    record = GeneratedRecord(
        kind="data",
        equipment_name="HB-C2W-9000-A",
        plan_id="plan-001",
        name="BondForce",
        value=120.5,
        equipment_time="2026-01-01T00:00:01Z",
        sequence=1,
        attributes={"plan_name": "DefaultPlan"},
    )
    await db.save_generated_record(record)
    records = await db.query_generated_records()
    assert len(records) == 1
    assert records[0].name == "BondForce"
    assert records[0].value == 120.5


@pytest.mark.asyncio
async def test_save_and_query_audit_record(db: SqliteSimulatorPersistence) -> None:
    await db.save_audit_record(
        category="auth",
        action="authenticate_success",
        principal_id="ADMIN",
        details={"equipment_name": "HB-C2W-9000-A"},
    )
    audit = await db.query_audit_records()
    assert len(audit) == 1
    assert audit[0].category == "auth"
    assert audit[0].action == "authenticate_success"
    assert audit[0].principal_id == "ADMIN"


@pytest.mark.asyncio
async def test_audit_category_filter(db: SqliteSimulatorPersistence) -> None:
    await db.save_audit_record("auth", "login", "ADMIN", {})
    await db.save_audit_record("dcp", "define", "ADMIN", {})
    await db.save_audit_record("session", "establish", "ADMIN", {})

    auth_records = await db.query_audit_records(category="auth")
    assert len(auth_records) == 1

    dcp_records = await db.query_audit_records(category="dcp")
    assert len(dcp_records) == 1


@pytest.mark.asyncio
async def test_restore_sessions(db: SqliteSimulatorPersistence) -> None:
    await db.save_session_snapshot(
        SessionSnapshot(session_id="s1", principal_id="A", equipment_name="EQ", status="active")
    )
    await db.save_session_snapshot(
        SessionSnapshot(session_id="s2", principal_id="B", equipment_name="EQ", status="frozen")
    )
    restored = await db.restore_sessions()
    assert len(restored) == 2
    statuses = {snap.session_id: status for snap, status in restored}
    assert statuses["s1"] == "active"
    assert statuses["s2"] == "frozen"


@pytest.mark.asyncio
async def test_restore_plans(db: SqliteSimulatorPersistence) -> None:
    await db.save_plan_snapshot(
        PlanSnapshot(plan_id="p1", plan_name="P1", equipment_name="EQ", active=True)
    )
    await db.save_plan_snapshot(
        PlanSnapshot(plan_id="p2", plan_name="P2", equipment_name="EQ", active=False)
    )
    restored = await db.restore_plans()
    assert len(restored) == 2
    active_flags = {snap.plan_id: was_active for snap, was_active in restored}
    assert active_flags["p1"] is True
    assert active_flags["p2"] is False


@pytest.mark.asyncio
async def test_upsert_plan_snapshot(db: SqliteSimulatorPersistence) -> None:
    snap = PlanSnapshot(plan_id="p1", plan_name="P1", equipment_name="EQ", active=False)
    await db.save_plan_snapshot(snap)
    await db.save_plan_snapshot(PlanSnapshot(plan_id="p1", plan_name="P1", equipment_name="EQ", active=True))
    plans = await db.query_plans()
    assert len(plans) == 1
    assert plans[0].active is True
