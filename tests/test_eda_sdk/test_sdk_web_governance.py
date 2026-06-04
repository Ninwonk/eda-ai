from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk.governance import ApprovalRequired
from eda_sdk.models.records import PlanStatus
from web.controllers import DcpController


class _FakeGoverned:
    def __init__(self) -> None:
        self.define_calls: list[dict[str, object]] = []
        self.activate_calls: list[dict[str, object]] = []
        self.issued: list[tuple[str, str, dict[str, object]]] = []

    def issue_approval_token(self, operation: str, equipment_name: str, args: dict[str, object]):
        self.issued.append((operation, equipment_name, args))
        return SimpleNamespace(approval_id=f"approval-{len(self.issued)}")

    async def define_plan(self, **kwargs):
        self.define_calls.append(dict(kwargs))
        if kwargs.get("approval_token") is None:
            return ApprovalRequired(
                correlation_id="gov-1",
                operation="define_plan",
                risk_summary={"operation": "define_plan"},
            )
        return "plan-1"

    async def activate_plan(self, equipment_name, plan_id, approval_token=None):
        self.activate_calls.append(
            {
                "equipment_name": equipment_name,
                "plan_id": plan_id,
                "approval_token": approval_token,
            }
        )
        if approval_token is None:
            return ApprovalRequired(
                correlation_id="gov-2",
                operation="activate_plan",
                risk_summary={"operation": "activate_plan"},
            )
        return PlanStatus(equipment_name, plan_id, "ACTIVE", datetime.now(UTC))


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


@pytest.mark.asyncio
async def test_sdk_web_dcp_auto_activate_returns_follow_up_activation_approval() -> None:
    raw_sdk = MagicMock()
    governed = _FakeGoverned()
    controller = DcpController(lambda: raw_sdk, lambda: governed)

    first = await controller.define_dcp(
        equipment_name="HB-C2W-9000-A",
        plan_name="OperatorPlan",
        parameters=["BondForce"],
        sampling_interval_seconds=1.0,
        auto_activate=True,
        request_id="req-1",
    )

    assert first["status"] == "ok"
    assert first["data"]["approval_required"] is True
    assert first["data"]["approval_token"] == "approval-1"

    approved_define = await controller.approve_dcp_write(
        approval_token="approval-1",
        approved=True,
        original_call_args={},
        request_id="req-2",
    )

    assert approved_define["status"] == "ok"
    assert approved_define["data"]["plan_id"] == "plan-1"
    assert approved_define["data"]["active"] is False
    assert approved_define["data"]["activation_approval_required"] is True
    assert approved_define["data"]["activation_approval_token"] == "approval-2"

    approved_activation = await controller.approve_dcp_write(
        approval_token="approval-2",
        approved=True,
        original_call_args={},
        request_id="req-3",
    )

    assert approved_activation["status"] == "ok"
    assert approved_activation["data"]["plan_id"] == "plan-1"
    assert approved_activation["data"]["active"] is True
    assert governed.activate_calls[-1]["approval_token"] == "approval-2"


@pytest.mark.asyncio
async def test_sdk_web_dcp_activate_approval_executes_and_returns_active_status() -> None:
    raw_sdk = MagicMock()
    governed = _FakeGoverned()
    controller = DcpController(lambda: raw_sdk, lambda: governed)

    first = await controller.activate_dcp(
        equipment_name="HB-C2W-9000-A",
        plan_id="plan-1",
        request_id="req-1",
    )

    assert first["status"] == "ok"
    assert first["data"]["approval_required"] is True
    assert first["data"]["approval_token"] == "approval-1"
    assert governed.issued[0][0] == "activate_plan"

    approved = await controller.approve_dcp_write(
        approval_token="approval-1",
        approved=True,
        original_call_args={},
        request_id="req-2",
    )

    assert approved["status"] == "ok"
    assert approved["data"]["approved"] is True
    assert approved["data"]["plan_id"] == "plan-1"
    assert approved["data"]["equipment_name"] == "HB-C2W-9000-A"
    assert approved["data"]["state"] == "ACTIVE"
    assert approved["data"]["active"] is True
    assert governed.activate_calls[-1]["approval_token"] == "approval-1"
