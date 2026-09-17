"""The alert agent main loop: poll -> suppress -> decide -> notify -> record -> ack."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from alert_agent.config import AlertAgentConfig
from alert_agent.decision import AlertDecisionOutput, DecisionRunner, build_decision_agent, build_model
from alert_agent.mcp_client import McpClient, McpToolError
from alert_agent.notifiers import DeliveryResult, LogNotifier, Notifier, ResendEmailNotifier, render_message
from alert_agent.state import AgentState
from alert_agent.suppressor import Suppressor

logger = logging.getLogger(__name__)


def _new_decision_id() -> str:
    return f"ad-{uuid.uuid4().hex[:12]}"


class AlertAgentRunner:
    def __init__(
        self,
        config: AlertAgentConfig,
        *,
        mcp: McpClient | None = None,
        notifiers: dict[str, Notifier] | None = None,
        decision_runner: DecisionRunner | None = None,
        suppressor: Suppressor | None = None,
        state: AgentState | None = None,
    ) -> None:
        self.config = config
        self.mcp = mcp or McpClient(config.mcp_url, headers=config.auth_headers())
        self.notifiers: dict[str, Notifier] = notifiers or self._default_notifiers()
        self.decision_runner = decision_runner
        self.suppressor = suppressor or Suppressor()
        self.state = state or AgentState.load(config.state_path)
        self.suppressor.restore(self.state.suppressor)
        self._policy_cache: dict[tuple[str, int], dict[str, Any]] = {}
        self._stop = asyncio.Event()
        self.stats = {"polled": 0, "notified": 0, "suppressed": 0, "llm_calls": 0, "errors": 0}

    # -- setup -----------------------------------------------------------------

    def _default_notifiers(self) -> dict[str, Notifier]:
        return {
            "log": LogNotifier(),
            "email": ResendEmailNotifier(
                self.config.resend_api_key, self.config.email_from, base_url=self.config.resend_base_url
            ),
        }

    def ensure_decision_runner(self) -> DecisionRunner:
        if self.decision_runner is None:
            agent = build_decision_agent(
                model=build_model(self.config.model, self.config.fallback_model),
                mcp_url=self.config.mcp_url,
                headers=self.config.auth_headers(),
                tool_allowlist=self.config.llm_tool_allowlist,
            )
            self.decision_runner = DecisionRunner(
                agent,
                timeout_seconds=self.config.llm_timeout_seconds,
                max_per_minute=self.config.max_llm_per_minute,
                concurrency=self.config.llm_concurrency,
                model_label=self.config.model,
            )
        return self.decision_runner

    def request_stop(self) -> None:
        self._stop.set()

    # -- main loop -------------------------------------------------------------

    async def run_forever(self) -> None:
        interval = self.config.poll_interval_seconds
        while not self._stop.is_set():
            try:
                processed = await self.run_once()
                interval = (
                    self.config.poll_interval_seconds
                    if processed
                    else min(interval * 1.5, self.config.poll_max_interval_seconds)
                )
            except (httpx.HTTPError, McpToolError) as exc:
                self.stats["errors"] += 1
                logger.warning("MCP service unreachable or refused (%s); retrying in %.0fs", exc, self.config.poll_max_interval_seconds)
                interval = self.config.poll_max_interval_seconds
            except Exception:
                self.stats["errors"] += 1
                logger.exception("alert agent loop iteration failed")
                interval = self.config.poll_max_interval_seconds
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass

    async def run_once(self) -> int:
        """Process one poll batch; returns how many triggers were handled."""
        result = await self.mcp.poll_triggers(self.state.cursor, self.config.poll_batch_size, self.config.equipment_name)
        triggers = result.get("triggers") or []
        if not triggers:
            return 0
        self.stats["polled"] += len(triggers)
        handled: list[str] = []
        for trigger in triggers:
            try:
                await self.handle_trigger(trigger)
            except Exception:
                self.stats["errors"] += 1
                logger.exception("trigger %s could not be processed", trigger.get("trigger_id"))
            handled.append(str(trigger["trigger_id"]))
            self.state.cursor = max(self.state.cursor, int(trigger["sequence"]))
        try:
            await self.mcp.ack_triggers(handled)
        except McpToolError as exc:
            logger.warning("ack failed for %d triggers: %s", len(handled), exc)
        self.state.processed_total += len(handled)
        self.state.suppressor = self.suppressor.export()
        self.state.save(self.config.state_path)
        return len(handled)

    # -- per trigger -------------------------------------------------------------

    async def _policy_for(self, trigger: dict[str, Any]) -> dict[str, Any] | None:
        key = (str(trigger["policy_id"]), int(trigger.get("policy_version") or 0))
        cached = self._policy_cache.get(key)
        if cached is not None:
            return cached
        policy = await self.mcp.get_policy(key[0])
        if policy is not None:
            self._policy_cache[key] = policy
        return policy

    async def handle_trigger(self, trigger: dict[str, Any]) -> dict[str, Any]:
        policy = await self._policy_for(trigger)
        now = datetime.now(UTC)
        base = {
            "decision_id": _new_decision_id(),
            "trigger_id": trigger["trigger_id"],
            "policy_id": trigger["policy_id"],
            "equipment_name": trigger["equipment_name"],
            "decided_at": now.isoformat(),
            "dry_run": self.config.dry_run,
            "channels": [],
            "recipients": [],
            "evidence": [],
            "delivery_status": "skipped",
        }
        if policy is None:
            decision = {**base, "decided_by": "rule", "notify": False, "severity": "info",
                        "summary": trigger.get("summary", ""), "reasoning": "policy no longer exists",
                        "suppression_reason": "policy_deleted"}
            return await self._record(decision)
        if not policy.get("enabled", True):
            decision = {**base, "decided_by": "rule", "notify": False, "severity": "info",
                        "summary": trigger.get("summary", ""), "reasoning": "policy is disabled",
                        "suppression_reason": "policy_disabled"}
            return await self._record(decision)

        action = policy.get("action") or {}
        mode = (policy.get("decision") or {}).get("mode", "notify_always")
        severity = str(action.get("severity") or "warning")

        verdict = self.suppressor.check(policy, trigger)
        if verdict.suppressed:
            self.stats["suppressed"] += 1
            decision = {**base, "decided_by": "suppressed", "notify": False, "severity": severity,
                        "summary": trigger.get("summary", ""), "reasoning": verdict.detail,
                        "suppression_reason": verdict.reason}
            return await self._record(decision)

        if mode == "log_only":
            decision = {**base, "decided_by": "rule", "notify": False, "severity": severity,
                        "summary": trigger.get("summary", ""), "reasoning": "policy is log_only"}
            return await self._record(decision)

        if mode == "llm_decide":
            decision = await self._llm_decision(policy, trigger, base, severity)
        else:
            decision = {**base, "decided_by": "rule", "notify": True, "severity": severity,
                        "summary": trigger.get("summary", ""),
                        "reasoning": "policy mode notify_always: every non-suppressed trigger is notified",
                        "evidence": [{"tool_name": "trigger_snapshot", "arguments": {},
                                      "observation": str(trigger.get("summary", ""))}]}

        if decision["notify"]:
            decision = await self._notify(policy, trigger, decision)
        return await self._record(decision)

    async def _llm_decision(
        self, policy: dict[str, Any], trigger: dict[str, Any], base: dict[str, Any], severity: str
    ) -> dict[str, Any]:
        runner = self.ensure_decision_runner()
        loop = asyncio.get_running_loop()
        if not runner.budget_available(loop.time()):
            self.stats["suppressed"] += 1
            return {**base, "decided_by": "rule", "notify": True, "severity": severity,
                    "summary": trigger.get("summary", ""),
                    "reasoning": "LLM budget exhausted this minute; notified by rule instead",
                    "suppression_reason": None, "confidence": 0.5}
        self.stats["llm_calls"] += 1
        try:
            output: AlertDecisionOutput = await runner.decide(policy, trigger)
        except asyncio.TimeoutError:
            return {**base, "decided_by": f"llm:{runner.model_label}", "notify": True, "severity": severity,
                    "summary": trigger.get("summary", ""),
                    "reasoning": "llm_timeout: the model did not answer in time; notified by rule", "confidence": 0.5}
        except Exception as exc:
            logger.exception("LLM decision failed for trigger %s", trigger.get("trigger_id"))
            return {**base, "decided_by": f"llm:{runner.model_label}", "notify": True, "severity": severity,
                    "summary": trigger.get("summary", ""),
                    "reasoning": f"llm_error:{type(exc).__name__}; notified by rule", "confidence": 0.5}
        allowed = list((policy.get("action") or {}).get("recipients") or [])
        recipients = [r for r in output.recommended_recipients if r in allowed] or allowed
        return {
            **base,
            "decided_by": f"llm:{runner.model_label}",
            "notify": output.notify,
            "severity": output.severity,
            "summary": output.summary,
            "reasoning": output.reasoning,
            "evidence": [item.model_dump() for item in output.evidence],
            "confidence": output.confidence,
            "recipients": recipients,
        }

    async def _notify(self, policy: dict[str, Any], trigger: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
        action = policy.get("action") or {}
        channels = list(action.get("channels") or ["log"])
        if not decision.get("recipients"):
            decision["recipients"] = list(action.get("recipients") or [])
        matched_at = datetime.fromisoformat(trigger["matched_at"])
        suppressed_before = self.suppressor.mark_notified(policy["policy_id"], matched_at)
        message = render_message(policy=policy, trigger=trigger, decision=decision, suppressed_count=suppressed_before)
        results: list[DeliveryResult] = []
        for channel in channels:
            notifier = self.notifiers.get(channel)
            if notifier is None:
                results.append(DeliveryResult(channel, "failed:unknown_channel"))
                continue
            try:
                results.append(await notifier.send(message, dry_run=self.config.dry_run))
            except Exception as exc:
                logger.exception("notifier %s failed", channel)
                results.append(DeliveryResult(channel, f"failed:{type(exc).__name__}"))
        decision["channels"] = channels
        decision["delivery_status"] = ";".join(f"{r.channel}={r.status}" for r in results)
        if any(r.ok for r in results):
            self.stats["notified"] += 1
        return decision

    async def _record(self, decision: dict[str, Any]) -> dict[str, Any]:
        try:
            await self.mcp.record_decision(decision)
        except McpToolError as exc:
            logger.warning("could not record decision %s: %s", decision.get("decision_id"), exc)
        return decision

    async def aclose(self) -> None:
        await self.mcp.aclose()
        email = self.notifiers.get("email")
        if isinstance(email, ResendEmailNotifier):
            await email.aclose()
