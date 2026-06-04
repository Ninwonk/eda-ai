from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk.governance import ApprovalRequired
from web.controllers import DcpController


class _FakeGoverned:
    def __init__(self) -> None:
        self.define_calls: list[dict[str, object]] = []
        self.issued: list[tuple[str, str, dict[str, object]]] = []

    def issue_approval_token(self, operation: str, equipment_name: str, args: dict[str, object]):
        self.issued.append((operation, equipment_name, args))
        return SimpleNamespace(approval_id="approval-1")

    async def define_plan(self, **kwargs):
        self.define_calls.append(dict(kwargs))
        if kwargs.get("approval_token") is None:
            return ApprovalRequired(
                correlation_id="gov-1",
                operation="define_plan",
                risk_summary={"operation": "define_plan"},
            )
        return "plan-1"


@pytest.mark.asyncio
async def test_sdk_web_dcp_approval_executes_through_governed_facade() -> None:
    raw_sdk = MagicMock()
    raw_sdk.define_plan = AsyncMock()
    governed = _FakeGoverned()
    controller = DcpController(lambda: raw_sdk, lambda: governed)

    first = await controller.define_dcp(
        equipment_name="HB-C2W-9000-A",
        plan_name="OperatorPlan",
        parameters=["BondForce"],
        sampling_interval_seconds=1.0,
        auto_activate=False,
        request_id="req-1",
    )

    assert first["status"] == "ok"
    assert first["data"]["approval_required"] is True
    assert first["data"]["approval_token"] == "approval-1"
    assert governed.issued[0][0] == "define_plan"

    approved = await controller.approve_dcp_write(
        approval_token="approval-1",
        approved=True,
        original_call_args={},
        request_id="req-2",
    )

    assert approved["status"] == "ok"
    assert approved["data"]["plan_id"] == "plan-1"
    assert governed.define_calls[-1]["approval_token"] == "approval-1"
    raw_sdk.define_plan.assert_not_called()
