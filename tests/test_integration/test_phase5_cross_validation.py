from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk import get_alpha_api_surface, get_conformance_status, get_sdk_contract_info
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.governance import GovernancePolicy, GovernedEdaService
from eda_sdk.models.records import DataQuery
from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import McpServerConfig, QueryDefaults
from simulator.services.eda_simulator import Phase1Simulator


def _sdk_mock() -> MagicMock:
    sdk = MagicMock()
    sdk.list_connections = AsyncMock(return_value=[])
    sdk.health_check = AsyncMock(return_value={"alive": True, "connected": True})
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.get_consumer_status = AsyncMock(return_value={})
    sdk.close = MagicMock()
    return sdk


@pytest.mark.asyncio
async def test_phase5_evidence_surfaces_are_cross_module_consistent() -> None:
    simulator = Phase1Simulator()
    simulator_readiness = await simulator.get_readiness()
    simulator_evidence = await simulator.get_conformance_evidence()

    sdk_info = get_sdk_contract_info()
    sdk_status = get_conformance_status()
    alpha_surface = get_alpha_api_surface()

    sdk = _sdk_mock()
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(max_time_range_hours=24, max_query_limit=5000),
    )
    adapter = EdaMcpAdapter(
        governed,
        config=McpServerConfig(
            query_defaults=QueryDefaults(
                max_time_range_hours=24,
                default_limit=500,
                max_limit=5000,
                max_parameters_per_call=20,
            )
        ),
    )
    mcp_readiness = await adapter.readiness()
    mcp_schema = adapter.tool_schema_snapshot()

    assert simulator_readiness["profile"] == "local_dev"
    assert simulator_evidence["audit_redaction"]["plaintext_passwords_exported"] is False
    assert "E132SessionManagement" in simulator_evidence["service_rpc_coverage"]

    assert sdk_status["status"] == "alpha_internal_evidence"
    assert sdk_info["fixture_categories"] == ["domain", "error", "governance", "profile", "replay"]
    assert sdk_info["alpha_api_surface_version"] == "alpha-api-v1"
    assert "query_collected_data" in alpha_surface["classification"]["sdk"]["stable"]
    assert "define_plan" in alpha_surface["classification"]["sdk"]["experimental"]

    assert mcp_readiness["status"] == "ready"
    assert mcp_readiness["checks"]["governance"] == "ok"
    assert mcp_schema["tools"]["eda_query_collected_data"]["operation_class"] == "read_query"
    assert mcp_schema["tools"]["eda_query_collected_data"]["alpha_status"] == "stable"
    assert "eda_define_collection_plan" not in mcp_schema["tools"]

    await simulator.shutdown()


def test_phase5_contract_fixtures_are_language_neutral_and_complete() -> None:
    contract_dir = Path(__file__).resolve().parents[2] / "sdks" / "contract"
    manifest = json.loads((contract_dir / "manifest.json").read_text(encoding="utf-8"))
    categories = set(manifest["categories"])

    assert categories == {"domain", "error", "governance", "profile", "replay"}
    for category in categories:
        assert (contract_dir / f"{category}.json").exists()

    governance = json.loads((contract_dir / "governance.json").read_text(encoding="utf-8"))
    profile = json.loads((contract_dir / "profile.json").read_text(encoding="utf-8"))
    replay = json.loads((contract_dir / "replay.json").read_text(encoding="utf-8"))

    assert {"allow", "deny", "approval_required", "rate_limited", "degraded_read_only"} <= set(governance)
    assert profile["strict"]["extensions_allowed"] is False
    assert profile["simulator_extension"]["extension_label_required"] is True
    assert replay["duplicate_suppression"]["expected_unique_record_ids"] == ["rec-001"]


@pytest.mark.asyncio
async def test_phase5_governance_decisions_shared_by_sdk_and_mcp_audit() -> None:
    sdk = _sdk_mock()
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(require_approval_for_dcp_write=True),
    )
    adapter = EdaMcpAdapter(
        governed,
        config=McpServerConfig(
            enabled_tool_groups=["read_queries", "connection", "dcp_write"],
            operator_profile_active=True,
            require_approval_for_dcp_write=True,
        ),
    )

    await adapter.call_tool_with_audit(
        "eda_query_collected_data",
        equipment_name=DEFAULT_EQUIPMENT_NAME,
    )
    result = await adapter.call_tool_with_audit(
        "eda_define_collection_plan",
        plan_name="NeedsApproval",
        parameters=["BondForce"],
        sampling_interval_seconds=1.0,
        equipment_name=DEFAULT_EQUIPMENT_NAME,
    )

    sdk_audit = governed.get_audit_events()
    mcp_metrics = adapter.get_metrics()

    assert any(event.decision == "allow" for event in sdk_audit)
    assert any(event.decision == "approval_required" for event in sdk_audit)
    assert result["approval_required"] is True
    assert mcp_metrics["governance_decisions"]["allowed"] >= 1
    assert mcp_metrics["governance_decisions"]["approval_required"] >= 1
