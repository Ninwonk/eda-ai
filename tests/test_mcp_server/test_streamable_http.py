"""MCP Streamable HTTP transport.

``POST /mcp`` is the endpoint real MCP clients attach to, and it is what lets a
single service back many clients instead of each one starting its own stdio
server (and with it, its own E132 session and collection plan).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import AuthConfig, McpServerConfig, RateLimitConfig, TransportConfig
from mcp_server.http_server import build_http_app

from test_mcp_server.test_phase3_transport import _mock_sdk


def _client(config: McpServerConfig | None = None) -> TestClient:
    config = config or McpServerConfig(transport=TransportConfig(trusted_proxy=False))
    return TestClient(build_http_app(EdaMcpAdapter(_mock_sdk()), config))


def _rpc(client: TestClient, method: str, params: dict | None = None, request_id: int = 1):
    payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        payload["params"] = params
    return client.post("/mcp", json=payload)


def test_initialize_returns_protocol_version_and_session_id() -> None:
    client = _client()
    resp = _rpc(client, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == 1
    assert body["result"]["protocolVersion"]
    assert body["result"]["serverInfo"]["name"]
    # Clients echo this back on subsequent requests.
    assert resp.headers.get("mcp-session-id")


def test_tools_list_and_call_over_http() -> None:
    client = _client()
    session_id = _rpc(client, "initialize", {}).headers["mcp-session-id"]

    listed = _rpc(client, "tools/list", request_id=2).json()
    names = [tool["name"] for tool in listed["result"]["tools"]]
    assert "eda_get_consumer_status" in names
    assert all("inputSchema" in tool for tool in listed["result"]["tools"])

    called = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "eda_get_consumer_status", "arguments": {}},
        },
        headers={"Mcp-Session-Id": session_id},
    ).json()
    assert called["result"]["isError"] is False
    payload = json.loads(called["result"]["content"][0]["text"])
    assert payload["status"]["equipment_name"] == "HB"


def test_notification_gets_202_with_no_body() -> None:
    client = _client()
    resp = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert resp.status_code == 202
    assert not resp.content


def test_batch_request_returns_array() -> None:
    client = _client()
    resp = client.post(
        "/mcp",
        json=[
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ],
    )
    body = resp.json()
    assert isinstance(body, list)
    assert [item["id"] for item in body] == [1, 2]


def test_unknown_tool_is_a_jsonrpc_error_not_an_http_error() -> None:
    client = _client()
    resp = _rpc(client, "tools/call", {"name": "nope", "arguments": {}})
    assert resp.status_code == 200
    assert resp.json()["error"]["code"] == -32602


def test_malformed_body_reports_parse_error() -> None:
    client = _client()
    resp = client.post(
        "/mcp", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == -32700


def test_delete_terminates_the_session() -> None:
    client = _client()
    session_id = _rpc(client, "initialize", {}).headers["mcp-session-id"]
    assert client.request("DELETE", "/mcp", headers={"Mcp-Session-Id": session_id}).status_code == 204


def test_bearer_auth_is_enforced_on_the_mcp_endpoint() -> None:
    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=False),
        auth=AuthConfig(required=True, mode="static_bearer", bearer_token="s3cret"),
    )
    client = _client(config)

    assert _rpc(client, "tools/list").status_code == 401

    ok = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": "Bearer s3cret"},
    )
    assert ok.status_code == 200
    assert "tools" in ok.json()["result"]


@pytest.mark.parametrize("burst", [3])
def test_rate_limit_applies_per_caller(burst: int) -> None:
    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=1, burst_size=burst),
    )
    client = _client(config)
    headers = {"X-Client-Id": "noisy"}

    statuses = [
        client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": i, "method": "ping"}, headers=headers
        ).status_code
        for i in range(burst + 3)
    ]
    assert 429 in statuses, statuses
    # A different caller still gets through.
    other = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 99, "method": "ping"},
        headers={"X-Client-Id": "quiet"},
    )
    assert other.status_code == 200
