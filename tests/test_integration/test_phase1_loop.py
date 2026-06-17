from __future__ import annotations

import asyncio

import pytest
import grpc

from eda_sdk.config.defaults import (
    DEFAULT_EQUIPMENT_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_PLAN_NAME,
    DEFAULT_PRINCIPAL_ID,
)
from eda_sdk.models.records import DataQuery, EventQuery, ExceptionQuery
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter
from mcp_server.stdio_server import MinimalMcpStdioServer
from simulator import Phase1Simulator
from simulator.security.auth import PrincipalRecord
from simulator.services.grpc_runtime import Phase1GrpcServer


async def _wait_for_query(query, *, timeout_seconds: float = 2.0):
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    result = []
    while asyncio.get_running_loop().time() < deadline:
        result = await query()
        if result:
            return result
        await asyncio.sleep(0.05)
    return result


@pytest.mark.asyncio
async def test_sdk_bootstrap_receives_records_and_mcp_queries_history() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    restarted_sdk: EdaService | None = None
    try:
        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=2)

        assert status.connected is True
        assert status.receiving is True
        assert status.data_records >= 4
        assert plan.plan_name == DEFAULT_PLAN_NAME
        parameter_name = plan.parameters[0]

        data = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=(parameter_name,))
        )
        events = await _wait_for_query(
            lambda: sdk.query_events(EventQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))
        )
        exceptions = await _wait_for_query(
            lambda: sdk.query_exceptions(ExceptionQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))
        )

        assert data
        assert events
        assert exceptions

        mcp = EdaMcpAdapter(sdk)
        mcp_status = await mcp.eda_get_consumer_status(DEFAULT_EQUIPMENT_NAME)
        mcp_data = await mcp.eda_query_collected_data(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            parameter_names=[parameter_name],
        )
        mcp_events = await mcp.eda_query_events(equipment_name=DEFAULT_EQUIPMENT_NAME)
        mcp_exceptions = await mcp.eda_query_exceptions(equipment_name=DEFAULT_EQUIPMENT_NAME)

        assert mcp_status["status"]["data_records"] >= 4
        assert mcp_data["records"]
        assert mcp_data["summary"][parameter_name]["count"] >= 1
        assert mcp_events["records"]
        assert mcp_exceptions["records"]
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_simulator_rejects_invalid_principal() -> None:
    simulator = Phase1Simulator()
    try:
        with pytest.raises(PermissionError):
            await simulator.establish_session(DEFAULT_PRINCIPAL_ID, "wrong-password")

        session = await simulator.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
        assert session.session_id
    finally:
        await simulator.shutdown()


@pytest.mark.asyncio
async def test_phase1_dcp_lifecycle_and_metadata_surface() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        metadata = await sdk.get_equipment_metadata()

        assert metadata["revision"]  # revision string is non-empty
        assert {parameter["name"] for parameter in metadata["parameters"]} >= {"BondForce", "HeadTemperature"}
        assert set(metadata["simple_events"]) >= {"CycleCompleted"}
        assert set(metadata["exceptions"]) >= {"HeadTemperatureHigh"}

        plan_id = await sdk.define_plan("LifecyclePlan", ("BondForce",), 0.05)
        assert plan_id in await sdk.list_defined_plans()

        await sdk.activate_plan(plan_id)
        assert plan_id in await sdk.list_active_plans()
        await sdk.wait_for_records(min_records=1, timeout_seconds=2)

        await sdk.deactivate_plan(plan_id)
        assert plan_id not in await sdk.list_active_plans()

        await sdk.delete_plan(plan_id)
        assert plan_id not in await sdk.list_defined_plans()
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_query_filters_and_restart_memory_limit() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        await sdk.wait_for_records(min_records=4, timeout_seconds=2)
        parameter_name = plan.parameters[0]

        collected = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=(parameter_name,))
        )
        unknown_parameter = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=("Unknown",))
        )

        assert collected
        assert unknown_parameter == []

        restarted_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
        assert (await restarted_sdk.get_consumer_status()).data_records == 0
    finally:
        sdk.close()
        if restarted_sdk is not None:
            restarted_sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_acl_denies_missing_dcp_privilege() -> None:
    simulator = Phase1Simulator(
        principals=[
            PrincipalRecord(
                principal_id="metadata-only",
                password="secret",
                privileges=frozenset({"session.establish", "metadata.read"}),
            )
        ]
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect(principal_id="metadata-only", password="secret")
        metadata = await sdk.get_equipment_metadata()
        assert metadata["parameters"]

        with pytest.raises(grpc.RpcError):
            await sdk.define_plan("DeniedPlan", ("BondForce",), 0.05)
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_mcp_stdio_protocol_lists_and_calls_tools() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        await sdk.wait_for_records(min_records=4, timeout_seconds=2)
        parameter_name = plan.parameters[0]
        server = MinimalMcpStdioServer(EdaMcpAdapter(sdk))

        initialize = await server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        tools = await server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        call = await server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "eda_query_collected_data",
                    "arguments": {
                        "equipment_name": DEFAULT_EQUIPMENT_NAME,
                        "parameter_names": [parameter_name],
                    },
                },
            }
        )

        assert initialize is not None
        assert initialize["result"]["capabilities"]["tools"] == {}
        assert tools is not None
        assert {tool["name"] for tool in tools["result"]["tools"]} >= {
            "eda_query_collected_data",
            "eda_query_events",
            "eda_query_exceptions",
        }
        assert call is not None
        assert call["result"]["isError"] is False
        assert parameter_name in call["result"]["content"][0]["text"]
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()
