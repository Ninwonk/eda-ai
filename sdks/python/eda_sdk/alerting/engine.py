"""AlertEngine: matches incoming records against enabled policies.

Runs inside the process that owns the SDK consumer. It is registered as a
record observer on ``EdaConsumer`` and must never let a policy problem break
ingestion, so every failure is counted and swallowed.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from eda_sdk.alerting.matcher import AnyRecord, PolicyMatcher
from eda_sdk.alerting.models import AlertPolicy, AlertTrigger
from eda_sdk.alerting.store import AlertStorePort
from eda_sdk.models.records import DataRecord, EventRecord, ExceptionRecord, TimeRange

logger = logging.getLogger(__name__)


class AlertEngine:
    def __init__(self, store: AlertStorePort, matcher: PolicyMatcher | None = None) -> None:
        self._store = store
        self._matcher = matcher or PolicyMatcher()
        self._policies: dict[str, AlertPolicy] = {}
        self._loaded = False
        self.stats: dict[str, int] = {
            "records_seen": 0,
            "triggers_emitted": 0,
            "match_errors": 0,
            "store_errors": 0,
        }

    @property
    def store(self) -> AlertStorePort:
        return self._store

    async def reload(self) -> None:
        """Refresh the in-memory snapshot of enabled policies from the store."""
        policies = await self._store.list_policies(enabled_only=True)
        self._policies = {p.policy_id: p for p in policies}
        self._loaded = True

    def snapshot(self) -> list[AlertPolicy]:
        return list(self._policies.values())

    async def on_record(self, record: Any) -> None:
        """Observer entry point; see ``EdaConsumer.add_observer``."""
        if not isinstance(record, (DataRecord, EventRecord, ExceptionRecord)):
            return
        if not self._loaded:
            try:
                await self.reload()
            except Exception:
                self.stats["store_errors"] += 1
                logger.exception("alert engine could not load policies")
                return
        self.stats["records_seen"] += 1
        for policy in list(self._policies.values()):
            try:
                trigger = self._matcher.match(policy, record)
            except Exception:
                self.stats["match_errors"] += 1
                logger.exception("alert policy %s failed to match", policy.policy_id)
                continue
            if trigger is None:
                continue
            try:
                await self._store.append_trigger(trigger)
                self.stats["triggers_emitted"] += 1
            except Exception:
                self.stats["store_errors"] += 1
                logger.exception("alert trigger for policy %s could not be stored", policy.policy_id)

    async def replay(
        self,
        policy: AlertPolicy,
        records: list[AnyRecord],
    ) -> list[AlertTrigger]:
        """Dry-run *policy* over *records* (oldest first) without storing anything."""
        matcher = PolicyMatcher()
        out: list[AlertTrigger] = []
        for index, record in enumerate(sorted(records, key=_sort_key), start=1):
            trigger = matcher.match(policy, record, sequence=index)
            if trigger is not None:
                out.append(trigger)
        return out


def _sort_key(record: AnyRecord) -> datetime:
    value = record.equipment_time
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def default_replay_range(hours: float = 1.0) -> TimeRange:
    from datetime import timedelta

    end = datetime.now(UTC)
    return TimeRange(start=end - timedelta(hours=hours), end=end)
