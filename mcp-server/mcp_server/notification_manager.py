from __future__ import annotations

import asyncio
import dataclasses
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


# ---------------------------------------------------------------------------
# Payload & Subscription models
# ---------------------------------------------------------------------------


@dataclass
class NotificationPayload:
    equipment_name: str
    record_class: str  # "data", "event", "exception", "notification", "consumer_status", "metadata", "plan_state"
    resource_uri: str
    time_basis: str  # "equipment_time" or "received_at"
    start_time: str
    end_time: str
    count_hint: int
    quality_hints: list[str]
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "equipment_name": self.equipment_name,
            "record_class": self.record_class,
            "resource_uri": self.resource_uri,
            "time_basis": self.time_basis,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "count_hint": self.count_hint,
            "quality_hints": list(self.quality_hints),
            "correlation_id": self.correlation_id,
        }


@dataclass
class NotificationSubscription:
    subscription_id: str
    client_id: str
    equipment_name: str | None  # None = all equipment
    record_classes: list[str]  # empty = all classes
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


# ---------------------------------------------------------------------------
# Coalescer
# ---------------------------------------------------------------------------


class NotificationCoalescer:
    """Merge notifications for the same equipment+record_class within a minimum interval."""

    def __init__(self, min_interval_seconds: float = 1.0) -> None:
        self._pending: dict[tuple[str, str], NotificationPayload] = {}
        self._last_sent: dict[tuple[str, str], float] = {}
        self._dropped_counts: dict[tuple[str, str], int] = defaultdict(int)
        self._min_interval = min_interval_seconds

    def coalesce(self, payload: NotificationPayload) -> NotificationPayload | None:
        """Return None if coalesced (not yet to be sent), return payload (possibly merged) if ready to send."""
        key = (payload.equipment_name, payload.record_class)
        now = datetime.now(UTC).timestamp()
        last = self._last_sent.get(key, 0.0)

        if now - last < self._min_interval:
            # Too soon — merge into pending
            self._dropped_counts[key] += 1
            existing = self._pending.get(key)
            if existing is not None:
                self._pending[key] = dataclasses.replace(
                    existing,
                    end_time=payload.end_time,
                    count_hint=existing.count_hint + payload.count_hint,
                )
            else:
                self._pending[key] = payload
            return None

        # Ready to send — check for any pending merged payload
        to_send = self._pending.pop(key, payload)
        dropped = self._dropped_counts.pop(key, 0)
        if dropped > 0:
            to_send = dataclasses.replace(
                to_send,
                quality_hints=list(to_send.quality_hints) + [f"coalesced:{dropped}"],
            )
        self._last_sent[key] = now
        return to_send

    def flush_pending(self) -> list[NotificationPayload]:
        """Flush any pending coalesced payloads, e.g. on shutdown."""
        result: list[NotificationPayload] = []
        for key, payload in list(self._pending.items()):
            dropped = self._dropped_counts.pop(key, 0)
            if dropped > 0:
                payload = dataclasses.replace(
                    payload,
                    quality_hints=list(payload.quality_hints) + [f"coalesced:{dropped}"],
                )
            result.append(payload)
        self._pending.clear()
        return result


# ---------------------------------------------------------------------------
# Manager
# ---------------------------------------------------------------------------


class NotificationManager:
    """Manages subscriptions and dispatches notifications to per-client queues."""

    def __init__(
        self,
        rate_limiter: Any = None,
        min_coalesce_interval: float = 1.0,
        max_queue_size: int = 100,
    ) -> None:
        self._subscriptions: dict[str, NotificationSubscription] = {}
        self._client_queues: dict[str, asyncio.Queue[NotificationPayload]] = {}
        self._coalescer = NotificationCoalescer(min_coalesce_interval)
        self._rate_limiter = rate_limiter
        self._max_queue_size = max_queue_size

    # ------------------------------------------------------------------
    # Subscription management
    # ------------------------------------------------------------------

    def subscribe(
        self,
        client_id: str,
        equipment_name: str | None = None,
        record_classes: list[str] | None = None,
    ) -> str:
        """Create a subscription; return subscription_id."""
        sub_id = str(uuid.uuid4())
        self._subscriptions[sub_id] = NotificationSubscription(
            subscription_id=sub_id,
            client_id=client_id,
            equipment_name=equipment_name,
            record_classes=list(record_classes or []),
        )
        if client_id not in self._client_queues:
            self._client_queues[client_id] = asyncio.Queue(maxsize=self._max_queue_size)
        return sub_id

    def unsubscribe(self, subscription_id: str) -> None:
        """Remove a subscription. Queue is left intact for in-flight notifications."""
        self._subscriptions.pop(subscription_id, None)

    def get_subscription(self, subscription_id: str) -> NotificationSubscription | None:
        return self._subscriptions.get(subscription_id)

    # ------------------------------------------------------------------
    # Publishing
    # ------------------------------------------------------------------

    async def publish(self, payload: NotificationPayload) -> None:
        """Publish a notification to all matching subscribers (non-blocking)."""
        # Apply coalescing
        coalesced = self._coalescer.coalesce(payload)
        if coalesced is None:
            return  # Suppressed by coalescer

        # Find matching client IDs
        client_ids: set[str] = set()
        for sub in self._subscriptions.values():
            if sub.equipment_name is not None and sub.equipment_name != coalesced.equipment_name:
                continue
            if sub.record_classes and coalesced.record_class not in sub.record_classes:
                continue
            client_ids.add(sub.client_id)

        # Enqueue to each matching client (drop if queue full)
        for client_id in client_ids:
            queue = self._client_queues.get(client_id)
            if queue is None:
                continue
            try:
                queue.put_nowait(coalesced)
            except asyncio.QueueFull:
                # Discard oldest to make room, then enqueue
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(coalesced)
                except asyncio.QueueFull:
                    pass  # Still full — drop silently

    # ------------------------------------------------------------------
    # Consuming
    # ------------------------------------------------------------------

    async def get_pending_notifications(
        self,
        client_id: str,
        max_count: int = 10,
    ) -> list[dict[str, Any]]:
        """Drain up to max_count notifications for the given client."""
        queue = self._client_queues.get(client_id)
        if queue is None:
            return []
        results: list[dict[str, Any]] = []
        for _ in range(max_count):
            try:
                payload = queue.get_nowait()
                results.append(payload.to_dict())
            except asyncio.QueueEmpty:
                break
        return results

    # ------------------------------------------------------------------
    # Stats / introspection
    # ------------------------------------------------------------------

    def get_subscription_stats(self) -> dict[str, Any]:
        queue_sizes = {
            client_id: queue.qsize()
            for client_id, queue in self._client_queues.items()
        }
        return {
            "subscription_count": len(self._subscriptions),
            "client_count": len(self._client_queues),
            "queue_sizes": queue_sizes,
            "subscriptions": [
                {
                    "subscription_id": sub.subscription_id,
                    "client_id": sub.client_id,
                    "equipment_name": sub.equipment_name,
                    "record_classes": sub.record_classes,
                    "created_at": sub.created_at,
                }
                for sub in self._subscriptions.values()
            ],
        }
