from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from tools.alpha_smoke import run_smoke


@pytest.mark.asyncio
async def test_alpha_smoke_report_passes() -> None:
    report = await run_smoke(
        min_data_records=4,
        min_event_records=1,
        min_exception_records=1,
        timeout_seconds=4.0,
    )

    assert report["status"] == "pass", report
    assert report["records"]["data"] >= 4
    assert report["records"]["events"] >= 1
    assert report["records"]["exceptions"] >= 1
    assert report["mcp_queries"] == {
        "data": "pass",
        "events": "pass",
        "exceptions": "pass",
    }
    gov = report["governance"]
    assert gov["enabled"] is True
    governance_decisions = gov["decisions"]
    assert "allowed" in governance_decisions
    assert governance_decisions["allowed"] >= 1
    assert gov["approval_required_triggered"] is True, (
        "Smoke report must show that approval_required was triggered; "
        "ensure the governance write probe fires correctly."
    )
    assert report["security"]["simulator_profile"] == report["profile"]
    assert report["errors"] == [], report["errors"]


@pytest.mark.asyncio
async def test_alpha_smoke_failing_governance_probe_sets_fail_status() -> None:
    """Status must remain 'fail' when the governance probe does not satisfy all gates."""

    _failing_gov: dict[str, Any] = {
        "enabled": True,
        "tool_calls_total": 1,
        "decisions": {
            "allowed": 1,
            "denied": 0,
            "approval_required": 0,   # <-- gate not met
            "rate_limited": 0,
            "error": 0,
        },
        "allowed_query_ok": True,
        "approval_required_triggered": False,  # <-- gate not met
        "recent_events": [],
    }

    with patch(
        "tools.alpha_smoke._run_governance_probe",
        new=AsyncMock(return_value=_failing_gov),
    ):
        report = await run_smoke(
            min_data_records=4,
            min_event_records=1,
            min_exception_records=1,
            timeout_seconds=4.0,
        )

    assert report["status"] == "fail", (
        "Status should be 'fail' when approval_required_triggered is False"
    )
    assert any("approval_required" in err for err in report["errors"]), (
        f"Expected an approval_required governance error; got: {report['errors']}"
    )
    assert report["governance"]["approval_required_triggered"] is False


@pytest.mark.asyncio
async def test_alpha_smoke_disabled_governance_sets_fail_status() -> None:
    """Status must remain 'fail' when governance is not enabled."""

    _disabled_gov: dict[str, Any] = {
        "enabled": False,
        "tool_calls_total": 0,
        "decisions": {
            "allowed": 0,
            "denied": 0,
            "approval_required": 0,
            "rate_limited": 0,
            "error": 0,
        },
        "allowed_query_ok": False,
        "approval_required_triggered": False,
        "recent_events": [],
    }

    with patch(
        "tools.alpha_smoke._run_governance_probe",
        new=AsyncMock(return_value=_disabled_gov),
    ):
        report = await run_smoke(
            min_data_records=4,
            min_event_records=1,
            min_exception_records=1,
            timeout_seconds=4.0,
        )

    assert report["status"] == "fail"
    assert any("governance not enabled" in err for err in report["errors"]), report["errors"]
