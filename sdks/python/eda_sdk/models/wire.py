"""SDK-internal wire types for data flowing from the Consumer gRPC receiver to the store.

These types are owned by the SDK and must not import from the simulator package.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GeneratedRecord:
    """Raw record as received from the equipment Consumer stream, before domain conversion."""

    kind: str  # "data" | "event" | "exception" | "notification"
    equipment_name: str
    plan_id: str | None
    name: str
    value: float | str | bool | None
    equipment_time: str  # ISO-8601
    sequence: int
    attributes: dict[str, object]
