"""Deterministic suppression: what never reaches the LLM or the mailbox.

All timing uses the trigger's ``matched_at`` (the service's clock), not the
agent's wall clock, so a backlog processed late is judged as if on time.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass(frozen=True)
class SuppressionVerdict:
    suppressed: bool
    reason: str | None = None
    detail: str = ""


@dataclass
class _PolicyState:
    last_notified_at: datetime | None = None
    notified_at: deque[datetime] = field(default_factory=deque)
    last_record_id: str = ""
    suppressed_since_last_notification: int = 0


class Suppressor:
    def __init__(self, *, storm_threshold_per_minute: int = 60) -> None:
        self._per_policy: dict[str, _PolicyState] = {}
        self._recent_triggers: deque[datetime] = deque()
        self._storm_threshold = storm_threshold_per_minute

    def state_for(self, policy_id: str) -> _PolicyState:
        return self._per_policy.setdefault(policy_id, _PolicyState())

    def export(self) -> dict[str, Any]:
        return {
            pid: {
                "last_notified_at": st.last_notified_at.isoformat() if st.last_notified_at else None,
                "notified_at": [t.isoformat() for t in st.notified_at],
                "last_record_id": st.last_record_id,
            }
            for pid, st in self._per_policy.items()
        }

    def restore(self, data: dict[str, Any]) -> None:
        for pid, raw in (data or {}).items():
            st = self.state_for(pid)
            last = raw.get("last_notified_at")
            st.last_notified_at = datetime.fromisoformat(last) if last else None
            st.notified_at = deque(datetime.fromisoformat(t) for t in raw.get("notified_at", []))
            st.last_record_id = str(raw.get("last_record_id") or "")

    def check(self, policy: dict[str, Any], trigger: dict[str, Any]) -> SuppressionVerdict:
        action = policy.get("action") or {}
        cooldown = int(action.get("cooldown_seconds") or 0)
        per_hour = int(action.get("max_notifications_per_hour") or 0)
        at = datetime.fromisoformat(trigger["matched_at"])
        st = self.state_for(policy["policy_id"])

        # Same source record delivered twice (replay / reconnect).
        record_id = str(trigger.get("record_id") or "")
        if record_id and record_id == st.last_record_id:
            return SuppressionVerdict(True, "duplicate", f"record {record_id} already handled")
        st.last_record_id = record_id

        # Global storm breaker: too many triggers across all policies.
        self._recent_triggers.append(at)
        cutoff = at - timedelta(minutes=1)
        while self._recent_triggers and self._recent_triggers[0] < cutoff:
            self._recent_triggers.popleft()
        if len(self._recent_triggers) > self._storm_threshold:
            st.suppressed_since_last_notification += 1
            return SuppressionVerdict(
                True, "storm_breaker", f"{len(self._recent_triggers)} triggers in the last minute"
            )

        if st.last_notified_at is not None and cooldown > 0:
            elapsed = (at - st.last_notified_at).total_seconds()
            if elapsed < cooldown:
                st.suppressed_since_last_notification += 1
                return SuppressionVerdict(
                    True, "cooldown", f"{elapsed:.0f}s since last notification, cooldown {cooldown}s"
                )

        hour_cutoff = at - timedelta(hours=1)
        while st.notified_at and st.notified_at[0] < hour_cutoff:
            st.notified_at.popleft()
        if per_hour > 0 and len(st.notified_at) >= per_hour:
            st.suppressed_since_last_notification += 1
            return SuppressionVerdict(True, "rate_limit", f"{len(st.notified_at)} notifications in the last hour")

        return SuppressionVerdict(False)

    def mark_notified(self, policy_id: str, at: datetime) -> int:
        """Record a sent notification; returns how many triggers were suppressed before it."""
        st = self.state_for(policy_id)
        st.last_notified_at = at
        st.notified_at.append(at)
        suppressed = st.suppressed_since_last_notification
        st.suppressed_since_last_notification = 0
        return suppressed
