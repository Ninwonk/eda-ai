"""The all-in-one demo entry point used by the Docker image."""

from __future__ import annotations

import sys
from dataclasses import replace

import pytest

import demo_server
from mcp_server.adapter import _TOOL_GROUPS
from mcp_server.bootstrap import build_config
from mcp_server.config import McpConfigError, TransportConfig
from tools.lan_address import reachable_host

_DEMO_VARS = ("EDA_MCP_DEMO_CONFIG", "EDA_MCP_OPERATOR_PROFILE", "EDA_MCP_REQUIRE_APPROVAL")


@pytest.fixture
def clean_env(monkeypatch):
    for name in _DEMO_VARS:
        # setenv first so monkeypatch also undoes what the code under test sets.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    return monkeypatch


def test_demo_exposes_queries_and_dcp_management_only(clean_env) -> None:
    demo_server.apply_demo_environment(demo_server.DEFAULT_CONFIG)
    config = build_config()

    assert config.enabled_tool_groups == [
        "read_queries", "connection", "metadata", "dcp_read", "dcp_write",
    ]
    assert config.operator_profile_active is True
    assert config.require_approval_for_dcp_write is False
    assert not [t for tools in _TOOL_GROUPS.values() for t in tools if "alert" in t]


def test_environment_overrides_the_demo_defaults(clean_env) -> None:
    clean_env.setenv("EDA_MCP_OPERATOR_PROFILE", "0")
    demo_server.apply_demo_environment(demo_server.DEFAULT_CONFIG)
    assert "dcp_write" not in build_config().enabled_tool_groups


def test_anonymous_access_is_opt_in_and_a_token_wins(monkeypatch) -> None:
    monkeypatch.delenv("EDA_MCP_BEARER_TOKEN", raising=False)
    lan = TransportConfig(mode="http", http_host="0.0.0.0")

    monkeypatch.delenv("EDA_MCP_ALLOW_ANONYMOUS", raising=False)
    with pytest.raises(McpConfigError):
        replace(build_config(), transport=lan).validate_startup()

    monkeypatch.setenv("EDA_MCP_ALLOW_ANONYMOUS", "1")
    replace(build_config(), transport=lan).validate_startup()

    monkeypatch.setenv("EDA_MCP_BEARER_TOKEN", "secret")
    assert build_config().auth.required is True


def test_refuses_a_network_bind_without_a_token(monkeypatch) -> None:
    monkeypatch.delenv("EDA_MCP_BEARER_TOKEN", raising=False)
    monkeypatch.delenv("EDA_MCP_ALLOW_ANONYMOUS", raising=False)
    monkeypatch.setattr(sys, "argv", ["demo_server.py"])
    with pytest.raises(SystemExit, match="EDA_MCP_BEARER_TOKEN"):
        demo_server.main()


def test_public_host_replaces_the_container_address(monkeypatch) -> None:
    monkeypatch.setenv("EDA_PUBLIC_HOST", "192.0.2.10")
    assert reachable_host("0.0.0.0") == "192.0.2.10"
    assert reachable_host("127.0.0.1") == "127.0.0.1"
