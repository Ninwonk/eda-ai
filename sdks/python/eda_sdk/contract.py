from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SDK_PACKAGE_VERSION = "0.1.0"
SEMI_PROTO_VERSION = "phase5-reference-freeze"
GENERATED_PROTO_VERSION = "local-generated"
SDK_CONTRACT_FIXTURE_VERSION = "2026-05-20.phase5"
COMPATIBILITY_PROFILE_VERSION = "phase5-profile-v1"
STORAGE_SCHEMA_VERSION = "phase3-durable-v1"


def get_sdk_contract_info() -> dict[str, Any]:
    return {
        "sdk_name": "eda_sdk",
        "sdk_package_version": SDK_PACKAGE_VERSION,
        "semi_proto_version": SEMI_PROTO_VERSION,
        "generated_proto_version": GENERATED_PROTO_VERSION,
        "sdk_contract_fixture_version": SDK_CONTRACT_FIXTURE_VERSION,
        "compatibility_profile_version": COMPATIBILITY_PROFILE_VERSION,
        "storage_schema_version": STORAGE_SCHEMA_VERSION,
        "fixture_categories": ["domain", "error", "governance", "profile", "replay"],
    }


def get_conformance_status() -> dict[str, Any]:
    return {
        "status": "reference_ready",
        "language": "python",
        "checked_at": datetime.now(UTC).isoformat(),
        "contract_info": get_sdk_contract_info(),
        "evidence": {
            "governed_facade": True,
            "approval_scope": True,
            "rate_limit": True,
            "audit_redaction": True,
            "degraded_read_only": True,
            "contract_fixtures": True,
        },
    }


def build_contract_fixture_set() -> dict[str, Any]:
    return {
        "manifest": {
            "fixture_version": SDK_CONTRACT_FIXTURE_VERSION,
            "generated_at": datetime.now(UTC).isoformat(),
            "categories": ["domain", "error", "governance", "profile", "replay"],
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
