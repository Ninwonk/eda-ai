"""Simulator diagnostic demo bootstrap."""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path

# Make the repository's Python SDK available when running this script directly.
_SDK_PATH = str(Path(__file__).resolve().parent / "sdks" / "python")
if _SDK_PATH not in sys.path:
    sys.path.insert(0, _SDK_PATH)

from simulator.scenario.engine import ScenarioEngine
from simulator.services.eda_simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer
from simulator.web.server import SimulatorWebServer
from tools.demo_config import (
    DEFAULT_DEMO_CONFIG_PATH,
    DEFAULT_SCENARIO_ID,
    load_demo_config,
    resolve_demo_seed,
    resolve_simulator_profile,
)
from tools.lan_address import describe_binding
from tools.port_check import PortBinding, ensure_ports_available

_DEFAULT_SIMULATOR_SCENARIO_DIR = Path("simulator/scenarios")


def _configure_scenario_library(cfg: dict) -> ScenarioEngine:
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}

    scenario_library = Path(str(simulator_cfg.get("scenario_library", _DEFAULT_SIMULATOR_SCENARIO_DIR)))
    engine = ScenarioEngine()
    if scenario_library.exists():
        engine.load_scenarios_from_directory(scenario_library)
    return engine


def _run_smoke(config_path: str) -> None:
    from tools.smoke_dependency_check import MissingSmokeDependenciesError, require_smoke_dependencies

    try:
        require_smoke_dependencies(context="simulator_demo.py")
    except MissingSmokeDependenciesError as exc:
        print(exc)
        raise SystemExit(1)

    cfg = load_demo_config(config_path)
    smoke_cfg = cfg.get("smoke", {})
    if not isinstance(smoke_cfg, dict):
        smoke_cfg = {}

    from tools.alpha_smoke import run_smoke

    report = asyncio.run(
        run_smoke(
            config_path=config_path,
            min_data_records=int(smoke_cfg.get("min_data_records", 10)),
            min_event_records=int(smoke_cfg.get("min_events", 1)),
            min_exception_records=int(smoke_cfg.get("min_exceptions", 1)),
            timeout_seconds=float(smoke_cfg.get("timeout_seconds", 8.0)),
            sampling_interval_seconds=float(smoke_cfg.get("sampling_interval_seconds", 0.05)),
        )
    )
    import json

    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if report["status"] == "pass" else 1)


@dataclass
class RunningSimulator:
    """A started simulator: its gRPC endpoint plus the diagnostics web UI."""

    simulator: Phase1Simulator
    grpc_server: Phase1GrpcServer
    web_server: SimulatorWebServer


def start_simulator(config_path: str) -> RunningSimulator:
    """Start the simulator described by ``config_path`` and return immediately.

    Everything runs on background threads, so the caller decides what keeps the
    process alive: a key press here, the MCP server in ``demo_server.py``.
    """
    cfg = load_demo_config(config_path)
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}

    host = str(simulator_cfg.get("host", "127.0.0.1"))
    # The diagnostics UI and the gRPC endpoint are bound separately so a shared
    # demo can publish the read-only web page to the office network while the
    # unauthenticated gRPC port stays on loopback, where the SDK reaches it from
    # this same machine. ``web_host`` defaults to ``host`` when unset.
    web_host = str(simulator_cfg.get("web_host") or host)
    grpc_port = int(simulator_cfg.get("grpc_port", 50051))
    web_port = int(simulator_cfg.get("web_port", 51080))

    ensure_ports_available(
        (
            PortBinding("simulator gRPC", host, grpc_port),
            PortBinding("simulator web", web_host, web_port),
        ),
        context="simulator demo",
        config_path=config_path,
    )

    security_profile = resolve_simulator_profile(cfg)
    validation = security_profile.validate()
    if not validation.valid:
        raise SystemExit(f"Invalid simulator security profile: {'; '.join(validation.errors)}")

    engine = _configure_scenario_library(cfg)
    scenario_loop = bool(simulator_cfg.get("scenario_loop", False))
    simulator = Phase1Simulator(
        scenario_engine=engine,
        security_profile=security_profile,
        default_scenario_loop=scenario_loop,
    )

    # Build the gRPC server first so its event loop is available before we
    # try to schedule the scenario tick task.
    grpc_server = Phase1GrpcServer(simulator, host=host, port=grpc_port)

    if simulator_cfg.get("auto_start_scenario", True):
        scenario_id = str(simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID))
        scenario_seed = resolve_demo_seed(cfg, "simulator", "scenario_seed")
        simulator.start_scenario(scenario_id, seed=scenario_seed)
        # Route tick-task creation through the gRPC server's event loop so
        # asyncio.create_task() is called from within a running loop.
        grpc_server.run_coroutine(simulator._ensure_scenario_tick_task())
        print(
            f"[simulator_demo] Started scenario={scenario_id} seed={scenario_seed} "
            f"loop={'on (every scenario replays indefinitely)' if scenario_loop else 'off'}"
        )

    grpc_server.start()
    web_server = SimulatorWebServer(simulator, host=web_host, port=web_port)
    web_server.start()

    print(
        "Simulator demo is running. "
        f"web={describe_binding(web_host, web_port)}, grpc={host}:{grpc_server.port}"
    )
    return RunningSimulator(simulator, grpc_server, web_server)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run simulator diagnostics demo.")
    parser.add_argument("--config", default=str(DEFAULT_DEMO_CONFIG_PATH), help="Demo config file path.")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run smoke bootstrap check and exit (no interactive UI).",
    )
    args = parser.parse_args()

    if args.smoke:
        _run_smoke(args.config)
        return

    start_simulator(args.config)
    input("Press Enter to stop.")


if __name__ == "__main__":
    main()
