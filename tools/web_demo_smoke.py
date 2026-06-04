from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import httpx
import uvicorn

from simulator import Phase1Simulator
from simulator.web.server import SimulatorWebServer
from web.server import SdkWebServer
from tools.demo_config import DEFAULT_DEMO_CONFIG_PATH, load_demo_config


def _section(cfg: dict[str, Any], name: str) -> dict[str, Any]:
    value = cfg.get(name, {})
    return value if isinstance(value, dict) else {}


def _free_tcp_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _wait_json(url: str, *, timeout_seconds: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_error: str | None = None
    while time.monotonic() < deadline:
        try:
            with httpx.Client(timeout=2.0) as client:
                response = client.get(url)
            if response.status_code == 200:
                return response.json()
            last_error = f"{response.status_code}: {response.text[:120]}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(0.2)
    raise RuntimeError(f"timed out waiting for {url}; last_error={last_error}")


def _start_uvicorn(app: Any, host: str, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level="warning",
            loop="asyncio",
            access_log=False,
        )
    )

    def _run() -> None:
        asyncio.run(server.serve())

    thread = threading.Thread(target=_run, name="web-demo-smoke-mcp", daemon=True)
    thread.start()
    return server, thread


def _smoke_simulator(cfg: dict[str, Any]) -> dict[str, Any]:
    simulator_cfg = _section(cfg, "simulator")
    host = str(simulator_cfg.get("host", "127.0.0.1"))
    port = _free_tcp_port(host)
    simulator = Phase1Simulator()
    server = SimulatorWebServer(simulator, host=host, port=port)
    started_at = time.perf_counter()
    try:
        server.start()
        summary = _wait_json(f"http://{host}:{port}/api/runtime/summary")
        readiness = _wait_json(f"http://{host}:{port}/api/runtime/readiness")
        return {
            "status": "pass",
            "url": f"http://{host}:{port}",
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
            "probes": {
                "runtime_summary": summary.get("status"),
                "runtime_readiness": readiness.get("status"),
            },
        }
    finally:
        server.stop()
        asyncio.run(simulator.shutdown())


def _smoke_sdk(cfg: dict[str, Any]) -> dict[str, Any]:
    sdk_cfg = _section(cfg, "sdk_demo")
    host = str(sdk_cfg.get("host", "127.0.0.1"))
    port = _free_tcp_port(host)
    server = SdkWebServer(host=host, port=port)
    started_at = time.perf_counter()
    try:
        server.start()
        connections = _wait_json(f"http://{host}:{port}/api/connections")
        readiness = _wait_json(f"http://{host}:{port}/api/alpha/readiness")
        return {
            "status": "pass",
            "url": f"http://{host}:{port}",
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
            "probes": {
                "connections": connections.get("status"),
                "alpha_readiness": readiness.get("status"),
                "writes_bypass_governance": readiness.get("data", {}).get("writes_bypass_governance"),
            },
        }
    finally:
        server.stop()


class _McpSmokeSdk:
    async def list_connections(self) -> list[Any]:
        return []


def _smoke_mcp(cfg: dict[str, Any], _config_path: str) -> dict[str, Any]:
    import mcp_demo
    from mcp_server.adapter import EdaMcpAdapter
    from mcp_server.config import OPERATOR_CONFIG
    from mcp_server.notification_manager import NotificationManager

    mcp_cfg = _section(cfg, "mcp_demo")
    host = str(mcp_cfg.get("host", "127.0.0.1"))
    port = _free_tcp_port(host)
    started_at = time.perf_counter()

    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, name="web-demo-smoke-loop", daemon=True)
    loop_thread.start()
    notification_manager = NotificationManager()
    mcp_demo._loop = loop
    mcp_demo._nm = notification_manager
    mcp_demo._adapter = EdaMcpAdapter(
        _McpSmokeSdk(),
        config=OPERATOR_CONFIG,
        notification_manager=notification_manager,
    )
    server, thread = _start_uvicorn(mcp_demo.app, host, port)
    try:
        tools = _wait_json(f"http://{host}:{port}/api/tools/list")
        readiness = _wait_json(f"http://{host}:{port}/api/phase5/status")
        return {
            "status": "pass",
            "url": f"http://{host}:{port}",
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
            "probes": {
                "tools": "ok" if tools.get("tools") else "empty",
                "phase_status": readiness.get("readiness", {}).get("status"),
                "schema_version": readiness.get("schema_version"),
            },
        }
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=5.0)
        loop.close()
        mcp_demo._adapter = None
        mcp_demo._nm = None
        mcp_demo._loop = None


def run_web_demo_smoke(config_path: str) -> dict[str, Any]:
    cfg = load_demo_config(config_path)
    report: dict[str, Any] = {
        "status": "pass",
        "config_path": str(config_path),
        "demos": {},
        "errors": [],
    }
    for name, runner in (
        ("simulator", lambda: _smoke_simulator(cfg)),
        ("sdk", lambda: _smoke_sdk(cfg)),
        ("mcp", lambda: _smoke_mcp(cfg, config_path)),
    ):
        try:
            report["demos"][name] = runner()
        except Exception as exc:
            report["status"] = "fail"
            report["demos"][name] = {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}
            report["errors"].append(f"{name}:{type(exc).__name__}:{exc}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run HTTP smoke checks for the alpha demo web apps.")
    parser.add_argument("--config", default=str(DEFAULT_DEMO_CONFIG_PATH), help="Demo config file path.")
    parser.add_argument("--report-json", default="", help="Optional path for JSON report output.")
    args = parser.parse_args()

    report = run_web_demo_smoke(args.config)
    payload = json.dumps(report, indent=2, sort_keys=True)
    print(payload)
    if args.report_json:
        path = Path(args.report_json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
