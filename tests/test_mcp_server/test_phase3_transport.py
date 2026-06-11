from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import UTC, datetime

from mcp_server.identity import extract_identity_from_headers, anonymous_identity, CallIdentity
from mcp_server.rate_limiter import RateLimiter
from mcp_server.adapter import EdaMcpAdapter, AuditEvent, McpAdapterError
from mcp_server.config import McpServerConfig, TransportConfig, RateLimitConfig

from eda_sdk.models.metadata import EquipmentNode, MetadataRevisionStatus, ParameterDef, UnitDef
from eda_sdk.models.records import ConsumerStatus, PlanDefinition


# ---------------------------------------------------------------------------
# Helper: build a sufficiently mocked SDK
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
    sdk.get_events_metadata = AsyncMock(return_value=[])
    sdk.get_exceptions_metadata = AsyncMock(return_value=[])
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
# Identity tests
# ---------------------------------------------------------------------------


def test_extract_identity_trusted_proxy() -> None:
    headers = {"x-client-id": "client-abc", "x-user-id": "user-xyz"}
    identity = extract_identity_from_headers(headers, trusted_proxy=True)
    assert identity.client_id == "client-abc"
    assert identity.user_id == "user-xyz"
    assert identity.correlation_id  # non-empty


def test_extract_identity_untrusted_proxy() -> None:
    headers = {"x-client-id": "client-abc", "x-user-id": "user-xyz"}
    identity = extract_identity_from_headers(headers, trusted_proxy=False)
    # Without trusted proxy, client/user from headers are ignored
    assert "client-abc" not in identity.client_id  # anonymized
    assert identity.user_id is None


def test_extract_identity_missing_headers_trusted() -> None:
    identity = extract_identity_from_headers({}, trusted_proxy=True)
    assert identity.client_id.startswith("anonymous-")
    assert identity.user_id is None
    assert len(identity.correlation_id) > 0


def test_anonymous_identity_has_stdio_prefix() -> None:
    identity = anonymous_identity("eda_health_check")
    assert identity.client_id.startswith("stdio-")
    assert identity.tool_name == "eda_health_check"
    assert identity.user_id is None


def test_call_identity_tool_name_mutable() -> None:
    identity = CallIdentity(user_id=None, client_id="test", correlation_id="cid-1")
    identity.tool_name = "my_tool"
    assert identity.tool_name == "my_tool"


# ---------------------------------------------------------------------------
# Rate limiter tests
# ---------------------------------------------------------------------------


def test_rate_limiter_allows_within_limit() -> None:
    limiter = RateLimiter(requests_per_minute=60, burst_size=5)
    results = [limiter.check("client-1") for _ in range(5)]
    assert all(results)  # burst allows 5


def test_rate_limiter_blocks_over_burst() -> None:
    limiter = RateLimiter(requests_per_minute=60, burst_size=3)
    results = [limiter.check("client-1") for _ in range(6)]
    # First 3 allowed, then some blocked
    assert results[:3] == [True, True, True]
    assert False in results[3:]


def test_rate_limiter_different_clients_independent() -> None:
    limiter = RateLimiter(requests_per_minute=60, burst_size=2)
    assert limiter.check("client-A") is True
    assert limiter.check("client-B") is True
    assert limiter.check("client-A") is True
    assert limiter.check("client-B") is True


def test_rate_limiter_reset_restores_bucket() -> None:
    limiter = RateLimiter(requests_per_minute=60, burst_size=1)
    assert limiter.check("client-X") is True
    assert limiter.check("client-X") is False
    limiter.reset("client-X")
    # After reset, new bucket created with full burst
    assert limiter.check("client-X") is True


# ---------------------------------------------------------------------------
# Audit event tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_event_recorded_on_tool_call() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    assert adapter.get_audit_events() == []
    await adapter.call_tool_with_audit("eda_health_check", identity=anonymous_identity("eda_health_check"))
    events = adapter.get_audit_events()
    assert len(events) == 1
    assert events[0].tool_name == "eda_health_check"
    assert events[0].outcome == "allowed"


@pytest.mark.asyncio
async def test_audit_event_on_error() -> None:
    sdk = _mock_sdk()
    sdk.health_check = AsyncMock(side_effect=Exception("simulated error"))
    adapter = EdaMcpAdapter(sdk)
    with pytest.raises(Exception):
        await adapter.call_tool_with_audit("eda_health_check", identity=anonymous_identity())
    events = adapter.get_audit_events()
    assert len(events) == 1
    assert events[0].outcome == "error"


@pytest.mark.asyncio
async def test_audit_event_unknown_tool_raises() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    with pytest.raises(McpAdapterError) as exc_info:
        await adapter.call_tool_with_audit("nonexistent_tool", identity=anonymous_identity())
    assert exc_info.value.kind == "unknown_tool"


@pytest.mark.asyncio
async def test_audit_log_accumulates_multiple_events() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    await adapter.call_tool_with_audit("eda_health_check", identity=anonymous_identity())
    await adapter.call_tool_with_audit("eda_list_connections", identity=anonymous_identity())
    events = adapter.get_audit_events()
    assert len(events) == 2
    tool_names = {e.tool_name for e in events}
    assert "eda_health_check" in tool_names
    assert "eda_list_connections" in tool_names


@pytest.mark.asyncio
async def test_audit_event_captures_identity() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    identity = CallIdentity(user_id="user-42", client_id="client-99", correlation_id="corr-xyz")
    await adapter.call_tool_with_audit("eda_health_check", identity=identity)
    event = adapter.get_audit_events()[0]
    assert event.client_id == "client-99"
    assert event.user_id == "user-42"
    assert event.correlation_id == "corr-xyz"


# ---------------------------------------------------------------------------
# HTTP server tests (using FastAPI TestClient)
# ---------------------------------------------------------------------------


def test_health_endpoint() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(transport=TransportConfig(trusted_proxy=False))
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["transport"] == "http"


def test_mcp_call_endpoint_success() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=False),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=10),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    r = client.post("/mcp/call", json={"tool_name": "eda_health_check", "arguments": {}})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "correlation_id" in data


def test_mcp_call_endpoint_rate_limited() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    # Use trusted_proxy=True so a fixed X-Client-Id header is used for both
    # requests — they share the same rate-limit bucket.
    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=1),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    fixed_headers = {"x-client-id": "rate-test-client"}
    # First call allowed
    r1 = client.post("/mcp/call", json={"tool_name": "eda_health_check", "arguments": {}}, headers=fixed_headers)
    assert r1.status_code == 200
    # Second call rate limited (burst=1 already consumed, same client_id)
    r2 = client.post("/mcp/call", json={"tool_name": "eda_health_check", "arguments": {}}, headers=fixed_headers)
    assert r2.status_code == 429
    assert r2.json()["error"] == "rate_limited"


def test_mcp_call_endpoint_unknown_tool() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(transport=TransportConfig(trusted_proxy=False))
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    r = client.post("/mcp/call", json={"tool_name": "no_such_tool", "arguments": {}})
    assert r.status_code == 400
    assert r.json()["error"] == "unknown_tool"


def test_mcp_call_trusted_proxy_passes_identity() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=10),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    r = client.post(
        "/mcp/call",
        json={"tool_name": "eda_health_check", "arguments": {}},
        headers={"x-client-id": "test-client", "x-user-id": "test-user"},
    )
    assert r.status_code == 200
    events = adapter.get_audit_events()
    assert len(events) == 1
    assert events[0].client_id == "test-client"
    assert events[0].user_id == "test-user"


def test_audit_endpoint_returns_events() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(transport=TransportConfig(trusted_proxy=False))
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    # Make a tool call first
    client.post("/mcp/call", json={"tool_name": "eda_health_check", "arguments": {}})
    resp = client.get("/mcp/audit")
    assert resp.status_code == 200
    data = resp.json()
    assert "events" in data
    assert len(data["events"]) >= 1
    event = data["events"][0]
    assert "event_id" in event
    assert "tool_name" in event
    assert "outcome" in event
