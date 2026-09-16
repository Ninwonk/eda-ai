from __future__ import annotations

import grpc


# ---------------------------------------------------------------------------
# Base exception
# ---------------------------------------------------------------------------


class EdaSdkError(Exception):
    """Base class for all typed SDK exceptions."""

    error_code: str = "sdk_error"


# ---------------------------------------------------------------------------
# gRPC ↔ typed exception mapping (P1 requirement)
# ---------------------------------------------------------------------------


class EdaAuthenticationError(EdaSdkError):
    """Authentication failed (bad credentials, unknown principal)."""

    error_code = "authentication_failed"

    def __init__(self, equipment_name: str, detail: str = "") -> None:
        self.equipment_name = equipment_name
        self.detail = detail
        super().__init__(
            f"Authentication failed for equipment '{equipment_name}'"
            + (f": {detail}" if detail else "")
        )


class EdaAuthorizationError(EdaSdkError, PermissionError):
    """Caller lacks the required privilege for the requested operation."""

    error_code = "authorization_denied"

    def __init__(self, equipment_name: str, operation: str = "", detail: str = "") -> None:
        self.equipment_name = equipment_name
        self.operation = operation
        self.detail = detail
        super().__init__(
            f"Authorization denied for '{operation}' on equipment '{equipment_name}'"
            + (f": {detail}" if detail else "")
        )


class EdaSessionClosedByEquipmentError(EdaSdkError):
    """Raised when the equipment deliberately closed the SDK's E132 session.

    Signalled by an E132 ``SessionClosedNotification`` on the session stream —
    most often because another client established a session for the same
    principal and superseded this one, or because an administrator closed it.
    Unlike a transport failure this is *not* retryable: reconnecting would only
    supersede the client that took over, so the SDK stops and surfaces this
    instead of looping.
    """

    error_code = "session_closed_by_equipment"

    def __init__(self, equipment_name: str, session_id: str | None = None) -> None:
        self.equipment_name = equipment_name
        self.session_id = session_id
        super().__init__(
            f"Equipment '{equipment_name}' closed the E132 session"
            + (f" (session={session_id})" if session_id else "")
            + "; another client may have connected with the same principal. "
            "Reconnect explicitly, or use a distinct principal per client."
        )


class EdaSessionError(EdaSdkError):
    """Session-level failure (session expired, closed, or invalid)."""

    error_code = "session_error"

    def __init__(self, equipment_name: str, session_id: str | None = None, detail: str = "") -> None:
        self.equipment_name = equipment_name
        self.session_id = session_id
        self.detail = detail
        super().__init__(
            f"Session error for equipment '{equipment_name}'"
            + (f" (session={session_id})" if session_id else "")
            + (f": {detail}" if detail else "")
        )


class EdaTimeoutError(EdaSdkError, TimeoutError):
    """Operation timed out communicating with equipment."""

    error_code = "timeout"

    def __init__(self, equipment_name: str, operation: str = "", detail: str = "") -> None:
        self.equipment_name = equipment_name
        self.operation = operation
        self.detail = detail
        super().__init__(
            f"Timeout during '{operation}' for equipment '{equipment_name}'"
            + (f": {detail}" if detail else "")
        )


class EdaConnectionError(EdaSdkError, ConnectionError):
    """Transport-level connection failure (network unreachable, TLS handshake failed)."""

    error_code = "connection_error"

    def __init__(self, equipment_name: str, detail: str = "") -> None:
        self.equipment_name = equipment_name
        self.detail = detail
        super().__init__(
            f"Connection failed for equipment '{equipment_name}'"
            + (f": {detail}" if detail else "")
        )


class EdaCredentialExpiredError(EdaAuthenticationError):
    """Credential has expired and must be rotated."""

    error_code = "credential_expired"


class EdaAccountLockedError(EdaAuthenticationError):
    """Account locked due to repeated authentication failures."""

    error_code = "account_locked"


# ---------------------------------------------------------------------------
# Mapping helper: translate gRPC RpcError → typed EdaSdkError
# ---------------------------------------------------------------------------

_GRPC_STATUS_MAP: dict[grpc.StatusCode, type[EdaSdkError]] = {
    grpc.StatusCode.UNAUTHENTICATED: EdaAuthenticationError,
    grpc.StatusCode.PERMISSION_DENIED: EdaAuthorizationError,
    grpc.StatusCode.DEADLINE_EXCEEDED: EdaTimeoutError,
    grpc.StatusCode.UNAVAILABLE: EdaConnectionError,
}


def translate_grpc_error(
    exc: grpc.RpcError,
    equipment_name: str,
    operation: str = "",
) -> EdaSdkError:
    """Translate a gRPC RpcError into the appropriate typed SDK exception.

    Returns an ``EdaSdkError`` subclass; callers should raise the returned value.
    """
    code = exc.code()
    detail = exc.details() or ""

    # Check for specific sub-conditions in the detail string
    if code == grpc.StatusCode.UNAUTHENTICATED:
        lower_detail = detail.lower()
        if "expired" in lower_detail:
            return EdaCredentialExpiredError(equipment_name, detail)
        if "locked" in lower_detail:
            return EdaAccountLockedError(equipment_name, detail)
        return EdaAuthenticationError(equipment_name, detail)

    if code == grpc.StatusCode.PERMISSION_DENIED:
        return EdaAuthorizationError(equipment_name, operation, detail)

    if code == grpc.StatusCode.DEADLINE_EXCEEDED:
        return EdaTimeoutError(equipment_name, operation, detail)

    if code == grpc.StatusCode.UNAVAILABLE:
        return EdaConnectionError(equipment_name, detail)

    # Session-specific errors typically surface as NOT_FOUND or FAILED_PRECONDITION
    if code in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.FAILED_PRECONDITION):
        lower_detail = detail.lower()
        if "session" in lower_detail:
            return EdaSessionError(equipment_name, detail=detail)

    # Generic fallback
    mapped_cls = _GRPC_STATUS_MAP.get(code)
    if mapped_cls is not None:
        return mapped_cls(equipment_name, detail)

    # Unmapped — wrap in base class
    err = EdaSdkError(f"gRPC error ({code}) for equipment '{equipment_name}': {detail}")
    err.error_code = f"grpc_{code.name.lower()}"
    return err


# ---------------------------------------------------------------------------
# Existing operational exceptions
# ---------------------------------------------------------------------------


class EdaRecoveryInProgressError(EdaSdkError):
    """Raised when a write operation is attempted while the connection is in
    DEGRADED_READ_ONLY state and recovery is still in progress."""

    error_code = "recovery_in_progress"

    def __init__(self, equipment_name: str, state: str = "DEGRADED_READ_ONLY") -> None:
        self.equipment_name = equipment_name
        self.state = state
        super().__init__(
            f"Equipment '{equipment_name}' is in {state} state; "
            "write operations are blocked until recovery completes."
        )


class EdaProjectionUnknownError(EdaSdkError):
    """Raised when the projected state of a plan cannot be determined because
    no authoritative information is available."""

    error_code = "projection_unknown"

    def __init__(self, equipment_name: str, plan_id: str) -> None:
        self.equipment_name = equipment_name
        self.plan_id = plan_id
        super().__init__(
            f"Plan state projection for '{plan_id}' on equipment '{equipment_name}' "
            "is unknown; reconcile() may help."
        )


class EdaAmbiguousEquipmentError(EdaSdkError):
    """Raised when equipment_name=None is used but multiple connections exist
    and the caller must be explicit."""

    error_code = "ambiguous_equipment"

    def __init__(self, connected_equipment: list[str]) -> None:
        self.connected_equipment = connected_equipment
        super().__init__(
            f"Multiple equipment connections exist ({connected_equipment}); "
            "specify equipment_name explicitly."
        )


class EdaConsumerStreamError(EdaSdkError):
    """Raised when the E134 Consumer stream encounters an unrecoverable failure."""

    error_code = "consumer_stream_error"

    def __init__(self, equipment_name: str, reason: str) -> None:
        self.equipment_name = equipment_name
        self.reason = reason
        super().__init__(
            f"Consumer stream error for equipment '{equipment_name}': {reason}"
        )


class EdaMutationOutcomeUnknownError(EdaSdkError):
    """Raised when a write operation was dispatched but its outcome cannot be
    confirmed (e.g., connection lost before acknowledgement)."""

    error_code = "mutation_outcome_unknown"

    def __init__(self, equipment_name: str, operation: str) -> None:
        self.equipment_name = equipment_name
        self.operation = operation
        super().__init__(
            f"Outcome of '{operation}' on equipment '{equipment_name}' is unknown; "
            "use reconcile() to verify actual equipment state."
        )


class EdaPolicyDeniedError(EdaSdkError, PermissionError):
    """Raised when governance policy denies an SDK operation."""

    error_code = "policy_denied"

    def __init__(self, operation: str, reason: str, correlation_id: str | None = None) -> None:
        self.operation = operation
        self.reason = reason
        self.correlation_id = correlation_id
        super().__init__(f"Operation '{operation}' denied by governance policy: {reason}")


class EdaApprovalRequiredError(EdaSdkError, PermissionError):
    """Raised when an SDK operation requires approval but no valid approval was supplied."""

    error_code = "approval_required"

    def __init__(self, operation: str, correlation_id: str, risk_summary: dict[str, object]) -> None:
        self.operation = operation
        self.correlation_id = correlation_id
        self.risk_summary = risk_summary
        super().__init__(
            f"Operation '{operation}' requires approval; correlation_id={correlation_id}"
        )


class EdaRateLimitedError(EdaSdkError):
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


class EdaGovernanceConfigurationError(EdaSdkError):
    """Raised when governance is configured inconsistently."""

    error_code = "governance_config"
