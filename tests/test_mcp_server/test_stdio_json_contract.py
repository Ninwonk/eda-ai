"""Transport-level contract tests for the MCP stdio server.

Everything the stdio/HTTP transports return must survive ``json.dumps``.
Tool methods that hand back SDK dataclasses (ConnectionStatus, HealthStatus,
InterfaceInfo, ...) break the transport with a bare ``TypeError`` that reaches
the client as an opaque ``internal error``, so serializability is asserted for
every enabled tool rather than for the handful known to have regressed.
"""
from __future__ import annotations

import json

import pytest

from eda_sdk.governance.governed_service import GovernancePolicy, GovernedEdaService
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import DEFAULT_CONFIG
from mcp_server.identity import anonymous_identity
from mcp_server.stdio_server import TOOL_SCHEMAS, MinimalMcpStdioServer
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

# Tools needing arguments a schema cannot supply, or that tear the session down.
_TOOL_ARGUMENTS: dict[str, dict] = {
    "eda_get_plan_definition": {"plan_id": "DefaultPlan"},
    "eda_get_node_descriptions": {"node_ids": []},
    "eda_subscribe_notifications": {"client_id": "contract-test"},
    "eda_get_notifications": {"client_id": "contract-test"},
    "eda_unsubscribe_notifications": {"subscription_id": "unknown"},
    "eda_create_alert_policy": {
        "name": "contract",
        "trigger": {"kind": "event", "event_name": "CycleCompleted"},
    },
    "eda_test_alert_policy": {"trigger": {"kind": "exception", "severity_min": "warning"}},
    "eda_ack_alert_triggers": {"trigger_ids": []},
    "eda_record_alert_decision": {
        "decision": {
            "trigger_id": "at-contract",
            "policy_id": "ap-contract",
            "equipment_name": "HB-C2W-9000-A",
            "decided_by": "rule",
            "notify": False,
            "severity": "info",
            "summary": "contract test",
        }
    },
}
# Tools that need an existing policy_id (covered in test_alert_policy_tools.py).
_SKIPPED_TOOLS = {
    "eda_connect",
    "eda_disconnect",
    "eda_update_alert_policy",
    "eda_delete_alert_policy",
    "eda_set_alert_policy_enabled",
    "eda_get_alert_policy",
}


@pytest.fixture
async def adapter():
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    await sdk.start_default_collection(sampling_interval_seconds=1.0)
    governed = GovernedEdaService(sdk, policy=GovernancePolicy())
    try:
        yield EdaMcpAdapter(governed, config=DEFAULT_CONFIG)
    finally:
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


async def test_every_enabled_tool_result_is_json_serializable(adapter):
    failures: list[str] = []
    for tool_name in adapter.tool_registry():
        if tool_name in _SKIPPED_TOOLS:
            continue
        result = await adapter.call_tool_with_audit(
            tool_name,
            identity=anonymous_identity(tool_name),
            **_TOOL_ARGUMENTS.get(tool_name, {}),
        )
        try:
            json.dumps(result, ensure_ascii=False)
        except TypeError as exc:
            failures.append(f"{tool_name}: {exc}")
    assert not failures, "tool results are not JSON-serializable: " + "; ".join(failures)


async def test_every_enabled_tool_is_advertised_with_a_schema(adapter):
    missing = [name for name in adapter.tool_registry() if name not in TOOL_SCHEMAS]
    assert not missing, f"tools enabled but not advertised in tools/list: {missing}"


async def test_ping_is_answered(adapter):
    server = MinimalMcpStdioServer(adapter)
    response = await server.handle({"jsonrpc": "2.0", "id": 7, "method": "ping"})
    assert response == {"jsonrpc": "2.0", "id": 7, "result": {}}


async def test_notifications_are_never_answered(adapter):
    server = MinimalMcpStdioServer(adapter)
    for method in ("notifications/initialized", "notifications/cancelled", "unknown/notification"):
        assert await server.handle({"jsonrpc": "2.0", "method": method}) is None


async def test_tool_call_response_payload_is_encodable(adapter):
    server = MinimalMcpStdioServer(adapter)
    response = await server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "eda_list_connections", "arguments": {}},
        }
    )
    assert response is not None and "error" not in response
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["connections"][0]["equipment_name"]
    assert isinstance(payload["connections"][0]["state"], str)
