from __future__ import annotations

from concurrent import futures
from dataclasses import dataclass, replace
import asyncio
import threading

import grpc

from simulator.config.profiles import SecurityProfileConfig
from simulator.services.e132_grpc import add_e132_servicers
from simulator.services.e134_grpc import add_e134_management_servicer
from simulator.services.e125_grpc import add_e125_servicers
from simulator.services.eda_simulator import Phase1Simulator


@dataclass
class Phase1GrpcServer:
    simulator: Phase1Simulator
    host: str = "127.0.0.1"
    port: int = 0

    def __post_init__(self) -> None:
        profile = replace(self.simulator.security_profile, bind_host=self.host)
        validation = profile.validate()
        if not validation.valid:
            raise RuntimeError(f"invalid simulator security profile: {'; '.join(validation.errors)}")
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._run_loop, name="phase1-simulator-asyncio", daemon=True)
        self._loop_thread.start()
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        bind_address = f"{self.host}:{self.port}"
        if profile.insecure_grpc:
            bound_port = self._server.add_insecure_port(bind_address)
            channel_credentials = None
        else:
            server_credentials = _build_server_credentials(profile)
            bound_port = self._server.add_secure_port(bind_address, server_credentials)
            channel_credentials = _build_channel_credentials(profile)
        if bound_port == 0:
            raise RuntimeError(f"failed to bind gRPC server to {bind_address}")
        self.port = bound_port
        add_e132_servicers(
            self._server,
            self.simulator,
            self.endpoint,
            self.run_coroutine,
            secure_connection=not profile.insecure_grpc,
        )
        add_e125_servicers(self._server, self.simulator)
        add_e134_management_servicer(
            self._server,
            self.simulator,
            run_coro=self.run_coroutine,
            channel_credentials=channel_credentials,
        )

    @property
    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    def start(self) -> None:
        self._server.start()

    def stop(self, grace: float | None = 1.0) -> None:
        self._server.stop(grace).wait()
        try:
            self.run_coroutine(self.simulator.shutdown())
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop_thread.join(timeout=2)

    def run_coroutine(self, awaitable):
        return asyncio.run_coroutine_threadsafe(awaitable, self._loop).result(timeout=10)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()


def _build_server_credentials(profile: SecurityProfileConfig) -> grpc.ServerCredentials:
    with open(profile.server_certificate_path, "rb") as f:  # type: ignore[arg-type]
        certificate_chain = f.read()
    with open(profile.server_private_key_path, "rb") as f:  # type: ignore[arg-type]
        private_key = f.read()
    root_certificates: bytes | None = None
    if profile.mtls_enabled and profile.client_ca_path:
        with open(profile.client_ca_path, "rb") as f:
            root_certificates = f.read()
    return grpc.ssl_server_credentials(
        [(private_key, certificate_chain)],
        root_certificates=root_certificates,
        require_client_auth=profile.mtls_enabled,
    )


def _build_channel_credentials(profile: SecurityProfileConfig) -> grpc.ChannelCredentials | None:
    if profile.insecure_grpc or not profile.server_certificate_path:
        return None
    root_certificates: bytes | None = None
    private_key: bytes | None = None
    certificate_chain: bytes | None = None
    if profile.client_ca_path:
        with open(profile.client_ca_path, "rb") as f:
            root_certificates = f.read()
    if profile.mtls_enabled and profile.server_private_key_path and profile.server_certificate_path:
        with open(profile.server_private_key_path, "rb") as f:
            private_key = f.read()
        with open(profile.server_certificate_path, "rb") as f:
            certificate_chain = f.read()
    return grpc.ssl_channel_credentials(
        root_certificates=root_certificates,
        private_key=private_key,
        certificate_chain=certificate_chain,
    )
