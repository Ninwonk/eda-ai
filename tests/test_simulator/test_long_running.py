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
