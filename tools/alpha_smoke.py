from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import tomllib
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME  # noqa: E402
from eda_sdk.service import EdaService  # noqa: E402
from mcp_server.adapter import EdaMcpAdapter  # noqa: E402
from simulator import Phase1Simulator  # noqa: E402
from simulator.services.grpc_runtime import Phase1GrpcServer  # noqa: E402


def _project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return str(tomllib.load(f)["project"]["version"])


def _empty_report(profile: str) -> dict[str, Any]:
    return {
        "status": "fail",
        "version": _project_version(),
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
        "errors": [],
        "warnings": [],
    }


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


async def run_smoke(
    *,
    min_data_records: int = 10,
    min_event_records: int = 1,
    min_exception_records: int = 1,
    timeout_seconds: float = 8.0,
    sampling_interval_seconds: float = 0.05,
) -> dict[str, Any]:
    """Run the local alpha simulator -> SDK -> MCP smoke check."""

    simulator = Phase1Simulator()
    profile = simulator.security_profile.profile
    report = _empty_report(profile)
    started_at = time.perf_counter()
    grpc_server = Phase1GrpcServer(simulator)
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)

    try:
        grpc_server.start()
        report["grpc_endpoint"] = grpc_server.endpoint

        collection_started_at = time.perf_counter()
        plan = await sdk.start_phase1_default_collection(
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

        failures = [
            name
            for name, result in report["mcp_queries"].items()
            if result != "pass"
        ]
        if failures:
            report["errors"].append(
                f"MCP query checks failed: {', '.join(failures)}"
            )
        else:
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
    parser = argparse.ArgumentParser(description="Run the alpha EDA smoke check.")
    parser.add_argument("--min-data-records", type=int, default=10)
    parser.add_argument("--min-events", type=int, default=1)
    parser.add_argument("--min-exceptions", type=int, default=1)
    parser.add_argument("--timeout-seconds", type=float, default=8.0)
    parser.add_argument("--sampling-interval-seconds", type=float, default=0.05)
    args = parser.parse_args()

    report = asyncio.run(
        run_smoke(
            min_data_records=args.min_data_records,
            min_event_records=args.min_events,
            min_exception_records=args.min_exceptions,
            timeout_seconds=args.timeout_seconds,
            sampling_interval_seconds=args.sampling_interval_seconds,
        )
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
