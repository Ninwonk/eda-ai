"""Alert policies: user-defined triggers evaluated as records arrive."""

from eda_sdk.alerting.engine import AlertEngine
from eda_sdk.alerting.matcher import PolicyMatcher, SustainTracker
from eda_sdk.alerting.models import (
    AlertActionConfig,
    AlertDecision,
    AlertDecisionConfig,
    AlertDecisionQuery,
    AlertPolicy,
    AlertTrigger,
    AlertTriggerSpec,
    apply_policy_changes,
    decision_from_dict,
    decision_to_dict,
    policy_from_dict,
    policy_to_dict,
    trigger_to_dict,
)
from eda_sdk.alerting.store import AlertStorePort, InMemoryAlertStore, SqliteAlertStore
from eda_sdk.alerting.validator import MetadataCatalogue, ValidationResult, validate_policy

__all__ = [
    "AlertActionConfig",
    "AlertDecision",
    "AlertDecisionConfig",
    "AlertDecisionQuery",
    "AlertEngine",
    "AlertPolicy",
    "AlertStorePort",
    "AlertTrigger",
    "AlertTriggerSpec",
    "InMemoryAlertStore",
    "MetadataCatalogue",
    "PolicyMatcher",
    "SqliteAlertStore",
    "SustainTracker",
    "ValidationResult",
    "apply_policy_changes",
    "decision_from_dict",
    "decision_to_dict",
    "policy_from_dict",
    "policy_to_dict",
    "trigger_to_dict",
    "validate_policy",
]
