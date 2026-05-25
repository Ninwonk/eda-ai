"""Bootstrap smoke tests for simulator_demo.py.

Verifies that simulator_demo boots without errors, the gRPC server starts,
and the scenario tick task is properly wired into the gRPC event loop.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from simulator.scenario.engine import ScenarioEngine
from simulator.services.eda_simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer
from tools.demo_config import (
    DEFAULT_SCENARIO_ID,
    load_demo_config,
    resolve_demo_seed,
    resolve_simulator_profile,
)

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "local_dev.yaml"


def _make_simulator_from_config(cfg: dict) -> tuple[Phase1Simulator, dict]:
    """Return a (simulator, simulator_cfg) pair built from a demo config."""
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}

    scenario_library = Path(str(simulator_cfg.get("scenario_library", "simulator/scenarios")))
    engine = ScenarioEngine()
    if scenario_library.exists():
        engine.load_scenarios_from_directory(scenario_library)

    security_profile = resolve_simulator_profile(cfg)
    return Phase1Simulator(scenario_engine=engine, security_profile=security_profile), simulator_cfg


def test_simulator_demo_boots_without_error() -> None:
    """Simulator + gRPC server starts without RuntimeError: no running event loop."""
    cfg = load_demo_config(_CONFIG_PATH)
    simulator, simulator_cfg = _make_simulator_from_config(cfg)

    # This mirrors simulator_demo.py: grpc server constructed BEFORE start_scenario
    grpc_server = Phase1GrpcServer(simulator, host="127.0.0.1", port=0)

    scenario_id = str(simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID))
    scenario_seed = resolve_demo_seed(cfg, "simulator", "scenario_seed")

    # Must not raise RuntimeError: no running event loop
    simulator.start_scenario(scenario_id, seed=scenario_seed)

    # Tick task wired through the gRPC loop — must not raise
    grpc_server.run_coroutine(simulator._ensure_scenario_tick_task())

    grpc_server.start()
    try:
        assert grpc_server.endpoint, "gRPC server endpoint should be non-empty"
        assert grpc_server.port > 0, "gRPC server should be listening on a real port"
        # Scenario should be active
        status = simulator.get_scenario_status()
        assert status.get("active") is True or status.get("status") in ("running", "active"), (
            f"Expected scenario to be active after start_scenario(), got: {status}"
        )
    finally:
        grpc_server.stop()


def test_simulator_demo_scenario_tick_task_runs_in_grpc_loop() -> None:
    """Scenario tick task is created in the gRPC server's event loop."""
    cfg = load_demo_config(_CONFIG_PATH)
    simulator, simulator_cfg = _make_simulator_from_config(cfg)

    grpc_server = Phase1GrpcServer(simulator, host="127.0.0.1", port=0)

    scenario_id = str(simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID))
    scenario_seed = resolve_demo_seed(cfg, "simulator", "scenario_seed")
    simulator.start_scenario(scenario_id, seed=scenario_seed)

    # Before _ensure_scenario_tick_task: tick task should be None (we're in a sync context)
    assert simulator._scenario_tick_task is None, (
        "Tick task should not exist before _ensure_scenario_tick_task() is called from the gRPC loop"
    )

    # Route tick task creation through the gRPC loop
    grpc_server.run_coroutine(simulator._ensure_scenario_tick_task())

    # After: tick task should exist and be running
    assert simulator._scenario_tick_task is not None, (
        "Tick task should exist after _ensure_scenario_tick_task() is called via run_coroutine"
    )
    assert not simulator._scenario_tick_task.done(), "Tick task should still be running"

    grpc_server.start()
    try:
        pass
    finally:
        grpc_server.stop()
