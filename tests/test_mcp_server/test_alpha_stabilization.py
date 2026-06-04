from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock

import pytest

from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import OPERATOR_CONFIG


@dataclass
class _MetadataItem:
    parameter_id: str | None = None
    event_id: str | None = None
    exception_id: str | None = None
    locator: str | None = None
    source_id: str | None = None


def test_operator_config_requires_dcp_write_approval() -> None:
    assert OPERATOR_CONFIG.operator_profile_active is True
    assert OPERATOR_CONFIG.require_approval_for_dcp_write is True


@pytest.mark.asyncio
async def test_mcp_metadata_tools_pass_locator_to_sdk_aliases() -> None:
    sdk = MagicMock()
    sdk.get_parameters = AsyncMock(return_value=[_MetadataItem(parameter_id="BondForce", locator="/Process")])
    sdk.get_events = AsyncMock(return_value=[_MetadataItem(event_id="CycleCompleted", locator="/Process")])
    sdk.get_exceptions = AsyncMock(return_value=[_MetadataItem(exception_id="HeadTemperatureHigh", locator="/Process")])

    adapter = EdaMcpAdapter(sdk)

    params = await adapter.eda_get_parameters("HB-C2W-9000-A", locator="/Process")
    events = await adapter.eda_get_events("HB-C2W-9000-A", locator="/Process")
    exceptions = await adapter.eda_get_exceptions("HB-C2W-9000-A", locator="/Process")

    sdk.get_parameters.assert_awaited_once_with("HB-C2W-9000-A", locator="/Process")
    sdk.get_events.assert_awaited_once_with("HB-C2W-9000-A", locator="/Process")
    sdk.get_exceptions.assert_awaited_once_with("HB-C2W-9000-A", locator="/Process")
    assert params["locator"] == "/Process"
    assert events["locator"] == "/Process"
    assert exceptions["locator"] == "/Process"
