from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from eda_sdk.governance.governed_service import ApprovalRequired, GovernancePolicy, GovernedEdaService
from eda_sdk.models.metadata import metadata_to_dict
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import OPERATOR_CONFIG, McpServerConfig
from simulator.services.grpc_runtime import Phase1GrpcServer
from simulator.services.eda_simulator import Phase1Simulator


# ---------------------------------------------------------------------------
# Shared stack fixture
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def phase2_stack():
    """Start a complete Phase 2 stack (simulator + gRPC + SDK + governance + MCP)."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()

    sdk = EdaService(
        e132_endpoint=grpc_server.endpoint,
        e134_endpoint=grpc_server.endpoint,
    )
    await sdk.connect()

    governed = GovernedEdaService(sdk)
    adapter = EdaMcpAdapter(governed, config=OPERATOR_CONFIG)

    yield {
        "simulator": simulator,
        "grpc_server": grpc_server,
        "sdk": sdk,
        "governed": governed,
        "adapter": adapter,
    }

    sdk.close()
    grpc_server.run_coroutine(simulator.shutdown())
    grpc_server.stop()


# ---------------------------------------------------------------------------
# Metadata structure parity: Simulator → SDK → MCP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_metadata_structure_parity(phase2_stack) -> None:
    """SDK get_equipment_structure and MCP tool output preserve equipment hierarchy."""
    sdk = phase2_stack["sdk"]
    adapter = phase2_stack["adapter"]

    sdk_structure = await sdk.get_equipment_structure()
    assert sdk_structure.node_id  # should have a node ID
    assert sdk_structure.name

    mcp_result = await adapter.eda_get_equipment_structure()
    assert "data" in mcp_result
    mcp_data = mcp_result["data"]

    # Both SDK and MCP should agree on the equipment name
    assert sdk_structure.node_id == mcp_data.get("node_id") or sdk_structure.name == mcp_data.get("name")


@pytest.mark.asyncio
async def test_metadata_catalog_parity(phase2_stack) -> None:
    """Parameters and units are consistent between SDK and MCP."""
    sdk = phase2_stack["sdk"]
    adapter = phase2_stack["adapter"]

    sdk_params = await sdk.get_parameters_metadata()
    mcp_params = await adapter.eda_get_parameters()

    sdk_names = {p.parameter_id for p in sdk_params}
    mcp_names = {p["parameter_id"] for p in mcp_params["data"]}
    assert sdk_names == mcp_names

    sdk_units = await sdk.get_units()
    mcp_units = await adapter.eda_get_units()
    sdk_unit_ids = {u.unit_id for u in sdk_units}
    mcp_unit_ids = {u["unit_id"] for u in mcp_units["data"]}
    assert sdk_unit_ids == mcp_unit_ids


# ---------------------------------------------------------------------------
# DCP tools: plan definition through governance
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dcp_write_allowed_through_governance(phase2_stack) -> None:
    """Operator can define/activate/deactivate/delete a plan via adapter."""
    adapter = phase2_stack["adapter"]

    define_result = await adapter.eda_define_collection_plan(
        "Phase2TestPlan", ["BondForce", "HeadTemperature"], 1.0
    )
    assert define_result.get("success") is True
    plan_id = define_result["plan_id"]
    assert plan_id

    activate_result = await adapter.eda_activate_plan(plan_id)
    assert activate_result.get("success") is True

    deactivate_result = await adapter.eda_deactivate_plan(plan_id)
    assert deactivate_result.get("success") is True

    delete_result = await adapter.eda_delete_plan(plan_id)
    assert delete_result.get("success") is True


@pytest.mark.asyncio
async def test_dcp_write_approval_required(phase2_stack) -> None:
    """When governance requires approval, define_plan returns approval_required."""
    sdk = phase2_stack["sdk"]
    policy = GovernancePolicy(require_approval_for_dcp_write=True)
    governed = GovernedEdaService(sdk, policy=policy)
    adapter = EdaMcpAdapter(governed, config=OPERATOR_CONFIG)

    result = await adapter.eda_define_collection_plan("AnotherPlan", ["BondForce"], 1.0)
    assert result.get("approval_required") is True
    # Simulator state unchanged (no plan was created)
    existing_plans = await sdk.list_defined_plans()
    plan_names = {p for p in existing_plans}  # plan IDs only
    assert len(existing_plans) == 0


# ---------------------------------------------------------------------------
# Query filter consistency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_filter_consistency(phase2_stack) -> None:
    """MCP filtered queries match SDK direct query results for same equipment."""
    sdk = phase2_stack["sdk"]
    adapter = phase2_stack["adapter"]

    from eda_sdk.models.records import EventQuery

    sdk_events = await sdk.query_events(EventQuery())
    mcp_events_result = await adapter.eda_query_events()

    assert len(sdk_events) == len(mcp_events_result["records"])


# ---------------------------------------------------------------------------
# Audit correlation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_correlation_in_governance(phase2_stack) -> None:
    """MCP tool calls generate audit events in GovernedEdaService."""
    governed = phase2_stack["governed"]
    adapter = phase2_stack["adapter"]

    initial_count = len(governed.get_audit_events())

    await adapter.eda_health_check()
    await adapter.eda_get_equipment_structure()

    events_after = governed.get_audit_events()
    assert len(events_after) > initial_count


# ---------------------------------------------------------------------------
# Argument bound rejection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unbounded_query_time_range_rejected(phase2_stack) -> None:
    """Query with time range exceeding max is rejected before SDK execution."""
    sdk = phase2_stack["sdk"]
    policy = GovernancePolicy(max_time_range_hours=1.0)
    governed = GovernedEdaService(sdk, policy=policy)
    config = McpServerConfig()
    config.query_defaults.max_time_range_hours = 1.0
    adapter = EdaMcpAdapter(governed, config=config)

    with pytest.raises(McpAdapterError) as exc_info:
        await adapter.eda_query_collected_data(
            start_time="2026-01-01T00:00:00Z",
            end_time="2026-01-05T00:00:00Z",  # 96h
        )
    assert "bound_exceeded" in exc_info.value.kind


# ---------------------------------------------------------------------------
# Metadata revision
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_metadata_revision_is_authoritative(phase2_stack) -> None:
    """SDK returns authoritative metadata revision from simulator."""
    sdk = phase2_stack["sdk"]
    revision = await sdk.get_latest_metadata_revision()
    assert revision.revision
    assert revision.confidence == "authoritative"
    assert revision.source == "get_latest_revision"


# ---------------------------------------------------------------------------
# DCP read tools
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_defined_plans_consistent(phase2_stack) -> None:
    """eda_list_defined_plans matches SDK list_defined_plans."""
    sdk = phase2_stack["sdk"]
    adapter = phase2_stack["adapter"]

    sdk_plans = await sdk.list_defined_plans()
    mcp_result = await adapter.eda_list_defined_plans()

    assert set(sdk_plans) == set(mcp_result["plans"])
