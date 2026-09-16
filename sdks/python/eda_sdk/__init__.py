from eda_sdk.contract import (
    export_contract_fixture_set,
    get_alpha_api_surface,
    get_conformance_status,
    get_sdk_contract_info,
)
from eda_sdk.service import EdaService
from eda_sdk.interfaces import PublicEdaService
from eda_sdk.models.session import EquipmentInfo, SessionInfo
from eda_sdk.models.records import (
    HealthStatus,
    ParameterValue,
    PerformanceStatus,
    PlanDefinition,
    PlanStatus,
)
from eda_sdk.models.connection import ConnectionStatus
from eda_sdk.models.metadata import InterfaceInfo
from eda_sdk.errors import (
    EdaAccountLockedError,
    EdaAmbiguousEquipmentError,
    EdaApprovalRequiredError,
    EdaAuthenticationError,
    EdaAuthorizationError,
    EdaConnectionError,
    EdaConsumerStreamError,
    EdaCredentialExpiredError,
    EdaMutationOutcomeUnknownError,
    EdaPolicyDeniedError,
    EdaProjectionUnknownError,
    EdaRateLimitedError,
    EdaRecoveryInProgressError,
    EdaSdkError,
    EdaSessionClosedByEquipmentError,
    EdaSessionError,
    EdaTimeoutError,
    translate_grpc_error,
)
from eda_sdk.governance.governed_service import (
    ApprovalRequired,
    ApprovalToken,
    AuditEvent,
    CallerIdentity,
    GovernancePolicy,
    GovernedEdaService,
    InMemoryApprovalProvider,
    InMemoryAuditSink,
    OperationClass,
    WindowRateLimiter,
)

__all__ = [
    # Core service
    "EdaService",
    "PublicEdaService",
    "SessionInfo",
    "EquipmentInfo",
    "HealthStatus",
    "InterfaceInfo",
    "ConnectionStatus",
    "ParameterValue",
    "PerformanceStatus",
    "PlanDefinition",
    "PlanStatus",
    # Typed SDK exceptions
    "EdaSdkError",
    "EdaAuthenticationError",
    "EdaAuthorizationError",
    "EdaSessionClosedByEquipmentError",
    "EdaSessionError",
    "EdaTimeoutError",
    "EdaConnectionError",
    "EdaCredentialExpiredError",
    "EdaAccountLockedError",
    "EdaRecoveryInProgressError",
    "EdaProjectionUnknownError",
    "EdaAmbiguousEquipmentError",
    "EdaConsumerStreamError",
    "EdaMutationOutcomeUnknownError",
    "EdaPolicyDeniedError",
    "EdaApprovalRequiredError",
    "EdaRateLimitedError",
    "translate_grpc_error",
    # Governed facade (production AI-facing entry point)
    "GovernedEdaService",
    "CallerIdentity",
    "GovernancePolicy",
    "OperationClass",
    "AuditEvent",
    "ApprovalRequired",
    "ApprovalToken",
    "InMemoryApprovalProvider",
    "InMemoryAuditSink",
    "WindowRateLimiter",
    # Contract helpers
    "export_contract_fixture_set",
    "get_alpha_api_surface",
    "get_conformance_status",
    "get_sdk_contract_info",
]
