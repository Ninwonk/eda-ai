"""
examples/mcp_query_demo.py
--------------------------
Demonstrates using the MCP adapter tools directly from Python.

This example starts an in-process simulator + SDK + MCP adapter, then calls
several MCP tools that an AI client (e.g. Claude Desktop) would call over
the stdio or HTTP transport.

Run from the project root:

    uv run python examples/mcp_query_demo.py

Expected output:
    ✓ Simulator + SDK + MCP adapter ready
    ── Tool: eda_list_connections
       {"connections": [...]}
    ── Tool: eda_query_collected_data
       {"records": [...], "count": N, ...}
    ...
"""
from __future__ import annotations

import asyncio
import io
import json
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


def _pp(label: str, data: object) -> None:
    print(f"\n── Tool: {label}")
    text = json.dumps(data, indent=2, default=str)
    lines = text.splitlines()
    # Print first 20 lines to keep output readable
    for line in lines[:20]:
        print(f"   {line}")
    if len(lines) > 20:
        print(f"   … ({len(lines) - 20} more lines)")


async def main() -> None:
    # ── Bootstrap stack ───────────────────────────────────────────────────
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()

    sdk = EdaService(
        e132_endpoint=grpc_server.endpoint,
        e134_endpoint=grpc_server.endpoint,
    )
    adapter = EdaMcpAdapter(sdk)

    try:
        await sdk.connect()
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.1)
        await sdk.wait_for_records(min_records=5, timeout_seconds=10.0)
        print(f"✓ Simulator + SDK + MCP adapter ready  (endpoint: {grpc_server.endpoint})")
        print(f"  Active plan: {plan.plan_name}  ({plan.plan_id})")

        # ── eda_list_connections ──────────────────────────────────────────
        result = await adapter.eda_list_connections()
        _pp("eda_list_connections", result)

        # ── eda_get_consumer_status ───────────────────────────────────────
        result = await adapter.eda_get_consumer_status(equipment_name=DEFAULT_EQUIPMENT_NAME)
        _pp("eda_get_consumer_status", result)

        # ── eda_query_collected_data ──────────────────────────────────────
        result = await adapter.eda_query_collected_data(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            limit=10,
        )
        _pp("eda_query_collected_data (limit=10)", result)

        # ── eda_query_events ──────────────────────────────────────────────
        result = await adapter.eda_query_events(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            limit=5,
        )
        _pp("eda_query_events (limit=5)", result)

        # ── eda_query_exceptions ──────────────────────────────────────────
        result = await adapter.eda_query_exceptions(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            limit=5,
        )
        _pp("eda_query_exceptions (limit=5)", result)

        # ── eda_list_defined_plans ────────────────────────────────────────
        result = await adapter.eda_list_defined_plans(equipment_name=DEFAULT_EQUIPMENT_NAME)
        _pp("eda_list_defined_plans", result)

        # ── eda_get_parameters (E125 metadata) ────────────────────────────
        result = await adapter.eda_get_parameters(equipment_name=DEFAULT_EQUIPMENT_NAME)
        _pp("eda_get_parameters", result)

        print("\n✓ MCP query demo complete.")

    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


if __name__ == "__main__":
    asyncio.run(main())
