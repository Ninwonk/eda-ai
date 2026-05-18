from __future__ import annotations

from concurrent import futures
from dataclasses import dataclass
import asyncio
import threading

import grpc

from simulator.services.e132_grpc import add_e132_servicers
from simulator.services.e134_grpc import add_e134_management_servicer, E134DataCollectionManagementServicer
from simulator.services.e125_grpc import add_e125_servicers
from simulator.services.phase1 import Phase1Simulator


@dataclass
class Phase1GrpcServer:
    simulator: Phase1Simulator
    host: str = "127.0.0.1"
    port: int = 0

    def __post_init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._run_loop, name="phase1-simulator-asyncio", daemon=True)
        self._loop_thread.start()
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        bind_address = f"{self.host}:{self.port}"
        bound_port = self._server.add_insecure_port(bind_address)
        if bound_port == 0:
            raise RuntimeError(f"failed to bind gRPC server to {bind_address}")
        self.port = bound_port
        add_e132_servicers(self._server, self.simulator, self.endpoint, self.run_coroutine)
        add_e125_servicers(self._server, self.simulator)
        self.e134_management: E134DataCollectionManagementServicer = add_e134_management_servicer(
            self._server,
            self.simulator,
            run_coro=self.run_coroutine,
        )

    @property
    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    def start(self) -> None:
        self._server.start()

    def stop(self, grace: float | None = 1.0) -> None:
        self._server.stop(grace).wait()
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop_thread.join(timeout=2)

    def run_coroutine(self, awaitable):
        return asyncio.run_coroutine_threadsafe(awaitable, self._loop).result(timeout=10)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()
