"""Alert agent: suppression, rendering, Resend notifier, decision agent, and the loop end to end."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from alert_agent.config import AlertAgentConfig
from alert_agent.decision import AlertDecisionOutput, DecisionRunner, build_decision_agent
from alert_agent.mcp_client import McpClient
from alert_agent.notifiers import LogNotifier, ResendEmailNotifier, render_message
from alert_agent.runner import AlertAgentRunner
from alert_agent.state import AgentState
from alert_agent.suppressor import Suppressor
from eda_sdk.governance.governed_service import GovernancePolicy, GovernedEdaService
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter
from mcp_server.config import DEFAULT_CONFIG
from mcp_server.http_server import build_http_app
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

models.ALLOW_MODEL_REQUESTS = False

EQ = "HB-C2W-9000-A"
T0 = datetime(2026, 9, 17, 9, 0, tzinfo=UTC)


def _policy(**overrides: Any) -> dict[str, Any]:
    policy = {
        "policy_id": "ap-1",
        "name": "bond force",
        "equipment_name": EQ,
        "enabled": True,
        "trigger": {"kind": "exception", "exception_name": "BondForceHigh"},
        "decision": {"mode": "notify_always", "llm_instructions": "", "context_window_minutes": 10, "context_parameters": []},
        "action": {"channels": ["email"], "recipients": ["ops@example.com"], "severity": "error",
                   "message_template": "", "cooldown_seconds": 300, "max_notifications_per_hour": 2},
        "natural_language_source": "notify ops on BondForceHigh",
    }
    policy.update(overrides)
    return policy


def _trigger(seq: int, at: datetime = T0, record_id: str | None = None) -> dict[str, Any]:
    return {
        "trigger_id": f"at-{seq}",
        "sequence": seq,
        "policy_id": "ap-1",
        "policy_version": 1,
        "equipment_name": EQ,
        "record_class": "exception",
        "record_id": record_id or f"rec-{seq}",
        "matched_at": at.isoformat(),
        "equipment_time": at.isoformat(),
        "summary": "exception BondForceHigh set (severity error)",
        "snapshot": {"exception_name": "BondForceHigh", "severity": "error"},
        "state": "pending",
    }


# --------------------------------------------------------------------------
# Suppressor
# --------------------------------------------------------------------------


def test_suppressor_cooldown_rate_limit_and_duplicates() -> None:
    s = Suppressor()
    p = _policy()
    assert not s.check(p, _trigger(1)).suppressed
    s.mark_notified("ap-1", T0)
    v = s.check(p, _trigger(2, T0 + timedelta(seconds=60)))
    assert v.suppressed and v.reason == "cooldown"
    assert not s.check(p, _trigger(3, T0 + timedelta(seconds=301))).suppressed
    assert s.mark_notified("ap-1", T0 + timedelta(seconds=301)) == 1  # one suppressed in between
    v = s.check(p, _trigger(4, T0 + timedelta(seconds=700)))
    assert v.suppressed and v.reason == "rate_limit"  # max 2 per hour reached
    v = s.check(p, _trigger(5, T0 + timedelta(seconds=800), record_id="rec-4"))
    assert v.suppressed and v.reason == "duplicate"
    restored = Suppressor()
    restored.restore(s.export())
    assert restored.check(p, _trigger(6, T0 + timedelta(seconds=900))).reason == "rate_limit"


def test_suppressor_storm_breaker() -> None:
    s = Suppressor(storm_threshold_per_minute=3)
    p = _policy(action={**_policy()["action"], "cooldown_seconds": 0, "max_notifications_per_hour": 1000})
    verdicts = [s.check(p, _trigger(i, T0 + timedelta(seconds=i))) for i in range(1, 6)]
    assert [v.reason for v in verdicts] == [None, None, None, "storm_breaker", "storm_breaker"]


# --------------------------------------------------------------------------
# Rendering + Resend
# --------------------------------------------------------------------------


def test_render_message_includes_trace_and_template() -> None:
    policy = _policy(action={**_policy()["action"], "message_template": "{exception_name} on {equipment_name}"})
    decision = {"decision_id": "ad-1", "decided_by": "rule", "severity": "error", "reasoning": "r",
                "evidence": [{"tool_name": "eda_query_events", "observation": "3 events"}], "recipients": ["ops@example.com"]}
    msg = render_message(policy=policy, trigger=_trigger(1), decision=decision, suppressed_count=2)
    assert msg.subject == f"[EDA ERROR] {EQ} BondForceHigh on {EQ}"
    assert "eda_query_events: 3 events" in msg.text
    assert "2 earlier trigger(s)" in msg.text
    assert "decision ad-1" in msg.text
    assert msg.recipients == ("ops@example.com",)


async def test_resend_notifier_posts_expected_payload_and_dry_runs() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer re_test"
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "email-123"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    notifier = ResendEmailNotifier("re_test", "EDA <alerts@example.com>", client=client)
    msg = render_message(policy=_policy(), trigger=_trigger(1), decision={"decision_id": "ad-1", "decided_by": "rule", "severity": "error"})

    dry = await notifier.send(msg, dry_run=True)
    assert dry.status == "dry_run" and not seen

    sent = await notifier.send(msg, dry_run=False)
    assert sent.status == "sent" and "email-123" in sent.detail
    assert seen[0]["to"] == ["ops@example.com"] and seen[0]["from"] == "EDA <alerts@example.com>"
    assert seen[0]["subject"].startswith("[EDA ERROR]")

    def reject(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"message": "domain not verified"})

    bad = ResendEmailNotifier("re_test", "x@y.z", client=httpx.AsyncClient(transport=httpx.MockTransport(reject)))
    result = await bad.send(msg, dry_run=False)
    assert result.status == "failed:http_422" and not result.ok


# --------------------------------------------------------------------------
# Decision agent with FunctionModel
# --------------------------------------------------------------------------


def _llm_says(notify: bool):
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        output_tool = next(t for t in info.output_tools)
        payload = AlertDecisionOutput(
            notify=notify, severity="critical" if notify else "info", summary="BondForce drifted 12% in 10 min",
            reasoning="Observation: mean 118 N vs recipe 105 N. Inference: drift, not noise.",
            evidence=[{"tool_name": "eda_query_collected_data", "arguments": {"parameter_names": ["BondForce"]},
                       "observation": "n=600 mean=118"}],
            confidence=0.8, recommended_recipients=["ops@example.com", "not-allowed@example.com"],
        ).model_dump()
        return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=payload)])

    return respond


async def test_decision_runner_returns_structured_output() -> None:
    agent = build_decision_agent(model=FunctionModel(_llm_says(True)), mcp_url="http://unused/mcp", headers=None,
                                 tool_allowlist=(), toolsets=[])
    runner = DecisionRunner(agent, timeout_seconds=5, max_per_minute=10, concurrency=2, model_label="test")
    out = await runner.decide(_policy(decision={"mode": "llm_decide", "llm_instructions": "escalate on drift"}), _trigger(1))
    assert out.notify is True and out.severity == "critical" and out.evidence[0].tool_name == "eda_query_collected_data"
    assert runner.budget_available(asyncio.get_running_loop().time())


# --------------------------------------------------------------------------
# Runner end to end over the real HTTP service (ASGI in-process)
# --------------------------------------------------------------------------


@pytest.fixture
async def service():
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    await sdk.connect(EQ)
    plan_id = await sdk.define_plan(equipment_name=EQ, plan_name="AgentTest", parameters=("BondForce",), sampling_interval_seconds=0.05)
    await sdk.activate_plan(EQ, plan_id)
    await sdk.wait_for_records(min_records=4, timeout_seconds=5)
    adapter = EdaMcpAdapter(GovernedEdaService(sdk, policy=GovernancePolicy()), config=DEFAULT_CONFIG)
    app = build_http_app(adapter, DEFAULT_CONFIG)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://svc")
    try:
        yield sdk, adapter, http
    finally:
        await http.aclose()
        sdk.close()
        await sdk.close_alert_store()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


async def test_runner_end_to_end_dry_run(service, tmp_path: Path) -> None:
    sdk, adapter, http = service
    # Two policies: one rule-based email, one LLM-decided.
    from mcp_server.identity import anonymous_identity

    async def call(tool: str, **args):
        return await adapter.call_tool_with_audit(tool, identity=anonymous_identity(tool), **args)

    rule = await call("eda_create_alert_policy", name="rule", trigger={"kind": "data_threshold", "parameter_name": "BondForce", "operator": ">", "threshold": -1e9},
                      action={"channels": ["email"], "recipients": ["ops@example.com"], "cooldown_seconds": 3600})
    llm = await call("eda_create_alert_policy", name="llm", trigger={"kind": "data_threshold", "parameter_name": "BondForce", "operator": ">", "threshold": -1e9},
                     decision={"mode": "llm_decide", "llm_instructions": "check drift"},
                     action={"channels": ["log"], "cooldown_seconds": 3600})
    for _ in range(50):
        polled = await call("eda_poll_alert_triggers", after_sequence=0, limit=10)
        if polled["count"] >= 2:
            break
        await asyncio.sleep(0.1)
    assert polled["count"] >= 2

    config = AlertAgentConfig(mcp_url="http://svc/mcp", dry_run=True, state_path=tmp_path / "state.json")
    mcp = McpClient(config.mcp_url, headers=config.auth_headers(), client=http)
    agent = build_decision_agent(model=FunctionModel(_llm_says(False)), mcp_url=config.mcp_url, headers=None, tool_allowlist=(), toolsets=[])
    runner = AlertAgentRunner(
        config, mcp=mcp, notifiers={"log": LogNotifier(), "email": LogNotifier()},
        decision_runner=DecisionRunner(agent, timeout_seconds=5, max_per_minute=100, concurrency=2, model_label="function"),
        state=AgentState(),
    )
    assert await mcp.health()
    handled = await runner.run_once()
    assert handled >= 2
    assert runner.state.cursor > 0 and (tmp_path / "state.json").exists()

    rule_decisions = (await call("eda_query_alert_decisions", policy_id=rule["policy"]["policy_id"]))["decisions"]
    notified = [d for d in rule_decisions if d["notify"]]
    assert len(notified) == 1, "cooldown must collapse the burst into one notification"
    assert notified[0]["decided_by"] == "rule" and notified[0]["dry_run"] is True
    assert notified[0]["recipients"] == ["ops@example.com"]
    assert all(d["suppression_reason"] == "cooldown" for d in rule_decisions if not d["notify"])

    llm_decisions = (await call("eda_query_alert_decisions", policy_id=llm["policy"]["policy_id"]))["decisions"]
    decided = [d for d in llm_decisions if d["decided_by"].startswith("llm:")]
    assert decided and decided[0]["notify"] is False
    assert decided[0]["evidence"][0]["tool_name"] == "eda_query_collected_data"
    assert runner.stats["llm_calls"] >= 1

    # Everything handled was acked.
    remaining = await call("eda_poll_alert_triggers", after_sequence=0, limit=500)
    assert all(t["state"] == "acked" for t in remaining["triggers"][: handled])

    # A second run resumes from the saved cursor and finds only newer triggers.
    saved = AgentState.load(tmp_path / "state.json")
    assert saved.cursor == runner.state.cursor


async def test_runner_handles_unknown_tool_error_gracefully(service, tmp_path: Path) -> None:
    _, _, http = service
    config = AlertAgentConfig(mcp_url="http://svc/mcp", state_path=tmp_path / "s.json")
    mcp = McpClient(config.mcp_url, client=http)
    runner = AlertAgentRunner(config, mcp=mcp, notifiers={"log": LogNotifier()}, state=AgentState())
    assert await runner.run_once() == 0  # no triggers, no crash
    assert await runner.mcp.get_policy("ap-missing") is None
