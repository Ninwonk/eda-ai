"""Display timezone for MCP tool results.

Records are stored and transported as UTC (protobuf ``Timestamp`` carries no
timezone). An agent answering an operator should still quote wall-clock time,
so the adapter can render the same instant with a configured offset — still
ISO 8601, still unambiguous.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk.models.records import ConsumerStatus, DataRecord, record_to_dict
from mcp_server.adapter import EdaMcpAdapter, resolve_display_timezone
from mcp_server.config import McpServerConfig

_INSTANT = datetime(2026, 9, 15, 10, 22, 5, 7000, tzinfo=UTC)

_RECORD = DataRecord(
    equipment_name="HB-C2W-9000-A",
    plan_id="P",
    parameter_name="BondForce",
    value=121.9,
    equipment_time=_INSTANT,
    sequence=1,
    attributes={},
    received_at=_INSTANT,
)


def _adapter(display_timezone: str | None) -> EdaMcpAdapter:
    config = McpServerConfig()
    config = replace(
        config,
        query_defaults=replace(config.query_defaults, display_timezone=display_timezone),
    )
    sdk = MagicMock()
    sdk.query_collected_data = AsyncMock(return_value=[_RECORD])
    sdk.get_consumer_status = AsyncMock(
        return_value=ConsumerStatus(True, True, "HB-C2W-9000-A", 1, 0, 0, 0)
    )
    return EdaMcpAdapter(sdk, config=config)


# ---------------------------------------------------------------------------
# resolve_display_timezone
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spec,expected_offset_hours",
    [
        ("+08:00", 8),
        ("UTC+8", 8),
        ("+8", 8),
        ("-05:30", -5.5),
        ("-0530", -5.5),
        ("UTC", 0),
        ("Z", 0),
    ],
)
def test_resolve_accepts_offsets_and_utc(spec: str, expected_offset_hours: float) -> None:
    tz = resolve_display_timezone(spec)
    assert tz is not None
    assert tz.utcoffset(_INSTANT).total_seconds() / 3600 == expected_offset_hours


@pytest.mark.parametrize("spec", [None, "", "   "])
def test_unset_means_leave_as_stored(spec: str | None) -> None:
    assert resolve_display_timezone(spec) is None


def test_local_resolves_to_a_real_zone() -> None:
    assert resolve_display_timezone("local") is not None


@pytest.mark.parametrize("spec", ["Bogus/Zone", "not a timezone", "+99:00"])
def test_bad_spec_is_rejected_rather_than_ignored(spec: str) -> None:
    # Silently shifting nothing would be the worst outcome: the agent would
    # keep quoting UTC and nobody would know why.
    with pytest.raises(ValueError):
        resolve_display_timezone(spec)


# ---------------------------------------------------------------------------
# record_to_dict
# ---------------------------------------------------------------------------


def test_record_to_dict_defaults_to_stored_value() -> None:
    assert record_to_dict(_RECORD)["equipment_time"] == "2026-09-15T10:22:05.007000+00:00"


def test_record_to_dict_renders_in_requested_zone() -> None:
    out = record_to_dict(_RECORD, tz=resolve_display_timezone("+08:00"))
    assert out["equipment_time"] == "2026-09-15T18:22:05.007000+08:00"


# ---------------------------------------------------------------------------
# adapter tool results
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_default_adapter_still_emits_utc() -> None:
    result = await _adapter(None).call_tool_with_audit("eda_query_collected_data")
    assert result["records"][0]["equipment_time"].endswith("+00:00")
    assert "timezone" not in result


@pytest.mark.asyncio
async def test_configured_zone_is_applied_to_every_timestamp() -> None:
    result = await _adapter("+08:00").call_tool_with_audit("eda_query_collected_data")
    record = result["records"][0]
    assert record["equipment_time"] == "2026-09-15T18:22:05.007000+08:00"
    assert record["received_at"] == "2026-09-15T18:22:05.007000+08:00"
    # Stated once so the caller need not infer it from the records.
    assert result["timezone"] == "+08:00"


@pytest.mark.asyncio
async def test_rendering_preserves_the_instant() -> None:
    utc = await _adapter(None).call_tool_with_audit("eda_query_collected_data")
    shifted = await _adapter("-05:00").call_tool_with_audit("eda_query_collected_data")
    assert datetime.fromisoformat(utc["records"][0]["equipment_time"]) == datetime.fromisoformat(
        shifted["records"][0]["equipment_time"]
    )
