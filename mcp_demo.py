"""
Alpha MCP Demo — governed query workflow with notify-then-query support.

Starts:
  - Phase1Simulator (in-process)
  - Phase1GrpcServer on port 50051
  - EdaService SDK connected to the simulator
  - NotificationManager with background notification simulator
  - FastAPI MCP Playground on http://127.0.0.1:53080

Usage:
    uv run python mcp_demo.py
"""
from __future__ import annotations

import asyncio
import argparse
import json
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tools.smoke_dependency_check import MissingSmokeDependenciesError, require_smoke_dependencies


def _is_smoke_mode_requested() -> bool:
    return "--smoke" in sys.argv


if _is_smoke_mode_requested():
    try:
        require_smoke_dependencies(
            context="mcp_demo.py",
            extra_requirements=(
                ("fastapi", "fastapi"),
                ("uvicorn", "uvicorn"),
                ("pydantic", "pydantic"),
            ),
        )
    except MissingSmokeDependenciesError as exc:
        print(exc)
        raise SystemExit(1)

# Make sure sdks/python and mcp-server are importable when running from project root
_ROOT = Path(__file__).resolve().parent
for _p in (_ROOT / "sdks" / "python", _ROOT / "mcp-server"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import OPERATOR_CONFIG
from mcp_server.identity import anonymous_identity
from mcp_server.notification_manager import NotificationManager, NotificationPayload
from mcp_server.stdio_server import TOOL_DESCRIPTIONS, TOOL_SCHEMAS
from simulator import Phase1Simulator
from simulator.scenario.engine import ScenarioEngine
from simulator.services.grpc_runtime import Phase1GrpcServer
from tools.demo_config import (
    DEFAULT_DEMO_CONFIG_PATH,
    DEFAULT_SCENARIO_ID,
    load_demo_config,
    resolve_demo_seed,
    resolve_simulator_profile,
)
from tools.lan_address import describe_binding
from tools.port_check import PortBinding, ensure_ports_available
from tools.alpha_smoke import run_smoke

# ---------------------------------------------------------------------------
# Global state (set up before uvicorn starts)
# ---------------------------------------------------------------------------

_adapter: EdaMcpAdapter | None = None
_nm: NotificationManager | None = None
_loop: asyncio.AbstractEventLoop | None = None


def _get_adapter() -> EdaMcpAdapter:
    if _adapter is None:
        raise RuntimeError("MCP adapter not initialised")
    return _adapter


def _get_nm() -> NotificationManager:
    if _nm is None:
        raise RuntimeError("NotificationManager not initialised")
    return _nm


# ---------------------------------------------------------------------------
# Notification simulator background task
# ---------------------------------------------------------------------------

def _parse_iso_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _record_timestamp(record: dict[str, Any]) -> datetime | None:
    for key in ("equipment_time", "received_at", "timestamp"):
        parsed = _parse_iso_time(record.get(key))
        if parsed is not None:
            return parsed
    return None


def _record_key(record: dict[str, Any]) -> str:
    timestamp = record.get("equipment_time") or record.get("received_at") or record.get("timestamp") or ""
    name = record.get("parameter_name") or record.get("event_name") or record.get("exception_name") or ""
    sequence = record.get("sequence") or record.get("sequence_number") or ""
    return f"{timestamp}|{name}|{sequence}"


async def _notification_simulator(nm: NotificationManager, adapter: EdaMcpAdapter) -> None:
    """Periodically publish simulated notifications every 5 seconds."""
    equipment_name = "HB-C2W-9000-A"
    last_seen: dict[str, str] = {}
    while True:
        await asyncio.sleep(5)
        end = datetime.now(UTC)
        start = end - timedelta(seconds=5)
        start_iso = start.isoformat()
        end_iso = end.isoformat()
        try:
            data_result = await adapter.eda_query_collected_data(
                equipment_name=equipment_name,
                start_time=start_iso,
                end_time=end_iso,
                time_basis="equipment_time",
                limit=20,
            )
            data_count = len(data_result.get("records", []))
        except Exception:
            data_count = 0
        if data_count:
            await nm.publish(NotificationPayload(
                equipment_name=equipment_name,
                record_class="data",
                resource_uri=f"eda://{equipment_name}/data/current",
                time_basis="equipment_time",
                start_time=start_iso,
                end_time=end_iso,
                count_hint=data_count,
                quality_hints=["available"],
            ))

        for record_class, query, uri_suffix in (
            ("event", adapter.eda_query_events, "events"),
            ("exception", adapter.eda_query_exceptions, "exceptions"),
        ):
            try:
                result = await query(equipment_name=equipment_name, time_basis="equipment_time", limit=20)
            except Exception:
                continue
            records = result.get("records", [])
            if not records:
                continue
            latest = records[-1]
            key = _record_key(latest)
            if not key or last_seen.get(record_class) == key:
                continue
            last_seen[record_class] = key
            latest_ts = _record_timestamp(latest) or end
            await nm.publish(NotificationPayload(
                equipment_name=equipment_name,
                record_class=record_class,
                resource_uri=f"eda://{equipment_name}/{uri_suffix}/current",
                time_basis="equipment_time",
                start_time=(latest_ts - timedelta(seconds=60)).isoformat(),
                end_time=(end + timedelta(seconds=5)).isoformat(),
                count_hint=1,
                quality_hints=["available"],
            ))


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="EDA MCP Playground", docs_url=None, redoc_url=None)


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


@app.get("/api/tools/list")
async def list_tools() -> dict[str, Any]:
    tools = [
        {
            "name": name,
            "description": TOOL_DESCRIPTIONS.get(name, ""),
            "inputSchema": schema,
        }
        for name, schema in TOOL_SCHEMAS.items()
    ]
    return {"tools": tools}


@app.post("/api/tools/call")
async def call_tool(req: ToolCallRequest) -> dict[str, Any]:
    adapter = _get_adapter()
    identity = anonymous_identity(req.name)
    try:
        result = await adapter.call_tool_with_audit(req.name, identity=identity, **req.arguments)
        return {"result": result, "isError": False}
    except McpAdapterError as exc:
        if exc.kind == "unknown_tool":
            raise HTTPException(status_code=404, detail=f"unknown tool: {req.name}") from exc
        return {"result": None, "isError": True, "error": str(exc)}
    except Exception as exc:
        return {"result": None, "isError": True, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/api/notifications/subscribe")
async def subscribe_notifications(client_id: str, record_classes: str = "") -> dict[str, Any]:
    """Subscribe a client to notifications for the given record classes."""
    nm = _get_nm()
    classes = [c.strip() for c in record_classes.split(",") if c.strip()] if record_classes else []
    loop = _loop
    if loop is None:
        raise HTTPException(status_code=503, detail="event loop not ready")
    result_holder: list[str] = []
    event = threading.Event()

    def _do_subscribe() -> None:
        sub_id = nm.subscribe(
            client_id=client_id,
            equipment_name=None,
            record_classes=classes,
        )
        result_holder.append(sub_id)
        event.set()

    loop.call_soon_threadsafe(_do_subscribe)
    event.wait(timeout=5)
    if not result_holder:
        raise HTTPException(status_code=503, detail="subscribe timed out")
    return {
        "subscription_id": result_holder[0],
        "client_id": client_id,
        "record_classes": classes,
    }


@app.get("/api/notifications/poll")
async def poll_notifications(client_id: str, max_count: int = 10) -> dict[str, Any]:
    """Poll pending notifications for the given client."""
    import concurrent.futures as _cf
    nm = _get_nm()
    loop = _loop
    if loop is None:
        raise HTTPException(status_code=503, detail="event loop not ready")
    future = asyncio.run_coroutine_threadsafe(
        nm.get_pending_notifications(client_id, max_count), loop
    )
    try:
        notifications = future.result(timeout=5)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"notifications": notifications, "count": len(notifications)}


@app.delete("/api/notifications/unsubscribe/{subscription_id}")
async def unsubscribe_notifications(subscription_id: str) -> dict[str, Any]:
    """Cancel a notification subscription."""
    nm = _get_nm()
    loop = _loop
    if loop is None:
        raise HTTPException(status_code=503, detail="event loop not ready")
    done = threading.Event()

    def _do_unsubscribe() -> None:
        nm.unsubscribe(subscription_id)
        done.set()

    loop.call_soon_threadsafe(_do_unsubscribe)
    done.wait(timeout=5)
    return {"unsubscribed": True, "subscription_id": subscription_id}


@app.get("/api/notifications/stats")
async def notification_stats() -> dict[str, Any]:
    """Return subscription stats from the NotificationManager."""
    nm = _get_nm()
    loop = _loop
    if loop is None:
        return {"error": "event loop not ready"}
    result_holder: list[dict] = []
    done = threading.Event()

    def _do_stats() -> None:
        result_holder.append(nm.get_subscription_stats())
        done.set()

    loop.call_soon_threadsafe(_do_stats)
    done.wait(timeout=5)
    return result_holder[0] if result_holder else {}


@app.get("/api/phase5/status")
async def phase5_status() -> dict[str, Any]:
    """Return Phase 5 readiness, tool schema summary, and governance info."""
    adapter = _get_adapter()
    loop = _loop
    if loop is None:
        return {"error": "event loop not ready"}
    future = asyncio.run_coroutine_threadsafe(adapter.readiness(), loop)
    try:
        readiness = future.result(timeout=5)
    except Exception as exc:
        readiness = {"error": str(exc)}
    schema = adapter.tool_schema_snapshot()
    tools = schema.get("tools", {})
    op_class_counts: dict[str, int] = {}
    for tool_info in tools.values():
        cls = tool_info.get("operation_class", "unknown")
        op_class_counts[cls] = op_class_counts.get(cls, 0) + 1
    return {
        "readiness": readiness,
        "schema_version": schema.get("schema_version", "–"),
        "tool_count": len(tools),
        "operation_class_counts": op_class_counts,
    }


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    # See the note in simulator/web/server.py: without this browsers keep
    # serving a stale page after the frontend is edited.
    return HTMLResponse(
        _FRONTEND_HTML, headers={"Cache-Control": "no-cache, must-revalidate"}
    )


def _run_smoke(config_path: str) -> None:
    cfg = load_demo_config(config_path)
    smoke_cfg = cfg.get("smoke", {})
    if not isinstance(smoke_cfg, dict):
        smoke_cfg = {}
    report = asyncio.run(
        run_smoke(
            config_path=config_path,
            min_data_records=int(smoke_cfg.get("min_data_records", 10)),
            min_event_records=int(smoke_cfg.get("min_events", 1)),
            min_exception_records=int(smoke_cfg.get("min_exceptions", 1)),
            timeout_seconds=float(smoke_cfg.get("timeout_seconds", 8.0)),
            sampling_interval_seconds=float(smoke_cfg.get("sampling_interval_seconds", 0.05)),
        )
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["status"] != "pass":
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

def _bootstrap(config_path: str | None) -> None:
    """Start simulator + gRPC server + SDK + NotificationManager. Run in a dedicated asyncio thread."""
    global _adapter, _nm, _loop

    demo_cfg = load_demo_config(config_path)
    simulator_cfg = demo_cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}
    mcp_cfg = demo_cfg.get("mcp_demo", {})
    if not isinstance(mcp_cfg, dict):
        mcp_cfg = {}

    simulator_host = str(simulator_cfg.get("host", "127.0.0.1"))
    simulator_port = int(simulator_cfg.get("grpc_port", 50051))
    mcp_web_host = str(mcp_cfg.get("host", "127.0.0.1"))
    mcp_web_port = int(mcp_cfg.get("web_port", 53080))

    security_profile = resolve_simulator_profile(demo_cfg)
    validation = security_profile.validate()
    if not validation.valid:
        raise RuntimeError(f"Invalid simulator security profile: {'; '.join(validation.errors)}")

    _loop = asyncio.new_event_loop()

    async def _run() -> None:
        global _adapter, _nm
        scenario_library = Path(str(simulator_cfg.get("scenario_library", "simulator/scenarios")))
        engine = ScenarioEngine()
        if scenario_library.exists():
            engine.load_scenarios_from_directory(scenario_library)

        simulator = Phase1Simulator(
            scenario_engine=engine,
            security_profile=security_profile,
            default_scenario_loop=bool(simulator_cfg.get("scenario_loop", False)),
        )
        if simulator_cfg.get("auto_start_scenario", True):
            scenario_id = str(simulator_cfg.get("scenario_id", DEFAULT_SCENARIO_ID))
            scenario_seed = resolve_demo_seed(demo_cfg, "simulator", "scenario_seed")
            simulator.start_scenario(scenario_id, seed=scenario_seed)
            print(f"[mcp_demo] Started scenario={scenario_id} seed={scenario_seed}")

        grpc_server = Phase1GrpcServer(
            simulator,
            host=simulator_host,
            port=simulator_port,
        )
        grpc_server.start()
        sdk = EdaService(
            e132_endpoint=grpc_server.endpoint,
            e134_endpoint=grpc_server.endpoint,
        )
        await sdk.start_default_collection(sampling_interval_seconds=1.0)

        # Phase 4: create NotificationManager and wire it to the adapter
        notification_manager = NotificationManager(min_coalesce_interval=0.5)
        _nm = notification_manager
        _adapter = EdaMcpAdapter(sdk, config=OPERATOR_CONFIG, notification_manager=notification_manager)

        # Start background notification publisher.
        asyncio.create_task(_notification_simulator(notification_manager, _adapter))

        print(f"[mcp_demo] Simulator gRPC running on {grpc_server.endpoint}")
        print("[mcp_demo] SDK connected and collecting data")
        print("[mcp_demo] NotificationManager ready (publishing every 5s)")
        print(
            f"[mcp_demo] MCP adapter ready — open http://{mcp_web_host}:{mcp_web_port}"
        )

        # keep the loop alive so the SDK Consumer keeps receiving
        try:
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            await simulator.shutdown()
            grpc_server.stop()

    t = threading.Thread(target=_loop.run_until_complete, args=(_run(),), daemon=True)
    t.start()

    # wait until adapter is ready
    import time
    deadline = time.time() + 15
    while _adapter is None:
        if time.time() > deadline:
            print("[mcp_demo] WARNING: adapter not ready after 15 s", file=sys.stderr)
            break
        time.sleep(0.1)


# ---------------------------------------------------------------------------
# Frontend HTML — Alpha MCP Demo (governed query workflow + notify-then-query)
# ---------------------------------------------------------------------------

_FRONTEND_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EDA MCP Playground — Alpha</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Segoe UI',system-ui,sans-serif;background:#0d1117;color:#c9d1d9;min-height:100vh;display:flex;flex-direction:column}
  header{background:#161b22;border-bottom:1px solid #30363d;padding:14px 20px;display:flex;align-items:center;gap:10px;flex-shrink:0}
  header h1{font-size:1.05rem;font-weight:600;color:#58a6ff}
  .badge{font-size:.68rem;background:#1f6feb33;border:1px solid #1f6feb;color:#58a6ff;padding:2px 7px;border-radius:10px}
  .badge-phase4{background:#6e40c933;border-color:#6e40c9;color:#a78bfa}
  .badge-phase5{background:#1f6feb33;border-color:#388bfd;color:#79c0ff}
  .warn-banner{background:rgba(255,152,0,.08);border-bottom:1px solid rgba(255,152,0,.3);color:#ffcc02;padding:8px 20px;font-size:.8rem;flex-shrink:0}
  /* Three-column layout */
  .layout{display:flex;flex:1;min-height:0;overflow:hidden}
  /* Sidebar */
  .sidebar{width:220px;border-right:1px solid #30363d;background:#161b22;overflow-y:auto;flex-shrink:0;display:flex;flex-direction:column}
  .sidebar-title{padding:10px 14px;font-size:.68rem;text-transform:uppercase;letter-spacing:.08em;color:#8b949e;border-bottom:1px solid #30363d;flex-shrink:0}
  .group-label{padding:8px 14px 6px;font-size:.68rem;text-transform:uppercase;letter-spacing:.06em;color:#6e7681;cursor:pointer;display:flex;align-items:center;justify-content:space-between;user-select:none;transition:color .12s,background .12s}
  .group-label:hover{color:#8b949e;background:#1a2130}
  .group-label .chevron{font-size:.6rem;transition:transform .2s ease;display:inline-block;opacity:.6}
  .group-label.open .chevron{transform:rotate(90deg)}
  .group-items{overflow:hidden;max-height:0;transition:max-height .25s ease}
  .group-items.open{max-height:600px}
  .tool-item{padding:8px 14px;cursor:pointer;border-bottom:1px solid #21262d;transition:background .12s}
  .tool-item:hover{background:#1f2937}
  .tool-item.active{background:#1f6feb1a;border-left:3px solid #58a6ff}
  .tool-item.active-notif{background:#6e40c91a;border-left:3px solid #a78bfa}
  .tool-item .name{font-size:.8rem;color:#c9d1d9;font-weight:500}
  .tool-item .desc{font-size:.7rem;color:#8b949e;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  /* Tool pane */
  .tool-pane{flex:1;display:flex;flex-direction:column;min-width:0;overflow:hidden;border-right:1px solid #30363d}
  .pane{flex:1;padding:18px;overflow-y:auto}
  .pane h2{font-size:.95rem;color:#58a6ff;margin-bottom:4px}
  .pane h2.notif-h2{color:#a78bfa}
  .pane .tool-desc{color:#8b949e;font-size:.8rem;margin-bottom:14px;line-height:1.5}
  .form-group{margin-bottom:10px}
  .form-group label{display:block;font-size:.75rem;color:#8b949e;margin-bottom:3px}
  .form-group input,.form-group textarea,.form-group select{width:100%;background:#0d1117;border:1px solid #30363d;border-radius:5px;color:#c9d1d9;padding:6px 9px;font-size:.82rem;font-family:inherit}
  .form-group input:focus,.form-group textarea:focus,.form-group select:focus{outline:none;border-color:#58a6ff}
  .form-group textarea{height:72px;resize:vertical}
  .form-group .hint{font-size:.69rem;color:#6e7681;margin-top:2px}
  .btn{background:#238636;border:1px solid #2ea043;color:#fff;border-radius:5px;padding:7px 18px;font-size:.82rem;cursor:pointer;font-weight:600;transition:background .12s}
  .btn:hover{background:#2ea043}
  .btn:disabled{opacity:.5;cursor:not-allowed}
  .btn-purple{background:#6e40c9;border-color:#8b5cf6}
  .btn-purple:hover{background:#7c3aed}
  .btn-red{background:#b91c1c;border-color:#ef4444}
  .btn-red:hover{background:#dc2626}
  .btn-sm{padding:4px 10px;font-size:.75rem}
  .result-box{background:#161b22;border:1px solid #30363d;border-radius:5px;padding:12px;margin-top:10px}
  .result-box .result-label{font-size:.69rem;text-transform:uppercase;letter-spacing:.07em;color:#8b949e;margin-bottom:6px}
  .result-box pre{font-size:.75rem;line-height:1.55;white-space:pre-wrap;word-break:break-word;font-family:'Cascadia Code','Fira Code',monospace;color:#c9d1d9}
  .result-box.error{border-color:#f85149;background:rgba(248,81,73,.06)}
  .result-box.error pre{color:#f85149}
  .result-box.success{border-color:#2ea04333}
  .tag{display:inline-block;background:#1f6feb22;border:1px solid #1f6feb55;color:#79c0ff;border-radius:3px;font-size:.68rem;padding:1px 5px;margin-right:3px;font-family:monospace}
  .empty{color:#8b949e;font-size:.85rem;padding:32px;text-align:center}
  /* Notification center (right panel) */
  .notif-panel{width:340px;flex-shrink:0;display:flex;flex-direction:column;background:#0d1117;overflow:hidden}
  .notif-header{background:linear-gradient(160deg,#161b2e 0%,#161b22 100%);border-bottom:1px solid #30363d;padding:14px 14px 12px;flex-shrink:0;position:relative;overflow:hidden}
  .notif-header::after{content:'';position:absolute;top:-30px;right:-30px;width:100px;height:100px;background:radial-gradient(circle,rgba(110,64,201,.18) 0%,transparent 70%);pointer-events:none}
  .notif-header-row{display:flex;align-items:center;gap:8px;margin-bottom:10px}
  .notif-header h3{font-size:.9rem;font-weight:700;color:#b197fc;flex:1;display:flex;align-items:center;gap:7px}
  .notif-pulse{width:7px;height:7px;border-radius:50%;background:#4b5563;flex-shrink:0;transition:background .3s}
  .notif-pulse.active{background:#a78bfa;animation:pulse-ring 2s infinite}
  @keyframes pulse-ring{0%{box-shadow:0 0 0 0 rgba(167,139,250,.5)}70%{box-shadow:0 0 0 6px rgba(167,139,250,0)}100%{box-shadow:0 0 0 0 rgba(167,139,250,0)}}
  .sub-status{font-size:.68rem;padding:3px 9px;border-radius:10px;font-weight:600;letter-spacing:.02em}
  .sub-status.subscribed{background:#1a472a;color:#4ade80;border:1px solid #166534}
  .sub-status.unsubscribed{background:#21262d;color:#6e7681;border:1px solid #30363d}
  .notif-config{background:#0d1117;border:1px solid #21262d;border-radius:8px;padding:10px 12px;margin-bottom:10px}
  .notif-field{margin-bottom:9px}
  .notif-field:last-child{margin-bottom:0}
  .notif-field-label{font-size:.64rem;text-transform:uppercase;letter-spacing:.08em;color:#6e7681;margin-bottom:5px;font-weight:600}
  .notif-field input{width:100%;background:#161b22;border:1px solid #30363d;border-radius:5px;color:#e6edf3;padding:6px 9px;font-size:.8rem;font-family:inherit;transition:border-color .15s,box-shadow .15s}
  .notif-field input:focus{outline:none;border-color:#7c3aed;box-shadow:0 0 0 2px rgba(124,58,237,.15)}
  .class-chips{display:flex;gap:5px;flex-wrap:wrap}
  .class-chip{padding:3px 10px;border-radius:20px;font-size:.68rem;font-weight:600;cursor:pointer;border:1px solid;transition:all .15s;user-select:none;opacity:.32;letter-spacing:.02em}
  .class-chip.active{opacity:1}
  .chip-data{color:#60a5fa;border-color:#2563eb55;background:#1d4ed818}
  .chip-data.active{background:#1d4ed833;border-color:#3b82f6;box-shadow:0 0 8px rgba(59,130,246,.2)}
  .chip-event{color:#4ade80;border-color:#16a34a55;background:#14532d18}
  .chip-event.active{background:#14532d33;border-color:#22c55e;box-shadow:0 0 8px rgba(34,197,94,.2)}
  .chip-exception{color:#f87171;border-color:#dc262655;background:#7f1d1d18}
  .chip-exception.active{background:#7f1d1d33;border-color:#ef4444;box-shadow:0 0 8px rgba(239,68,68,.2)}
  .chip-notification{color:#a78bfa;border-color:#7c3aed55;background:#4c1d9518}
  .chip-notification.active{background:#4c1d9533;border-color:#8b5cf6;box-shadow:0 0 8px rgba(139,92,246,.2)}
  .notif-action-row{display:flex;gap:5px}
  .notif-action-row .btn{flex:1;font-size:.75rem;padding:6px 6px}
  .btn-clear{background:#1f2937;border-color:#374151;color:#8b949e}
  .btn-clear:hover{background:#374151;color:#c9d1d9}
  .notif-feed{flex:1;overflow-y:auto;padding:10px}
  .notif-empty{color:#6e7681;font-size:.8rem;text-align:center;padding:24px 8px}
  /* Notification cards */
  .notif-card{background:#161b22;border:1px solid #30363d;border-radius:6px;padding:10px 12px;margin-bottom:8px;animation:fadeIn .3s ease;position:relative}
  .notif-card:hover{border-color:#58a6ff44}
  @keyframes fadeIn{from{opacity:0;transform:translateY(-4px)}to{opacity:1;transform:translateY(0)}}
  .notif-card-top{display:flex;align-items:center;gap:6px;margin-bottom:6px}
  .rc-badge{display:inline-block;border-radius:3px;font-size:.65rem;font-weight:700;padding:2px 6px;text-transform:uppercase;letter-spacing:.05em}
  .rc-data{background:#1d4ed822;border:1px solid #2563eb55;color:#60a5fa}
  .rc-event{background:#14532d22;border:1px solid #16a34a55;color:#4ade80}
  .rc-exception{background:#7f1d1d22;border:1px solid #dc262655;color:#f87171}
  .rc-notification{background:#4c1d9522;border:1px solid #7c3aed55;color:#a78bfa}
  .rc-other{background:#1f2937;border:1px solid #374151;color:#9ca3af}
  .merged-badge{background:#92400e22;border:1px solid #d9770655;color:#fbbf24;margin-left:4px}
  .notif-eq{font-size:.75rem;color:#8b949e;font-family:monospace}
  .notif-meta{font-size:.72rem;color:#6e7681;margin-bottom:6px;line-height:1.5}
  .notif-meta span{margin-right:10px}
  .notif-hints{display:flex;flex-wrap:wrap;gap:3px;margin-bottom:8px}
  .notif-hint{font-size:.65rem;background:#1f2937;border:1px solid #374151;color:#9ca3af;border-radius:3px;padding:1px 5px}
  .notif-hint.coalesced{background:#92400e22;border-color:#d9770655;color:#fbbf24}
  .query-btn{background:#1f6feb22;border:1px solid #1f6feb55;color:#58a6ff;border-radius:4px;padding:3px 9px;font-size:.72rem;cursor:pointer;transition:background .12s}
  .query-btn:hover{background:#1f6feb44}
  .notif-time{font-size:.67rem;color:#4b5563;position:absolute;top:8px;right:10px}
  /* Stats bar */
  .stats-bar{background:#161b22;border-top:1px solid #30363d;padding:6px 12px;font-size:.7rem;color:#6e7681;flex-shrink:0;display:flex;gap:14px;align-items:center}
  .stats-bar span{white-space:nowrap}
  .stats-dot{width:7px;height:7px;border-radius:50%;display:inline-block;margin-right:4px;vertical-align:middle}
  .dot-green{background:#4ade80}
  .dot-gray{background:#4b5563}
  @media(max-width:900px){.notif-panel{width:280px}}
  @media(max-width:640px){.layout{flex-direction:column}.sidebar{width:100%;height:180px;flex-direction:row;overflow-x:auto}.notif-panel{width:100%;height:280px}}
</style>
</head>
<body>
<header>
  <h1>EDA MCP Playground</h1>
  <span class="badge badge-phase4">Notify-Then-Query</span>
</header>
<div class="warn-banner">
  In-memory mode: simulator state and SDK history are held in process memory.
  Notifications are published every 5 s by a background task.
</div>
<div class="layout">
  <!-- Sidebar: tool list grouped -->
  <div class="sidebar">
    <div class="sidebar-title">Tools</div>
    <div id="tool-list"></div>
  </div>

  <!-- Centre: tool call pane -->
  <div class="tool-pane">
    <div class="pane" id="pane">
      <div class="empty">Select a tool from the sidebar to call it.</div>
    </div>
  </div>

  <!-- Right: Notification Centre -->
  <div class="notif-panel">
    <div class="notif-header">
      <div class="notif-header-row">
        <h3><span class="notif-pulse" id="notif-pulse"></span>Notification Centre</h3>
        <span class="sub-status unsubscribed" id="sub-status-badge">Unsubscribed</span>
      </div>
      <div class="notif-config">
        <div class="notif-field">
          <div class="notif-field-label">Client ID</div>
          <input id="notif-client-id" placeholder="demo-client" value="demo-client">
        </div>
        <div class="notif-field">
          <div class="notif-field-label">Record Classes</div>
          <div class="class-chips">
            <span class="class-chip chip-data active" data-class="data" onclick="toggleChip(this)">data</span>
            <span class="class-chip chip-event active" data-class="event" onclick="toggleChip(this)">event</span>
            <span class="class-chip chip-exception active" data-class="exception" onclick="toggleChip(this)">exception</span>
            <span class="class-chip chip-notification" data-class="notification" onclick="toggleChip(this)">notify</span>
          </div>
        </div>
      </div>
      <div class="notif-action-row">
        <button class="btn btn-purple btn-sm" onclick="subscribe()">Subscribe</button>
        <button class="btn btn-red btn-sm" onclick="unsubscribe()">Unsubscribe</button>
        <button class="btn btn-sm btn-clear" onclick="clearFeed()">Clear</button>
      </div>
    </div>

    <div class="notif-feed" id="notif-feed">
      <div class="notif-empty" id="notif-empty">Subscribe to start receiving notifications.</div>
    </div>

    <div class="stats-bar" id="stats-bar">
      <span><span class="stats-dot dot-gray" id="stats-dot"></span><span id="stats-sub-count">0</span> subscriptions</span>
      <span id="stats-queue">queue: 0</span>
      <span id="stats-total">received: 0</span>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let tools = [];
let activeTool = null;
let subscriptionId = null;
let pollTimer = null;
let totalReceived = 0;
const openGroups = new Set(['Query']);

// --- Tool groups for sidebar display ---
const TOOL_GROUPS = {
  'Query': ['eda_list_connections','eda_get_consumer_status','eda_query_collected_data',
            'eda_query_events','eda_query_exceptions','eda_query_notifications'],
  'Connection': ['eda_connect','eda_disconnect','eda_health_check',
                 'eda_get_equipment_info','eda_discover_interfaces'],
  'Metadata': ['eda_get_equipment_structure','eda_get_parameters','eda_get_events',
               'eda_get_exceptions_metadata','eda_get_type_definitions',
               'eda_get_units','eda_get_metadata_revision'],
  'DCP Read': ['eda_list_defined_plans','eda_list_active_plans',
               'eda_get_plan_definition','eda_get_current_performance_status'],
  'DCP Write': ['eda_define_collection_plan','eda_activate_plan',
                'eda_deactivate_plan','eda_delete_plan'],
  'Notifications': ['eda_subscribe_notifications','eda_get_notifications',
                    'eda_unsubscribe_notifications'],
};

async function loadTools() {
  const res = await fetch('/api/tools/list');
  const data = await res.json();
  tools = data.tools;
  renderToolList();
  if (tools.length) selectTool(tools[0].name);
}

function renderToolList() {
  const list = $('tool-list');
  let html = '';
  const placed = new Set();
  for (const [group, names] of Object.entries(TOOL_GROUPS)) {
    const inGroup = tools.filter(t => names.includes(t.name));
    if (!inGroup.length) continue;
    const sg = group.replace(/ /g, '_');
    const isOpen = openGroups.has(sg);
    html += `<div class="group-label ${isOpen ? 'open' : ''}" id="gl-${sg}" onclick="toggleGroup('${sg}')">
      <span>${group}</span><span class="chevron">&#9658;</span>
    </div>`;
    html += `<div class="group-items ${isOpen ? 'open' : ''}" id="gi-${sg}">`;
    for (const t of inGroup) {
      placed.add(t.name);
      html += `<div class="tool-item" id="ti-${t.name}" onclick="selectTool('${t.name}')">
        <div class="name">${t.name.replace('eda_','')}</div>
        <div class="desc">${esc(t.description.slice(0,55))}…</div>
      </div>`;
    }
    html += `</div>`;
  }
  // ungrouped
  const ungrouped = tools.filter(t => !placed.has(t.name));
  if (ungrouped.length) {
    const isOpen = openGroups.has('Other');
    html += `<div class="group-label ${isOpen ? 'open' : ''}" id="gl-Other" onclick="toggleGroup('Other')">
      <span>Other</span><span class="chevron">&#9658;</span>
    </div>`;
    html += `<div class="group-items ${isOpen ? 'open' : ''}" id="gi-Other">`;
    for (const t of ungrouped) {
      html += `<div class="tool-item" id="ti-${t.name}" onclick="selectTool('${t.name}')">
        <div class="name">${t.name}</div>
        <div class="desc">${esc(t.description.slice(0,55))}…</div>
      </div>`;
    }
    html += `</div>`;
  }
  // Diagnostics section
  const isDiagOpen = openGroups.has('Diagnostics');
  html += `<div class="group-label ${isDiagOpen ? 'open' : ''}" id="gl-Diagnostics" onclick="toggleGroup('Diagnostics')">
    <span>Diagnostics</span><span class="chevron">&#9658;</span>
  </div>`;
  html += `<div class="group-items ${isDiagOpen ? 'open' : ''}" id="gi-Diagnostics">`;
  html += `<div class="tool-item" id="ti-__phase5_status__" onclick="showPhase5Status()">
    <div class="name" style="color:#79c0ff">readiness_status</div>
    <div class="desc">Readiness, governance, tool schema summary</div>
  </div>`;
  html += `</div>`;
  list.innerHTML = html;
}

function toggleGroup(sg) {
  const nowOpen = !openGroups.has(sg);
  if (nowOpen) { openGroups.add(sg); } else { openGroups.delete(sg); }
  const labelEl = document.getElementById('gl-' + sg);
  const itemsEl = document.getElementById('gi-' + sg);
  if (labelEl) labelEl.classList.toggle('open', nowOpen);
  if (itemsEl) itemsEl.classList.toggle('open', nowOpen);
  // Re-apply active highlight if the active tool is inside this group
  if (activeTool) {
    const el = document.getElementById('ti-' + activeTool.name);
    if (el) {
      const isNotif = ['eda_subscribe_notifications','eda_get_notifications','eda_unsubscribe_notifications'].includes(activeTool.name);
      el.classList.add(isNotif ? 'active-notif' : 'active');
    }
  }
}

function selectTool(name) {
  activeTool = tools.find(t => t.name === name);
  // Ensure the group containing this tool is open
  for (const [group, names] of Object.entries(TOOL_GROUPS)) {
    if (names.includes(name)) {
      const sg = group.replace(/ /g, '_');
      if (!openGroups.has(sg)) { openGroups.add(sg); renderToolList(); break; }
    }
  }
  document.querySelectorAll('.tool-item').forEach(el => {
    el.classList.remove('active','active-notif');
  });
  const el = document.getElementById('ti-' + name);
  if (el) {
    const isNotif = ['eda_subscribe_notifications','eda_get_notifications','eda_unsubscribe_notifications'].includes(name);
    el.classList.add(isNotif ? 'active-notif' : 'active');
  }
  renderPane();
}

function renderPane() {
  if (!activeTool) return;
  const t = activeTool;
  const isNotif = ['eda_subscribe_notifications','eda_get_notifications','eda_unsubscribe_notifications'].includes(t.name);
  const props = t.inputSchema.properties || {};
  const fields = Object.entries(props).map(([key, schema]) => {
    const hint = schema.description ? `<div class="hint">${esc(schema.description)}</div>` : '';
    if (schema.type === 'array') {
      return `<div class="form-group">
        <label>${key} <span class="tag">array</span></label>
        <textarea id="arg-${key}" placeholder='e.g. ["BondForce","HeadTemperature"]'></textarea>
        ${hint}
      </div>`;
    }
    return `<div class="form-group">
      <label>${key} <span class="tag">${schema.type||'any'}</span></label>
      <input id="arg-${key}" type="text" placeholder="${esc(schema.description||'')}">
      ${hint}
    </div>`;
  });
  const h2class = isNotif ? 'notif-h2' : '';
  $('pane').innerHTML = `
    <h2 class="${h2class}">${esc(t.name)}</h2>
    <div class="tool-desc">${esc(t.description)}</div>
    ${fields.length ? fields.join('') : '<p style="color:#8b949e;font-size:.8rem;margin-bottom:10px">No parameters required.</p>'}
    <button class="btn${isNotif?' btn-purple':''}" id="call-btn" onclick="callTool()">Call Tool</button>
    <div id="result"></div>`;
}

async function callTool() {
  if (!activeTool) return;
  const btn = $('call-btn');
  btn.disabled = true;
  btn.textContent = 'Calling…';
  const props = activeTool.inputSchema.properties || {};
  const args = {};
  for (const [key, schema] of Object.entries(props)) {
    const el = document.getElementById('arg-' + key);
    if (!el || !el.value.trim()) continue;
    if (schema.type === 'array') {
      try { args[key] = JSON.parse(el.value.trim()); }
      catch { args[key] = el.value.trim().split(',').map(s=>s.trim()).filter(Boolean); }
    } else if (schema.type === 'integer' || schema.type === 'number') {
      args[key] = Number(el.value.trim());
    } else {
      args[key] = el.value.trim();
    }
  }
  try {
    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({name: activeTool.name, arguments: args}),
    });
    const data = await res.json();
    const box = document.createElement('div');
    box.className = 'result-box ' + (data.isError ? 'error' : 'success');
    const label = data.isError ? 'Error' : 'Result';
    const content = data.isError ? data.error : JSON.stringify(data.result, null, 2);
    box.innerHTML = `<div class="result-label">${label}</div><pre>${esc(content)}</pre>`;
    const resultDiv = $('result');
    resultDiv.innerHTML = '';
    resultDiv.appendChild(box);
  } catch (e) {
    $('result').innerHTML = `<div class="result-box error"><pre>${esc(String(e))}</pre></div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = 'Call Tool';
  }
}

// ---------------------------------------------------------------------------
// Notification Centre
// ---------------------------------------------------------------------------

async function subscribe() {
  const clientId = $('notif-client-id').value.trim() || 'demo-client';
  const classes = Array.from(document.querySelectorAll('.class-chip.active')).map(el => el.dataset.class);
  try {
    const params = new URLSearchParams({client_id: clientId, record_classes: classes.join(',')});
    const res = await fetch('/api/notifications/subscribe?' + params);
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    subscriptionId = data.subscription_id;
    updateSubStatus(true);
    startPolling(clientId);
    showToast('Subscribed — polling every 3 s', 'success');
  } catch (e) {
    showToast('Subscribe failed: ' + e, 'error');
  }
}

async function unsubscribe() {
  if (!subscriptionId) { showToast('Not subscribed', 'warn'); return; }
  try {
    await fetch('/api/notifications/unsubscribe/' + subscriptionId, {method:'DELETE'});
    subscriptionId = null;
    stopPolling();
    updateSubStatus(false);
    showToast('Unsubscribed', 'warn');
  } catch(e) {
    showToast('Unsubscribe failed: ' + e, 'error');
  }
}

function startPolling(clientId) {
  stopPolling();
  pollTimer = setInterval(() => pollNotifications(clientId), 3000);
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

async function pollNotifications(clientId) {
  try {
    const params = new URLSearchParams({client_id: clientId, max_count: 20});
    const res = await fetch('/api/notifications/poll?' + params);
    if (!res.ok) return;
    const data = await res.json();
    if (data.notifications && data.notifications.length > 0) {
      data.notifications.forEach(n => appendNotifCard(n));
    }
    await refreshStats();
  } catch {}
}

async function refreshStats() {
  try {
    const res = await fetch('/api/notifications/stats');
    const data = await res.json();
    const subCount = data.subscription_count || 0;
    const queueSizes = data.queue_sizes || {};
    const totalQ = Object.values(queueSizes).reduce((a,b) => a + b, 0);
    $('stats-sub-count').textContent = subCount;
    $('stats-queue').textContent = 'queue: ' + totalQ;
    $('stats-total').textContent = 'received: ' + totalReceived;
    const dot = $('stats-dot');
    dot.className = 'stats-dot ' + (subscriptionId ? 'dot-green' : 'dot-gray');
  } catch {}
}

function toggleChip(el) {
  el.classList.toggle('active');
}

function updateSubStatus(subscribed) {
  const badge = $('sub-status-badge');
  const pulse = $('notif-pulse');
  if (subscribed) {
    badge.textContent = 'Subscribed';
    badge.className = 'sub-status subscribed';
    if (pulse) pulse.classList.add('active');
  } else {
    badge.textContent = 'Unsubscribed';
    badge.className = 'sub-status unsubscribed';
    if (pulse) pulse.classList.remove('active');
  }
}

function rcBadgeClass(rc) {
  switch(rc) {
    case 'data': return 'rc-badge rc-data';
    case 'event': return 'rc-badge rc-event';
    case 'exception': return 'rc-badge rc-exception';
    case 'notification': return 'rc-badge rc-notification';
    default: return 'rc-badge rc-other';
  }
}

function appendNotifCard(n) {
  totalReceived++;
  $('notif-empty').style.display = 'none';
  const feed = $('notif-feed');

  // Detect coalesced hints
  const coalesced = (n.quality_hints || []).filter(h => h.startsWith('coalesced:'));
  const otherHints = (n.quality_hints || []).filter(h => !h.startsWith('coalesced:'));

  const hintsHtml = [
    ...otherHints.map(h => `<span class="notif-hint">${esc(h)}</span>`),
    ...coalesced.map(h => `<span class="notif-hint coalesced">${esc(h)}</span>`)
  ].join('');

  const timeStr = new Date().toLocaleTimeString();
  const queryLabel = queryLabelFor(n.record_class);

  const card = document.createElement('div');
  card.className = 'notif-card';
  card.innerHTML = `
    <div class="notif-time">${timeStr}</div>
    <div class="notif-card-top">
      <span class="${rcBadgeClass(n.record_class)}">${esc(n.record_class)}</span>
      ${coalesced.length ? '<span class="rc-badge merged-badge">merged</span>' : ''}
      <span class="notif-eq">${esc(n.equipment_name)}</span>
    </div>
    <div class="notif-meta">
      <span>count_hint: <strong>${n.count_hint}</strong></span>
      <span>basis: ${esc(n.time_basis)}</span>
    </div>
    <div class="notif-hints">${hintsHtml}</div>
    <button class="query-btn" onclick="queryFromNotif(${esc(JSON.stringify(n))})">
      ${queryLabel}
    </button>`;

  // Prepend newest at top
  feed.insertBefore(card, feed.firstChild);

  // Keep at most 30 cards
  const cards = feed.querySelectorAll('.notif-card');
  if (cards.length > 30) cards[cards.length-1].remove();
}

function queryLabelFor(rc) {
  switch(rc) {
    case 'data': return 'Query Data';
    case 'event': return 'Query Events';
    case 'exception': return 'Query Exceptions';
    default: return 'Query Notifications';
  }
}

function notificationQueryWindow(n) {
  let start = n.start_time || '';
  let end = n.end_time || '';
  if (n.record_class === 'event' || n.record_class === 'exception') {
    const st = start ? new Date(start) : null;
    const et = end ? new Date(end) : null;
    if (st && !Number.isNaN(st.getTime())) {
      start = new Date(st.getTime() - 60_000).toISOString();
    }
    if (et && !Number.isNaN(et.getTime())) {
      end = new Date(et.getTime() + 10_000).toISOString();
    }
  }
  return { start, end };
}

function queryFromNotif(n) {
  // Map record_class -> tool name
  const toolMap = {
    data: 'eda_query_collected_data',
    event: 'eda_query_events',
    exception: 'eda_query_exceptions',
    notification: 'eda_query_notifications',
  };
  const toolName = toolMap[n.record_class] || 'eda_query_notifications';
  selectTool(toolName);

  // Pre-fill equipment_name
  setTimeout(() => {
    const range = notificationQueryWindow(n);
    const eqEl = document.getElementById('arg-equipment_name');
    if (eqEl) eqEl.value = n.equipment_name || '';
    // Pre-fill time range from notification
    const stEl = document.getElementById('arg-start_time');
    if (stEl && range.start) stEl.value = range.start;
    const etEl = document.getElementById('arg-end_time');
    if (etEl && range.end) etEl.value = range.end;
    const tbEl = document.getElementById('arg-time_basis');
    if (tbEl && n.time_basis) tbEl.value = n.time_basis;
    const limitEl = document.getElementById('arg-limit');
    if (limitEl) limitEl.value = String(Math.max(1, Number(n.count_hint || 0)));
    // Scroll pane to top
    const pane = $('pane');
    if (pane) pane.scrollTop = 0;
    callTool();
  }, 50);
}

function clearFeed() {
  const feed = $('notif-feed');
  feed.querySelectorAll('.notif-card').forEach(c => c.remove());
  $('notif-empty').style.display = '';
  totalReceived = 0;
  $('stats-total').textContent = 'received: 0';
}

// Simple toast
function showToast(msg, type) {
  const existing = document.getElementById('toast');
  if (existing) existing.remove();
  const t = document.createElement('div');
  t.id = 'toast';
  const color = type === 'success' ? '#4ade80' : type === 'error' ? '#f87171' : '#fbbf24';
  t.style.cssText = `position:fixed;bottom:20px;right:20px;background:#161b22;border:1px solid ${color};color:${color};padding:8px 16px;border-radius:6px;font-size:.8rem;z-index:999;animation:fadeIn .2s ease`;
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3000);
}

function esc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Alpha readiness status panel
async function showPhase5Status() {
  document.querySelectorAll('.tool-item').forEach(el => el.classList.remove('active','active-notif'));
  const si = document.getElementById('ti-__phase5_status__');
  if (si) si.classList.add('active');
  const pane = $('pane');
  pane.innerHTML = '<div class="empty">Loading alpha readiness status&hellip;</div>';
  try {
    const res = await fetch('/api/phase5/status');
    const d = await res.json();
    const readiness = d.readiness || {};
    const checks = readiness.checks || {};
    const overallOk = readiness.status === 'ready';
    const overallColor = overallOk ? '#3fb950' : '#f85149';
    const checkRows = Object.entries(checks).map(([k,v]) => {
      const ok = v === 'ok' || v === true || (typeof v === 'object' && v !== null && v.ready !== false);
      const label = typeof v === 'string' ? v : (ok ? 'ok' : 'fail');
      return `<tr>
        <td style="font-size:12px">${esc(k)}</td>
        <td><span style="font-size:11px;padding:1px 6px;border-radius:3px;background:${ok?'rgba(63,185,80,.2)':'rgba(248,81,73,.2)'};color:${ok?'#3fb950':'#f85149'};border:1px solid ${ok?'rgba(63,185,80,.4)':'rgba(248,81,73,.4)'}">${esc(label)}</span></td>
      </tr>`;
    }).join('');
    const opClasses = d.operation_class_counts || {};
    const opRows = Object.entries(opClasses).map(([cls, count]) =>
      `<tr><td style="font-size:12px;color:#79c0ff">${esc(cls)}</td><td style="font-size:12px">${count} tool(s)</td></tr>`
    ).join('');
    pane.innerHTML = `
      <h2 style="color:#79c0ff">Alpha MCP Readiness — Governed Query Workflow</h2>
      <p class="tool-desc">Adapter readiness, governance policy, tool schema version, and operation class distribution.</p>
      <div class="result-box" style="margin-top:0">
        <div class="result-label">Readiness</div>
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
          <span style="font-size:22px;font-weight:700;color:${overallColor}">${esc(readiness.status || '–')}</span>
        </div>
        ${checkRows ? `<table style="width:100%;border-collapse:collapse"><thead><tr><th style="text-align:left;font-size:11px;color:#8b949e;padding-bottom:4px">Check</th><th style="text-align:left;font-size:11px;color:#8b949e;padding-bottom:4px">Status</th></tr></thead><tbody>${checkRows}</tbody></table>` : ''}
      </div>
      <div class="result-box" style="margin-top:10px">
        <div class="result-label">Tool Schema</div>
        <div style="display:flex;gap:20px;flex-wrap:wrap;margin-bottom:10px">
          <div><span style="color:#8b949e;font-size:11px">Schema Version</span><br><span style="font-size:14px;font-weight:600;color:#79c0ff">${esc(d.schema_version || '–')}</span></div>
          <div><span style="color:#8b949e;font-size:11px">Total Tools</span><br><span style="font-size:14px;font-weight:600;color:#c9d1d9">${d.tool_count ?? '–'}</span></div>
        </div>
        ${opRows ? `<table style="width:100%;border-collapse:collapse"><thead><tr><th style="text-align:left;font-size:11px;color:#8b949e;padding-bottom:4px">Operation Class</th><th style="text-align:left;font-size:11px;color:#8b949e;padding-bottom:4px">Count</th></tr></thead><tbody>${opRows}</tbody></table>` : ''}
      </div>`;
  } catch(e) {
    pane.innerHTML = `<div class="result-box error"><div class="result-label">Error</div><pre>${esc(e.message)}</pre></div>`;
  }
}

// Boot
loadTools();
refreshStats();
setInterval(refreshStats, 10000);
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Run MCP HTTP playground demo.")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_DEMO_CONFIG_PATH),
        help="Demo config file path.",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run smoke check and exit.",
    )
    args = parser.parse_args()
    cfg = load_demo_config(args.config)
    mcp_cfg = cfg.get("mcp_demo", {})
    if not isinstance(mcp_cfg, dict):
        mcp_cfg = {}

    host = str(mcp_cfg.get("host", "127.0.0.1"))
    port = int(mcp_cfg.get("web_port", 53080))

    print(
        "[mcp_demo] configuration: "
        f"host={host}, port={port}, profile={mcp_cfg.get('compatibility_profile', 'local_dev')}"
    )
    if args.smoke:
        _run_smoke(args.config)
        return

    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}
    simulator_host = str(simulator_cfg.get("host", "127.0.0.1"))
    simulator_port = int(simulator_cfg.get("grpc_port", 50051))
    ensure_ports_available(
        (
            PortBinding("simulator gRPC", simulator_host, simulator_port),
            PortBinding("MCP web", host, port),
        ),
        context="MCP demo",
        config_path=args.config,
    )

    _bootstrap(args.config)
    print(f"[mcp_demo] MCP playground is running. Open {describe_binding(host, port)}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
