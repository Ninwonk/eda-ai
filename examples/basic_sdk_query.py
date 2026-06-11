"""
examples/basic_sdk_query.py
---------------------------
Minimal end-to-end example: start an in-process simulator, connect the SDK,
collect a few seconds of data, then run a handful of queries.

Run from the project root:

    uv run python examples/basic_sdk_query.py

Expected output:
    ✓ Simulator started on 127.0.0.1:<port>
    ✓ SDK connected (session established)
    ✓ Data collection started (plan: DefaultPlan)
    ✓ Collected 10+ data records
    BondForce         : 9.83 N    (last 5)
    HeadTemperature   : 200.1 °C  (last 5)
    ...
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows consoles that default to cp1252
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# Allow running from the project root without installing the package
ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "sdks" / "python"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.models.records import DataQuery
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


async def main() -> None:
    # ── 1. Start in-process simulator ────────────────────────────────────
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    print(f"✓ Simulator started on {grpc_server.endpoint}")

    # ── 2. Connect the SDK ────────────────────────────────────────────────
    sdk = EdaService(
        e132_endpoint=grpc_server.endpoint,
        e134_endpoint=grpc_server.endpoint,
    )
    try:
        await sdk.connect()
        print("✓ SDK connected (session established)")

        # ── 3. Start default data collection ─────────────────────────────
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.1)
        print(f"✓ Data collection started (plan: {plan.plan_name})")

        # ── 4. Wait for at least 10 records ──────────────────────────────
        await sdk.wait_for_records(min_records=10, timeout_seconds=10.0)
        status = await sdk.get_consumer_status(DEFAULT_EQUIPMENT_NAME)
        print(f"✓ Collected {status.data_records} data records")

        # ── 5. Query data ─────────────────────────────────────────────────
        records = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, limit=50)
        )
        print(f"\n── Latest parameter readings (up to 5 per parameter) ──")
        by_param: dict[str, list] = {}
        for r in records:
            by_param.setdefault(r.parameter_name, []).append(r)

        for param_name, param_records in sorted(by_param.items()):
            last = param_records[-5:]
            vals = ", ".join(f"{r.value:.3g}" if isinstance(r.value, float) else str(r.value) for r in last)
            unit = last[-1].unit or ""
            print(f"  {param_name:<24} {vals}  {unit}")

        # ── 6. Query events ───────────────────────────────────────────────
        from eda_sdk.models.records import EventQuery
        events = await sdk.query_events(EventQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, limit=5))
        print(f"\n── Events (last {len(events)}) ──")
        for ev in events:
            print(f"  [{ev.equipment_time.strftime('%H:%M:%S')}] {ev.event_name}")

        # ── 7. Query exceptions ───────────────────────────────────────────
        from eda_sdk.models.records import ExceptionQuery
        exceptions = await sdk.query_exceptions(
            ExceptionQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, limit=5)
        )
        print(f"\n── Exceptions (last {len(exceptions)}) ──")
        for ex in exceptions:
            print(f"  [{ex.severity}] {ex.exception_name}")

        print("\n✓ Basic SDK query example complete.")

    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


if __name__ == "__main__":
    asyncio.run(main())
