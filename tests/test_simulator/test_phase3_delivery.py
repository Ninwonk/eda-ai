"""Phase 3 Delivery Reliability tests.

Verifies:
- record_id assigned on publish
- delivery buffer fills when consumer is absent
- buffered records replayed (with quality="replayed") on reconnect
- overflow drops oldest records when buffer exceeds max_buffer_size
- delivery metrics reflect active/buffering consumer counts
"""

from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from simulator.config.defaults import DEFAULT_PASSWORD, DEFAULT_PRINCIPAL_ID
from simulator.persistence.ports import GeneratedRecord, InMemorySimulatorPersistence
from simulator.services.eda_simulator import Phase1Simulator


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

async def _setup_simulator(max_buffer_size: int | None = None) -> tuple[Phase1Simulator, str, str]:
    """Create simulator, establish session, define+activate a plan.

    Returns (simulator, session_id, plan_id).
    """
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    if max_buffer_size is not None:
        sim._max_buffer_size = max_buffer_size

    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
    plan = await sim.define_plan(session.session_id, "TestPlan", sampling_interval_seconds=0.2)
    await sim.activate_plan(session.session_id, plan.plan_id)
    return sim, session.session_id, plan.plan_id


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_id_assigned_on_publish():
    """Every record delivered to a consumer must have a 'record_id' attribute."""
    received: list[GeneratedRecord] = []

    async def capture(record: GeneratedRecord) -> None:
        received.append(record)

    sim, session_id, plan_id = await _setup_simulator()
    try:
        await sim.register_consumer("c1", capture)
        await asyncio.sleep(1.5)
    finally:
        await sim.shutdown()

    assert len(received) > 0, "Expected at least one record to be delivered"
    for record in received:
        assert "record_id" in record.attributes, f"record_id missing from attributes: {record.attributes}"


@pytest.mark.asyncio
async def test_delivery_buffer_fills_when_consumer_absent():
    """Buffer should accumulate records for a consumer that has disconnected."""
    received: list[GeneratedRecord] = []

    async def capture(record: GeneratedRecord) -> None:
        received.append(record)

    sim, session_id, plan_id = await _setup_simulator()
    try:
        await sim.register_consumer("c1", capture)
        await asyncio.sleep(0.3)  # let a few records arrive
        await sim.unregister_consumer("c1")
        # Now records should buffer
        await asyncio.sleep(1.5)
    finally:
        await sim.shutdown()

    assert "c1" in sim._delivery_buffers, "Expected buffer entry for c1"
    assert len(sim._delivery_buffers["c1"]) > 0, "Expected non-empty buffer for c1"


@pytest.mark.asyncio
async def test_replay_on_reconnect():
    """Records buffered while consumer was absent must be replayed with quality='replayed'."""
    received_first: list[GeneratedRecord] = []
    received_replayed: list[GeneratedRecord] = []

    async def capture_first(record: GeneratedRecord) -> None:
        received_first.append(record)

    async def capture_second(record: GeneratedRecord) -> None:
        received_replayed.append(record)

    sim, session_id, plan_id = await _setup_simulator()
    try:
        await sim.register_consumer("c1", capture_first)
        await asyncio.sleep(0.5)  # let some records flow through
        await sim.unregister_consumer("c1")
        await asyncio.sleep(1.5)  # let records accumulate in buffer

        # Re-register with new callback
        await sim.register_consumer("c1", capture_second)
        # Replay happens synchronously inside register_consumer, so no extra sleep needed
    finally:
        await sim.shutdown()

    replayed = [r for r in received_replayed if r.attributes.get("quality") == "replayed"]
    assert len(replayed) > 0, "Expected at least one replayed record with quality='replayed'"


@pytest.mark.asyncio
async def test_overflow_drops_oldest():
    """When buffer exceeds max_buffer_size, oldest records are dropped."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    sim._max_buffer_size = 5

    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)

    # Start buffering for a consumer key without ever registering a live consumer
    sim._buffering_consumers.add("c1")
    sim._delivery_buffers["c1"] = []

    # Publish 10 records manually
    record_ids: list[str] = []
    for i in range(10):
        rid = f"test-record-id-{i}"
        record_ids.append(rid)
        record = GeneratedRecord(
            kind="data",
            equipment_name="HB-C2W-9000-A",
            plan_id="test-plan",
            name=f"Param{i}",
            value=float(i),
            equipment_time="2024-01-01T00:00:00+00:00",
            sequence=i,
            attributes={"record_id": rid},
        )
        await sim._publish(record)

    buf = sim._delivery_buffers.get("c1", [])
    assert len(buf) == 5, f"Expected buffer depth 5, got {len(buf)}"

    # The remaining records should be the 5 most recent (record_ids 5..9)
    remaining_ids = [r.attributes["record_id"] for r in buf]
    expected_ids = record_ids[5:]
    assert remaining_ids == expected_ids, f"Expected newest 5 records, got {remaining_ids}"

    await sim.shutdown()


@pytest.mark.asyncio
async def test_delivery_metrics():
    """get_delivery_metrics() should reflect the current consumer state."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())

    async def noop(record: GeneratedRecord) -> None:
        pass

    await sim.register_consumer("c1", noop)
    await sim.register_consumer("c2", noop)

    metrics_before = sim.get_delivery_metrics()
    assert metrics_before["active_consumers"] == 2
    assert metrics_before["buffering_consumers"] == 0

    await sim.unregister_consumer("c1")

    metrics_after = sim.get_delivery_metrics()
    assert metrics_after["active_consumers"] == 1
    assert metrics_after["buffering_consumers"] == 1

    await sim.shutdown()
