"""Deterministic policy matching.

``PolicyMatcher.match`` is a pure function of (policy, record) except for
``data_threshold`` triggers with ``sustain_seconds``, whose "condition has held
since" bookkeeping lives in :class:`SustainTracker`. No I/O happens here, so
the same code answers both the live ingestion path and the historical
replay behind ``test_alert_policy``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from eda_sdk.alerting.models import (
    SEVERITY_ORDER,
    AlertPolicy,
    AlertTrigger,
    AlertTriggerSpec,
    new_trigger_id,
)
from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord, record_to_dict

AnyRecord = DataRecord | EventRecord | ExceptionRecord


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class SustainTracker:
    """Remembers, per policy, when a threshold condition first became true."""

    def __init__(self) -> None:
        self._since: dict[str, datetime] = {}

    def update(self, policy_id: str, condition: bool, at: datetime) -> float | None:
        """Return how long the condition has held (seconds), or None if it does not hold."""
        if not condition:
            self._since.pop(policy_id, None)
            return None
        started = self._since.setdefault(policy_id, at)
        return max(0.0, (at - started).total_seconds())

    def reset(self, policy_id: str | None = None) -> None:
        if policy_id is None:
            self._since.clear()
        else:
            self._since.pop(policy_id, None)


def _compare(op: str, value: float, low: float, high: float | None) -> bool:
    if op == ">":
        return value > low
    if op == ">=":
        return value >= low
    if op == "<":
        return value < low
    if op == "<=":
        return value <= low
    if op == "==":
        return value == low
    if op == "!=":
        return value != low
    if op == "outside":
        return high is not None and (value < low or value > high)
    if op == "inside":
        return high is not None and low <= value <= high
    return False


def _format_threshold(spec: AlertTriggerSpec) -> str:
    if spec.operator in ("outside", "inside"):
        return f"{spec.operator} [{spec.threshold}, {spec.threshold_high}]"
    return f"{spec.operator} {spec.threshold}"


class PolicyMatcher:
    def __init__(self, sustain: SustainTracker | None = None) -> None:
        self._sustain = sustain or SustainTracker()

    @property
    def sustain(self) -> SustainTracker:
        return self._sustain

    def match(self, policy: AlertPolicy, record: AnyRecord, *, sequence: int = 0) -> AlertTrigger | None:
        if not policy.enabled:
            return None
        if record.equipment_name != policy.equipment_name:
            return None
        spec = policy.trigger
        summary: str | None
        if spec.kind == "event" and isinstance(record, EventRecord):
            summary = self._match_event(spec, record)
        elif spec.kind == "exception" and isinstance(record, ExceptionRecord):
            summary = self._match_exception(spec, record)
        elif spec.kind == "data_threshold" and isinstance(record, DataRecord):
            summary = self._match_data(policy.policy_id, spec, record)
        else:
            return None
        if summary is None:
            return None
        return AlertTrigger(
            trigger_id=new_trigger_id(),
            sequence=sequence,
            policy_id=policy.policy_id,
            policy_version=policy.version,
            equipment_name=record.equipment_name,
            record_class=_record_class(record),
            record_id=record.record_id,
            matched_at=_aware(record.received_at),
            equipment_time=_aware(record.equipment_time),
            summary=summary,
            snapshot=record_to_dict(record),
        )

    # -- per-kind matchers ---------------------------------------------------

    @staticmethod
    def _match_event(spec: AlertTriggerSpec, record: EventRecord) -> str | None:
        if spec.event_name and record.event_name != spec.event_name:
            return None
        for key, expected in spec.attribute_filters.items():
            if str(record.attributes.get(key)) != expected:
                return None
        return f"event {record.event_name}" + (f": {record.description}" if record.description else "")

    @staticmethod
    def _match_exception(spec: AlertTriggerSpec, record: ExceptionRecord) -> str | None:
        if spec.exception_name and record.exception_name != spec.exception_name:
            return None
        if spec.state != "any" and record.state != spec.state:
            return None
        if spec.severity_min is not None:
            have = SEVERITY_ORDER.get(str(record.severity).lower())
            need = SEVERITY_ORDER.get(spec.severity_min)
            if have is None or need is None or have < need:
                return None
        return f"exception {record.exception_name} {record.state} (severity {record.severity})"

    def _match_data(self, policy_id: str, spec: AlertTriggerSpec, record: DataRecord) -> str | None:
        if record.parameter_name != spec.parameter_name:
            return None
        if spec.operator is None or spec.threshold is None:
            return None
        try:
            value = float(record.value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        condition = _compare(spec.operator, value, spec.threshold, spec.threshold_high)
        at = _aware(record.equipment_time)
        if spec.sustain_seconds > 0:
            held = self._sustain.update(policy_id, condition, at)
            if held is None or held < spec.sustain_seconds:
                return None
            # Fire once per excursion: reset so the next sample starts a new count.
            self._sustain.reset(policy_id)
            return (
                f"{record.parameter_name}={value:g} {_format_threshold(spec)} "
                f"sustained {held:.0f}s"
            )
        if not condition:
            return None
        return f"{record.parameter_name}={value:g} {_format_threshold(spec)}"


def _record_class(record: Any) -> str:
    if isinstance(record, DataRecord):
        return "data"
    if isinstance(record, EventRecord):
        return "event"
    if isinstance(record, ExceptionRecord):
        return "exception"
    return type(record).__name__
