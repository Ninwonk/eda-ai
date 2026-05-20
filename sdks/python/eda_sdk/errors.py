from __future__ import annotations


class EdaRecoveryInProgressError(RuntimeError):
    """Raised when a write operation is attempted while the connection is in
    DEGRADED_READ_ONLY state and recovery is still in progress."""

    def __init__(self, equipment_name: str, state: str = "DEGRADED_READ_ONLY") -> None:
        self.equipment_name = equipment_name
        self.state = state
        super().__init__(
            f"Equipment '{equipment_name}' is in {state} state; "
            "write operations are blocked until recovery completes."
        )


class EdaProjectionUnknownError(RuntimeError):
    """Raised when the projected state of a plan cannot be determined because
    no authoritative information is available."""

    def __init__(self, equipment_name: str, plan_id: str) -> None:
        self.equipment_name = equipment_name
        self.plan_id = plan_id
        super().__init__(
            f"Plan state projection for '{plan_id}' on equipment '{equipment_name}' "
            "is unknown; reconcile() may help."
        )


class EdaAmbiguousEquipmentError(RuntimeError):
    """Raised when equipment_name=None is used but multiple connections exist
    and the caller must be explicit."""

    def __init__(self, connected_equipment: list[str]) -> None:
        self.connected_equipment = connected_equipment
        super().__init__(
            f"Multiple equipment connections exist ({connected_equipment}); "
            "specify equipment_name explicitly."
        )


class EdaConsumerStreamError(RuntimeError):
    """Raised when the E134 Consumer stream encounters an unrecoverable failure."""

    def __init__(self, equipment_name: str, reason: str) -> None:
        self.equipment_name = equipment_name
        self.reason = reason
        super().__init__(
            f"Consumer stream error for equipment '{equipment_name}': {reason}"
        )


class EdaMutationOutcomeUnknownError(RuntimeError):
    """Raised when a write operation was dispatched but its outcome cannot be
    confirmed (e.g., connection lost before acknowledgement)."""

    def __init__(self, equipment_name: str, operation: str) -> None:
        self.equipment_name = equipment_name
        self.operation = operation
        super().__init__(
            f"Outcome of '{operation}' on equipment '{equipment_name}' is unknown; "
            "use reconcile() to verify actual equipment state."
        )
