"""Milestone B — default collection compatibility tests.

Verifies that start_default_collection / stop_default_collection are the
canonical default collection APIs while the phase1_ prefixed methods remain
available as backward-compatible aliases.
"""
from __future__ import annotations

import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME, DEFAULT_PLAN_NAME
from eda_sdk.models.records import DataQuery
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.model.equipment import EquipmentModel, EquipmentParameter
from simulator.services.grpc_runtime import Phase1GrpcServer


@pytest.mark.asyncio
async def test_start_default_collection_uses_canonical_default_plan() -> None:
    """start_default_collection() starts the canonical default plan."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=3.0)
        parameter_name = plan.parameters[0]
        data = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=(parameter_name,))
        )
        assert plan.plan_name == DEFAULT_PLAN_NAME
        assert len(plan.parameters) == 1
        assert status.data_records >= 4
        assert data
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_stop_default_collection_alias_works() -> None:
    """stop_default_collection() deactivates the plan started by start_default_collection()."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.05)
        await sdk.wait_for_records(min_records=2, timeout_seconds=3.0)

        # stop via alias — should not raise
        await sdk.stop_default_collection()

        active_plans = await sdk.list_active_plans()
        assert plan.plan_id not in active_plans, (
            f"Plan {plan.plan_id} should be deactivated after stop_default_collection()"
        )
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_start_default_collection_uses_first_server_parameter() -> None:
    """Default collection parameters come from server metadata."""
    server_parameter_name = "ServerReportedPressure"
    simulator = Phase1Simulator(
        equipment_model=EquipmentModel(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            parameters=(
                EquipmentParameter(
                    name=server_parameter_name,
                    unit="kPa",
                    nominal=88.0,
                    description="Pressure reported by server metadata",
                ),
            ),
            simple_events=(),
            exceptions=(),
        )
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=2, timeout_seconds=3.0)
        data = await sdk.query_collected_data(
            DataQuery(
                equipment_name=DEFAULT_EQUIPMENT_NAME,
                parameter_names=(server_parameter_name,),
            )
        )

        assert plan.parameters == (server_parameter_name,)
        assert status.data_records >= 2
        assert data
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


def test_alias_methods_exist_on_eda_service() -> None:
    """EdaService exposes canonical names and backward-compatible phase1 aliases."""
    assert callable(getattr(EdaService, "start_default_collection", None))
    assert callable(getattr(EdaService, "stop_default_collection", None))
    assert callable(getattr(EdaService, "start_phase1_default_collection", None))
    assert callable(getattr(EdaService, "stop_phase1_default_collection", None))


def test_alias_methods_exist_on_governed_service() -> None:
    """GovernedEdaService exposes canonical names and backward-compatible phase1 aliases."""
    from eda_sdk.governance.governed_service import GovernedEdaService

    assert callable(getattr(GovernedEdaService, "start_default_collection", None))
    assert callable(getattr(GovernedEdaService, "stop_default_collection", None))
    assert callable(getattr(GovernedEdaService, "start_phase1_default_collection", None))
    assert callable(getattr(GovernedEdaService, "stop_phase1_default_collection", None))
