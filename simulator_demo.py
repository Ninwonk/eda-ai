from simulator.services.phase1 import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer
from simulator.web.server import SimulatorWebServer

sim = Phase1Simulator()
Phase1GrpcServer(sim, port=50051).start()
SimulatorWebServer(sim, port=51080).start()
input('Simulator server is running. Open http://127.0.0.1:51080')