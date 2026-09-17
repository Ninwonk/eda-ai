"""Alert policies: matching, validation, persistence, engine, service integration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from eda_sdk.alerting import (
    AlertActionConfig,
    AlertDecision,
    AlertDecisionConfig,
    AlertDecisionQuery,
    AlertEngine,
    AlertPolicy,
    AlertTriggerSpec,
    InMemoryAlertStore,
    MetadataCatalogue,
    PolicyMatcher,
    SqliteAlertStore,
    apply_policy_changes,
    policy_from_dict,
    policy_to_dict,
    validate_policy,
)
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord
from eda_sdk.models.wire import GeneratedRecord
from eda_sdk.service import EdaService
from eda_sdk.store.persistence import InMemorySdkPersistence
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

EQ = "HB-C2W-9000-A"
T0 = datetime(2026, 9, 17, 8, 0, 0, tzinfo=UTC)


def _policy(trigger: AlertTriggerSpec, **overrides) -> AlertPolicy:
    base = dict(
        policy_id="ap-test",
        name="test",
        equipment_name=EQ,
        trigger=trigger,
        decision=AlertDecisionConfig(),
        action=AlertActionConfig(channels=("log",)),
    )
    base.update(overrides)
    return AlertPolicy(**base)


def _event(name: str, at: datetime = T0, **attrs) -> EventRecord:
    return EventRecord(
        equipment_name=EQ, plan_id="p", event_name=name, description="d",
        equipment_time=at, sequence=1, attributes=attrs, record_id=f"ev-{name}", received_at=at,
    )


def _exception(name: str, severity: str = "warning", state: str = "set") -> ExceptionRecord:
    return ExceptionRecord(
        equipment_name=EQ, plan_id="p", exception_name=name, severity=severity, state=state,
        equipment_time=T0, sequence=1, attributes={}, record_id=f"ex-{name}", received_at=T0,
    )


def _data(param: str, value: float, at: datetime) -> DataRecord:
    return DataRecord(
        equipment_name=EQ, plan_id="p", parameter_name=param, value=value,
        equipment_time=at, sequence=1, attributes={}, record_id=f"d-{at.timestamp()}", received_at=at,
    )


# --------------------------------------------------------------------------
# Matcher
# --------------------------------------------------------------------------


def test_event_trigger_matches_name_and_attributes() -> None:
    m = PolicyMatcher()
    p = _policy(AlertTriggerSpec(kind="event", event_name="BondForceDeviationDetected", attribute_filters={"lane": "2"}))
    assert m.match(p, _event("BondForceDeviationDetected", lane="2")) is not None
    assert m.match(p, _event("BondForceDeviationDetected", lane="1")) is None
    assert m.match(p, _event("CycleCompleted", lane="2")) is None
    assert m.match(p, _exception("BondForceDeviationDetected")) is None  # wrong record class


def test_exception_trigger_respects_severity_and_state() -> None:
    m = PolicyMatcher()
    p = _policy(AlertTriggerSpec(kind="exception", severity_min="error"))
    assert m.match(p, _exception("X", "critical")) is not None
    assert m.match(p, _exception("X", "warning")) is None
    assert m.match(p, _exception("X", "critical", state="cleared")) is None
    any_state = _policy(AlertTriggerSpec(kind="exception", exception_name="X", state="any"))
    assert m.match(any_state, _exception("X", "info", state="cleared")) is not None


def test_disabled_policy_or_other_equipment_never_matches() -> None:
    m = PolicyMatcher()
    p = _policy(AlertTriggerSpec(kind="event", event_name="CycleCompleted"), enabled=False)
    assert m.match(p, _event("CycleCompleted")) is None
    other = _policy(AlertTriggerSpec(kind="event", event_name="CycleCompleted"), equipment_name="OTHER")
    assert m.match(other, _event("CycleCompleted")) is None


def test_data_threshold_operators() -> None:
    m = PolicyMatcher()
    gt = _policy(AlertTriggerSpec(kind="data_threshold", parameter_name="HeadTemperature", operator=">", threshold=85))
    assert m.match(gt, _data("HeadTemperature", 86.0, T0)) is not None
    assert m.match(gt, _data("HeadTemperature", 85.0, T0)) is None
    assert m.match(gt, _data("BondForce", 90.0, T0)) is None
    outside = _policy(AlertTriggerSpec(kind="data_threshold", parameter_name="BondForce", operator="outside", threshold=10, threshold_high=20))
    assert m.match(outside, _data("BondForce", 25.0, T0)) is not None
    assert m.match(outside, _data("BondForce", 15.0, T0)) is None


def test_data_threshold_sustain_fires_once_per_excursion() -> None:
    m = PolicyMatcher()
    p = _policy(AlertTriggerSpec(kind="data_threshold", parameter_name="HeadTemperature", operator=">", threshold=85, sustain_seconds=30))
    hits = []
    for offset, value in [(0, 90), (10, 90), (20, 90), (31, 90), (32, 90), (40, 80), (50, 90), (82, 90)]:
        t = m.match(p, _data("HeadTemperature", value, T0 + timedelta(seconds=offset)))
        if t is not None:
            hits.append((offset, t.summary))
    # Fires at 31s (held >= 30s), counter resets, a dip at 40s resets again, fires at 82s.
    assert [h[0] for h in hits] == [31, 82]
    assert "sustained" in hits[0][1]


# --------------------------------------------------------------------------
# Validator + dict round trip
# --------------------------------------------------------------------------


def test_validator_errors_and_warnings() -> None:
    cat = MetadataCatalogue(events=frozenset({"CycleCompleted"}), parameters=frozenset({"BondForce"}))
    bad = _policy(
        AlertTriggerSpec(kind="data_threshold", parameter_name="BondForce", operator="outside", threshold=5),
        action=AlertActionConfig(channels=("email",), recipients=("not-an-email",)),
    )
    result = validate_policy(bad, cat)
    assert not result.ok
    assert any("threshold_high" in e for e in result.errors)
    assert any("invalid email" in e for e in result.errors)

    unknown_event = _policy(AlertTriggerSpec(kind="event", event_name="ParticleCountHigh"))
    result = validate_policy(unknown_event, cat)
    assert result.ok
    assert any("not declared" in w for w in result.warnings)


def test_policy_dict_round_trip_and_partial_update() -> None:
    p = policy_from_dict(
        {
            "name": "bond force",
            "equipment_name": EQ,
            "trigger": {"kind": "exception", "exception_name": "BondForceHigh"},
            "decision": {"mode": "llm_decide", "llm_instructions": "check BondForce trend"},
            "action": {"channels": ["email"], "recipients": ["a@b.co"], "cooldown_seconds": 600},
            "natural_language_source": "notify me on BondForceHigh",
        }
    )
    assert p.policy_id.startswith("ap-")
    assert policy_from_dict(policy_to_dict(p)) == p
    updated = apply_policy_changes(p, {"action": {"cooldown_seconds": 60}, "policy_id": "ignored"})
    assert updated.policy_id == p.policy_id
    assert updated.action.cooldown_seconds == 60
    assert updated.action.recipients == ("a@b.co",)  # untouched fields survive the merge


# --------------------------------------------------------------------------
# Stores
# --------------------------------------------------------------------------


@pytest.mark.parametrize("store_factory", [InMemoryAlertStore, lambda: SqliteAlertStore(":memory:")])
async def test_store_policy_trigger_decision_lifecycle(store_factory) -> None:
    store = store_factory()
    await store.initialize()
    try:
        p = _policy(AlertTriggerSpec(kind="event", event_name="CycleCompleted"), created_at=T0)
        await store.upsert_policy(p)
        assert (await store.get_policy("ap-test")) == p
        assert len(await store.list_policies(EQ, enabled_only=True)) == 1
        await store.upsert_policy(AlertPolicy(**{**p.__dict__, "enabled": False}))
        assert await store.list_policies(enabled_only=True) == []

        m = PolicyMatcher()
        first = await store.append_trigger(m.match(p, _event("CycleCompleted")))
        second = await store.append_trigger(m.match(p, _event("CycleCompleted")))
        assert second.sequence == first.sequence + 1
        assert await store.latest_trigger_sequence() == second.sequence
        polled = await store.poll_triggers(after_sequence=first.sequence, limit=10)
        assert [t.trigger_id for t in polled] == [second.trigger_id]
        assert await store.ack_triggers([second.trigger_id]) == 1
        assert (await store.poll_triggers(first.sequence, 10))[0].state == "acked"

        decision = AlertDecision(
            decision_id="ad-1", trigger_id=first.trigger_id, policy_id="ap-test", equipment_name=EQ,
            decided_at=T0, decided_by="rule", notify=True, severity="warning", summary="s",
            channels=("log",), evidence=({"tool_name": "x", "observation": "y"},), delivery_status="dry_run",
        )
        await store.append_decision(decision)
        found = await store.query_decisions(AlertDecisionQuery(policy_id="ap-test", notify_only=True))
        assert found == [decision]
        assert await store.query_decisions(AlertDecisionQuery(start=T0 + timedelta(seconds=1))) == []
        assert await store.delete_policy("ap-test") is True
        assert await store.delete_policy("ap-test") is False
    finally:
        await store.close()


# --------------------------------------------------------------------------
# Engine through the consumer observer hook
# --------------------------------------------------------------------------


async def test_engine_receives_records_through_consumer_observer() -> None:
    store = InMemoryAlertStore()
    engine = AlertEngine(store)
    await store.upsert_policy(_policy(AlertTriggerSpec(kind="exception", exception_name="BondForceHigh")))
    await engine.reload()

    consumer = EdaConsumer(InMemorySdkPersistence())
    consumer.add_observer(engine.on_record)
    await consumer.start(EQ)
    await consumer.receive(
        GeneratedRecord("exception", EQ, "p", "BondForceHigh", None, T0.isoformat(), 1, {"severity": "error", "state": "set"})
    )
    await consumer.receive(GeneratedRecord("event", EQ, "p", "CycleCompleted", None, T0.isoformat(), 2, {}))

    triggers = await store.poll_triggers(0, 10)
    assert len(triggers) == 1
    assert triggers[0].record_class == "exception"
    assert triggers[0].snapshot["exception_name"] == "BondForceHigh"
    assert engine.stats["records_seen"] == 2 and engine.stats["triggers_emitted"] == 1


async def test_observer_failure_does_not_break_ingestion() -> None:
    consumer = EdaConsumer(InMemorySdkPersistence())

    async def boom(record) -> None:
        raise RuntimeError("observer bug")

    consumer.add_observer(boom)
    await consumer.start(EQ)
    await consumer.receive(GeneratedRecord("event", EQ, "p", "CycleCompleted", None, T0.isoformat(), 1, {}))
    assert consumer.status_for_equipment(EQ).event_records == 1


# --------------------------------------------------------------------------
# Service integration against the simulator
# --------------------------------------------------------------------------


async def test_service_policy_crud_and_replay_with_simulator() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect(EQ)
        plan_id = await sdk.define_plan(
            equipment_name=EQ, plan_name="AlertTest", parameters=("BondForce",), sampling_interval_seconds=0.05
        )
        await sdk.activate_plan(EQ, plan_id)
        await sdk.wait_for_records(min_records=8, timeout_seconds=5)

        policy = policy_from_dict(
            {
                "name": "any bond force sample",
                "equipment_name": EQ,
                "trigger": {"kind": "data_threshold", "parameter_name": "BondForce", "operator": ">", "threshold": -1e9},
            }
        )
        stored, validation = await sdk.create_alert_policy(policy, created_by="tester")
        assert stored.created_by == "tester" and stored.version == 1 and validation.ok
        assert [p.policy_id for p in await sdk.list_alert_policies(EQ)] == [stored.policy_id]

        triggers, _ = await sdk.test_alert_policy(stored)
        assert triggers, "replay over collected history should hit every BondForce sample"

        # Live path: the engine now watches the consumer, so new samples become triggers.
        deadline = datetime.now(UTC) + timedelta(seconds=5)
        live: list = []
        while datetime.now(UTC) < deadline and not live:
            live = await sdk.poll_alert_triggers(0, 10)
            if not live:
                import asyncio

                await asyncio.sleep(0.1)
        assert live and live[0].policy_id == stored.policy_id

        updated, _ = await sdk.update_alert_policy(stored.policy_id, {"action": {"cooldown_seconds": 1}})
        assert updated.version == 2 and updated.action.cooldown_seconds == 1
        disabled = await sdk.set_alert_policy_enabled(stored.policy_id, False)
        assert disabled.enabled is False and sdk.alert_engine.snapshot() == []

        with pytest.raises(ValueError):
            await sdk.create_alert_policy(
                policy_from_dict({"name": "bad", "equipment_name": EQ, "trigger": {"kind": "event"}})
            )
        with pytest.raises(KeyError):
            await sdk.update_alert_policy("ap-missing", {"name": "x"})
        assert await sdk.delete_alert_policy(stored.policy_id) is True
    finally:
        sdk.close()
        await sdk.close_alert_store()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()
