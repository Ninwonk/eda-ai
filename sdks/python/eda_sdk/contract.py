from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eda_sdk.version import PROJECT_VERSION, RELEASE_TAG, SDK_CONTRACT_VERSION, SMOKE_SCHEMA_VERSION

SDK_PACKAGE_VERSION = PROJECT_VERSION
SEMI_PROTO_VERSION = "phase5-reference-freeze"
GENERATED_PROTO_VERSION = "local-generated"
SDK_CONTRACT_FIXTURE_VERSION = "2026-05-20.phase5"
COMPATIBILITY_PROFILE_VERSION = "phase5-profile-v1"
STORAGE_SCHEMA_VERSION = "phase3-durable-v1"
ALPHA_API_SURFACE_VERSION = SDK_CONTRACT_VERSION


ALPHA_API_SURFACE: dict[str, dict[str, list[str]]] = {
        "sdk": {
            "stable": [
                "connect",
                "disconnect",
                "start_default_collection",
                "query_collected_data",
                "query_events",
                "query_exceptions",
                "query_notifications",
                "get_consumer_status",
                "get_runtime_status",
            ],
            "experimental": [
                "discover_interfaces",
            "get_equipment_metadata",
            "read_parameters",
            "reconcile",
                "get_stream_status",
                "get_clock_drift",
                "get_fallback_signals",
                "clear_fallback_signals",
                "define_plan",
            "activate_plan",
            "deactivate_plan",
            "delete_plan",
            "rotate_acl_password",
            "create_alert_policy",
            "update_alert_policy",
            "delete_alert_policy",
            "set_alert_policy_enabled",
            "get_alert_policy",
            "list_alert_policies",
            "test_alert_policy",
            "poll_alert_triggers",
            "ack_alert_triggers",
            "record_alert_decision",
            "query_alert_decisions",
        ],
        "internal": [
            "start_phase1_default_collection",
            "generated_proto_modules",
            "simulator_internal_registries",
            "direct_security_admin_mutation",
            "low_level_persistence_ports",
        ],
    },
    "mcp": {
        "stable": [
            "eda_list_connections",
            "eda_get_consumer_status",
            "eda_query_collected_data",
            "eda_query_events",
            "eda_query_exceptions",
            "eda_query_notifications",
        ],
        "experimental": [
            "eda_connect",
            "eda_disconnect",
            "eda_health_check",
            "eda_get_equipment_info",
            "eda_discover_interfaces",
            "eda_get_equipment_structure",
            "eda_get_node_descriptions",
            "eda_get_parameters",
            "eda_get_state_machines",
            "eda_get_events",
            "eda_get_exceptions",
            "eda_get_type_definitions",
            "eda_get_units",
            "eda_get_metadata_revision",
            "eda_list_defined_plans",
            "eda_list_active_plans",
            "eda_get_plan_definition",
            "eda_get_current_performance_status",
            "eda_subscribe_notifications",
            "eda_get_notifications",
            "eda_unsubscribe_notifications",
            "eda_define_collection_plan",
            "eda_activate_plan",
            "eda_deactivate_plan",
            "eda_delete_plan",
            "eda_create_alert_policy",
            "eda_update_alert_policy",
            "eda_delete_alert_policy",
            "eda_set_alert_policy_enabled",
            "eda_get_alert_policy",
            "eda_list_alert_policies",
            "eda_test_alert_policy",
            "eda_poll_alert_triggers",
            "eda_ack_alert_triggers",
            "eda_record_alert_decision",
            "eda_query_alert_decisions",
        ],
        "internal": [],
    },
}


def get_sdk_contract_info() -> dict[str, Any]:
    return {
        "sdk_name": "eda_sdk",
        "sdk_package_version": SDK_PACKAGE_VERSION,
        "semi_proto_version": SEMI_PROTO_VERSION,
        "generated_proto_version": GENERATED_PROTO_VERSION,
        "sdk_contract_fixture_version": SDK_CONTRACT_FIXTURE_VERSION,
        "compatibility_profile_version": COMPATIBILITY_PROFILE_VERSION,
        "storage_schema_version": STORAGE_SCHEMA_VERSION,
        "alpha_api_surface_version": ALPHA_API_SURFACE_VERSION,
        "fixture_categories": ["domain", "error", "governance", "profile", "replay"],
        "alpha_api_surface": get_alpha_api_surface(),
    }


def get_alpha_api_surface() -> dict[str, Any]:
    return {
        "version": ALPHA_API_SURFACE_VERSION,
        "classification": ALPHA_API_SURFACE,
        "policy": {
            "stable": "Supported for local alpha users and alpha smoke validation.",
            "experimental": "Available for demos or hardening, but may change before beta.",
            "internal": "Not part of the alpha user-facing API.",
        },
    }


def get_conformance_status() -> dict[str, Any]:
    return {
        "status": "alpha_internal_evidence",
        "scope": "simulator-backed local validation",
        "language": "python",
        "checked_at": datetime.now(UTC).isoformat(),
        "contract_info": get_sdk_contract_info(),
        "evidence": {
            "governed_facade": {
                "result": True,
                "notes": "GovernedEdaService wraps EdaService with OperationClass classification and policy enforcement",
            },
            "approval_scope": {
                "result": True,
                "notes": "InMemoryApprovalProvider validates scoped tokens against operation, equipment, caller, argument hash, expiry, reuse",
            },
            "rate_limit": {
                "result": True,
                "notes": "WindowRateLimiter enforces per-caller limits; HTTP transport adds TokenBucket per client",
            },
            "audit_redaction": {
                "result": True,
                "notes": "AuditEvent emission with argument redaction for sensitive fields; verified by test_phase5_governance.py",
            },
            "degraded_read_only": {
                "result": True,
                "notes": "ConnectionRegistry DEGRADED_READ_ONLY state blocks write operations during active recovery",
            },
            "contract_fixtures": {
                "result": True,
                "notes": "sdks/contract/ exports language-neutral JSON fixtures for domain models, errors, governance, profiles, replay",
            },
            "alpha_api_surface": {
                "result": True,
                "notes": "ALPHA_API_SURFACE and PublicEdaService classify stable/experimental/internal surfaces; version-locked at ALPHA_API_SURFACE_VERSION",
            },
            "runtime_managers": {
                "result": True,
                "notes": "EdaService runtime state is grouped into connection/session/consumer/dcp/history/runtime diagnostics managers",
            },
            "fallback_observability": {
                "result": True,
                "notes": "Live read fallbacks emit FallbackSignal entries queryable through get_fallback_signals()",
            },
        },
    }


def build_contract_fixture_set() -> dict[str, Any]:
    return {
        "manifest": {
            "fixture_version": SDK_CONTRACT_FIXTURE_VERSION,
            "generated_at": datetime.now(UTC).isoformat(),
            "categories": ["domain", "error", "governance", "profile", "replay"],
            "project_version": PROJECT_VERSION,
            "release_tag": RELEASE_TAG,
            "sdk_contract_version": SDK_CONTRACT_VERSION,
            "smoke_schema_version": SMOKE_SCHEMA_VERSION,
        },
        "domain": {
            "plan_definition": {
                "plan_id": "plan-001",
                "plan_name": "BaselineDcp",
                "equipment_name": "EQ-A",
                "parameters": ["BondForce", "ChuckTemp"],
                "sampling_interval_seconds": 1.0,
            },
            "data_record": {
                "record_id": "rec-001",
                "equipment_name": "EQ-A",
                "plan_id": "plan-001",
                "parameter_name": "BondForce",
                "value": 42.0,
                "equipment_time": "2026-01-01T00:00:00+00:00",
                "sequence": 1,
                "quality": "good",
                "attributes": {"source": "fixture"},
            },
        },
        "error": {
            "policy_denied": {
                "error_code": "policy_denied",
                "operation": "raw_call",
                "message": "Operation denied by governance policy",
            },
            "approval_required": {
                "error_code": "approval_required",
                "operation": "define_plan",
                "correlation_id": "gov-example",
            },
            "rate_limited": {
                "error_code": "rate_limited",
                "operation": "query_collected_data",
                "retry_after_seconds": 60.0,
            },
            "governance_config": {
                "error_code": "governance_config",
                "message": "approval provider missing",
            },
        },
        "governance": {
            "allow": {
                "decision": "allow",
                "operation": "query_collected_data",
                "operation_class": "read",
                "equipment_name": "EQ-A",
            },
            "deny": {
                "decision": "deny",
                "operation": "raw_call",
                "operation_class": "unsafe",
                "reason": "operation classified unsafe",
            },
            "approval_required": {
                "decision": "approval_required",
                "operation": "define_plan",
                "scope": {
                    "operation": "define_plan",
                    "equipment_name": "EQ-A",
                    "caller_id": "user-1",
                    "argument_hash": "sha256:<fixture>",
                    "execution_count": 1,
                },
            },
            "rate_limited": {
                "decision": "rate_limited",
                "operation": "query_collected_data",
                "scope": ["caller", "operation", "equipment"],
            },
            "degraded_read_only": {
                "decision": "degraded_read_only",
                "operation": "define_plan",
                "equipment_state": "DEGRADED_READ_ONLY",
            },
        },
        "profile": {
            "strict": {
                "profile": "strict",
                "extensions_allowed": False,
                "unsupported_behavior": "reject",
            },
            "simulator_extension": {
                "profile": "simulator-extension",
                "extensions_allowed": True,
                "extension_label_required": True,
            },
        },
        "replay": {
            "duplicate_suppression": {
                "input_records": [
                    {"record_id": "rec-001", "sequence": 1, "quality": "good"},
                    {"record_id": "rec-001", "sequence": 1, "quality": "replayed"},
                ],
                "expected_unique_record_ids": ["rec-001"],
            },
            "durable_replay": {
                "checkpoint": {"equipment_name": "EQ-A", "last_sequence": 41},
                "replayed_records": [
                    {"record_id": "rec-042", "sequence": 42, "quality": "replayed"}
                ],
            },
        },
    }


def export_contract_fixture_set(output_dir: str | Path | None = None) -> dict[str, str]:
    root = Path(output_dir) if output_dir is not None else _default_contract_dir()
    root.mkdir(parents=True, exist_ok=True)
    fixtures = build_contract_fixture_set()
    written: dict[str, str] = {}
    for name, payload in fixtures.items():
        path = root / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written[name] = str(path)
    return written


def _default_contract_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "contract"
