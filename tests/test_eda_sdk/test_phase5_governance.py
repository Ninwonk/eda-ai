from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from eda_sdk import (
    export_contract_fixture_set,
    get_conformance_status,
    get_sdk_contract_info,
)
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.errors import EdaApprovalRequiredError, EdaPolicyDeniedError, EdaRateLimitedError
from eda_sdk.governance import (
    ApprovalRequired,
    CallerIdentity,
    GovernancePolicy,
    GovernedEdaService,
    InMemoryApprovalProvider,
    WindowRateLimiter,
)
from eda_sdk.models.connection import ConnectionState
from eda_sdk.models.records import DataQuery, PlanDefinition
from eda_sdk.runtime.connection_registry import ConnectionRegistry


def _make_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.define_plan = AsyncMock(
        return_value=PlanDefinition("plan-1", "TestPlan", DEFAULT_EQUIPMENT_NAME, ("BondForce",), 1.0)
    )
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.connect = AsyncMock()
    sdk.get_runtime_status = AsyncMock(return_value={})
    sdk.close = MagicMock()
    sdk._registry = ConnectionRegistry()
    return sdk


@pytest.mark.asyncio
async def test_approval_token_rejects_scope_mismatch() -> None:
    sdk = _make_sdk()
    caller = CallerIdentity(caller_id="user-1", user_id="user-1")
    provider = InMemoryApprovalProvider()
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(require_approval_for_dcp_write=True),
        approval_provider=provider,
        caller=caller,
    )
    request = governed.build_approval_request(
        "define_plan",
        DEFAULT_EQUIPMENT_NAME,
        {
            "plan_name": "TestPlan",
            "parameters": ["BondForce"],
            "sampling_interval_seconds": 1.0,
        },
        caller,
    )
    token = provider.issue(request)

    with pytest.raises(EdaApprovalRequiredError) as exc_info:
        await governed.define_plan(
            "TestPlan",
            ("ChuckTemp",),
            1.0,
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            approval_token=token,
        )

    assert "argument_hash" in exc_info.value.risk_summary["mismatches"]
    sdk.define_plan.assert_not_called()
    assert governed.get_audit_events()[-1].decision == "approval_required"


@pytest.mark.asyncio
async def test_approval_token_expiry_and_reuse_are_rejected() -> None:
    caller = CallerIdentity(caller_id="user-1")

    expired_sdk = _make_sdk()
    expired_provider = InMemoryApprovalProvider()
    expired_governed = GovernedEdaService(
        expired_sdk,
        policy=GovernancePolicy(require_approval_for_dcp_write=True),
        approval_provider=expired_provider,
        caller=caller,
    )
    args = {
        "plan_name": "TestPlan",
        "parameters": ["BondForce"],
        "sampling_interval_seconds": 1.0,
    }
    expired_request = expired_governed.build_approval_request(
        "define_plan", DEFAULT_EQUIPMENT_NAME, args, caller
    )
    expired_token = expired_provider.issue(expired_request, ttl_seconds=-1)

    with pytest.raises(EdaApprovalRequiredError):
        await expired_governed.define_plan(
            "TestPlan",
            ("BondForce",),
            1.0,
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            approval_token=expired_token,
        )
    expired_sdk.define_plan.assert_not_called()

    reuse_sdk = _make_sdk()
    reuse_provider = InMemoryApprovalProvider()
    reuse_governed = GovernedEdaService(
        reuse_sdk,
        policy=GovernancePolicy(require_approval_for_dcp_write=True),
        approval_provider=reuse_provider,
        caller=caller,
    )
    reuse_request = reuse_governed.build_approval_request(
        "define_plan", DEFAULT_EQUIPMENT_NAME, args, caller
    )
    reuse_token = reuse_provider.issue(reuse_request, execution_count=1)

    await reuse_governed.define_plan(
        "TestPlan",
        ("BondForce",),
        1.0,
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        approval_token=reuse_token,
    )
    with pytest.raises(EdaApprovalRequiredError):
        await reuse_governed.define_plan(
            "TestPlan",
            ("BondForce",),
            1.0,
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            approval_token=reuse_token,
        )
    assert reuse_sdk.define_plan.await_count == 1


@pytest.mark.asyncio
async def test_rate_limit_blocks_and_audits() -> None:
    sdk = _make_sdk()
    governed = GovernedEdaService(
        sdk,
        rate_limiter=WindowRateLimiter(max_calls=1, window_seconds=60.0),
        caller=CallerIdentity(caller_id="user-1"),
    )

    await governed.query_collected_data(DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))
    with pytest.raises(EdaRateLimitedError):
        await governed.query_collected_data(DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))

    assert governed.get_audit_events()[-1].decision == "rate_limited"
    assert sdk.query_collected_data.await_count == 1


@pytest.mark.asyncio
async def test_audit_redacts_secrets() -> None:
    sdk = _make_sdk()
    governed = GovernedEdaService(sdk)

    await governed.connect(DEFAULT_EQUIPMENT_NAME, "principal", "plain-password")

    payload = json.dumps(governed.get_audit_events()[0].details)
    assert "plain-password" not in payload
    assert "<redacted>" in payload


@pytest.mark.asyncio
async def test_degraded_read_only_blocks_write_but_allows_read() -> None:
    sdk = _make_sdk()
    sdk._registry.register(DEFAULT_EQUIPMENT_NAME)
    sdk._registry.update_state(DEFAULT_EQUIPMENT_NAME, ConnectionState.DEGRADED_READ_ONLY)
    governed = GovernedEdaService(
        sdk,
        policy=GovernancePolicy(require_approval_for_dcp_write=False),
    )

    await governed.query_collected_data(DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))
    assert governed.get_audit_events()[-1].details["local_only"] is True

    with pytest.raises(EdaPolicyDeniedError):
        await governed.define_plan(
            "TestPlan",
            ("BondForce",),
            1.0,
            equipment_name=DEFAULT_EQUIPMENT_NAME,
        )

    assert governed.get_audit_events()[-1].decision == "degraded_read_only"
    assert sdk.define_plan.await_count == 0


def test_contract_info_status_and_fixture_export(tmp_path) -> None:
    info = get_sdk_contract_info()
    assert info["sdk_contract_fixture_version"] == "2026-05-20.phase5"
    assert {"domain", "error", "governance", "profile", "replay"} <= set(info["fixture_categories"])

    status = get_conformance_status()
    assert status["status"] == "alpha_internal_evidence"
    assert status["scope"] == "simulator-backed local validation"
    assert status["evidence"]["governed_facade"]["result"] is True

    written = export_contract_fixture_set(tmp_path)
    assert {"manifest", "domain", "error", "governance", "profile", "replay"} == set(written)
    governance = json.loads((tmp_path / "governance.json").read_text(encoding="utf-8"))
    assert governance["approval_required"]["decision"] == "approval_required"
    assert governance["degraded_read_only"]["equipment_state"] == "DEGRADED_READ_ONLY"


@pytest.mark.asyncio
async def test_sdk_error_is_audited() -> None:
    sdk = _make_sdk()
    sdk.query_collected_data = AsyncMock(side_effect=RuntimeError("backend unavailable"))
    governed = GovernedEdaService(sdk)

    with pytest.raises(RuntimeError, match="backend unavailable"):
        await governed.query_collected_data(DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME))

    event = governed.get_audit_events()[-1]
    assert event.decision == "sdk_error"
    assert event.details["error_type"] == "RuntimeError"
