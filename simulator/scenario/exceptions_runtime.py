"""Exception runtime for Phase 4 scenario richness.

Tracks the current set/cleared state of equipment exceptions driven by
scenario timelines or threshold-based parameter patterns.  Replaces the
hard-coded ``get_current_set_exceptions()`` in Phase1Simulator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class ExceptionState:
    """Runtime state of a single exception."""

    exception_name: str
    severity: str
    state: str  # "set" | "cleared"
    set_at: str = ""
    cleared_at: str = ""
    source_locator: str = "Equipment"

    def as_dict(self) -> dict[str, str]:
        d: dict[str, str] = {
            "exception_name": self.exception_name,
            "severity": self.severity,
            "state": self.state,
            "source_locator": self.source_locator,
        }
        if self.set_at:
            d["set_at"] = self.set_at
        if self.state == "cleared" and self.cleared_at:
            d["cleared_at"] = self.cleared_at
        return d


class ExceptionRuntime:
    """Manages the current set of active (set) exceptions.

    Attributes
    ----------
    current_set : dict[str, ExceptionState]
        All known exceptions keyed by exception_name; includes both set and
        cleared states so history is available for audit.
    """

    def __init__(self) -> None:
        self.current_set: dict[str, ExceptionState] = {}

    # ------------------------------------------------------------------
    # Mutation helpers
    # ------------------------------------------------------------------

    def set_exception(
        self,
        name: str,
        severity: str = "warning",
        source_locator: str = "Equipment",
    ) -> ExceptionState:
        """Mark an exception as set (active)."""
        now = datetime.now(UTC).isoformat()
        state = ExceptionState(
            exception_name=name,
            severity=severity,
            state="set",
            set_at=now,
            source_locator=source_locator,
        )
        self.current_set[name] = state
        return state

    def clear_exception(
        self,
        name: str,
        source_locator: str = "Equipment",
    ) -> ExceptionState | None:
        """Mark an exception as cleared.

        Returns the updated ExceptionState, or None if the exception was not
        previously set.
        """
        existing = self.current_set.get(name)
        if existing is None:
            return None
        now = datetime.now(UTC).isoformat()
        cleared = ExceptionState(
            exception_name=name,
            severity=existing.severity,
            state="cleared",
            set_at=existing.set_at,
            cleared_at=now,
            source_locator=source_locator,
        )
        self.current_set[name] = cleared
        return cleared

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def get_current_set(self) -> list[dict[str, str]]:
        """Return currently *set* (active) exceptions as list of dicts.

        This is the authoritative source for GetCurrentSetExceptions responses.
        """
        return [
            exc.as_dict()
            for exc in self.current_set.values()
            if exc.state == "set"
        ]

    def is_set(self, name: str) -> bool:
        """Return True if the named exception is currently set."""
        exc = self.current_set.get(name)
        return exc is not None and exc.state == "set"

    def get_all(self) -> list[dict[str, str]]:
        """Return all exceptions (set and cleared) for diagnostic purposes."""
        return [exc.as_dict() for exc in self.current_set.values()]

    def reset(self) -> None:
        """Clear all exception state (used when a new scenario starts)."""
        self.current_set.clear()
