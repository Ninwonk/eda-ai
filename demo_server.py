"""All-in-one demo: simulator, diagnostics UI and shared MCP service in one process.

    $env:EDA_MCP_BEARER_TOKEN = "<random string>"
    uv run python demo_server.py

This is what the Docker image runs. It publishes two ports, the diagnostics UI
(51080) and the MCP service (53100). gRPC and the SDK consumer stay on loopback.
The MCP service attaches to the same simulator the UI shows, so switching the
scenario in the browser changes the data an MCP client reads.

See docs/13-docker-demo.md.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import signal

import mcp_service  # first: puts the SDK, MCP and proto packages on sys.path
from simulator_demo import start_simulator
from tools.port_check import PortBinding, ensure_ports_available

DEFAULT_CONFIG = "config/lan_demo.yaml"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def apply_demo_environment(config_path: str) -> None:
    """Default the MCP service to query + DCP management.

    MCP clients have no channel to obtain an approval token, so the approval
    gate has to be off for them to define and activate plans. Query bounds still
    apply. Values already set in the environment win.
    """
    os.environ.setdefault("EDA_MCP_DEMO_CONFIG", config_path)
    os.environ.setdefault("EDA_MCP_OPERATOR_PROFILE", "1")
    os.environ.setdefault("EDA_MCP_REQUIRE_APPROVAL", "0")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="Demo config file path.")
    parser.add_argument("--host", default="0.0.0.0", help="MCP service bind address.")
    parser.add_argument("--port", type=int, default=mcp_service.DEFAULT_PORT, help="MCP service port.")
    args = parser.parse_args()

    auth = mcp_service.build_config().auth
    if args.host not in _LOOPBACK_HOSTS and not auth.required:
        if not auth.allow_anonymous_lan:
            raise SystemExit(
                "The MCP service is reachable from the network: set EDA_MCP_BEARER_TOKEN, "
                "or EDA_MCP_ALLOW_ANONYMOUS=1 to run it without a token."
            )
        print("[demo-server] WARNING: no token; anyone who can reach the MCP port can use it.", flush=True)

    ensure_ports_available((PortBinding("MCP service", args.host, args.port),), context="demo server")
    apply_demo_environment(args.config)

    # `docker stop` sends SIGTERM. uvicorn handles it while serving, then
    # re-raises it, which by default would kill the process before the SDK
    # releases its plan and session. Ignoring the second delivery lets the
    # cleanup finish. Startup takes seconds, so ignoring it there is harmless.
    signal.signal(signal.SIGTERM, lambda *_: None)

    running = start_simulator(args.config)
    os.environ["EDA_MCP_SIMULATOR_ENDPOINT"] = running.grpc_server.endpoint
    try:
        asyncio.run(mcp_service._serve(args.host, args.port))
    except KeyboardInterrupt:
        pass
    print("[demo-server] stopped", flush=True)


if __name__ == "__main__":
    main()
