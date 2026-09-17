"""Notifier protocol and the message every channel renders."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class AlertMessage:
    subject: str
    text: str
    html: str
    recipients: tuple[str, ...] = ()
    severity: str = "warning"
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DeliveryResult:
    channel: str
    status: str            # "sent" | "dry_run" | "failed:<reason>" | "skipped"
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("sent", "dry_run")


class Notifier(Protocol):
    channel: str

    async def send(self, message: AlertMessage, *, dry_run: bool) -> DeliveryResult: ...


_SEVERITY_LABEL = {"info": "INFO", "warning": "WARNING", "error": "ERROR", "critical": "CRITICAL"}


def render_message(
    *,
    policy: dict[str, Any],
    trigger: dict[str, Any],
    decision: dict[str, Any],
    suppressed_count: int = 0,
) -> AlertMessage:
    """Turn a decision into the subject/body used by every channel."""
    severity = str(decision.get("severity") or policy.get("action", {}).get("severity") or "warning")
    label = _SEVERITY_LABEL.get(severity, severity.upper())
    equipment = str(trigger.get("equipment_name", ""))
    summary = str(decision.get("summary") or trigger.get("summary") or policy.get("name", "alert"))
    template = str((policy.get("action") or {}).get("message_template") or "")
    if template:
        snapshot = dict(trigger.get("snapshot") or {})
        try:
            summary = template.format(**{**snapshot, "equipment_name": equipment, "summary": summary,
                                         "policy_name": policy.get("name", "")})
        except (KeyError, IndexError, ValueError):
            pass
    subject = f"[EDA {label}] {equipment} {summary}"[:180]

    lines = [
        f"Equipment: {equipment}",
        f"Policy: {policy.get('name')} ({policy.get('policy_id')})",
        f"Trigger: {trigger.get('summary')}",
        f"Equipment time: {trigger.get('equipment_time')}",
        f"Decided by: {decision.get('decided_by')}",
        "",
        "Assessment:",
        str(decision.get("reasoning") or "(rule-based notification)"),
    ]
    evidence = decision.get("evidence") or []
    if evidence:
        lines += ["", "Evidence:"]
        for item in evidence:
            lines.append(f"  - {item.get('tool_name', '?')}: {item.get('observation', '')}")
    if suppressed_count:
        lines += ["", f"{suppressed_count} earlier trigger(s) of this policy were suppressed by cooldown or rate limit."]
    source = str(policy.get("natural_language_source") or "")
    if source:
        lines += ["", f"Policy as requested: \"{source}\""]
    lines += ["", f"Trace: trigger {trigger.get('trigger_id')}, decision {decision.get('decision_id')}. "
                  "Ask the EDA MCP assistant with eda_query_alert_decisions for details."]
    text = "\n".join(lines)
    html = "<pre style=\"font-family:ui-monospace,monospace\">" + _escape(text) + "</pre>"
    recipients = tuple(decision.get("recipients") or (policy.get("action") or {}).get("recipients") or ())
    return AlertMessage(
        subject=subject,
        text=text,
        html=html,
        recipients=recipients,
        severity=severity,
        meta={"policy_id": policy.get("policy_id"), "trigger_id": trigger.get("trigger_id")},
    )


def _escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
