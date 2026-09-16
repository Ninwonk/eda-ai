"""Shared EDA MCP service.

One process, one E132 session, one DCP, one history store — and any number of
MCP clients (Claude Code, Claude Desktop, Codex, ...) attached over HTTP.

Contrast with ``python -m mcp_server.stdio_server``, which every client starts
its own copy of: with N clients that is N sessions and N collection plans, so
the simulator generates N x records and fans each one out to N consumers.
Pointing every client at this service instead makes that load constant.

    uv run python mcp_service.py

Then register it with a client, e.g. in .mcp.json:

    { "mcpServers": { "eda": { "type": "http",
                               "url": "http://127.0.0.1:53100/mcp" } } }
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import replace
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _p in (_ROOT, _ROOT / "sdks" / "python", _ROOT / "mcp-server", _ROOT / "protos" / "generated"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import uvicorn  # noqa: E402

from mcp_server.bootstrap import bootstrap_runtime, build_config  # noqa: E402
from mcp_server.http_server import build_http_app  # noqa: E402
from tools.port_check import PortBinding, ensure_ports_available  # noqa: E402

DEFAULT_PORT = 53100


async def _serve(host: str, port: int) -> None:
    base = build_config()
    config = replace(
        base,
        transport=replace(base.transport, mode="http", http_host=host, http_port=port),
    )

    runtime = await bootstrap_runtime(config)
    tz = config.query_defaults.display_timezone
    print(
        f"[mcp-service] simulator={runtime.endpoint} equipment={runtime.equipment_name} "
        f"plan={runtime.plan_id} timestamps={tz or 'UTC (as stored)'}",
        file=sys.stderr,
        flush=True,
    )

    app = build_http_app(runtime.adapter, config)
    # Serve on this event loop, not a background thread: the SDK's consumer
    # dispatches received records into the loop it was connected on, and the
    # tool handlers must run there too.
    server = uvicorn.Server(
        uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False)
    )
    print(
        f"[mcp-service] MCP endpoint: http://{host}:{port}/mcp   "
        f"(health: http://{host}:{port}/health)",
        file=sys.stderr,
        flush=True,
    )
    try:
        await server.serve()
    finally:
        await runtime.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="Bind address.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Bind port.")
    args = parser.parse_args()

    ensure_ports_available(
        (PortBinding("MCP service", args.host, args.port),),
        context="MCP service",
    )

    try:
        asyncio.run(_serve(args.host, args.port))
    except KeyboardInterrupt:
        print("[mcp-service] stopped", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
