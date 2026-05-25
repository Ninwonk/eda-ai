"""Simulator diagnostic demo bootstrap."""
from __future__ import annotations

import argparse
from pathlib import Path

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run simulator diagnostics demo.")
    parser.add_argument("--config", default=str(DEFAULT_DEMO_CONFIG_PATH), help="Demo config file path.")
    args = parser.parse_args()

    cfg = load_demo_config(args.config)
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}

    host = str(simulator_cfg.get("host", "127.0.0.1"))
    grpc_port = int(simulator_cfg.get("grpc_port", 50051))
    web_port = int(simulator_cfg.get("web_port", 51080))

    security_profile = resolve_simulator_profile(cfg)
    validation = security_profile.validate()
    if not validation.valid:
        raise SystemExit(f"Invalid simulator security profile: {'; '.join(validation.errors)}")

    engine = _configure_scenario_library(cfg)
    simulator = Phase1Simulator(scenario_engine=engine, security_profile=security_profile)

    if simulator_cfg.get("auto_start_scenario", True):
        scenario_id = str(simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID))
        scenario_seed = resolve_demo_seed(cfg, "simulator", "scenario_seed")
        simulator.start_scenario(scenario_id, seed=scenario_seed)
        print(f"[simulator_demo] Started scenario={scenario_id} seed={scenario_seed}")

    grpc_server = Phase1GrpcServer(simulator, host=host, port=grpc_port)
    grpc_server.start()
    SimulatorWebServer(simulator, host=host, port=web_port).start()

    print(f"Simulator demo is running. web=http://{host}:{web_port}, grpc={host}:{grpc_server.port}")
    input("Press Enter to stop.")


if __name__ == "__main__":
    main()
