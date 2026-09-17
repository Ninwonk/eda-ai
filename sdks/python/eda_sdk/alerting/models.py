"""Alert policy domain models.

An *alert policy* says which incoming record should raise a trigger, how that
trigger should be decided (by rule or by an LLM) and how the decision should
be delivered. Policies are created by people through an MCP client, matched
inside the SDK as records arrive, and consumed by the alert agent process.

Everything here is a frozen dataclass so ``record_to_dict`` renders it the
same way it renders the collection records.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

TriggerKind = Literal["event", "exception", "data_threshold"]
DecisionMode = Literal["notify_always", "llm_decide", "log_only"]
ThresholdOperator = Literal[">", ">=", "<", "<=", "==", "!=", "outside", "inside"]

TRIGGER_KINDS: tuple[str, ...] = ("event", "exception", "data_threshold")
DECISION_MODES: tuple[str, ...] = ("notify_always", "llm_decide", "log_only")
THRESHOLD_OPERATORS: tuple[str, ...] = (">", ">=", "<", "<=", "==", "!=", "outside", "inside")
CHANNELS: tuple[str, ...] = ("log", "email")
EXCEPTION_STATES: tuple[str, ...] = ("set", "cleared", "any")
SEVERITY_ORDER: dict[str, int] = {"info": 0, "warning": 1, "error": 2, "critical": 3}


def new_policy_id() -> str:
    return f"ap-{uuid.uuid4().hex[:12]}"


def new_trigger_id() -> str:
    return f"at-{uuid.uuid4().hex[:12]}"


def new_decision_id() -> str:
    return f"ad-{uuid.uuid4().hex[:12]}"


@dataclass(frozen=True)
class AlertTriggerSpec:
    """What has to arrive for the policy to fire.

    Only the fields relevant to ``kind`` are read; the rest stay at their
    defaults. Validation lives in :mod:`eda_sdk.alerting.validator`.
    """

    kind: str
    # kind == "event"
    event_name: str | None = None
    attribute_filters: dict[str, str] = field(default_factory=dict)
    # kind == "exception"
    exception_name: str | None = None
    severity_min: str | None = None
    state: str = "set"
    # kind == "data_threshold"
    parameter_name: str | None = None
    operator: str | None = None
    threshold: float | None = None
    threshold_high: float | None = None
    sustain_seconds: float = 0.0


@dataclass(frozen=True)
class AlertDecisionConfig:
    mode: str = "notify_always"
    llm_instructions: str = ""
    context_window_minutes: int = 10
    context_parameters: tuple[str, ...] = ()


@dataclass(frozen=True)
class AlertActionConfig:
    channels: tuple[str, ...] = ("log",)
    recipients: tuple[str, ...] = ()
    severity: str = "warning"
    message_template: str = ""
    cooldown_seconds: int = 300
    max_notifications_per_hour: int = 12


@dataclass(frozen=True)
class AlertPolicy:
    policy_id: str
    name: str
    equipment_name: str
    trigger: AlertTriggerSpec
    decision: AlertDecisionConfig = field(default_factory=AlertDecisionConfig)
    action: AlertActionConfig = field(default_factory=AlertActionConfig)
    description: str = ""
    enabled: bool = True
    natural_language_source: str = ""
    created_by: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int = 1


@dataclass(frozen=True)
class AlertTrigger:
    """One policy match against one incoming record."""

    trigger_id: str
    sequence: int
    policy_id: str
    policy_version: int
    equipment_name: str
    record_class: str
    record_id: str
    matched_at: datetime
    equipment_time: datetime
    summary: str
    snapshot: dict[str, Any] = field(default_factory=dict)
    state: str = "pending"


@dataclass(frozen=True)
class AlertDecision:
    """What the agent decided to do about a trigger, and what happened."""

    decision_id: str
    trigger_id: str
    policy_id: str
    equipment_name: str
    decided_at: datetime
    decided_by: str
    notify: bool
    severity: str
    summary: str
    reasoning: str = ""
    suppression_reason: str | None = None
    channels: tuple[str, ...] = ()
    recipients: tuple[str, ...] = ()
    evidence: tuple[dict[str, Any], ...] = ()
    confidence: float | None = None
    delivery_status: str = "skipped"
    dry_run: bool = True


@dataclass(frozen=True)
class AlertDecisionQuery:
    equipment_name: str | None = None
    policy_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    notify_only: bool = False
    limit: int | None = None


# ---------------------------------------------------------------------------
# dict <-> dataclass helpers
# ---------------------------------------------------------------------------


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def policy_to_dict(policy: AlertPolicy) -> dict[str, Any]:
    data = asdict(policy)
    data["created_at"] = _iso(data["created_at"])
    data["updated_at"] = _iso(data["updated_at"])
    data["decision"]["context_parameters"] = list(policy.decision.context_parameters)
    data["action"]["channels"] = list(policy.action.channels)
    data["action"]["recipients"] = list(policy.action.recipients)
    return data


def trigger_to_dict(trigger: AlertTrigger) -> dict[str, Any]:
    data = asdict(trigger)
    data["matched_at"] = _iso(data["matched_at"])
    data["equipment_time"] = _iso(data["equipment_time"])
    return data


def decision_to_dict(decision: AlertDecision) -> dict[str, Any]:
    data = asdict(decision)
    data["decided_at"] = _iso(data["decided_at"])
    data["channels"] = list(decision.channels)
    data["recipients"] = list(decision.recipients)
    data["evidence"] = [dict(item) for item in decision.evidence]
    return data


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _str_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value)


def _opt_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def trigger_spec_from_dict(data: dict[str, Any]) -> AlertTriggerSpec:
    if not isinstance(data, dict):
        raise ValueError("trigger must be an object")
    kind = str(data.get("kind", "")).strip()
    if not kind:
        raise ValueError("trigger.kind is required")
    filters = data.get("attribute_filters") or {}
    if not isinstance(filters, dict):
        raise ValueError("trigger.attribute_filters must be an object")
    return AlertTriggerSpec(
        kind=kind,
        event_name=data.get("event_name") or None,
        attribute_filters={str(k): str(v) for k, v in filters.items()},
        exception_name=data.get("exception_name") or None,
        severity_min=data.get("severity_min") or None,
        state=str(data.get("state") or "set"),
        parameter_name=data.get("parameter_name") or None,
        operator=data.get("operator") or None,
        threshold=_opt_float(data.get("threshold")),
        threshold_high=_opt_float(data.get("threshold_high")),
        sustain_seconds=float(data.get("sustain_seconds") or 0.0),
    )


def decision_config_from_dict(data: dict[str, Any] | None) -> AlertDecisionConfig:
    data = data or {}
    if not isinstance(data, dict):
        raise ValueError("decision must be an object")
    return AlertDecisionConfig(
        mode=str(data.get("mode") or "notify_always"),
        llm_instructions=str(data.get("llm_instructions") or ""),
        context_window_minutes=int(data.get("context_window_minutes") or 10),
        context_parameters=_str_tuple(data.get("context_parameters")),
    )


def action_config_from_dict(data: dict[str, Any] | None) -> AlertActionConfig:
    data = data or {}
    if not isinstance(data, dict):
        raise ValueError("action must be an object")
    channels = _str_tuple(data.get("channels")) or ("log",)
    cooldown = data.get("cooldown_seconds")
    per_hour = data.get("max_notifications_per_hour")
    return AlertActionConfig(
        channels=channels,
        recipients=_str_tuple(data.get("recipients")),
        severity=str(data.get("severity") or "warning"),
        message_template=str(data.get("message_template") or ""),
        cooldown_seconds=int(cooldown) if cooldown is not None else 300,
        max_notifications_per_hour=int(per_hour) if per_hour is not None else 12,
    )


def policy_from_dict(data: dict[str, Any]) -> AlertPolicy:
    """Build a policy from a JSON object (MCP tool arguments or a stored row)."""
    if not isinstance(data, dict):
        raise ValueError("policy must be an object")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")
    equipment_name = str(data.get("equipment_name") or "").strip()
    if not equipment_name:
        raise ValueError("equipment_name is required")
    if "trigger" not in data:
        raise ValueError("trigger is required")
    return AlertPolicy(
        policy_id=str(data.get("policy_id") or new_policy_id()),
        name=name,
        equipment_name=equipment_name,
        trigger=trigger_spec_from_dict(data["trigger"]),
        decision=decision_config_from_dict(data.get("decision")),
        action=action_config_from_dict(data.get("action")),
        description=str(data.get("description") or ""),
        enabled=bool(data.get("enabled", True)),
        natural_language_source=str(data.get("natural_language_source") or ""),
        created_by=str(data.get("created_by") or ""),
        created_at=_parse_dt(data.get("created_at")),
        updated_at=_parse_dt(data.get("updated_at")),
        version=int(data.get("version") or 1),
    )


def apply_policy_changes(policy: AlertPolicy, changes: dict[str, Any]) -> AlertPolicy:
    """Return a copy of *policy* with *changes* merged in (partial update).

    ``trigger`` / ``decision`` / ``action`` are merged field-by-field so a
    caller can change one cooldown without restating the whole action.
    Identity fields (``policy_id``, ``created_*``, ``version``) are ignored.
    """
    if not isinstance(changes, dict):
        raise ValueError("changes must be an object")
    current = policy_to_dict(policy)
    for key, value in changes.items():
        if key in {"policy_id", "created_at", "created_by", "version", "updated_at"}:
            continue
        if key in {"trigger", "decision", "action"} and isinstance(value, dict):
            merged = dict(current[key])
            merged.update(value)
            current[key] = merged
        else:
            current[key] = value
    updated = policy_from_dict(current)
    return replace(
        updated,
        policy_id=policy.policy_id,
        created_at=policy.created_at,
        created_by=policy.created_by,
        version=policy.version,
    )


def trigger_from_dict(data: dict[str, Any]) -> AlertTrigger:
    return AlertTrigger(
        trigger_id=str(data["trigger_id"]),
        sequence=int(data["sequence"]),
        policy_id=str(data["policy_id"]),
        policy_version=int(data.get("policy_version") or 1),
        equipment_name=str(data["equipment_name"]),
        record_class=str(data["record_class"]),
        record_id=str(data.get("record_id") or ""),
        matched_at=_parse_dt(data["matched_at"]),  # type: ignore[arg-type]
        equipment_time=_parse_dt(data["equipment_time"]),  # type: ignore[arg-type]
        summary=str(data.get("summary") or ""),
        snapshot=dict(data.get("snapshot") or {}),
        state=str(data.get("state") or "pending"),
    )


def decision_from_dict(data: dict[str, Any]) -> AlertDecision:
    if not isinstance(data, dict):
        raise ValueError("decision must be an object")
    for required in ("trigger_id", "policy_id", "equipment_name", "decided_by", "notify", "severity", "summary"):
        if required not in data:
            raise ValueError(f"decision.{required} is required")
    evidence = data.get("evidence") or ()
    if not isinstance(evidence, (list, tuple)):
        raise ValueError("decision.evidence must be an array")
    confidence = data.get("confidence")
    return AlertDecision(
        decision_id=str(data.get("decision_id") or new_decision_id()),
        trigger_id=str(data["trigger_id"]),
        policy_id=str(data["policy_id"]),
        equipment_name=str(data["equipment_name"]),
        decided_at=_parse_dt(data.get("decided_at")) or datetime.now().astimezone(),
        decided_by=str(data["decided_by"]),
        notify=bool(data["notify"]),
        severity=str(data["severity"]),
        summary=str(data["summary"]),
        reasoning=str(data.get("reasoning") or ""),
        suppression_reason=data.get("suppression_reason") or None,
        channels=_str_tuple(data.get("channels")),
        recipients=_str_tuple(data.get("recipients")),
        evidence=tuple(dict(item) for item in evidence if isinstance(item, dict)),
        confidence=float(confidence) if confidence is not None else None,
        delivery_status=str(data.get("delivery_status") or "skipped"),
        dry_run=bool(data.get("dry_run", True)),
    )
