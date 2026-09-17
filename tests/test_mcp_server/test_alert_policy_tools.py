"""MCP alert-policy tools end to end: governed SDK + real simulator + adapter."""

from __future__ import annotations

import asyncio

import pytest

from eda_sdk.governance.governed_service import GovernancePolicy, GovernedEdaService, OperationClass
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError, _TOOL_GROUPS
from mcp_server.config import DEFAULT_CONFIG, OPERATOR_CONFIG
from mcp_server.identity import anonymous_identity
from mcp_server.jsonrpc import McpJsonRpcHandler
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

EQ = "HB-C2W-9000-A"


@pytest.fixture
async def runtime():
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    await sdk.connect(EQ)
    plan_id = await sdk.define_plan(
        equipment_name=EQ, plan_name="AlertToolsTest", parameters=("BondForce",), sampling_interval_seconds=0.05
    )
    await sdk.activate_plan(EQ, plan_id)
    await sdk.wait_for_records(min_records=4, timeout_seconds=5)
    governed = GovernedEdaService(sdk, policy=GovernancePolicy())
    adapter = EdaMcpAdapter(governed, config=DEFAULT_CONFIG)
    try:
        yield adapter, governed, sdk
    finally:
        sdk.close()
        await sdk.close_alert_store()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


async def _call(adapter: EdaMcpAdapter, tool: str, **args):
    return await adapter.call_tool_with_audit(tool, identity=anonymous_identity(tool), **args)


def test_alert_tools_are_enabled_by_default_and_classified() -> None:
    for name in _TOOL_GROUPS["alert_policies"]:
        assert name in EdaMcpAdapter.__dict__, name
    assert "alert_policies" in DEFAULT_CONFIG.enabled_tool_groups
    assert "alert_policies" in OPERATOR_CONFIG.enabled_tool_groups
    classification = GovernedEdaService.OPERATION_CLASSIFICATION
    for op in ("create_alert_policy", "update_alert_policy", "delete_alert_policy", "record_alert_decision"):
        assert classification[op] is OperationClass.DIAGNOSTIC
    for op in ("list_alert_policies", "test_alert_policy", "poll_alert_triggers", "query_alert_decisions"):
        assert classification[op] is OperationClass.READ


async def test_policy_crud_through_tools(runtime) -> None:
    adapter, governed, _ = runtime
    created = await _call(
        adapter,
        "eda_create_alert_policy",
        name="bond force deviation",
        trigger={"kind": "event", "event_name": "BondForceDeviationDetected"},
        action={"channels": ["email"], "recipients": ["ops@example.com"], "cooldown_seconds": 600},
        natural_language_source="当 BondForceDeviationDetected 出现时通知 ops@example.com",
    )
    assert created["success"] is True
    policy = created["policy"]
    assert policy["equipment_name"] == EQ  # defaulted from the single connection
    assert policy["action"]["recipients"] == ["ops@example.com"]
    assert policy["natural_language_source"].startswith("当")
    pid = policy["policy_id"]

    listed = await _call(adapter, "eda_list_alert_policies")
    assert listed["count"] == 1 and listed["policies"][0]["policy_id"] == pid

    fetched = await _call(adapter, "eda_get_alert_policy", policy_id=pid)
    assert fetched["policy"]["version"] == 1

    updated = await _call(adapter, "eda_update_alert_policy", policy_id=pid, changes={"action": {"cooldown_seconds": 30}})
    assert updated["policy"]["version"] == 2
    assert updated["policy"]["action"]["cooldown_seconds"] == 30
    assert updated["policy"]["action"]["recipients"] == ["ops@example.com"]

    disabled = await _call(adapter, "eda_set_alert_policy_enabled", policy_id=pid, enabled=False)
    assert disabled["policy"]["enabled"] is False
    assert (await _call(adapter, "eda_list_alert_policies", enabled_only=True))["count"] == 0

    deleted = await _call(adapter, "eda_delete_alert_policy", policy_id=pid)
    assert deleted["success"] is True
    with pytest.raises(McpAdapterError) as exc:
        await _call(adapter, "eda_get_alert_policy", policy_id=pid)
    assert exc.value.kind == "not_found"

    # Every write went through governance and was audited without approval.
    ops = [e.operation for e in governed.get_audit_events()]
    assert {"create_alert_policy", "update_alert_policy", "set_alert_policy_enabled", "delete_alert_policy"} <= set(ops)
    assert all(e.decision == "allow" for e in governed.get_audit_events() if e.operation.endswith("alert_policy"))


async def test_invalid_policy_is_rejected_with_invalid_request(runtime) -> None:
    adapter, _, _ = runtime
    with pytest.raises(McpAdapterError) as exc:
        await _call(
            adapter,
            "eda_create_alert_policy",
            name="broken",
            trigger={"kind": "data_threshold", "parameter_name": "BondForce", "operator": "outside", "threshold": 1},
            action={"channels": ["email"]},
        )
    assert exc.value.kind == "invalid_request"
    assert "threshold_high" in str(exc.value) and "recipients" in str(exc.value)


async def test_test_poll_ack_decision_flow(runtime) -> None:
    adapter, _, sdk = runtime
    trigger = {"kind": "data_threshold", "parameter_name": "BondForce", "operator": ">", "threshold": -1e9}

    preview = await _call(adapter, "eda_test_alert_policy", trigger=trigger)
    assert preview["would_trigger_count"] > 0
    assert len(preview["sample_triggers"]) <= 20
    assert preview["window"]["start"] and preview["window"]["end"]
    assert any("only 'log'" in w for w in preview["warnings"])

    created = await _call(adapter, "eda_create_alert_policy", name="every sample", trigger=trigger)
    pid = created["policy"]["policy_id"]

    polled = {"count": 0}
    for _ in range(50):
        polled = await _call(adapter, "eda_poll_alert_triggers", after_sequence=0, limit=5)
        if polled["count"]:
            break
        await asyncio.sleep(0.1)
    assert polled["count"] > 0
    first = polled["triggers"][0]
    assert first["policy_id"] == pid and first["record_class"] == "data"
    assert polled["next_sequence"] == polled["triggers"][-1]["sequence"]

    acked = await _call(adapter, "eda_ack_alert_triggers", trigger_ids=[first["trigger_id"]])
    assert acked["acked"] == 1

    recorded = await _call(
        adapter,
        "eda_record_alert_decision",
        decision={
            "trigger_id": first["trigger_id"],
            "policy_id": pid,
            "equipment_name": EQ,
            "decided_by": "rule",
            "notify": True,
            "severity": "warning",
            "summary": "BondForce sample seen",
            "channels": ["log"],
            "evidence": [{"tool_name": "eda_query_collected_data", "observation": "n=5"}],
            "delivery_status": "dry_run",
            "dry_run": True,
        },
    )
    assert recorded["success"] is True

    decisions = await _call(adapter, "eda_query_alert_decisions", policy_id=pid, notify_only=True)
    assert decisions["count"] == 1
    assert decisions["decisions"][0]["decision_id"] == recorded["decision_id"]
    assert decisions["decisions"][0]["evidence"][0]["tool_name"] == "eda_query_collected_data"

    with pytest.raises(McpAdapterError) as exc:
        await _call(adapter, "eda_record_alert_decision", decision={"trigger_id": "x"})
    assert exc.value.kind == "invalid_request"


async def test_tools_are_advertised_over_jsonrpc(runtime) -> None:
    adapter, _, _ = runtime
    handler = McpJsonRpcHandler(adapter)
    listed = await handler.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert set(_TOOL_GROUPS["alert_policies"]) <= names
    create = next(t for t in listed["result"]["tools"] if t["name"] == "eda_create_alert_policy")
    assert "eda_test_alert_policy" in create["description"]
    assert create["inputSchema"]["required"] == ["name", "trigger"]
