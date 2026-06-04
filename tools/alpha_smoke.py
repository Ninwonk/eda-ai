from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tools.demo_config import (
    DEFAULT_DEMO_CONFIG_PATH,
    DEFAULT_SCENARIO_ID,
    load_demo_config,
    resolve_demo_seed,
    resolve_simulator_profile,
)
from tools.smoke_dependency_check import MissingSmokeDependenciesError, require_smoke_dependencies

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME  # noqa: E402
from eda_sdk.version import PROJECT_VERSION, RELEASE_TAG, SDK_CONTRACT_VERSION, SMOKE_SCHEMA_VERSION  # noqa: E402
from eda_sdk.models.connection import EquipmentConnection  # noqa: E402
from eda_sdk.security.credentials import PlaintextCredentialProvider  # noqa: E402
from eda_sdk.service import EdaService  # noqa: E402
from simulator import Phase1Simulator  # noqa: E402
from simulator.scenario.engine import ScenarioEngine  # noqa: E402
from simulator.services.grpc_runtime import Phase1GrpcServer  # noqa: E402
from mcp_server.adapter import EdaMcpAdapter  # noqa: E402


def _resolve_demo_path(path: str | Path | None) -> str | None:
    if path is None:
        return None
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    return str((ROOT / candidate).resolve())


def _empty_report(profile: str) -> dict[str, Any]:
    return {
        "status": "fail",
        "version": PROJECT_VERSION,
        "release_tag": RELEASE_TAG,
        "schema_version": SMOKE_SCHEMA_VERSION,
        "sdk_contract_version": SDK_CONTRACT_VERSION,
        "profile": profile,
        "equipment_name": DEFAULT_EQUIPMENT_NAME,
        "grpc_endpoint": None,
        "duration_ms": 0,
        "records": {
            "data": 0,
            "events": 0,
            "exceptions": 0,
        },
        "mcp_queries": {
            "data": "fail",
            "events": "fail",
            "exceptions": "fail",
        },
        "latency_ms": {},
        "security": {
            "simulator_profile": profile,
            "tls_enabled": False,
            "mtls_enabled": False,
            "certificate_paths": {},
        },
        "governance": {
            "enabled": False,
            "tool_calls_total": 0,
            "decisions": {
                "allowed": 0,
                "denied": 0,
                "approval_required": 0,
                "rate_limited": 0,
                "error": 0,
            },
            "allowed_query_ok": False,
            "approval_required_triggered": False,
            "recent_events": [],
        },
        "errors": [],
        "warnings": [],
    }


def _build_sdk(cfg: dict[str, Any], security_profile) -> EdaService:
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}
    sdk_cfg = cfg.get("sdk_demo", {})
    if not isinstance(sdk_cfg, dict):
        sdk_cfg = {}

    if security_profile.insecure_grpc:
        host = str(sdk_cfg.get("grpc_host", str(simulator_cfg.get("host", "127.0.0.1"))))
        port = int(sdk_cfg.get("grpc_port", int(simulator_cfg.get("grpc_port", 50051))))
        return EdaService(e132_endpoint=f"{host}:{port}", e134_endpoint=f"{host}:{port}")

    connection = EquipmentConnection(
        name=DEFAULT_EQUIPMENT_NAME,
        host=str(sdk_cfg.get("grpc_host", str(simulator_cfg.get("host", "127.0.0.1")))),
        port=int(sdk_cfg.get("grpc_port", int(simulator_cfg.get("grpc_port", 50051)))),
        client_id=str(sdk_cfg.get("principal_id", "phase1-sdk")),
        equipment_id=DEFAULT_EQUIPMENT_NAME,
        compatibility_profile=str(security_profile.profile),
        tls_enabled=bool(security_profile.tls_enabled),
        tls_mtls=bool(security_profile.mtls_enabled),
        tls_ca_cert=_resolve_demo_path(security_profile.client_ca_path),
        tls_client_cert=_resolve_demo_path(getattr(security_profile, "client_certificate_path", None)),
        tls_client_key=_resolve_demo_path(getattr(security_profile, "client_private_key_path", None)),
        consumer_tls_server_cert=_resolve_demo_path(security_profile.server_certificate_path),
        consumer_tls_server_key=_resolve_demo_path(security_profile.server_private_key_path),
        tls_server_name=str(sdk_cfg.get("grpc_host", str(simulator_cfg.get("host", "127.0.0.1")))),
        credential_ref=str(sdk_cfg.get("password", "phase1-secret")),
        credential_provider=PlaintextCredentialProvider(),
    )
    return EdaService(
        connections=[connection],
        credential_provider=PlaintextCredentialProvider(),
    )


async def _query_until(
    query,
    *,
    records_key: str = "records",
    min_count: int = 1,
    timeout_seconds: float = 5.0,
) -> tuple[dict[str, Any], float]:
    deadline = time.perf_counter() + timeout_seconds
    last_result: dict[str, Any] = {}
    start = time.perf_counter()
    while time.perf_counter() < deadline:
        last_result = await query()
        if len(last_result.get(records_key, [])) >= min_count:
            return last_result, (time.perf_counter() - start) * 1000
        await asyncio.sleep(0.05)
    return last_result, (time.perf_counter() - start) * 1000


def _normalise_audit_events(events: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    return [dict(event) for event in events[:limit]]


async def _run_governance_probe(sdk: EdaService) -> dict[str, Any]:
    from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
    from mcp_server.config import McpServerConfig, QueryDefaults

    config = McpServerConfig(
        enabled_tool_groups=[
            "read_queries",
            "connection",
            "metadata",
            "dcp_read",
            "dcp_write",
            "notifications",
        ],
        operator_profile_active=True,
        require_approval_for_dcp_write=True,
        query_defaults=QueryDefaults(
            max_time_range_hours=24,
            default_limit=500,
            max_limit=5000,
            default_time_basis="equipment_time",
            max_parameters_per_call=20,
        ),
    )
    adapter = EdaMcpAdapter(sdk, config=config)
    report: dict[str, Any] = {
        "enabled": True,
        "tool_calls_total": 0,
        "decisions": {
            "allowed": 0,
            "denied": 0,
            "approval_required": 0,
            "rate_limited": 0,
            "error": 0,
        },
        "allowed_query_ok": False,
        "approval_required_triggered": False,
        "recent_events": [],
    }

    try:
        query_result = await adapter.call_tool_with_audit(
            "eda_query_collected_data",
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            limit=1,
            parameter_names=["BondForce"],
        )
        report["allowed_query_ok"] = bool(query_result.get("records") is not None)
    except Exception as exc:  # pragma: no cover - best-effort evidence collection
        report.setdefault("errors", []).append(f"read_probe_error:{type(exc).__name__}:{exc}")

    try:
        write_result = await adapter.call_tool_with_audit(
            "eda_define_collection_plan",
            plan_name="SmokeApprovalPlan",
            parameters=["BondForce"],
            sampling_interval_seconds=1.0,
            equipment_name=DEFAULT_EQUIPMENT_NAME,
        )
        report["approval_required_triggered"] = write_result.get("approval_required") is True
    except McpAdapterError as exc:
        report.setdefault("errors", []).append(f"write_probe_error:{type(exc).__name__}:{exc}")

    metrics = adapter.get_metrics()
    report["tool_calls_total"] = metrics.get("tool_calls_total", 0)
    decisions = metrics.get("governance_decisions")
    if isinstance(decisions, dict):
        report["decisions"] = decisions
    report["recent_events"] = _normalise_audit_events(adapter.get_audit_snapshot(10))
    return report


async def run_smoke(
    *,
    config_path: str | Path | None = None,
    min_data_records: int = 10,
    min_event_records: int = 1,
    min_exception_records: int = 1,
    timeout_seconds: float = 8.0,
    sampling_interval_seconds: float = 0.05,
) -> dict[str, Any]:
    """Run the local alpha simulator -> SDK -> MCP smoke check."""

    cfg = load_demo_config(config_path)
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}
    security_profile = resolve_simulator_profile(cfg)

    validation = security_profile.validate()
    if not validation.valid:
        raise RuntimeError(f"Invalid simulator security profile: {'; '.join(validation.errors)}")

    scenario_library = Path(str(simulator_cfg.get("scenario_library", "simulator/scenarios")))
    engine = ScenarioEngine()
    if scenario_library.exists():
        engine.load_scenarios_from_directory(scenario_library)

    simulator = Phase1Simulator(
        scenario_engine=engine,
        security_profile=security_profile,
    )
    smoke_cfg = cfg.get("smoke", {})
    if not isinstance(smoke_cfg, dict):
        smoke_cfg = {}
    if simulator_cfg.get("auto_start_scenario", True):
        smoke_scenario_id = smoke_cfg.get("scenario_id")
        scenario_id = str(
            smoke_scenario_id
            if smoke_scenario_id is not None
            else simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID)
        )
        scenario_seed = resolve_demo_seed(cfg, "simulator", "scenario_seed")
        simulator.start_scenario(scenario_id, seed=scenario_seed)
        print(f"[alpha_smoke] Started scenario={scenario_id} seed={scenario_seed}")

    profile = simulator.security_profile.profile
    report = _empty_report(profile)
    report["security"].update(
        {
            "tls_enabled": bool(security_profile.tls_enabled),
            "mtls_enabled": bool(security_profile.mtls_enabled),
            "certificate_paths": {
                "server_certificate": _resolve_demo_path(security_profile.server_certificate_path),
                "server_private_key": _resolve_demo_path(security_profile.server_private_key_path),
                "client_ca": _resolve_demo_path(security_profile.client_ca_path),
            },
        }
    )
    started_at = time.perf_counter()
    grpc_server = Phase1GrpcServer(
        simulator,
        host=str(simulator_cfg.get("host", "127.0.0.1")),
        port=int(simulator_cfg.get("grpc_port", 50051)),
        # security profile is bound via scenario config on server startup
    )
    sdk = _build_sdk(cfg, security_profile)

    try:
        grpc_server.start()
        report["grpc_endpoint"] = grpc_server.endpoint

        collection_started_at = time.perf_counter()
        plan = await sdk.start_default_collection(
            sampling_interval_seconds=sampling_interval_seconds,
        )
        status = await sdk.wait_for_records(
            min_records=min_data_records,
            timeout_seconds=timeout_seconds,
        )
        report["latency_ms"]["collection_ready"] = int(
            (time.perf_counter() - collection_started_at) * 1000
        )
        report["plan"] = {
            "plan_id": plan.plan_id,
            "plan_name": plan.plan_name,
            "parameters": list(plan.parameters),
        }
        report["consumer_status"] = {
            "connected": status.connected,
            "receiving": status.receiving,
            "data_records": status.data_records,
            "event_records": status.event_records,
            "exception_records": status.exception_records,
        }

        adapter = EdaMcpAdapter(sdk)
        data_result, data_latency = await _query_until(
            lambda: adapter.eda_query_collected_data(
                equipment_name=DEFAULT_EQUIPMENT_NAME,
                parameter_names=["BondForce"],
                limit=min_data_records,
            ),
            min_count=min_data_records,
            timeout_seconds=timeout_seconds,
        )
        event_result, event_latency = await _query_until(
            lambda: adapter.eda_query_events(
                equipment_name=DEFAULT_EQUIPMENT_NAME,
                limit=min_event_records,
            ),
            min_count=min_event_records,
            timeout_seconds=timeout_seconds,
        )
        exception_result, exception_latency = await _query_until(
            lambda: adapter.eda_query_exceptions(
                equipment_name=DEFAULT_EQUIPMENT_NAME,
                limit=min_exception_records,
            ),
            min_count=min_exception_records,
            timeout_seconds=timeout_seconds,
        )

        data_count = len(data_result.get("records", []))
        event_count = len(event_result.get("records", []))
        exception_count = len(exception_result.get("records", []))
        report["records"] = {
            "data": data_count,
            "events": event_count,
            "exceptions": exception_count,
        }
        report["mcp_queries"] = {
            "data": "pass" if data_count >= min_data_records else "fail",
            "events": "pass" if event_count >= min_event_records else "fail",
            "exceptions": "pass" if exception_count >= min_exception_records else "fail",
        }
        report["latency_ms"].update(
            {
                "mcp_query_data": int(data_latency),
                "mcp_query_events": int(event_latency),
                "mcp_query_exceptions": int(exception_latency),
            }
        )

        mcp_failures = [
            name
            for name, result in report["mcp_queries"].items()
            if result != "pass"
        ]
        if mcp_failures:
            report["errors"].append(
                f"MCP query checks failed: {', '.join(mcp_failures)}"
            )

        # Always run governance probe so CI evidence is always collected.
        gov = await _run_governance_probe(sdk)
        report["governance"] = gov

        # Validate governance evidence requirements AFTER the probe completes.
        if not gov.get("enabled"):
            report["errors"].append("governance_probe_error: governance not enabled")
        if not gov.get("allowed_query_ok"):
            report["errors"].append("governance_probe_error: no allowed query recorded")
        if not gov.get("approval_required_triggered"):
            report["errors"].append(
                "governance_probe_error: approval_required not triggered "
                "(governance.decisions.approval_required must be >= 1)"
            )

        # Set final status only after ALL checks are evaluated.
        if not report["errors"]:
            report["status"] = "pass"

    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
    finally:
        report["duration_ms"] = int((time.perf_counter() - started_at) * 1000)
        try:
            sdk.close()
        finally:
            grpc_server.stop()

    return report


def main() -> int:
    try:
        require_smoke_dependencies(context="alpha_smoke.py")
    except MissingSmokeDependenciesError as exc:
        print(exc)
        return 1

    pre_parser = argparse.ArgumentParser(add_help=False)
    pre_parser.add_argument(
        "--config",
        default=str(DEFAULT_DEMO_CONFIG_PATH),
        help="Demo config file path.",
    )
    pre_args, unknown = pre_parser.parse_known_args()
    cfg = load_demo_config(pre_args.config)
    smoke_cfg = cfg.get("smoke", {})
    if not isinstance(smoke_cfg, dict):
        smoke_cfg = {}

    parser = argparse.ArgumentParser(description="Run the alpha EDA smoke check.")
    parser.add_argument(
        "--config",
        default=pre_args.config,
        help="Demo config file path.",
    )
    parser.add_argument(
        "--min-data-records",
        type=int,
        default=int(smoke_cfg.get("min_data_records", 10)),
    )
    parser.add_argument(
        "--min-events",
        type=int,
        default=int(smoke_cfg.get("min_events", 1)),
    )
    parser.add_argument(
        "--min-exceptions",
        type=int,
        default=int(smoke_cfg.get("min_exceptions", 1)),
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=float(smoke_cfg.get("timeout_seconds", 8.0)),
    )
    parser.add_argument(
        "--sampling-interval-seconds",
        type=float,
        default=float(smoke_cfg.get("sampling_interval_seconds", 0.05)),
    )
    parser.add_argument(
        "--report-json",
        default=None,
        help="Optional path for JSON report output.",
    )
    args = parser.parse_args(unknown)

    report = asyncio.run(
        run_smoke(
            config_path=args.config,
            min_data_records=args.min_data_records,
            min_event_records=args.min_events,
            min_exception_records=args.min_exceptions,
            timeout_seconds=args.timeout_seconds,
            sampling_interval_seconds=args.sampling_interval_seconds,
        )
    )
    payload = json.dumps(report, indent=2, sort_keys=True)
    print(payload)
    if args.report_json:
        Path(args.report_json).write_text(payload, encoding="utf-8")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
