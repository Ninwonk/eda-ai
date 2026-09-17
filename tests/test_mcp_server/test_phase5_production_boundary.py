from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import (
    AuditConfig,
    AuthConfig,
    McpConfigError,
    McpServerConfig,
    QueryDefaults,
    TransportConfig,
)
from mcp_server.http_server import _build_http_app
from eda_sdk.version import SDK_CONTRACT_VERSION


def _mock_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.list_connections = AsyncMock(return_value=[])
    sdk.health_check = AsyncMock(return_value={"alive": True})
    sdk.get_consumer_status = AsyncMock(return_value={})
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.query_events = AsyncMock(return_value=[])
    sdk.query_exceptions = AsyncMock(return_value=[])
    sdk.query_notifications = AsyncMock(return_value=[])
    return sdk


def _production_config(**overrides: object) -> McpServerConfig:
    config = McpServerConfig(
        deployment_profile="production",
        compatibility_profile="strict_standard",
        transport=TransportConfig(mode="http", http_host="0.0.0.0"),
        auth=AuthConfig(required=True, mode="static_bearer", bearer_token="test-token"),
        audit=AuditConfig(required=True, sink_available=True),
        governance_policy_configured=True,
    )
    for key, value in overrides.items():
        setattr(config, key, value)
    return config


def test_production_startup_validation_requires_auth() -> None:
    config = _production_config(auth=AuthConfig(required=False, mode="none"))
    with pytest.raises(McpConfigError) as exc_info:
        config.validate_startup()
    assert "authentication" in str(exc_info.value)


def test_production_startup_validation_requires_governance_and_query_bounds() -> None:
    config = _production_config(
        governance_policy_configured=False,
        query_defaults=QueryDefaults(max_time_range_hours=None),
    )
    with pytest.raises(McpConfigError) as exc_info:
        config.validate_startup()
    message = str(exc_info.value)
    assert "governance policy" in message
    assert "query bounds" in message


def test_local_dev_http_rejects_remote_bind() -> None:
    config = McpServerConfig(
        compatibility_profile="local_dev",
        transport=TransportConfig(mode="http", http_host="0.0.0.0"),
    )
    with pytest.raises(McpConfigError) as exc_info:
        config.validate_startup()
    assert "local host" in str(exc_info.value)


def test_local_dev_http_allows_remote_bind_with_authentication() -> None:
    """Sharing the demo on a LAN is allowed exactly when callers need a token."""
    config = McpServerConfig(
        compatibility_profile="local_dev",
        transport=TransportConfig(mode="http", http_host="0.0.0.0"),
        auth=AuthConfig(required=True, mode="static_bearer", bearer_token="shared-secret"),
    )
    config.validate_startup()


def test_local_dev_lan_bind_enforces_the_token_on_every_request() -> None:
    config = McpServerConfig(
        compatibility_profile="local_dev",
        transport=TransportConfig(mode="http", http_host="0.0.0.0"),
        auth=AuthConfig(required=True, mode="static_bearer", bearer_token="shared-secret"),
    )
    client = TestClient(_build_http_app(EdaMcpAdapter(_mock_sdk(), config=config), config))
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    assert client.post("/mcp", json=call).status_code == 401
    assert client.post("/mcp", json=call, headers={"authorization": "Bearer wrong"}).status_code == 401
    ok = client.post("/mcp", json=call, headers={"authorization": "Bearer shared-secret"})
    assert ok.status_code == 200
    assert ok.json()["result"]["tools"]


def test_readiness_metrics_and_schema_endpoints() -> None:
    config = _production_config()
    adapter = EdaMcpAdapter(_mock_sdk(), config=config)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    headers = {"authorization": "Bearer test-token"}

    assert client.get("/readiness", headers=headers).status_code == 200
    metrics = client.get("/metrics", headers=headers).json()
    assert metrics["compatibility_profile"] == "strict_standard"
    schema = client.get("/mcp/tools/schema", headers=headers).json()
    assert schema["schema_version"] == SDK_CONTRACT_VERSION
    assert "eda_query_collected_data" in schema["tools"]
    assert schema["tools"]["eda_query_collected_data"]["operation_class"] == "read_query"


def test_diagnostics_require_auth_in_production() -> None:
    config = _production_config()
    adapter = EdaMcpAdapter(_mock_sdk(), config=config)
    client = TestClient(_build_http_app(adapter, config))

    assert client.get("/metrics").status_code == 401
    assert client.get("/mcp/tools/schema").status_code == 401
    assert client.get("/mcp/audit").status_code == 401


def test_mcp_call_requires_auth_in_production() -> None:
    config = _production_config()
    adapter = EdaMcpAdapter(_mock_sdk(), config=config)
    client = TestClient(_build_http_app(adapter, config))

    denied = client.post("/mcp/call", json={"tool_name": "eda_health_check", "arguments": {}})
    assert denied.status_code == 401

    allowed = client.post(
        "/mcp/call",
        json={"tool_name": "eda_health_check", "arguments": {}},
        headers={"authorization": "Bearer test-token"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["result"]["compatibility_profile"] == "strict_standard"


def test_audit_redacts_sensitive_arguments() -> None:
    config = _production_config()
    adapter = EdaMcpAdapter(_mock_sdk(), config=config)
    client = TestClient(_build_http_app(adapter, config))

    client.post(
        "/mcp/call",
        json={
            "tool_name": "eda_health_check",
            "arguments": {"password": "super-secret", "equipment_name": "HB"},
        },
        headers={"authorization": "Bearer test-token"},
    )
    audit = client.get("/mcp/audit", headers={"authorization": "Bearer test-token"}).json()["events"][0]
    assert audit["details"]["arguments"]["password"] == "<redacted>"
    assert "super-secret" not in str(audit)


def test_tool_schema_snapshot_is_stable_for_core_tools() -> None:
    adapter = EdaMcpAdapter(_mock_sdk())
    snapshot = adapter.tool_schema_snapshot()
    tools = snapshot["tools"]
    assert list(tools) == sorted(tools)
    assert tools["eda_query_collected_data"]["alpha_status"] == "stable"
    assert tools["eda_get_consumer_status"]["alpha_status"] == "stable"
    assert tools["eda_health_check"]["arguments"]["properties"]["equipment_name"]["required"] is False
    assert tools["eda_health_check"]["alpha_status"] == "experimental"
    assert "eda_define_collection_plan" not in tools


def test_sdk_web_phase5_status_endpoint_present() -> None:
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "sdks" / "python"))
    try:
        from web.server import create_app

        client = TestClient(create_app())
        response = client.get("/api/phase5/status")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["governance_boundary"] == "GovernedEdaService"
        assert data["writes_bypass_governance"] is False
        assert "compatibility_profile" in data
    finally:
        sys.path.remove(str(root / "sdks" / "python"))


def test_simulator_web_phase5_status_endpoint_present() -> None:
    from simulator.web.server import _build_app

    class FakeSnapshot:
        async def get_summary(self) -> dict:
            return {"scenario_status": {"profile": "simulator_extended"}}

    client = TestClient(_build_app(FakeSnapshot()))  # type: ignore[arg-type]
    response = client.get("/api/phase5/status")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["compatibility_profile"] == "simulator_extended"
    assert data["standard_api"] is False
