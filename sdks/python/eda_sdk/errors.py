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


class EdaPolicyDeniedError(PermissionError):
    """Raised when governance policy denies an SDK operation."""

    error_code = "policy_denied"

    def __init__(self, operation: str, reason: str, correlation_id: str | None = None) -> None:
        self.operation = operation
        self.reason = reason
        self.correlation_id = correlation_id
        super().__init__(f"Operation '{operation}' denied by governance policy: {reason}")


class EdaApprovalRequiredError(PermissionError):
    """Raised when an SDK operation requires approval but no valid approval was supplied."""

    error_code = "approval_required"

    def __init__(self, operation: str, correlation_id: str, risk_summary: dict[str, object]) -> None:
        self.operation = operation
        self.correlation_id = correlation_id
        self.risk_summary = risk_summary
        super().__init__(
            f"Operation '{operation}' requires approval; correlation_id={correlation_id}"
        )


class EdaRateLimitedError(RuntimeError):
    """Raised when governance rate limits reject an SDK operation."""

    error_code = "rate_limited"

    def __init__(self, operation: str, retry_after_seconds: float | None = None) -> None:
        self.operation = operation
        self.retry_after_seconds = retry_after_seconds
        suffix = (
            f"; retry after {retry_after_seconds:.1f}s"
            if retry_after_seconds is not None
            else ""
        )
        super().__init__(f"Operation '{operation}' exceeded governance rate limits{suffix}")


class EdaGovernanceConfigurationError(RuntimeError):
    """Raised when governance is configured inconsistently."""

    error_code = "governance_config"
