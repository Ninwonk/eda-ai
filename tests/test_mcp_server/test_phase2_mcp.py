from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk.governance.governed_service import ApprovalRequired, GovernancePolicy, GovernedEdaService
from eda_sdk.models.metadata import EquipmentNode, MetadataRevisionStatus, ParameterDef, UnitDef
from eda_sdk.models.records import ConsumerStatus, PlanDefinition
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import DEFAULT_CONFIG, OPERATOR_CONFIG, McpServerConfig

from datetime import UTC, datetime


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _mock_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.connect = AsyncMock()
    sdk.disconnect = AsyncMock()
    sdk.health_check = AsyncMock(return_value={"alive": True, "connected": True})
    sdk.discover_interfaces = AsyncMock(return_value=["E125", "E132", "E134"])
    sdk.list_connections = AsyncMock(return_value=[{"equipment_name": "HB", "connected": True}])
    sdk.get_equipment_structure = AsyncMock(
        return_value=EquipmentNode("HB", "HB", "desc", "equipment", None, None)
    )
    sdk.get_node_descriptions = AsyncMock(return_value=[])
    sdk.get_parameters_metadata = AsyncMock(
        return_value=[ParameterDef("BondForce", "F8", "Force", "N", None)]
    )
    sdk.get_parameters = AsyncMock(
        return_value=[ParameterDef("BondForce", "F8", "Force", "N", None)]
    )
    sdk.get_events_metadata = AsyncMock(return_value=[])
    sdk.get_events = AsyncMock(return_value=[])
    sdk.get_exceptions_metadata = AsyncMock(return_value=[])
    sdk.get_exceptions = AsyncMock(return_value=[])
    sdk.get_type_definitions = AsyncMock(return_value=[])
    sdk.get_units = AsyncMock(return_value=[UnitDef("N", "Newton")])
    sdk.get_latest_metadata_revision = AsyncMock(
        return_value=MetadataRevisionStatus("HB", "rev-1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_metadata_status = AsyncMock(
        return_value=MetadataRevisionStatus("HB", "rev-1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_full_metadata = AsyncMock()
    sdk.list_defined_plans = AsyncMock(return_value=[])
    sdk.list_active_plans = AsyncMock(return_value=[])
    sdk.get_plan_definition = AsyncMock(
        return_value=PlanDefinition("plan-1", "P1", "HB", ("BondForce",), 1.0)
    )
    sdk.get_consumer_status = AsyncMock(
        return_value=ConsumerStatus(True, True, "HB", 10, 2, 1, 3)
    )
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.query_events = AsyncMock(return_value=[])
    sdk.query_exceptions = AsyncMock(return_value=[])
    sdk.query_notifications = AsyncMock(return_value=[])
    sdk.define_plan = AsyncMock(
        return_value=PlanDefinition("plan-new", "NewPlan", "HB", ("BondForce",), 1.0)
    )
    sdk.activate_plan = AsyncMock(
        return_value=PlanDefinition("plan-1", "P1", "HB", ("BondForce",), 1.0)
    )
    sdk.deactivate_plan = AsyncMock(return_value=None)
    sdk.delete_plan = AsyncMock(return_value=None)
    sdk.start_phase1_default_collection = AsyncMock()
    sdk.stop_phase1_default_collection = AsyncMock()
    sdk.close = MagicMock()
    return sdk


# ---------------------------------------------------------------------------
# Connection tool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_eda_connect_calls_sdk() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=OPERATOR_CONFIG)
    result = await adapter.eda_connect("HB", "ADMIN", "admin")
    assert result["success"] is True
    assert result["equipment_name"] == "HB"
    assert "correlation_id" in result


@pytest.mark.asyncio
async def test_eda_health_check_returns_health() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=OPERATOR_CONFIG)
    result = await adapter.eda_health_check("HB")
    assert "health" in result
    assert "correlation_id" in result


# ---------------------------------------------------------------------------
# Metadata tool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_eda_get_equipment_structure_returns_dict() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_get_equipment_structure("HB")
    assert "data" in result
    assert result["data"]["node_id"] == "HB"
    assert "correlation_id" in result


@pytest.mark.asyncio
async def test_eda_get_parameters_returns_list() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_get_parameters("HB")
    assert "data" in result
    assert isinstance(result["data"], list)
    assert result["data"][0]["parameter_id"] == "BondForce"


@pytest.mark.asyncio
async def test_eda_get_units_returns_list() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_get_units("HB")
    assert "data" in result
    assert result["data"][0]["unit_id"] == "N"


# ---------------------------------------------------------------------------
# Query bounds tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_collected_data_with_limit() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_query_collected_data(limit=100)
    assert "records" in result
    assert "correlation_id" in result
    assert "time_basis" in result


@pytest.mark.asyncio
async def test_query_collected_data_max_limit_enforced() -> None:
    sdk = _mock_sdk()
    config = McpServerConfig()
    config.query_defaults.max_limit = 100
    adapter = EdaMcpAdapter(sdk, config=config)
    # Limit above max → returns truncated=True but does NOT raise
    result = await adapter.eda_query_collected_data(limit=9999)
    assert result.get("truncated") is True


@pytest.mark.asyncio
async def test_query_time_range_exceeded_raises() -> None:
    sdk = _mock_sdk()
    config = McpServerConfig()
    config.query_defaults.max_time_range_hours = 1.0
    adapter = EdaMcpAdapter(sdk, config=config)

    with pytest.raises(McpAdapterError) as exc_info:
        await adapter.eda_query_collected_data(
            start_time="2026-01-01T00:00:00Z",
            end_time="2026-01-04T00:00:00Z",  # 72h > 1h
        )
    assert "bound_exceeded" in exc_info.value.kind


# ---------------------------------------------------------------------------
# DCP write tool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dcp_write_tools_absent_without_operator_profile() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)  # no operator profile
    registry = adapter.tool_registry()
    assert "eda_define_collection_plan" not in registry
    assert "eda_activate_plan" not in registry


@pytest.mark.asyncio
async def test_dcp_write_tools_present_with_operator_profile() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=OPERATOR_CONFIG)
    registry = adapter.tool_registry()
    assert "eda_define_collection_plan" in registry
    assert "eda_activate_plan" in registry


@pytest.mark.asyncio
async def test_define_plan_returns_plan_id_on_success() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(
        sdk,
        config=replace(OPERATOR_CONFIG, require_approval_for_dcp_write=False),
    )
    result = await adapter.eda_define_collection_plan("NewPlan", ["BondForce"], 1.0)
    assert result["success"] is True
    assert result["plan_id"] == "plan-new"


@pytest.mark.asyncio
async def test_approval_required_response_shape() -> None:
    sdk = _mock_sdk()
    policy = GovernancePolicy(require_approval_for_dcp_write=True)
    governed = GovernedEdaService(sdk, policy=policy)
    adapter = EdaMcpAdapter(governed, config=OPERATOR_CONFIG)

    result = await adapter.eda_define_collection_plan("NewPlan", ["BondForce"], 1.0)
    assert result.get("approval_required") is True
    assert "correlation_id" in result
    assert "operation" in result
    assert "message" in result
    assert "risk_summary" in result
    # SDK was NOT called
    sdk.define_plan.assert_not_called()


# ---------------------------------------------------------------------------
# Correlation ID tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correlation_id_in_query_response() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_query_events()
    assert "correlation_id" in result
    assert result["correlation_id"].startswith("mcp-")


@pytest.mark.asyncio
async def test_correlation_id_in_metadata_response() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    result = await adapter.eda_get_equipment_structure()
    assert "correlation_id" in result


# ---------------------------------------------------------------------------
# Tool registry respects enabled groups
# ---------------------------------------------------------------------------


def test_tool_registry_default_config() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=DEFAULT_CONFIG)
    registry = adapter.tool_registry()
    # read_queries should be present
    assert "eda_query_collected_data" in registry
    # connection should be present
    assert "eda_health_check" in registry
    # metadata should be present
    assert "eda_get_equipment_structure" in registry
    # dcp_read should be present
    assert "eda_list_defined_plans" in registry
    # dcp_write should NOT be present (not operator profile)
    assert "eda_define_collection_plan" not in registry


def test_tool_registry_operator_config() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk, config=OPERATOR_CONFIG)
    registry = adapter.tool_registry()
    assert "eda_define_collection_plan" in registry
    assert "eda_activate_plan" in registry
    assert "eda_deactivate_plan" in registry
    assert "eda_delete_plan" in registry
