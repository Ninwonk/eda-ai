"""Alert policy validation.

Errors block the policy; warnings are returned to the caller (and, through the
MCP tool, relayed to the person creating the policy). A name that is absent
from the E125 metadata is a *warning*, not an error: the reference scenarios
emit a few event and exception names the equipment model does not declare,
and a vendor's metadata can lag its firmware the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from eda_sdk.alerting.models import (
    CHANNELS,
    DECISION_MODES,
    EXCEPTION_STATES,
    SEVERITY_ORDER,
    THRESHOLD_OPERATORS,
    TRIGGER_KINDS,
    AlertPolicy,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class MetadataCatalogue:
    """Names the equipment declares; empty sets mean "unknown, skip the check"."""

    events: frozenset[str] = frozenset()
    exceptions: frozenset[str] = frozenset()
    parameters: frozenset[str] = frozenset()


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_policy(policy: AlertPolicy, catalogue: MetadataCatalogue | None = None) -> ValidationResult:
    result = ValidationResult()
    cat = catalogue or MetadataCatalogue()
    trig = policy.trigger

    if not policy.name.strip():
        result.errors.append("name must not be empty")
    if not policy.equipment_name.strip():
        result.errors.append("equipment_name must not be empty")

    if trig.kind not in TRIGGER_KINDS:
        result.errors.append(f"trigger.kind must be one of {list(TRIGGER_KINDS)}, got {trig.kind!r}")
    elif trig.kind == "event":
        if not trig.event_name:
            result.errors.append("trigger.event_name is required for kind 'event'")
        elif cat.events and trig.event_name not in cat.events:
            result.warnings.append(
                f"event {trig.event_name!r} is not declared in the equipment metadata; "
                "the policy will only fire if the equipment emits it anyway"
            )
    elif trig.kind == "exception":
        if trig.state not in EXCEPTION_STATES:
            result.errors.append(f"trigger.state must be one of {list(EXCEPTION_STATES)}, got {trig.state!r}")
        if trig.severity_min is not None and trig.severity_min not in SEVERITY_ORDER:
            result.errors.append(
                f"trigger.severity_min must be one of {list(SEVERITY_ORDER)}, got {trig.severity_min!r}"
            )
        if trig.exception_name and cat.exceptions and trig.exception_name not in cat.exceptions:
            result.warnings.append(
                f"exception {trig.exception_name!r} is not declared in the equipment metadata; "
                "the policy will only fire if the equipment raises it anyway"
            )
        if not trig.exception_name and trig.severity_min is None:
            result.warnings.append("exception trigger matches every alarm; consider exception_name or severity_min")
    elif trig.kind == "data_threshold":
        if not trig.parameter_name:
            result.errors.append("trigger.parameter_name is required for kind 'data_threshold'")
        elif cat.parameters and trig.parameter_name not in cat.parameters:
            result.warnings.append(
                f"parameter {trig.parameter_name!r} is not declared in the equipment metadata"
            )
        if trig.operator not in THRESHOLD_OPERATORS:
            result.errors.append(
                f"trigger.operator must be one of {list(THRESHOLD_OPERATORS)}, got {trig.operator!r}"
            )
        if trig.threshold is None:
            result.errors.append("trigger.threshold is required for kind 'data_threshold'")
        if trig.operator in ("outside", "inside"):
            if trig.threshold_high is None:
                result.errors.append(f"trigger.threshold_high is required for operator {trig.operator!r}")
            elif trig.threshold is not None and trig.threshold_high < trig.threshold:
                result.errors.append("trigger.threshold_high must be >= trigger.threshold")
        if trig.sustain_seconds < 0:
            result.errors.append("trigger.sustain_seconds must be >= 0")

    dec = policy.decision
    if dec.mode not in DECISION_MODES:
        result.errors.append(f"decision.mode must be one of {list(DECISION_MODES)}, got {dec.mode!r}")
    if dec.context_window_minutes <= 0:
        result.errors.append("decision.context_window_minutes must be > 0")
    if dec.mode == "llm_decide" and not dec.llm_instructions.strip():
        result.warnings.append(
            "decision.mode is llm_decide without llm_instructions; the agent will use its default judgement"
        )

    act = policy.action
    if not act.channels:
        result.errors.append("action.channels must not be empty")
    for channel in act.channels:
        if channel not in CHANNELS:
            result.errors.append(f"action.channels contains unknown channel {channel!r}; allowed: {list(CHANNELS)}")
    if "email" in act.channels:
        if not act.recipients:
            result.errors.append("action.recipients is required when 'email' is in action.channels")
        for address in act.recipients:
            if not _EMAIL_RE.match(address):
                result.errors.append(f"action.recipients contains an invalid email address {address!r}")
    if act.severity not in SEVERITY_ORDER:
        result.errors.append(f"action.severity must be one of {list(SEVERITY_ORDER)}, got {act.severity!r}")
    if act.cooldown_seconds < 0:
        result.errors.append("action.cooldown_seconds must be >= 0")
    if act.max_notifications_per_hour <= 0:
        result.errors.append("action.max_notifications_per_hour must be > 0")
    if act.channels == ("log",) and dec.mode != "log_only":
        result.warnings.append(
            "action.channels is only 'log': decisions are recorded but nobody is notified"
        )
    return result
