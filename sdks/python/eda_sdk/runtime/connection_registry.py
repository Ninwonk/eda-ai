from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from eda_sdk.errors import EdaAmbiguousEquipmentError
from eda_sdk.models.connection import ConnectionState

logger = logging.getLogger(__name__)


class ConnectionRegistry:
    """Tracks connection state for one or more equipment connections.

    Each equipment is registered independently so that a failure on one
    equipment does not block operations on another.
    """

    def __init__(self) -> None:
        self._states: dict[str, ConnectionState] = {}
        self._metadata: dict[str, dict[str, Any]] = {}

    def register(self, equipment_name: str, config: dict[str, Any] | None = None) -> ConnectionState:
        """Register an equipment connection, initialising it in CONNECTING state."""
        self._states[equipment_name] = ConnectionState.CONNECTING
        self._metadata[equipment_name] = {
            "config": config or {},
            "registered_at": datetime.now(UTC).isoformat(),
            "connected_at": None,
            "degraded_at": None,
            "last_error": None,
        }
        logger.debug("ConnectionRegistry: registered %s -> CONNECTING", equipment_name)
        return ConnectionState.CONNECTING

    def update_state(
        self,
        equipment_name: str,
        new_state: ConnectionState,
        *,
        error: str | None = None,
    ) -> None:
        """Update the connection state for the named equipment."""
        old_state = self._states.get(equipment_name)
        self._states[equipment_name] = new_state
        meta = self._metadata.setdefault(equipment_name, {})

        if new_state == ConnectionState.ESTABLISHED:
            meta["connected_at"] = datetime.now(UTC).isoformat()
            meta["degraded_at"] = None
            meta["last_error"] = None
        elif new_state == ConnectionState.DEGRADED_READ_ONLY:
            meta["degraded_at"] = datetime.now(UTC).isoformat()
            if error:
                meta["last_error"] = error
        elif new_state == ConnectionState.FROZEN:
            meta["frozen_at"] = datetime.now(UTC).isoformat()
            if error:
                meta["last_error"] = error
        elif new_state in (ConnectionState.CLOSED, ConnectionState.DISCONNECTED):
            if error:
                meta["last_error"] = error
        else:
            if error:
                meta["last_error"] = error

        logger.debug(
            "ConnectionRegistry: %s %s -> %s",
            equipment_name,
            old_state.value if old_state else "None",
            new_state.value,
        )

    def get_state(self, equipment_name: str) -> ConnectionState:
        """Return the current state for the named equipment."""
        return self._states.get(equipment_name, ConnectionState.DISCONNECTED)

    def get_all_states(self) -> dict[str, ConnectionState]:
        """Return a snapshot of all tracked equipment states."""
        return dict(self._states)

    def get_metadata(self, equipment_name: str) -> dict[str, Any]:
        """Return internal metadata for the named equipment."""
        return dict(self._metadata.get(equipment_name, {}))

    def require_single_equipment(self, equipment_name: str | None = None) -> str:
        """Return the effective equipment name, raising if ambiguous.

        If *equipment_name* is None and exactly one equipment is registered
        the single name is returned.  If multiple are registered and no name
        is supplied, :class:`~eda_sdk.errors.EdaAmbiguousEquipmentError` is
        raised.
        """
        if equipment_name is not None:
            return equipment_name
        names = list(self._states.keys())
        if len(names) == 1:
            return names[0]
        raise EdaAmbiguousEquipmentError(names)
