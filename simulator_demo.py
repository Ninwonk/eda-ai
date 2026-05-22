from pathlib import Path

from simulator.scenario.engine import ScenarioEngine
from simulator.services.grpc_runtime import Phase1GrpcServer
from simulator.services.eda_simulator import Phase1Simulator
from simulator.web.server import SimulatorWebServer

_SCENARIOS_DIR = Path(__file__).parent / "simulator" / "scenarios"

# Phase 4: create a shared scenario engine and pre-load all bundled scenarios
engine = ScenarioEngine()
if _SCENARIOS_DIR.is_dir():
    engine.load_scenarios_from_directory(_SCENARIOS_DIR)

sim = Phase1Simulator(scenario_engine=engine)
Phase1GrpcServer(sim, port=50051).start()
SimulatorWebServer(sim, port=51080).start()
input("Simulator server is running. Open http://127.0.0.1:51080\nPress Enter to stop.")
