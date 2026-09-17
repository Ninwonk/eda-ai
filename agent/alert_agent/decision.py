"""LLM decision step (Pydantic AI).

Used only for policies whose ``decision.mode`` is ``llm_decide``. The model
sees the trigger snapshot and the policy, may call a read-only subset of the
EDA MCP tools to look at recent data, and must answer with an
``AlertDecisionOutput``. Everything else (cooldown, rate limits, delivery) is
decided in code.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel

logger = logging.getLogger(__name__)


class EvidenceItem(BaseModel):
    tool_name: str = Field(description="MCP tool that was called, or 'trigger_snapshot'.")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Arguments that were passed.")
    observation: str = Field(description="What the result showed, in one or two sentences with numbers.")


class AlertDecisionOutput(BaseModel):
    notify: bool = Field(description="True when a person should be told about this trigger now.")
    severity: Literal["info", "warning", "error", "critical"]
    summary: str = Field(max_length=300, description="One sentence for the notification subject line.")
    reasoning: str = Field(description="Why, referring to the evidence. Separate observations from inferences.")
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_recipients: list[str] = Field(
        default_factory=list,
        description="Subset of the policy's recipients that should receive this; empty = all of them.",
    )


@dataclass
class DecisionDeps:
    policy: dict[str, Any]
    trigger: dict[str, Any]


DECISION_INSTRUCTIONS = """\
You are the alert triage step for semiconductor equipment (SEMI EDA data). A user-defined alert
policy has just matched an incoming record on one equipment. Decide whether a person must be
notified now, and produce a structured decision.

Rules:
1. Base every conclusion on data. The trigger snapshot is one data point; when the policy's
   instructions or your own judgement need context, call the available read-only query tools
   (recent parameter values, events, exceptions, earlier decisions). Query only the equipment and
   the time window that matter; the policy suggests a window and parameters.
2. List every tool call you made in `evidence`, with the arguments and a numeric observation.
   If you used no tools, put one evidence item with tool_name "trigger_snapshot".
3. Keep observations (what the data shows), inferences (what it likely means) and the
   recommendation apart in `reasoning`.
4. When in doubt, notify: a missed real problem costs more than one extra message. Lower
   `confidence` instead of suppressing.
5. Never recommend recipients outside the policy's recipient list. Do not invent actions the
   policy does not allow; you only decide whether and how urgently to notify.
6. Answer with the structured output only.
"""


def build_model(model_name: str, fallback_name: str = "") -> Model | str:
    """Resolve the model string(s) from config into a Pydantic AI model."""
    if not fallback_name:
        return model_name
    from pydantic_ai.models import infer_model

    return FallbackModel(infer_model(model_name), infer_model(fallback_name))


def build_decision_agent(
    *,
    model: Model | str,
    mcp_url: str,
    headers: dict[str, str] | None,
    tool_allowlist: tuple[str, ...],
    toolsets: list[Any] | None = None,
) -> Agent[DecisionDeps, AlertDecisionOutput]:
    """Create the agent. Pass ``toolsets`` to replace the MCP toolset (tests)."""
    if toolsets is None:
        mcp = MCPToolset(mcp_url, headers=headers or None, id="eda")
        allowed = set(tool_allowlist)
        toolsets = [mcp.filtered(lambda ctx, tool_def: tool_def.name in allowed)]
    agent: Agent[DecisionDeps, AlertDecisionOutput] = Agent(
        model,
        output_type=AlertDecisionOutput,
        deps_type=DecisionDeps,
        instructions=DECISION_INSTRUCTIONS,
        toolsets=toolsets,
        retries=2,
        name="eda-alert-decision",
    )

    @agent.instructions
    def policy_context(ctx: RunContext[DecisionDeps]) -> str:
        policy = ctx.deps.policy
        decision = policy.get("decision") or {}
        action = policy.get("action") or {}
        lines = [
            f"Policy name: {policy.get('name')}",
            f"Equipment: {policy.get('equipment_name')}",
            f"Trigger definition: {json.dumps(policy.get('trigger'), ensure_ascii=False)}",
            f"Suggested context window: last {decision.get('context_window_minutes', 10)} minutes",
        ]
        if decision.get("context_parameters"):
            lines.append(f"Suggested parameters to inspect: {', '.join(decision['context_parameters'])}")
        if action.get("recipients"):
            lines.append(f"Allowed recipients: {', '.join(action['recipients'])}")
        if policy.get("natural_language_source"):
            lines.append(f"The user asked for this policy in their own words: \"{policy['natural_language_source']}\"")
        if decision.get("llm_instructions"):
            lines.append(f"User's judgement rules for this policy: {decision['llm_instructions']}")
        return "\n".join(lines)

    return agent


def trigger_prompt(trigger: dict[str, Any]) -> str:
    snapshot = json.dumps(trigger.get("snapshot") or {}, ensure_ascii=False, default=str)
    return (
        f"A trigger fired at {trigger.get('matched_at')} (equipment time {trigger.get('equipment_time')}).\n"
        f"Summary: {trigger.get('summary')}\n"
        f"Record class: {trigger.get('record_class')}\n"
        f"Record snapshot: {snapshot}\n\n"
        "Decide whether to notify."
    )


class DecisionRunner:
    """Runs the agent with a timeout and a per-minute budget."""

    def __init__(
        self,
        agent: Agent[DecisionDeps, AlertDecisionOutput],
        *,
        timeout_seconds: float,
        max_per_minute: int,
        concurrency: int,
        model_label: str,
    ) -> None:
        self._agent = agent
        self._timeout = timeout_seconds
        self._max_per_minute = max_per_minute
        self._semaphore = asyncio.Semaphore(max(1, concurrency))
        self._recent: list[float] = []
        self.model_label = model_label

    @property
    def agent(self) -> Agent[DecisionDeps, AlertDecisionOutput]:
        return self._agent

    def budget_available(self, now: float) -> bool:
        cutoff = now - 60.0
        self._recent = [t for t in self._recent if t >= cutoff]
        return len(self._recent) < self._max_per_minute

    async def decide(self, policy: dict[str, Any], trigger: dict[str, Any]) -> AlertDecisionOutput:
        loop = asyncio.get_running_loop()
        self._recent.append(loop.time())
        async with self._semaphore:
            result = await asyncio.wait_for(
                self._agent.run(trigger_prompt(trigger), deps=DecisionDeps(policy=policy, trigger=trigger)),
                timeout=self._timeout,
            )
        return result.output
