"""Sharing the demos on an office LAN.

The pieces that let a colleague on another machine reach this project: the
bearer token that build_config() reads from the environment, and the address
helper that turns a wildcard bind into a URL someone can actually open.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock

from mcp_server.adapter import EdaMcpAdapter
from mcp_server.bootstrap import build_config
from mcp_server.config import AuthConfig, McpServerConfig, TransportConfig
from mcp_server.http_server import _build_http_app
from tools.lan_address import describe_binding, is_wildcard, reachable_host


@pytest.fixture
def authenticated_client() -> TestClient:
    sdk = MagicMock()
    sdk.list_connections = AsyncMock(return_value=[])
    config = McpServerConfig(
        compatibility_profile="local_dev",
        transport=TransportConfig(mode="http", http_host="0.0.0.0"),
        auth=AuthConfig(required=True, mode="static_bearer", bearer_token="shared-secret"),
    )
    return TestClient(_build_http_app(EdaMcpAdapter(sdk, config=config), config))


def test_build_config_leaves_auth_off_without_a_token(monkeypatch) -> None:
    monkeypatch.delenv("EDA_MCP_BEARER_TOKEN", raising=False)
    auth = build_config().auth
    assert auth.required is False
    assert auth.mode == "none"


def test_build_config_enables_bearer_auth_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("EDA_MCP_BEARER_TOKEN", "shared-secret")
    auth = build_config().auth
    assert auth.required is True
    assert auth.mode == "static_bearer"
    assert auth.bearer_token == "shared-secret"


def test_build_config_ignores_a_blank_token(monkeypatch) -> None:
    """An exported-but-empty variable must not half-enable authentication."""
    monkeypatch.setenv("EDA_MCP_BEARER_TOKEN", "   ")
    assert build_config().auth.required is False


def test_is_wildcard_distinguishes_bind_from_reachable_addresses() -> None:
    assert is_wildcard("0.0.0.0")
    assert is_wildcard("::")
    assert not is_wildcard("127.0.0.1")
    assert not is_wildcard("192.168.1.10")


def test_reachable_host_keeps_a_specific_bind_address() -> None:
    assert reachable_host("127.0.0.1") == "127.0.0.1"
    assert reachable_host("192.168.1.10") == "192.168.1.10"


def test_reachable_host_resolves_a_wildcard_bind_to_a_usable_address() -> None:
    host = reachable_host("0.0.0.0")
    assert host != "0.0.0.0"
    # Either a real LAN address, or loopback when the machine is offline.
    assert host == "127.0.0.1" or not host.startswith("127.")


def test_describe_binding_never_advertises_the_wildcard() -> None:
    described = describe_binding("0.0.0.0", 53100, path="/mcp")
    assert "0.0.0.0" not in described
    assert described.endswith("/mcp on this machine)")
    assert "http://127.0.0.1:53100/mcp" in described

    assert describe_binding("127.0.0.1", 52080) == "http://127.0.0.1:52080"


# --------------------------------------------------------------------------
# History retention for a service left running
# --------------------------------------------------------------------------


def test_history_window_defaults_to_one_hour_of_the_demo_plan(monkeypatch) -> None:
    from mcp_server.bootstrap import _history_max_records

    monkeypatch.delenv("EDA_MCP_HISTORY_MAX_RECORDS", raising=False)
    # 4 parameters x 1 sample/second x 3600 seconds.
    assert _history_max_records() == 14_400


def test_history_window_is_tunable(monkeypatch) -> None:
    from mcp_server.bootstrap import _history_max_records

    monkeypatch.setenv("EDA_MCP_HISTORY_MAX_RECORDS", "50000")
    assert _history_max_records() == 50_000


def test_a_bad_history_window_falls_back_instead_of_crashing(monkeypatch) -> None:
    """A typo must not take down a service colleagues are attached to."""
    from mcp_server.bootstrap import _history_max_records

    for bad in ("oops", "-5", "0"):
        monkeypatch.setenv("EDA_MCP_HISTORY_MAX_RECORDS", bad)
        assert _history_max_records() == 14_400


async def test_the_store_actually_bounds_growth() -> None:
    """The point of the cap: an unattended service must not grow without limit."""
    from datetime import UTC, datetime

    from eda_sdk.models.records import DataRecord
    from eda_sdk.store.persistence import InMemorySdkPersistence

    store = InMemorySdkPersistence(max_records_per_class=100)
    for i in range(1000):
        await store.append_data(
            DataRecord(
                equipment_name="HB-C2W-9000-A",
                plan_id="p",
                parameter_name="BondForce",
                value=float(i),
                equipment_time=datetime.now(UTC),
                sequence=i,
                attributes={},
            )
        )

    assert len(store._data) == 100
    # The window keeps the newest records and drops the oldest.
    assert store._data[-1].value == 999.0
    assert store._data[0].value == 900.0


# ----------------------------------------------------------------------
# Telling a caller *how* to authenticate
#
# A 401 that says nothing sends MCP clients into OAuth discovery, and the
# operator ends up reading "Dynamic Client Registration rejected" instead of
# "configure your token". These cover both halves of keeping that legible.
# ----------------------------------------------------------------------


def test_401_without_credentials_advertises_the_bearer_scheme(authenticated_client) -> None:
    r = authenticated_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    # RFC 6750: no credentials were offered, so no error code — just the challenge.
    assert r.headers["www-authenticate"] == 'Bearer realm="eda-mcp"'


def test_401_on_a_bad_token_reports_invalid_token(authenticated_client) -> None:
    r = authenticated_client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"authorization": "Bearer wrong"},
    )
    assert r.status_code == 401
    challenge = r.headers["www-authenticate"]
    assert challenge.startswith('Bearer realm="eda-mcp"')
    assert 'error="invalid_token"' in challenge


@pytest.mark.parametrize(
    "path",
    [
        "/.well-known/oauth-authorization-server",
        "/.well-known/oauth-protected-resource",
        "/register",
    ],
)
def test_oauth_discovery_paths_explain_the_static_token(authenticated_client, path: str) -> None:
    """Clients echo this body verbatim, so it has to be the fix, not "Not Found"."""
    r = authenticated_client.get(path)
    assert r.status_code == 404
    body = r.json()
    assert body["error"] == "no_authorization_server"
    assert "Authorization" in body["detail"]
    assert "Bearer" in body["detail"]
    assert "Not Found" not in body["detail"]


def test_oauth_register_rejects_by_post_too(authenticated_client) -> None:
    """Dynamic Client Registration POSTs; a GET-only handler would miss it."""
    r = authenticated_client.post("/register", json={"client_name": "probe"})
    assert r.status_code == 404
    assert r.json()["error"] == "no_authorization_server"
