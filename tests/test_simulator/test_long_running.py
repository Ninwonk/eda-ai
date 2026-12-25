"""Leaving the simulator running for hours.

Two things used to make a long run look broken: the scenario stopped producing
data once its duration elapsed, and a suspended browser tab printed a full
traceback every time the server reaped its dead WebSocket.
"""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import MagicMock

from simulator.scenario.engine import ScenarioEngine
from simulator.web.server import _quiet_client_disconnects

SCENARIO_DIR = "simulator/scenarios"
SCENARIO_ID = "scenario-001"


def _engine() -> ScenarioEngine:
    engine = ScenarioEngine()
    engine.load_scenarios_from_directory(SCENARIO_DIR)
    return engine


def _run_past_duration(engine: ScenarioEngine, passes: float = 1.5, step: float = 10.0) -> None:
    runtime = engine.get_active_scenario()
    assert runtime is not None
    total = runtime.definition.duration_seconds * passes
    for _ in range(int(total / step)):
        engine.advance_tick(step)


# --------------------------------------------------------------------------
# Scenario looping
# --------------------------------------------------------------------------


def test_scenario_stops_at_its_duration_by_default() -> None:
    """The existing contract: a scenario ends when its timeline ends."""
    engine = _engine()
    engine.start_scenario(SCENARIO_ID, seed=42)
    _run_past_duration(engine)

    assert engine.get_scenario_status()["active"] is False


def test_looping_scenario_keeps_running_past_its_duration() -> None:
    engine = _engine()
    engine.start_scenario(SCENARIO_ID, seed=42, loop=True)
    _run_past_duration(engine, passes=3.5)

    status = engine.get_scenario_status()
    assert status["active"] is True
    assert status["loops_completed"] == 3
    assert status["loop"] is True


def test_loop_rewinds_the_timeline_but_not_the_signals() -> None:
    """Patterns are functions of ``tick``, which must not snap back.

    If the loop reset ``tick`` too, every sinusoid would jump to its starting
    value at each seam and the charts would show a sawtooth that the equipment
    never produced.
    """
    engine = _engine()
    runtime = engine.start_scenario(SCENARIO_ID, seed=42, loop=True)
    duration = int(runtime.definition.duration_seconds)

    before = []
    for _ in range(duration - 2):
        engine.advance_tick(1.0)
    before.append(runtime.get_parameter_value("BondForce"))
    engine.advance_tick(1.0)
    before.append(runtime.get_parameter_value("BondForce"))

    engine.advance_tick(1.0)  # crosses the boundary
    assert runtime.loops_completed == 1
    assert runtime.elapsed_seconds == 0.0  # timeline clock rewound
    assert runtime.tick == duration  # signal clock did not

    after = runtime.get_parameter_value("BondForce")
    # A 20-tick sinusoid of amplitude 2.4 moves well under 1.0 per tick, so a
    # continuous seam stays small while a reset to nominal would be a jump.
    assert abs(after - before[-1]) < 1.0


def test_loop_flag_can_come_from_the_scenario_file() -> None:
    engine = _engine()
    definition = engine.list_definitions()[0]
    assert definition.loop is False  # shipped scenarios keep the old behaviour

    engine.start_scenario(SCENARIO_ID, seed=42, loop=True)
    assert engine.get_scenario_status()["loop"] is True
    # The override must not leak back into the registered definition.
    assert engine.list_definitions()[0].loop is False


# --------------------------------------------------------------------------
# WebSocket disconnect noise
# --------------------------------------------------------------------------


def _closed_error() -> BaseException:
    from websockets.exceptions import ConnectionClosedError
    from websockets.frames import Close

    return ConnectionClosedError(None, Close(1011, "keepalive ping timeout"), None)


def test_suspended_browser_tab_does_not_print_a_traceback(caplog) -> None:
    """The overnight symptom: a tab stops answering pings and gets reaped."""
    loop = MagicMock(spec=asyncio.AbstractEventLoop)

    with caplog.at_level(logging.DEBUG, logger="simulator.web.server"):
        _quiet_client_disconnects(loop, {"exception": _closed_error()})

    loop.default_exception_handler.assert_not_called()
    assert any(r.levelno == logging.DEBUG for r in caplog.records)


def test_a_dropped_connection_is_also_quiet() -> None:
    loop = MagicMock(spec=asyncio.AbstractEventLoop)
    _quiet_client_disconnects(loop, {"exception": ConnectionResetError("peer reset")})
    loop.default_exception_handler.assert_not_called()


def test_real_faults_still_reach_asyncio() -> None:
    """The filter must stay narrow — a silenced server is worse than a noisy one."""
    loop = MagicMock(spec=asyncio.AbstractEventLoop)
    context = {"exception": ValueError("snapshot serialisation blew up")}

    _quiet_client_disconnects(loop, context)

    loop.default_exception_handler.assert_called_once_with(context)


def test_context_without_an_exception_reaches_asyncio() -> None:
    loop = MagicMock(spec=asyncio.AbstractEventLoop)
    context = {"message": "Task was destroyed but it is pending!"}

    _quiet_client_disconnects(loop, context)

    loop.default_exception_handler.assert_called_once_with(context)


# --------------------------------------------------------------------------
# The loop default must survive switching scenarios
# --------------------------------------------------------------------------


def _simulator(default_scenario_loop: bool):
    from simulator.services.eda_simulator import Phase1Simulator

    return Phase1Simulator(
        scenario_engine=_engine(), default_scenario_loop=default_scenario_loop
    )


def test_configured_loop_applies_to_every_scenario_not_just_the_first() -> None:
    """The regression: only the boot-time auto-start scenario looped.

    Picking any other scenario in the UI reverted to run-once, so the demo went
    quiet again a few minutes later.
    """
    for scenario_id in ("scenario-001", "scenario-002", "scenario-003"):
        sim = _simulator(default_scenario_loop=True)
        sim.start_scenario(scenario_id, seed=42)
        assert sim.get_scenario_status()["loop"] is True, scenario_id


def test_switching_scenarios_keeps_looping() -> None:
    sim = _simulator(default_scenario_loop=True)
    sim.start_scenario("scenario-001", seed=42)
    sim.start_scenario("scenario-002", seed=42)

    status = sim.get_scenario_status()
    assert status["scenario_id"] == "scenario-002"
    assert status["loop"] is True


def test_without_the_config_flag_scenarios_still_run_once() -> None:
    sim = _simulator(default_scenario_loop=False)
    sim.start_scenario("scenario-001", seed=42)
    assert sim.get_scenario_status()["loop"] is False


def test_an_explicit_argument_can_still_force_looping_off() -> None:
    sim = _simulator(default_scenario_loop=True)
    sim.start_scenario("scenario-001", seed=42, loop=False)
    assert sim.get_scenario_status()["loop"] is False


def test_web_ui_scenario_switch_inherits_the_configured_default() -> None:
    """Covers the exact path that regressed: POST /api/scenario/start."""
    from datetime import UTC, datetime

    from fastapi.testclient import TestClient

    from simulator.web.server import _build_app
    from simulator.web.snapshot import RuntimeSnapshotService

    sim = _simulator(default_scenario_loop=True)
    snapshot = RuntimeSnapshotService(sim, run_id="run-loop", started_at=datetime.now(UTC))
    client = TestClient(_build_app(snapshot))

    body = client.post("/api/scenario/start", json={"scenario_id": "scenario-002"}).json()
    assert body["status"] == "ok"
    assert sim.get_scenario_status()["loop"] is True


def test_web_ui_can_override_the_default_per_start() -> None:
    from datetime import UTC, datetime

    from fastapi.testclient import TestClient

    from simulator.web.server import _build_app
    from simulator.web.snapshot import RuntimeSnapshotService

    sim = _simulator(default_scenario_loop=True)
    snapshot = RuntimeSnapshotService(sim, run_id="run-loop", started_at=datetime.now(UTC))
    client = TestClient(_build_app(snapshot))

    client.post("/api/scenario/start", json={"scenario_id": "scenario-002", "loop": False})
    assert sim.get_scenario_status()["loop"] is False
