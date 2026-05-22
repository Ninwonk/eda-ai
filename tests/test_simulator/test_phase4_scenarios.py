"""Phase 4 Scenario Richness tests for the Simulator module.

Verifies:
- Scenario YAML files load and validate without errors
- NormalOperation produces deterministic parameter values with a fixed seed
- AlignmentDrift triggers and clears AlignmentDrift exception
- ParticleEvent triggers and clears ParticleCountHigh alarm
- BondForceAnomaly triggers and clears BondForceHigh alarm
- E164 state-transition event ID format is validated correctly
- GetCurrentSetExceptions reflects scenario exception runtime state
- Manufacturing context fields appear in data records
- Scenarios can be started, stopped, and queried via Phase1Simulator
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from simulator.config.defaults import DEFAULT_PASSWORD, DEFAULT_PRINCIPAL_ID
from simulator.persistence.ports import GeneratedRecord, InMemorySimulatorPersistence
from simulator.scenario.engine import ScenarioDefinition, ScenarioEngine, ScenarioRuntime
from simulator.scenario.exceptions_runtime import ExceptionRuntime
from simulator.scenario.manufacturing_context import ManufacturingContext
from simulator.scenario.patterns import (
    DriftPattern,
    RandomWalkPattern,
    SinusoidalPattern,
    StaticPattern,
    StepPattern,
    ThresholdPattern,
)
from simulator.scenario.state_machines import (
    StateMachineInstance,
    StateMachineRegistry,
    format_event_id,
    validate_event_id_format,
)
from simulator.services.eda_simulator import Phase1Simulator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SCENARIOS_DIR = Path(__file__).parent.parent.parent / "simulator" / "scenarios"


def _scenario_path(filename: str) -> Path:
    return SCENARIOS_DIR / filename


# ---------------------------------------------------------------------------
# Scenario Loading and Validation
# ---------------------------------------------------------------------------


def test_scenario_files_exist():
    """All required scenario YAML files must be present."""
    required = [
        "normal_operation.yaml",
        "alignment_drift.yaml",
        "particle_event.yaml",
        "bond_force_anomaly.yaml",
        "multiple_alarms.yaml",
        "high_dcp_load.yaml",
    ]
    for filename in required:
        path = _scenario_path(filename)
        assert path.exists(), f"Missing scenario file: {path}"


def test_scenario_load_normal_operation():
    """NormalOperation scenario loads without validation errors."""
    defn = ScenarioDefinition.load(_scenario_path("normal_operation.yaml"))
    errors = defn.validate()
    assert errors == [], f"Validation errors: {errors}"
    assert defn.scenario_id == "scenario-001"
    assert defn.name == "NormalOperation"
    assert "baseline" in defn.tags
    assert defn.profile == "simulator_extended"


def test_scenario_load_alignment_drift():
    """AlignmentDrift scenario loads and has expected exception config."""
    defn = ScenarioDefinition.load(_scenario_path("alignment_drift.yaml"))
    errors = defn.validate()
    assert errors == []
    assert "AlignmentDrift" in defn.exception_configs
    exc_cfg = defn.exception_configs["AlignmentDrift"]
    assert exc_cfg["severity"] == "warning"


def test_scenario_load_particle_event():
    """ParticleEvent scenario loads with alarm severity."""
    defn = ScenarioDefinition.load(_scenario_path("particle_event.yaml"))
    errors = defn.validate()
    assert errors == []
    assert "ParticleCountHigh" in defn.exception_configs
    assert defn.exception_configs["ParticleCountHigh"]["severity"] == "alarm"


def test_scenario_load_bond_force_anomaly():
    """BondForceAnomaly scenario loads with alarm severity."""
    defn = ScenarioDefinition.load(_scenario_path("bond_force_anomaly.yaml"))
    errors = defn.validate()
    assert errors == []
    assert "BondForceHigh" in defn.exception_configs
    assert defn.exception_configs["BondForceHigh"]["severity"] == "alarm"


def test_scenario_load_multiple_alarms():
    """MultipleAlarms scenario loads with four exception configs."""
    defn = ScenarioDefinition.load(_scenario_path("multiple_alarms.yaml"))
    errors = defn.validate()
    assert errors == []
    assert len(defn.exception_configs) >= 4


def test_scenario_load_high_dcp_load():
    """HighDcpLoad scenario loads with performance tags."""
    defn = ScenarioDefinition.load(_scenario_path("high_dcp_load.yaml"))
    errors = defn.validate()
    assert errors == []
    assert "performance" in defn.tags


def test_engine_loads_all_scenarios_from_directory():
    """ScenarioEngine.load_scenarios_from_directory loads all scenario files."""
    engine = ScenarioEngine()
    loaded = engine.load_scenarios_from_directory(SCENARIOS_DIR)
    assert len(loaded) >= 6, f"Expected at least 6 scenarios, got {len(loaded)}"


# ---------------------------------------------------------------------------
# NormalOperation Determinism
# ---------------------------------------------------------------------------


def test_normal_operation_deterministic():
    """NormalOperation with the same seed produces identical parameter sequences."""
    defn = ScenarioDefinition.load(_scenario_path("normal_operation.yaml"))

    engine1 = ScenarioEngine()
    engine1._definitions[defn.scenario_id] = defn
    runtime1 = engine1.start_scenario(defn.scenario_id, seed=42)

    engine2 = ScenarioEngine()
    engine2._definitions[defn.scenario_id] = defn
    runtime2 = engine2.start_scenario(defn.scenario_id, seed=42)

    values1 = [runtime1.get_parameter_value("BondForce", t) for t in range(1, 21)]
    values2 = [runtime2.get_parameter_value("BondForce", t) for t in range(1, 21)]

    assert values1 == values2, "Same seed must produce identical parameter values"
    assert all(v is not None for v in values1), "All values must be non-None"


def test_random_walk_different_seeds_differ():
    """RandomWalkPattern with different seeds produces different sequences."""
    p1 = RandomWalkPattern(nominal=1.0, step_size=0.1, seed=42)
    p2 = RandomWalkPattern(nominal=1.0, step_size=0.1, seed=999)
    vals1 = [p1.value(t) for t in range(1, 21)]
    vals2 = [p2.value(t) for t in range(1, 21)]
    assert vals1 != vals2, "Different seeds should produce different value sequences"


# ---------------------------------------------------------------------------
# Parameter Patterns
# ---------------------------------------------------------------------------


def test_static_pattern():
    p = StaticPattern(value=42.0)
    assert p.value(0) == 42.0
    assert p.value(100) == 42.0


def test_sinusoidal_pattern_nominal_at_zero():
    p = SinusoidalPattern(nominal=100.0, amplitude=10.0, period_ticks=20)
    # sin(0) = 0, so value at tick=0 should be nominal
    assert p.value(0) == pytest.approx(100.0, abs=1e-9)


def test_sinusoidal_pattern_oscillates():
    p = SinusoidalPattern(nominal=100.0, amplitude=10.0, period_ticks=20)
    values = [p.value(t) for t in range(20)]
    assert min(values) < 100.0
    assert max(values) > 100.0


def test_random_walk_deterministic():
    p1 = RandomWalkPattern(nominal=1.0, step_size=0.1, seed=42)
    p2 = RandomWalkPattern(nominal=1.0, step_size=0.1, seed=42)
    vals1 = [p1.value(t) for t in range(10)]
    vals2 = [p2.value(t) for t in range(10)]
    assert vals1 == vals2


def test_drift_pattern_increases():
    p = DriftPattern(nominal=10.0, drift_rate_per_tick=1.0)
    assert p.value(0) == pytest.approx(10.0)
    assert p.value(5) == pytest.approx(15.0)
    assert p.value(10) == pytest.approx(20.0)


def test_step_pattern_before_and_after():
    p = StepPattern(nominal=3.0, step_at_tick=10, step_value=50.0)
    assert p.value(9) == pytest.approx(3.0)
    assert p.value(10) == pytest.approx(50.0)
    assert p.value(20) == pytest.approx(50.0)


def test_step_pattern_recovery():
    p = StepPattern(nominal=3.0, step_at_tick=10, step_value=50.0, recovery_at_tick=20, recovery_value=3.0)
    assert p.value(10) == pytest.approx(50.0)
    assert p.value(20) == pytest.approx(3.0)


def test_threshold_pattern_exceeded():
    inner = DriftPattern(nominal=0.0, drift_rate_per_tick=1.0)
    p = ThresholdPattern(inner=inner, threshold=5.0, exception_name="TestException")
    assert not p.is_exceeded
    p.value(4)  # value = 4.0 < 5.0
    assert not p.is_exceeded
    p.value(5)  # value = 5.0 >= 5.0
    assert p.is_exceeded


# ---------------------------------------------------------------------------
# State Machines
# ---------------------------------------------------------------------------


def test_e164_event_id_format():
    """State-transition event IDs must follow E164 canonical format."""
    event_id = format_event_id("ControlState", 1, "STANDBY", "PROCESSING")
    assert event_id == "ControlState:1:STANDBY-PROCESSING"


def test_validate_event_id_format_valid():
    assert validate_event_id_format("ControlState:1:STANDBY-PROCESSING") is True
    assert validate_event_id_format("ProcessJobState:3:QUEUED-SETUP") is True


def test_validate_event_id_format_invalid():
    assert validate_event_id_format("ControlState:STANDBY-PROCESSING") is False  # missing transition num
    assert validate_event_id_format("ControlState:1") is False  # missing state pair
    assert validate_event_id_format(":1:STANDBY-PROCESSING") is False  # empty sm name


def test_state_machine_instance_transition():
    sm = StateMachineInstance(name="ControlState", current_state="STANDBY")
    event_id = sm.transition(1, "PROCESSING")
    assert event_id == "ControlState:1:STANDBY-PROCESSING"
    assert sm.current_state == "PROCESSING"
    assert sm.previous_state == "STANDBY"
    assert sm.transition_seq == 1


def test_state_machine_registry():
    reg = StateMachineRegistry()
    event_id = reg.transition("ControlState", 1, "PROCESSING", initial_state="STANDBY")
    assert event_id == "ControlState:1:STANDBY-PROCESSING"
    sm = reg.get("ControlState")
    assert sm is not None
    assert sm.current_state == "PROCESSING"


# ---------------------------------------------------------------------------
# Exception Runtime
# ---------------------------------------------------------------------------


def test_exception_runtime_set_and_get():
    exc = ExceptionRuntime()
    exc.set_exception("AlignmentDrift", severity="warning")
    current = exc.get_current_set()
    assert len(current) == 1
    assert current[0]["exception_name"] == "AlignmentDrift"
    assert current[0]["severity"] == "warning"
    assert current[0]["state"] == "set"


def test_exception_runtime_clear():
    exc = ExceptionRuntime()
    exc.set_exception("AlignmentDrift", severity="warning")
    exc.clear_exception("AlignmentDrift")
    current = exc.get_current_set()
    assert current == [], "No exceptions should be in current set after clearing"


def test_exception_runtime_multiple():
    exc = ExceptionRuntime()
    exc.set_exception("ExcA", "warning")
    exc.set_exception("ExcB", "alarm")
    current = exc.get_current_set()
    names = {e["exception_name"] for e in current}
    assert names == {"ExcA", "ExcB"}
    exc.clear_exception("ExcA")
    current = exc.get_current_set()
    assert len(current) == 1
    assert current[0]["exception_name"] == "ExcB"


def test_exception_runtime_reset():
    exc = ExceptionRuntime()
    exc.set_exception("ExcA", "warning")
    exc.reset()
    assert exc.get_current_set() == []


# ---------------------------------------------------------------------------
# Manufacturing Context
# ---------------------------------------------------------------------------


def test_manufacturing_context_from_dict():
    ctx = ManufacturingContext.from_dict({
        "lot_id": "LOT-001",
        "carrier_id": "CARRIER-001",
        "recipe_id": "RECIPE-STD",
        "unknown_field": "ignored",
    })
    assert ctx.lot_id == "LOT-001"
    assert ctx.carrier_id == "CARRIER-001"
    assert ctx.recipe_id == "RECIPE-STD"


def test_manufacturing_context_as_attributes():
    ctx = ManufacturingContext(lot_id="LOT-001", recipe_id="RECIPE-STD")
    attrs = ctx.as_attributes()
    assert attrs["mfg_lot_id"] == "LOT-001"
    assert attrs["mfg_recipe_id"] == "RECIPE-STD"
    assert "mfg_context_profile" in attrs
    assert "mfg_carrier_id" not in attrs  # None fields omitted


def test_manufacturing_context_empty():
    ctx = ManufacturingContext()
    attrs = ctx.as_attributes()
    assert attrs == {}  # All None -> empty


# ---------------------------------------------------------------------------
# GetCurrentSetExceptions Reflects Scenario State
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_current_exceptions_reflects_scenario():
    """get_current_set_exceptions uses ExceptionRuntime when scenario is active."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)

    engine = ScenarioEngine()
    # Build a minimal inline scenario definition
    defn = ScenarioDefinition(
        scenario_id="test-exc-001",
        name="TestExceptions",
        duration_seconds=60,
        seed=0,
        initial_state={"equipment_state": "PROCESSING"},
        parameter_configs={},
        exception_configs={},
        timeline=[],
        tags=[],
        profile="simulator_extended",
    )
    engine._definitions[defn.scenario_id] = defn
    sim._scenario_engine = engine
    runtime = engine.start_scenario("test-exc-001")

    # No exceptions set yet
    result = await sim.get_current_set_exceptions(session.session_id)
    assert result == []

    # Set an exception directly in the runtime
    runtime.exceptions.set_exception("TestAlarm", "alarm")
    result = await sim.get_current_set_exceptions(session.session_id)
    assert len(result) == 1
    assert result[0]["exception_name"] == "TestAlarm"
    assert result[0]["severity"] == "alarm"
    assert result[0]["state"] == "set"

    # Clear it
    runtime.exceptions.clear_exception("TestAlarm")
    result = await sim.get_current_set_exceptions(session.session_id)
    assert result == []

    await sim.shutdown()


@pytest.mark.asyncio
async def test_get_current_exceptions_fallback_when_no_scenario():
    """When no scenario is active, fall back to legacy hardcoded exception."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
    result = await sim.get_current_set_exceptions(session.session_id)
    assert len(result) == 1
    assert result[0]["exception_name"] == "HeadTemperatureHigh"
    await sim.shutdown()


# ---------------------------------------------------------------------------
# Manufacturing Context in Data Records
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mfg_context_in_data_records():
    """Data records include manufacturing context fields when a scenario is active."""
    received: list[GeneratedRecord] = []

    async def capture(record: GeneratedRecord) -> None:
        received.append(record)

    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
    plan = await sim.define_plan(session.session_id, "TestPlan", sampling_interval_seconds=0.1)
    await sim.activate_plan(session.session_id, plan.plan_id)
    await sim.register_consumer("c1", capture)

    # Load and start the NormalOperation scenario
    defn = ScenarioDefinition.load(_scenario_path("normal_operation.yaml"))
    sim._scenario_engine._definitions[defn.scenario_id] = defn
    sim._scenario_engine.start_scenario(defn.scenario_id)

    try:
        await asyncio.sleep(0.5)
    finally:
        await sim.shutdown()

    data_records = [r for r in received if r.kind == "data"]
    assert len(data_records) > 0, "Expected at least one data record"

    # At least some records should have mfg context
    context_records = [r for r in data_records if "mfg_lot_id" in r.attributes]
    assert len(context_records) > 0, (
        f"Expected mfg_lot_id in some data record attributes; "
        f"got attributes: {data_records[0].attributes}"
    )


# ---------------------------------------------------------------------------
# Scenario Timeline Events Published
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scenario_state_transition_event_published():
    """State-transition events from a scenario timeline are published as event records."""
    received: list[GeneratedRecord] = []

    async def capture(record: GeneratedRecord) -> None:
        received.append(record)

    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
    plan = await sim.define_plan(session.session_id, "TestPlan", sampling_interval_seconds=0.05)
    await sim.activate_plan(session.session_id, plan.plan_id)
    await sim.register_consumer("c1", capture)

    # Use NormalOperation which has a state transition at at_second=0
    # With 0.05s interval, at_second=0 fires on the first tick (elapsed >= 0)
    defn = ScenarioDefinition.load(_scenario_path("normal_operation.yaml"))
    sim._scenario_engine._definitions[defn.scenario_id] = defn
    sim._scenario_engine.start_scenario(defn.scenario_id)

    try:
        await asyncio.sleep(0.5)
    finally:
        await sim.shutdown()

    event_records = [r for r in received if r.kind == "event"]
    assert len(event_records) > 0, "Expected at least one event record from scenario"

    # Check that at least one event has E164 format (state-transition)
    e164_events = [r for r in event_records if validate_event_id_format(r.name)]
    assert len(e164_events) > 0, (
        f"Expected at least one E164 state-transition event; "
        f"event names: {[r.name for r in event_records]}"
    )


# ---------------------------------------------------------------------------
# Phase1Simulator scenario control API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_simulator_start_stop_scenario():
    """Phase1Simulator.start_scenario and stop_scenario work correctly."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())

    # Load scenario into the engine
    defn = ScenarioDefinition.load(_scenario_path("normal_operation.yaml"))
    sim._scenario_engine._definitions[defn.scenario_id] = defn

    status = sim.start_scenario(defn.scenario_id)
    assert status["active"] is True
    assert status["scenario_id"] == defn.scenario_id

    sim.stop_scenario()
    status_after = sim.get_scenario_status()
    assert status_after["active"] is False

    await sim.shutdown()


@pytest.mark.asyncio
async def test_simulator_load_scenario_from_file():
    """Phase1Simulator.load_scenario loads and registers a definition."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    result = sim.load_scenario(_scenario_path("normal_operation.yaml"))
    assert result["scenario_id"] == "scenario-001"
    assert result["name"] == "NormalOperation"
    await sim.shutdown()


@pytest.mark.asyncio
async def test_simulator_load_scenarios_from_directory():
    """Phase1Simulator.load_scenarios_from_directory loads all YAML files."""
    sim = Phase1Simulator(persistence=InMemorySimulatorPersistence())
    results = sim.load_scenarios_from_directory(SCENARIOS_DIR)
    assert len(results) >= 6
    names = {r["name"] for r in results}
    assert "NormalOperation" in names
    assert "AlignmentDrift" in names
    await sim.shutdown()


# ---------------------------------------------------------------------------
# AlignmentDrift exception scenario integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_alignment_drift_exception_set_and_clear():
    """AlignmentDrift scenario timeline sets and clears AlignmentDrift exception."""
    defn = ScenarioDefinition.load(_scenario_path("alignment_drift.yaml"))
    engine = ScenarioEngine()
    engine._definitions[defn.scenario_id] = defn
    runtime = engine.start_scenario(defn.scenario_id)

    # Advance to at_second=120 (set_exception action) using 1s ticks
    for _ in range(125):
        runtime.advance(1.0)

    current = runtime.exceptions.get_current_set()
    names = {e["exception_name"] for e in current}
    assert "AlignmentDrift" in names, f"Expected AlignmentDrift to be set; current: {current}"

    # Advance to at_second=200 (clear_exception action)
    for _ in range(80):
        runtime.advance(1.0)

    current_after = runtime.exceptions.get_current_set()
    names_after = {e["exception_name"] for e in current_after}
    assert "AlignmentDrift" not in names_after, f"Expected AlignmentDrift to be cleared; current: {current_after}"


# ---------------------------------------------------------------------------
# BondForceAnomaly exception scenario integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bond_force_anomaly_exception_set_and_clear():
    """BondForceAnomaly scenario timeline sets and clears BondForceHigh exception."""
    defn = ScenarioDefinition.load(_scenario_path("bond_force_anomaly.yaml"))
    engine = ScenarioEngine()
    engine._definitions[defn.scenario_id] = defn
    runtime = engine.start_scenario(defn.scenario_id)

    # Advance to at_second=80 (set_exception)
    for _ in range(85):
        runtime.advance(1.0)

    current = runtime.exceptions.get_current_set()
    names = {e["exception_name"] for e in current}
    assert "BondForceHigh" in names, f"Expected BondForceHigh to be set; current: {current}"

    # Advance to at_second=180 (clear_exception)
    for _ in range(100):
        runtime.advance(1.0)

    current_after = runtime.exceptions.get_current_set()
    names_after = {e["exception_name"] for e in current_after}
    assert "BondForceHigh" not in names_after, f"Expected BondForceHigh to be cleared; current: {current_after}"


# ---------------------------------------------------------------------------
# ParticleEvent alarm scenario integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_particle_event_alarm_set_and_clear():
    """ParticleEvent scenario timeline sets and clears ParticleCountHigh alarm."""
    defn = ScenarioDefinition.load(_scenario_path("particle_event.yaml"))
    engine = ScenarioEngine()
    engine._definitions[defn.scenario_id] = defn
    runtime = engine.start_scenario(defn.scenario_id)

    # Advance to at_second=60 (set_exception)
    for _ in range(65):
        runtime.advance(1.0)

    current = runtime.exceptions.get_current_set()
    names = {e["exception_name"] for e in current}
    assert "ParticleCountHigh" in names, f"Expected ParticleCountHigh to be set; current: {current}"

    # Advance to at_second=150 (clear_exception)
    for _ in range(90):
        runtime.advance(1.0)

    current_after = runtime.exceptions.get_current_set()
    names_after = {e["exception_name"] for e in current_after}
    assert "ParticleCountHigh" not in names_after, f"Expected ParticleCountHigh to be cleared; current: {current_after}"
