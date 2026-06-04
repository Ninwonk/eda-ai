from __future__ import annotations

import json
from pathlib import Path

import pytest

from eda_sdk import EdaService, PublicEdaService
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME, DEFAULT_PASSWORD
from eda_sdk.runtime.managers import ConnectionManager, HistoryService
from eda_sdk.store.persistence import InMemorySdkPersistence
from tools.demo_config import load_demo_config


def test_service_state_is_owned_by_runtime_managers() -> None:
    sdk = EdaService(e132_endpoint="127.0.0.1:1")

    assert sdk._sessions is sdk.session_manager.sessions
    assert sdk._connections is sdk.session_manager.connections
    assert sdk._registry is sdk.session_manager.registry
    assert sdk._consumer_servers is sdk.consumer_manager.consumer_servers
    assert sdk._e134_clients is sdk.dcp_manager.e134_clients
    assert sdk._plan_projections is sdk.dcp_manager.plan_projections
    assert sdk.runtime_diagnostics.registry is sdk._registry


def test_connection_manager_resolves_legacy_endpoint_password() -> None:
    manager = ConnectionManager(e132_endpoint="127.0.0.1:1")

    assert manager.resolve_password(DEFAULT_EQUIPMENT_NAME) == DEFAULT_PASSWORD


def test_history_service_records_fallback_signals() -> None:
    history = HistoryService(InMemorySdkPersistence())

    history.record_fallback(
        operation="read_parameters",
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        source="history_fallback",
        reason="UNIMPLEMENTED",
    )

    signal = history.fallback_signals()[0]
    assert signal.operation == "read_parameters"
    assert signal.source == "history_fallback"
    assert signal.reason == "UNIMPLEMENTED"


@pytest.mark.asyncio
async def test_read_parameters_records_history_fallback_signal() -> None:
    sdk = EdaService(e132_endpoint="127.0.0.1:1")

    values = await sdk.read_parameters(DEFAULT_EQUIPMENT_NAME, ["BondForce"])

    assert values == []
    signal = sdk.get_fallback_signals()[-1]
    assert signal.operation == "read_parameters"
    assert signal.source == "history_fallback"
    assert signal.reason == "no_e134_client"


def test_public_eda_service_protocol_is_exported() -> None:
    assert hasattr(PublicEdaService, "connect")
    assert hasattr(PublicEdaService, "start_default_collection")


def test_demo_config_schema_covers_current_config_sections() -> None:
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "config" / "demo-config.schema.json").read_text(encoding="utf-8"))
    cfg = load_demo_config(root / "config" / "local_dev.yaml")

    for section in ("meta", "simulator", "sdk_demo", "mcp_demo", "smoke"):
        assert section in schema["properties"]
        assert section in cfg
