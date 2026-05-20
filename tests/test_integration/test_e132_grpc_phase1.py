from __future__ import annotations

import grpc
import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


@pytest.mark.asyncio
async def test_sdk_uses_e132_grpc_for_auth_acl_and_session_registry() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        interfaces = await sdk.discover_interfaces()
        assert "E132SessionManagement" in interfaces
        assert "E132SecurityAdmin" in interfaces

        await sdk.connect()
        security = await sdk.get_e132_security_snapshot()

        assert security["transport"] == "grpc-e132"
        assert "session.establish" in security["defined_privileges"]
        assert "phase1-sdk" in security["acl"]
        assert security["active_sessions"]

        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=2)

        assert plan.equipment_name == DEFAULT_EQUIPMENT_NAME
        assert status.data_records >= 4
    finally:
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e132_grpc_rejects_bad_challenge_response() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        with pytest.raises(grpc.RpcError) as exc:
            await sdk.connect(password="bad-password")

        assert exc.value.code() == grpc.StatusCode.PERMISSION_DENIED
        assert simulator.list_active_sessions() == []
    finally:
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_sdk_close_closes_e132_session() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        assert len(simulator.list_active_sessions()) == 1

        sdk.close()

        assert simulator.list_active_sessions() == []
    finally:
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_reconnect_with_same_principal_replaces_stale_session() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    first_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    second_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await first_sdk.connect()
        first_session_id = simulator.list_active_sessions()[0].session_id

        await second_sdk.connect()

        active_sessions = simulator.list_active_sessions()
        assert len(active_sessions) == 1
        assert active_sessions[0].session_id != first_session_id
    finally:
        second_sdk.close()
        first_sdk.close()
        await simulator.shutdown()
        grpc_server.stop()
