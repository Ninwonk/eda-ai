from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol

from eda_sdk.errors import (
    EdaApprovalRequiredError,
    EdaGovernanceConfigurationError,
    EdaPolicyDeniedError,
    EdaRateLimitedError,
)
from eda_sdk.models.connection import ConnectionState, ConnectionStatus
from eda_sdk.models.metadata import InterfaceInfo
from eda_sdk.models.records import DataQuery, PlanDefinition

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from eda_sdk.service import EdaService

logger = logging.getLogger(__name__)


class OperationClass(Enum):
    READ = "read"
    DIAGNOSTIC = "diagnostic"
    DATA_COLLECTION_WRITE = "data_collection_write"
    ADMIN = "admin"
    UNSAFE = "unsafe"


@dataclass(frozen=True)
class CallerIdentity:
    caller_id: str = "anonymous"
    caller_type: str = "user"
    user_id: str | None = None
    agent_id: str | None = None
    workflow_id: str | None = None


@dataclass
class ApprovalRequired:
    correlation_id: str
    operation: str
    risk_summary: dict[str, Any]
    message: str = "Operation requires approval"


@dataclass
class ApprovalToken:
    approval_id: str
    operation: str
    equipment_name: str | None
    caller_id: str
    argument_hash: str
    expires_at: str
    remaining_executions: int = 1


@dataclass
class AuditEvent:
    correlation_id: str
    operation: str
    operation_class: OperationClass
    decision: str
    equipment_name: str | None
    details: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    caller: dict[str, Any] = field(default_factory=dict)
    approval_id: str | None = None
    duration_ms: float | None = None
    sdk_result_summary: dict[str, Any] | None = None   # governance contract §9.9
    error_summary: dict[str, Any] | None = None        # governance contract §9.9


@dataclass
class GovernanceDecision:
    decision: str
    reason: str | None = None
    requires_approval: bool = False
    risk_summary: dict[str, Any] = field(default_factory=dict)


@dataclass
class GovernanceRequest:
    correlation_id: str
    operation: str
    operation_class: OperationClass
    equipment_name: str | None
    caller: CallerIdentity
    args: dict[str, Any]
    argument_hash: str
    risk_summary: dict[str, Any]


@dataclass
class GovernancePolicy:
    max_time_range_hours: float = 24.0
    max_query_limit: int = 5000
    default_query_limit: int = 500
    max_parameters_per_query: int = 20
    min_dcp_sample_interval: float = 0.1
    require_approval_for_dcp_write: bool = False
    default_decision: str = "deny"
    allow_dcp_write_without_approval: bool = False
    operation_overrides: dict[str, str] = field(default_factory=dict)

    def __init__(self, config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        cfg = dict(config or {})
        cfg.update(kwargs)
        self.max_time_range_hours = float(cfg.get("max_time_range_hours", 24.0))
        self.max_query_limit = int(cfg.get("max_query_limit", 5000))
        self.default_query_limit = int(cfg.get("default_query_limit", 500))
        self.max_parameters_per_query = int(cfg.get("max_parameters_per_query", 20))
        self.min_dcp_sample_interval = float(cfg.get("min_dcp_sample_interval", 0.1))
        self.require_approval_for_dcp_write = bool(
            cfg.get("require_approval_for_dcp_write", False)
        )
        self.default_decision = str(cfg.get("default_decision", "deny"))
        self.allow_dcp_write_without_approval = bool(
            cfg.get("allow_dcp_write_without_approval", False)
        )
        self.operation_overrides = dict(cfg.get("operation_overrides", {}))
        if self.default_decision not in {"allow", "deny"}:
            raise EdaGovernanceConfigurationError("default_decision must be 'allow' or 'deny'")


class ApprovalProvider(Protocol):
    def validate(self, token: ApprovalToken | str, request: GovernanceRequest) -> ApprovalToken: ...


class AuditSink(Protocol):
    def record(self, event: AuditEvent) -> None: ...


class RateLimiter(Protocol):
    def check(self, request: GovernanceRequest) -> None: ...


class ArgumentSummarizer:
    SECRET_MARKERS = (
        "password",
        "token",
        "private_key",
        "privatekey",
        "secret",
        "credential",
        "challenge_hash",
        "certificate",
    )

    def __init__(self, max_items: int = 20, max_string: int = 160) -> None:
        self.max_items = max_items
        self.max_string = max_string

    def summarize(self, value: Any) -> Any:
        return self._redact(value)

    def argument_hash(self, args: dict[str, Any]) -> str:
        payload = json.dumps(
            self._normalize(args),
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _redact(self, value: Any, key: str | None = None) -> Any:
        if key is not None and self._is_secret_key(key):
            return "<redacted>"
        if is_dataclass(value) and not isinstance(value, type):
            value = asdict(value)
        elif hasattr(value, "__dict__") and not isinstance(value, type):
            value = {
                k: v
                for k, v in vars(value).items()
                if not k.startswith("_")
            }
        if isinstance(value, dict):
            items = list(value.items())
            result = {
                str(k): self._redact(v, str(k))
                for k, v in items[: self.max_items]
            }
            if len(items) > self.max_items:
                result["<truncated>"] = len(items) - self.max_items
            return result
        if isinstance(value, (list, tuple, set)):
            items = list(value)
            result = [self._redact(item) for item in items[: self.max_items]]
            if len(items) > self.max_items:
                result.append({"<truncated>": len(items) - self.max_items})
            return result
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, str) and len(value) > self.max_string:
            return value[: self.max_string] + "...<truncated>"
        return value

    def _normalize(self, value: Any) -> Any:
        if is_dataclass(value) and not isinstance(value, type):
            value = asdict(value)
        elif hasattr(value, "__dict__") and not isinstance(value, type):
            value = {
                k: v
                for k, v in vars(value).items()
                if not k.startswith("_")
            }
        if isinstance(value, dict):
            return {str(k): self._normalize(v) for k, v in sorted(value.items())}
        if isinstance(value, (list, tuple, set)):
            return [self._normalize(item) for item in value]
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        return value

    def _is_secret_key(self, key: str) -> bool:
        normalized = key.lower().replace("-", "_")
        return any(marker in normalized for marker in self.SECRET_MARKERS)


class InMemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> None:
        self.events.append(event)


class DecisionCache:
    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._entries: dict[tuple[str, str, str | None, str], tuple[float, GovernanceDecision]] = {}

    def get(self, request: GovernanceRequest) -> GovernanceDecision | None:
        key = self._key(request)
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, decision = entry
        if time.monotonic() > expires_at:
            self._entries.pop(key, None)
            return None
        return decision

    def put(self, request: GovernanceRequest, decision: GovernanceDecision) -> None:
        self._entries[self._key(request)] = (
            time.monotonic() + self.ttl_seconds,
            decision,
        )

    def _key(self, request: GovernanceRequest) -> tuple[str, str, str | None, str]:
        return (
            request.caller.caller_id,
            request.operation,
            request.equipment_name,
            request.argument_hash,
        )


class InMemoryApprovalProvider:
    def __init__(self) -> None:
        self._tokens: dict[str, ApprovalToken] = {}

    def issue(
        self,
        request: GovernanceRequest,
        *,
        ttl_seconds: float = 300.0,
        execution_count: int = 1,
        approval_id: str | None = None,
    ) -> ApprovalToken:
        token = ApprovalToken(
            approval_id=approval_id or f"approval-{uuid.uuid4().hex[:12]}",
            operation=request.operation,
            equipment_name=request.equipment_name,
            caller_id=request.caller.caller_id,
            argument_hash=request.argument_hash,
            expires_at=(datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat(),
            remaining_executions=execution_count,
        )
        self._tokens[token.approval_id] = token
        return token

    def validate(self, token: ApprovalToken | str, request: GovernanceRequest) -> ApprovalToken:
        approval = self._resolve(token)
        now = datetime.now(UTC)
        expires_at = datetime.fromisoformat(approval.expires_at)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if now >= expires_at:
            raise EdaApprovalRequiredError(
                request.operation,
                request.correlation_id,
                {"reason": "approval_expired", **request.risk_summary},
            )
        mismatches: list[str] = []
        if approval.operation != request.operation:
            mismatches.append("operation")
        if approval.equipment_name != request.equipment_name:
            mismatches.append("equipment")
        if approval.caller_id != request.caller.caller_id:
            mismatches.append("caller")
        if approval.argument_hash != request.argument_hash:
            mismatches.append("argument_hash")
        if approval.remaining_executions <= 0:
            mismatches.append("execution_count")
        if mismatches:
            raise EdaApprovalRequiredError(
                request.operation,
                request.correlation_id,
                {"reason": "approval_scope_mismatch", "mismatches": mismatches, **request.risk_summary},
            )
        approval.remaining_executions -= 1
        return approval

    def _resolve(self, token: ApprovalToken | str) -> ApprovalToken:
        if isinstance(token, ApprovalToken):
            return token
        if token not in self._tokens:
            raise EdaGovernanceConfigurationError(f"unknown approval token {token!r}")
        return self._tokens[token]


class WindowRateLimiter:
    def __init__(
        self,
        *,
        max_calls: int = 100,
        window_seconds: float = 60.0,
        scopes: tuple[str, ...] = ("caller", "operation", "equipment"),
    ) -> None:
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self.scopes = scopes
        self._hits: dict[tuple[str, ...], list[float]] = {}

    def check(self, request: GovernanceRequest) -> None:
        now = time.monotonic()
        key = tuple(self._scope_value(scope, request) for scope in self.scopes)
        hits = [hit for hit in self._hits.get(key, []) if now - hit < self.window_seconds]
        if len(hits) >= self.max_calls:
            oldest = min(hits)
            retry_after = max(0.0, self.window_seconds - (now - oldest))
            self._hits[key] = hits
            raise EdaRateLimitedError(request.operation, retry_after)
        hits.append(now)
        self._hits[key] = hits

    def _scope_value(self, scope: str, request: GovernanceRequest) -> str:
        if scope == "caller":
            return request.caller.caller_id
        if scope == "agent":
            return request.caller.agent_id or ""
        if scope == "workflow":
            return request.caller.workflow_id or ""
        if scope == "operation":
            return request.operation
        if scope == "operation_class":
            return request.operation_class.value
        if scope == "equipment":
            return request.equipment_name or ""
        raise EdaGovernanceConfigurationError(f"unknown rate limit scope {scope!r}")


class PolicyEngine:
    def __init__(self, policy: GovernancePolicy) -> None:
        self.policy = policy

    def evaluate(self, request: GovernanceRequest) -> GovernanceDecision:
        if request.operation_class == OperationClass.UNSAFE:
            return GovernanceDecision("deny", "operation classified unsafe")
        bound_violation = _check_query_bounds(request.args, self.policy)
        if bound_violation is not None:
            return GovernanceDecision("deny", bound_violation)
        write_classes = {OperationClass.DATA_COLLECTION_WRITE, OperationClass.ADMIN}
        if request.operation_class in write_classes:
            if self.policy.allow_dcp_write_without_approval:
                return GovernanceDecision("allow")
            if self.policy.require_approval_for_dcp_write or request.operation_class == OperationClass.ADMIN:
                return GovernanceDecision(
                    "approval_required",
                    "write/admin operation requires scoped approval",
                    True,
                    request.risk_summary,
                )
        return GovernanceDecision("allow")


_OPERATION_CLASSIFICATION: dict[str, OperationClass] = {
    "connect": OperationClass.DIAGNOSTIC,
    "disconnect": OperationClass.DIAGNOSTIC,
    "health_check": OperationClass.READ,
    "discover_interfaces": OperationClass.READ,
    "get_e132_security_snapshot": OperationClass.ADMIN,
    "get_equipment_metadata": OperationClass.READ,
    "get_equipment_structure": OperationClass.READ,
    "get_node_descriptions": OperationClass.READ,
    "get_parameters_metadata": OperationClass.READ,
    "get_events_metadata": OperationClass.READ,
    "get_exceptions_metadata": OperationClass.READ,
    "get_type_definitions": OperationClass.READ,
    "get_units": OperationClass.READ,
    "get_semi_object_types": OperationClass.READ,
    "get_latest_metadata_revision": OperationClass.READ,
    "get_metadata_status": OperationClass.READ,
    "get_full_metadata": OperationClass.READ,
    "list_connections": OperationClass.READ,
    "list_defined_plans": OperationClass.READ,
    "list_active_plans": OperationClass.READ,
    "get_plan_definition": OperationClass.READ,
    "query_collected_data": OperationClass.READ,
    "query_events": OperationClass.READ,
    "query_exceptions": OperationClass.READ,
    "query_notifications": OperationClass.READ,
    "get_consumer_status": OperationClass.DIAGNOSTIC,
    "wait_for_records": OperationClass.DIAGNOSTIC,
    "start_phase1_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "stop_phase1_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "start_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "stop_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "define_plan": OperationClass.DATA_COLLECTION_WRITE,
    "activate_plan": OperationClass.DATA_COLLECTION_WRITE,
    "deactivate_plan": OperationClass.DATA_COLLECTION_WRITE,
    "delete_plan": OperationClass.DATA_COLLECTION_WRITE,
    "get_runtime_status": OperationClass.DIAGNOSTIC,
    "get_plan_projection": OperationClass.DIAGNOSTIC,
    "reconcile": OperationClass.DIAGNOSTIC,
    "get_stream_status": OperationClass.DIAGNOSTIC,
    "get_clock_drift": OperationClass.DIAGNOSTIC,
    "get_fallback_signals": OperationClass.DIAGNOSTIC,
    "clear_fallback_signals": OperationClass.DIAGNOSTIC,
    # Canonical aliases
    "get_parameters": OperationClass.READ,
    "get_state_machines": OperationClass.READ,
    "get_events": OperationClass.READ,
    "get_exceptions": OperationClass.READ,
    # Equipment identity & security
    "get_equipment_info": OperationClass.READ,
    "rotate_acl_password": OperationClass.ADMIN,
    # Live equipment state
    "read_parameters": OperationClass.READ,
    "get_current_exceptions": OperationClass.READ,
    "get_current_performance_status": OperationClass.DIAGNOSTIC,
    "get_equipment_time": OperationClass.READ,
    # Alert policies. Writes are DIAGNOSTIC by decision (2026-09-17): they
    # configure the SDK's own alerting, never the equipment, so they are not
    # approval-gated and stay available in degraded read-only mode. Operators
    # can re-class them through GovernancePolicy.operation_overrides.
    "create_alert_policy": OperationClass.DIAGNOSTIC,
    "update_alert_policy": OperationClass.DIAGNOSTIC,
    "delete_alert_policy": OperationClass.DIAGNOSTIC,
    "set_alert_policy_enabled": OperationClass.DIAGNOSTIC,
    "record_alert_decision": OperationClass.DIAGNOSTIC,
    "ack_alert_triggers": OperationClass.DIAGNOSTIC,
    "get_alert_policy": OperationClass.READ,
    "list_alert_policies": OperationClass.READ,
    "test_alert_policy": OperationClass.READ,
    "poll_alert_triggers": OperationClass.READ,
    "query_alert_decisions": OperationClass.READ,
}


def _new_cid() -> str:
    return f"gov-{uuid.uuid4().hex[:16]}"


def _check_query_bounds(args: dict[str, Any], policy: GovernancePolicy) -> str | None:
    query = args.get("query")
    time_range = getattr(query, "time_range", None) if query is not None else args.get("time_range")
    if time_range is not None:
        start = getattr(time_range, "start", None)
        end = getattr(time_range, "end", None)
        if start is not None and end is not None:
            if start.tzinfo is None:
                start = start.replace(tzinfo=UTC)
            if end.tzinfo is None:
                end = end.replace(tzinfo=UTC)
            delta_hours = (end - start).total_seconds() / 3600.0
            if delta_hours > policy.max_time_range_hours:
                return (
                    f"query time range {delta_hours:.1f}h exceeds maximum "
                    f"{policy.max_time_range_hours}h"
                )
    limit = getattr(query, "limit", None) if query is not None else args.get("limit")
    if limit is not None and limit > policy.max_query_limit:
        return f"query limit {limit} exceeds maximum {policy.max_query_limit}"
    param_names = (
        getattr(query, "parameter_names", None)
        if query is not None
        else args.get("param_names")
    )
    if param_names and len(param_names) > policy.max_parameters_per_query:
        return (
            f"parameter_names count {len(param_names)} exceeds maximum "
            f"{policy.max_parameters_per_query}"
        )
    return None


class GovernedEdaService:
    """Governed facade over EdaService with approval, limits, redacted audit, and degraded mode."""

    OPERATION_CLASSIFICATION = _OPERATION_CLASSIFICATION

    def __init__(
        self,
        sdk: EdaService,
        policy: GovernancePolicy | None = None,
        *,
        approval_provider: ApprovalProvider | None = None,
        rate_limiter: RateLimiter | None = None,
        audit_sink: InMemoryAuditSink | None = None,
        argument_summarizer: ArgumentSummarizer | None = None,
        decision_cache: DecisionCache | None = None,
        caller: CallerIdentity | None = None,
    ) -> None:
        self._sdk = sdk
        self._policy = policy or GovernancePolicy()
        self._policy_engine = PolicyEngine(self._policy)
        self._approval_provider = approval_provider
        self._rate_limiter = rate_limiter
        self._audit_sink = audit_sink or InMemoryAuditSink()
        self._summarizer = argument_summarizer or ArgumentSummarizer()
        self._decision_cache = decision_cache
        self._default_caller = caller or CallerIdentity()

    def _classify(self, operation: str) -> OperationClass:
        override = self._policy.operation_overrides.get(operation)
        if override is not None:
            return OperationClass(override)
        cls = _OPERATION_CLASSIFICATION.get(operation)
        if cls is None:
            logger.warning("Unknown operation %r; failing closed (UNSAFE)", operation)
            return OperationClass.UNSAFE
        return cls

    def _request(
        self,
        operation: str,
        equipment_name: str | None,
        args: dict[str, Any],
        caller: CallerIdentity | None,
    ) -> GovernanceRequest:
        op_class = self._classify(operation)
        risk = self._risk_summary(operation, args)
        return GovernanceRequest(
            correlation_id=_new_cid(),
            operation=operation,
            operation_class=op_class,
            equipment_name=equipment_name,
            caller=caller or self._default_caller,
            args=args,
            argument_hash=self._summarizer.argument_hash(args),
            risk_summary=risk,
        )

    def _risk_summary(self, operation: str, args: dict[str, Any]) -> dict[str, Any]:
        risk: dict[str, Any] = {"operation": operation}
        if "plan_name" in args:
            risk["plan_name"] = args["plan_name"]
        if "plan_id" in args:
            risk["plan_id"] = args["plan_id"]
        if "sampling_interval_seconds" in args:
            risk["sampling_interval_seconds"] = args["sampling_interval_seconds"]
        if "parameters" in args:
            risk["parameter_count"] = len(args.get("parameters") or [])
        return risk

    def issue_approval_token(
        self,
        operation: str,
        equipment_name: str | None,
        args: dict[str, Any],
        *,
        caller: CallerIdentity | None = None,
        ttl_seconds: float = 300.0,
        execution_count: int = 1,
    ) -> ApprovalToken:
        issuer = getattr(self._approval_provider, "issue", None)
        if issuer is None:
            raise EdaGovernanceConfigurationError(
                "approval_provider with issue() is required to create approval tokens"
            )
        request = self._request(operation, equipment_name, args, caller)
        return issuer(request, ttl_seconds=ttl_seconds, execution_count=execution_count)

    async def _call(
        self,
        operation: str,
        equipment_name: str | None,
        args: dict[str, Any],
        invoke: Callable[[], Awaitable[Any]],
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
        return_approval_required: bool = True,
    ) -> Any:
        request = self._request(operation, equipment_name, args, caller)
        start = time.monotonic()
        approval_id: str | None = None
        try:
            degraded = self._is_degraded(equipment_name)
            if degraded and request.operation_class in {
                OperationClass.DATA_COLLECTION_WRITE,
                OperationClass.ADMIN,
                OperationClass.UNSAFE,
            }:
                self._audit(request, "degraded_read_only", {"reason": "recovery_in_progress"}, start)
                raise EdaPolicyDeniedError(operation, "equipment is degraded read-only", request.correlation_id)

            if self._rate_limiter is not None:
                self._rate_limiter.check(request)

            decision = self._decision_cache.get(request) if self._decision_cache else None
            if decision is None:
                decision = self._policy_engine.evaluate(request)
                if self._decision_cache is not None:
                    self._decision_cache.put(request, decision)

            if decision.decision == "deny":
                details = {"reason": decision.reason, "args": self._summarizer.summarize(args)}
                self._audit(request, "deny", details, start)
                if str(decision.reason or "").startswith("query "):
                    raise ValueError(f"Query bound exceeded: {decision.reason}")
                raise EdaPolicyDeniedError(operation, decision.reason or "denied", request.correlation_id)

            if decision.requires_approval:
                if approval_token is None:
                    self._audit(request, "approval_required", decision.risk_summary, start)
                    if return_approval_required:
                        return ApprovalRequired(
                            correlation_id=request.correlation_id,
                            operation=operation,
                            risk_summary=decision.risk_summary,
                        )
                    raise EdaApprovalRequiredError(
                        operation, request.correlation_id, decision.risk_summary
                    )
                if self._approval_provider is None:
                    raise EdaGovernanceConfigurationError(
                        "approval_provider is required to validate approval tokens"
                    )
                approval = self._approval_provider.validate(approval_token, request)
                approval_id = approval.approval_id

            result = await invoke()
            details = {
                "args": self._summarizer.summarize(args),
                "result": self._summarize_result(result),
            }
            if degraded:
                details["local_only"] = True
            self._audit(request, "allow", details, start, approval_id=approval_id)
            return result
        except EdaRateLimitedError as exc:
            self._audit(
                request,
                "rate_limited",
                {"retry_after_seconds": exc.retry_after_seconds},
                start,
            )
            raise
        except EdaApprovalRequiredError:
            self._audit(request, "approval_required", {"reason": "approval_invalid"}, start)
            raise
        except Exception as exc:
            if isinstance(exc, (EdaPolicyDeniedError, ValueError)):
                raise
            self._audit(
                request,
                "sdk_error",
                {"error_type": type(exc).__name__, "error": str(exc)},
                start,
                approval_id=approval_id,
            )
            raise

    def _is_degraded(self, equipment_name: str | None) -> bool:
        if equipment_name is None:
            return False
        registry = getattr(self._sdk, "_registry", None)
        if registry is None:
            return False
        try:
            return registry.get_state(equipment_name) == ConnectionState.DEGRADED_READ_ONLY
        except Exception:
            return False

    def _audit(
        self,
        request: GovernanceRequest,
        decision: str,
        details: dict[str, Any],
        start: float,
        *,
        approval_id: str | None = None,
    ) -> None:
        summarized = self._summarizer.summarize(details)
        result_summary = summarized.get("result") if decision == "allow" else None
        error_summary = None
        if decision == "sdk_error":
            error_summary = {
                key: summarized[key] for key in ("error_type", "error") if key in summarized
            } or None
        event = AuditEvent(
            correlation_id=request.correlation_id,
            operation=request.operation,
            operation_class=request.operation_class,
            decision=decision,
            equipment_name=request.equipment_name,
            details=summarized,
            caller=asdict(request.caller),
            approval_id=approval_id,
            duration_ms=round((time.monotonic() - start) * 1000.0, 3),
            sdk_result_summary=result_summary if isinstance(result_summary, dict) else None,
            error_summary=error_summary,
        )
        self._audit_sink.record(event)

    def _summarize_result(self, result: Any) -> dict[str, Any]:
        if isinstance(result, list):
            return {"type": "list", "count": len(result)}
        if result is None:
            return {"type": "none"}
        if is_dataclass(result) and not isinstance(result, type):
            return {"type": type(result).__name__}
        if isinstance(result, dict):
            return {"type": "dict", "keys": sorted(str(k) for k in result.keys())[:20]}
        return {"type": type(result).__name__}

    def get_audit_events(self) -> list[AuditEvent]:
        return list(self._audit_sink.events)

    def build_approval_request(
        self,
        operation: str,
        equipment_name: str | None,
        args: dict[str, Any],
        caller: CallerIdentity | None = None,
    ) -> GovernanceRequest:
        return self._request(operation, equipment_name, args, caller)

    async def connect(
        self,
        equipment_name: str,
        principal_id: str | None = None,
        password: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> None:
        return await self._call(
            "connect",
            equipment_name,
            {"principal_id": principal_id, "password": password},
            lambda: self._sdk.connect(equipment_name, principal_id, password),
            caller=caller,
        )

    async def disconnect(self, equipment_name: str, *, caller: CallerIdentity | None = None) -> None:
        return await self._call(
            "disconnect",
            equipment_name,
            {},
            lambda: self._sdk.disconnect(equipment_name),
            caller=caller,
        )

    async def health_check(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> dict[str, Any]:
        return await self._call(
            "health_check",
            equipment_name,
            {},
            lambda: self._sdk.health_check(equipment_name),
            caller=caller,
        )

    async def discover_interfaces(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> list[InterfaceInfo]:
        return await self._call(
            "discover_interfaces",
            equipment_name,
            {},
            lambda: self._sdk.discover_interfaces(equipment_name),
            caller=caller,
        )

    async def list_connections(self, *, caller: CallerIdentity | None = None) -> list[ConnectionStatus]:
        return await self._call(
            "list_connections",
            None,
            {},
            lambda: self._sdk.list_connections(),
            caller=caller,
        )

    async def get_equipment_metadata(
        self, equipment_name: str, *, caller: CallerIdentity | None = None
    ) -> dict[str, Any]:
        return await self._call(
            "get_equipment_metadata",
            equipment_name,
            {},
            lambda: self._sdk.get_equipment_metadata(equipment_name),
            caller=caller,
        )

    async def get_equipment_structure(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call(
            "get_equipment_structure",
            equipment_name,
            {},
            lambda: self._sdk.get_equipment_structure(equipment_name),
            caller=caller,
        )

    async def get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
        filter_mask: int = 0,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "get_node_descriptions",
            equipment_name,
            {"node_ids": node_ids, "filter_mask": filter_mask},
            lambda: self._sdk.get_node_descriptions(
                equipment_name,
                node_ids=node_ids,
                filter_mask=filter_mask,
            ),
            caller=caller,
        )

    async def get_parameters_metadata(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_parameters_metadata", equipment_name, {}, lambda: self._sdk.get_parameters_metadata(equipment_name), caller=caller)

    async def get_events_metadata(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_events_metadata", equipment_name, {}, lambda: self._sdk.get_events_metadata(equipment_name), caller=caller)

    async def get_exceptions_metadata(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_exceptions_metadata", equipment_name, {}, lambda: self._sdk.get_exceptions_metadata(equipment_name), caller=caller)

    async def get_type_definitions(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_type_definitions", equipment_name, {}, lambda: self._sdk.get_type_definitions(equipment_name), caller=caller)

    async def get_units(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_units", equipment_name, {}, lambda: self._sdk.get_units(equipment_name), caller=caller)

    async def get_semi_object_types(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_semi_object_types", equipment_name, {}, lambda: self._sdk.get_semi_object_types(equipment_name), caller=caller)

    async def get_latest_metadata_revision(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_latest_metadata_revision", equipment_name, {}, lambda: self._sdk.get_latest_metadata_revision(equipment_name), caller=caller)

    async def get_full_metadata(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_full_metadata", equipment_name, {}, lambda: self._sdk.get_full_metadata(equipment_name), caller=caller)

    async def get_metadata_status(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_metadata_status", equipment_name, {}, lambda: self._sdk.get_metadata_status(equipment_name), caller=caller)

    async def list_defined_plans(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> list[str]:
        return await self._call("list_defined_plans", equipment_name, {}, lambda: self._sdk.list_defined_plans(equipment_name), caller=caller)

    async def list_active_plans(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> list[str]:
        return await self._call("list_active_plans", equipment_name, {}, lambda: self._sdk.list_active_plans(equipment_name), caller=caller)

    async def get_plan_definition(
        self, equipment_name: str, plan_id: str, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_plan_definition", equipment_name, {"plan_id": plan_id}, lambda: self._sdk.get_plan_definition(equipment_name, plan_id), caller=caller)

    async def get_consumer_status(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_consumer_status", equipment_name, {}, lambda: self._sdk.get_consumer_status(equipment_name), caller=caller)

    async def get_fallback_signals(
        self, limit: int | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        async def _invoke() -> Any:
            return self._sdk.get_fallback_signals(limit)

        return await self._call("get_fallback_signals", None, {"limit": limit}, _invoke, caller=caller)

    async def clear_fallback_signals(self, *, caller: CallerIdentity | None = None) -> None:
        async def _invoke() -> None:
            self._sdk.clear_fallback_signals()

        await self._call("clear_fallback_signals", None, {}, _invoke, caller=caller)

    async def wait_for_records(
        self,
        equipment_name: str | None = None,
        min_records: int = 1,
        timeout_seconds: float = 10.0,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "wait_for_records",
            equipment_name,
            {"min_records": min_records, "timeout_seconds": timeout_seconds},
            lambda: self._sdk.wait_for_records(equipment_name, min_records, timeout_seconds),
            caller=caller,
        )

    async def query_collected_data(
        self,
        equipment_name: Any,
        plan_id: str | None = None,
        time_range: Any = None,
        param_names: list[str] | tuple[str, ...] | None = None,
        locator: str | None = None,
        node_id: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> list[Any]:
        if isinstance(equipment_name, DataQuery):
            query = equipment_name
            eq_name = query.equipment_name
            return await self._call(
                "query_collected_data",
                eq_name,
                {"query": query},
                lambda: self._sdk.query_collected_data(query),
                caller=caller,
            )
        args = {
            "equipment_name": equipment_name,
            "plan_id": plan_id,
            "time_range": time_range,
            "param_names": list(param_names) if param_names else [],
            "locator": locator,
            "node_id": node_id,
        }
        return await self._call(
            "query_collected_data",
            equipment_name,
            args,
            lambda: self._sdk.query_collected_data(
                equipment_name,
                plan_id=plan_id,
                time_range=time_range,
                param_names=param_names,
                locator=locator,
                node_id=node_id,
            ),
            caller=caller,
        )

    async def query_events(
        self,
        equipment_name: str,
        time_range: Any = None,
        event_name: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> list[Any]:
        return await self._call(
            "query_events",
            equipment_name,
            {"time_range": time_range, "event_name": event_name},
            lambda: self._sdk.query_events(equipment_name, time_range=time_range, event_name=event_name),
            caller=caller,
        )

    async def query_exceptions(
        self,
        equipment_name: str,
        time_range: Any = None,
        severity: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> list[Any]:
        return await self._call(
            "query_exceptions",
            equipment_name,
            {"time_range": time_range, "severity": severity},
            lambda: self._sdk.query_exceptions(equipment_name, time_range=time_range, severity=severity),
            caller=caller,
        )

    async def query_notifications(
        self,
        equipment_name: str,
        time_range: Any = None,
        notification_type: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> list[Any]:
        return await self._call(
            "query_notifications",
            equipment_name,
            {"time_range": time_range, "notification_type": notification_type},
            lambda: self._sdk.query_notifications(equipment_name, time_range=time_range, notification_type=notification_type),
            caller=caller,
        )

    async def define_plan(
        self,
        plan_name_or_equipment_name: str | None = None,
        parameters_or_plan_def: Any = None,
        sampling_interval_seconds: float | None = None,
        *,
        plan_name: str | None = None,
        parameters: tuple[str, ...] | list[str] | None = None,
        equipment_name: str | None = None,
        events: tuple[str, ...] | list[str] | None = None,
        exceptions: tuple[str, ...] | list[str] | None = None,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        # Support keyword-only form: define_plan(plan_name=..., parameters=..., ...)
        if plan_name is not None and parameters is not None:
            eq_name = equipment_name
            resolved_params = tuple(parameters)
            resolved_events = tuple(events) if events else ()
            resolved_exceptions = tuple(exceptions) if exceptions else ()
            args = {
                "plan_name": plan_name,
                "parameters": list(resolved_params),
                "sampling_interval_seconds": sampling_interval_seconds or 1.0,
                "events": list(resolved_events),
                "exceptions": list(resolved_exceptions),
            }
            invoke = lambda: self._sdk.define_plan(
                plan_name=plan_name,
                parameters=resolved_params,
                sampling_interval_seconds=sampling_interval_seconds or 1.0,
                equipment_name=eq_name,
                events=resolved_events,
                exceptions=resolved_exceptions,
            )
        elif isinstance(parameters_or_plan_def, PlanDefinition):
            eq_name = plan_name_or_equipment_name
            plan_def = parameters_or_plan_def
            args = {"plan_def": plan_def}
            invoke = lambda: self._sdk.define_plan(eq_name, plan_def)
        else:
            eq_name = equipment_name
            resolved_name = plan_name_or_equipment_name
            resolved_params = tuple(parameters_or_plan_def) if parameters_or_plan_def is not None else ()
            args = {
                "plan_name": resolved_name,
                "parameters": list(resolved_params),
                "sampling_interval_seconds": sampling_interval_seconds or 1.0,
            }
            invoke = lambda: self._sdk.define_plan(
                resolved_name,
                resolved_params,
                sampling_interval_seconds or 1.0,
                equipment_name=eq_name,
            )
        return await self._call(
            "define_plan",
            eq_name,
            args,
            invoke,
            caller=caller,
            approval_token=approval_token,
        )

    async def activate_plan(
        self,
        equipment_name: str,
        plan_id: str | None = None,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._sdk._require_single_equipment(None)
        return await self._call(
            "activate_plan",
            equipment_name,
            {"plan_id": plan_id},
            lambda: self._sdk.activate_plan(equipment_name, plan_id),
            caller=caller,
            approval_token=approval_token,
        )

    async def deactivate_plan(
        self,
        equipment_name: str,
        plan_id: str | None = None,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._sdk._require_single_equipment(None)
        return await self._call(
            "deactivate_plan",
            equipment_name,
            {"plan_id": plan_id},
            lambda: self._sdk.deactivate_plan(equipment_name, plan_id),
            caller=caller,
            approval_token=approval_token,
        )

    async def delete_plan(
        self,
        equipment_name: str,
        plan_id: str | None = None,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        if plan_id is None:
            plan_id = equipment_name
            equipment_name = self._sdk._require_single_equipment(None)
        return await self._call(
            "delete_plan",
            equipment_name,
            {"plan_id": plan_id},
            lambda: self._sdk.delete_plan(equipment_name, plan_id),
            caller=caller,
            approval_token=approval_token,
        )

    async def get_runtime_status(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_runtime_status", equipment_name, {}, lambda: self._sdk.get_runtime_status(equipment_name), caller=caller)

    async def get_plan_projection(
        self,
        equipment_name: str,
        plan_id: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call("get_plan_projection", equipment_name, {"plan_id": plan_id}, lambda: self._sdk.get_plan_projection(equipment_name, plan_id), caller=caller)

    async def reconcile(
        self, equipment_name: str, scope: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("reconcile", equipment_name, {"scope": scope}, lambda: self._sdk.reconcile(equipment_name, scope), caller=caller)

    async def get_stream_status(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_stream_status", equipment_name, {}, lambda: self._sdk.get_stream_status(equipment_name), caller=caller)

    async def get_clock_drift(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_clock_drift", equipment_name, {}, lambda: self._sdk.get_clock_drift(equipment_name), caller=caller)

    async def start_phase1_default_collection(
        self,
        equipment_name: str | None = None,
        sampling_interval_seconds: float = 1.0,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        return await self._call(
            "start_phase1_default_collection",
            equipment_name,
            {"sampling_interval_seconds": sampling_interval_seconds},
            lambda: self._sdk.start_phase1_default_collection(equipment_name, sampling_interval_seconds),
            caller=caller,
            approval_token=approval_token,
        )

    async def stop_phase1_default_collection(
        self,
        equipment_name: str | None = None,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        return await self._call(
            "stop_phase1_default_collection",
            equipment_name,
            {},
            lambda: self._sdk.stop_phase1_default_collection(equipment_name),
            caller=caller,
            approval_token=approval_token,
        )

    async def start_default_collection(
        self,
        equipment_name: str | None = None,
        sampling_interval_seconds: float = 1.0,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        """Start the default data collection plan."""
        return await self._call(
            "start_default_collection",
            equipment_name,
            {"sampling_interval_seconds": sampling_interval_seconds},
            lambda: self._sdk.start_default_collection(equipment_name, sampling_interval_seconds),
            caller=caller,
            approval_token=approval_token,
        )

    async def stop_default_collection(
        self,
        equipment_name: str | None = None,
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        """Stop the default data collection plan."""
        return await self._call(
            "stop_default_collection",
            equipment_name,
            {},
            lambda: self._sdk.stop_default_collection(equipment_name),
            caller=caller,
            approval_token=approval_token,
        )

    # ------------------------------------------------------------------
    # Canonical alias pass-throughs
    # ------------------------------------------------------------------

    async def get_parameters(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "get_parameters",
            equipment_name,
            {"locator": locator},
            lambda: self._sdk.get_parameters(equipment_name, locator=locator),
            caller=caller,
        )

    async def get_state_machines(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_state_machines", equipment_name, {}, lambda: self._sdk.get_state_machines(equipment_name), caller=caller)

    async def get_events(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "get_events",
            equipment_name,
            {"locator": locator},
            lambda: self._sdk.get_events(equipment_name, locator=locator),
            caller=caller,
        )

    async def get_exceptions(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "get_exceptions",
            equipment_name,
            {"locator": locator},
            lambda: self._sdk.get_exceptions(equipment_name, locator=locator),
            caller=caller,
        )

    # ------------------------------------------------------------------
    # Equipment identity & security pass-throughs
    # ------------------------------------------------------------------

    async def get_equipment_info(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_equipment_info", equipment_name, {}, lambda: self._sdk.get_equipment_info(equipment_name), caller=caller)

    async def rotate_acl_password(
        self,
        equipment_name: str,
        credential_ref: str,
        principal_id: str = "ADMIN",
        *,
        caller: CallerIdentity | None = None,
        approval_token: ApprovalToken | str | None = None,
    ) -> Any:
        return await self._call(
            "rotate_acl_password",
            equipment_name,
            {"principal_id": principal_id, "credential_ref": credential_ref},
            lambda: self._sdk.rotate_acl_password(equipment_name, credential_ref, principal_id),
            caller=caller,
            approval_token=approval_token,
        )

    # ------------------------------------------------------------------
    # Live equipment state pass-throughs
    # ------------------------------------------------------------------

    async def read_parameters(
        self,
        equipment_name: str | None = None,
        param_names: list[str] | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "read_parameters",
            equipment_name,
            {"param_names": param_names},
            lambda: self._sdk.read_parameters(equipment_name, param_names),
            caller=caller,
        )

    async def get_current_exceptions(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_current_exceptions", equipment_name, {}, lambda: self._sdk.get_current_exceptions(equipment_name), caller=caller)

    async def get_current_performance_status(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_current_performance_status", equipment_name, {}, lambda: self._sdk.get_current_performance_status(equipment_name), caller=caller)

    async def get_equipment_time(
        self, equipment_name: str | None = None, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call("get_equipment_time", equipment_name, {}, lambda: self._sdk.get_equipment_time(equipment_name), caller=caller)

    # ------------------------------------------------------------------
    # Alert policy pass-throughs
    # ------------------------------------------------------------------

    async def create_alert_policy(
        self, policy: Any, *, created_by: str = "", caller: CallerIdentity | None = None
    ) -> Any:
        identity = caller or self._default_caller
        actor = created_by or identity.user_id or identity.agent_id or identity.caller_id or ""
        return await self._call(
            "create_alert_policy",
            policy.equipment_name,
            {"name": policy.name, "trigger_kind": policy.trigger.kind, "decision_mode": policy.decision.mode,
             "channels": list(policy.action.channels)},
            lambda: self._sdk.create_alert_policy(policy, created_by=actor),
            caller=caller,
        )

    async def update_alert_policy(
        self, policy_id: str, changes: dict[str, Any], *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call(
            "update_alert_policy",
            None,
            {"policy_id": policy_id, "changed_fields": sorted(changes.keys())},
            lambda: self._sdk.update_alert_policy(policy_id, changes),
            caller=caller,
        )

    async def set_alert_policy_enabled(
        self, policy_id: str, enabled: bool, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call(
            "set_alert_policy_enabled",
            None,
            {"policy_id": policy_id, "enabled": enabled},
            lambda: self._sdk.set_alert_policy_enabled(policy_id, enabled),
            caller=caller,
        )

    async def delete_alert_policy(self, policy_id: str, *, caller: CallerIdentity | None = None) -> Any:
        return await self._call(
            "delete_alert_policy",
            None,
            {"policy_id": policy_id},
            lambda: self._sdk.delete_alert_policy(policy_id),
            caller=caller,
        )

    async def get_alert_policy(self, policy_id: str, *, caller: CallerIdentity | None = None) -> Any:
        return await self._call(
            "get_alert_policy", None, {"policy_id": policy_id},
            lambda: self._sdk.get_alert_policy(policy_id), caller=caller,
        )

    async def list_alert_policies(
        self, equipment_name: str | None = None, enabled_only: bool = False, *, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call(
            "list_alert_policies",
            equipment_name,
            {"enabled_only": enabled_only},
            lambda: self._sdk.list_alert_policies(equipment_name, enabled_only),
            caller=caller,
        )

    async def test_alert_policy(
        self, policy: Any, time_range: Any = None, *, limit: int | None = None, caller: CallerIdentity | None = None
    ) -> Any:
        return await self._call(
            "test_alert_policy",
            policy.equipment_name,
            {"name": policy.name, "trigger_kind": policy.trigger.kind, "time_range": time_range, "limit": limit},
            lambda: self._sdk.test_alert_policy(policy, time_range, limit=limit),
            caller=caller,
        )

    async def poll_alert_triggers(
        self,
        after_sequence: int = 0,
        limit: int = 100,
        equipment_name: str | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "poll_alert_triggers",
            equipment_name,
            {"after_sequence": after_sequence, "limit": limit},
            lambda: self._sdk.poll_alert_triggers(after_sequence, limit, equipment_name),
            caller=caller,
        )

    async def ack_alert_triggers(self, trigger_ids: list[str], *, caller: CallerIdentity | None = None) -> Any:
        return await self._call(
            "ack_alert_triggers",
            None,
            {"count": len(trigger_ids)},
            lambda: self._sdk.ack_alert_triggers(trigger_ids),
            caller=caller,
        )

    async def record_alert_decision(self, decision: Any, *, caller: CallerIdentity | None = None) -> Any:
        return await self._call(
            "record_alert_decision",
            decision.equipment_name,
            {"policy_id": decision.policy_id, "trigger_id": decision.trigger_id, "notify": decision.notify,
             "decided_by": decision.decided_by},
            lambda: self._sdk.record_alert_decision(decision),
            caller=caller,
        )

    async def query_alert_decisions(
        self,
        equipment_name: str | None = None,
        policy_id: str | None = None,
        time_range: Any = None,
        notify_only: bool = False,
        limit: int | None = None,
        *,
        caller: CallerIdentity | None = None,
    ) -> Any:
        return await self._call(
            "query_alert_decisions",
            equipment_name,
            {"policy_id": policy_id, "time_range": time_range, "notify_only": notify_only, "limit": limit},
            lambda: self._sdk.query_alert_decisions(
                equipment_name, policy_id, time_range, notify_only, limit
            ),
            caller=caller,
        )

    def close(self) -> None:
        self._sdk.close()
