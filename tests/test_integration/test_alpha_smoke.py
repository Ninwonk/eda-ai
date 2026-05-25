from __future__ import annotations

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
    assert report["governance"]["enabled"] is True
    governance_decisions = report["governance"]["decisions"]
    assert "allowed" in governance_decisions
    assert governance_decisions["allowed"] >= 1
    assert report["security"]["simulator_profile"] == report["profile"]
