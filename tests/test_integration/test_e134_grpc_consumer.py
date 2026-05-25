from __future__ import annotations

import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.models.records import DataQuery
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


@pytest.mark.asyncio
async def test_e134_grpc_dcp_and_consumer_push_loop() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        assert sdk.e134_consumer_endpoint is not None

        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=2)
        data = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=("BondForce",))
        )

        assert plan.plan_name == "Phase1DefaultCollection"
        assert status.data_records >= 4
        assert data
        assert {record.attributes.get("transport") for record in data} == {"e134-grpc"}
        assert plan.plan_id in await sdk.list_defined_plans()
        assert plan.plan_id in await sdk.list_active_plans()
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()
