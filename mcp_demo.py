"""
MCP Phase 1 Demo — interactive web playground.

Starts:
  - Phase1Simulator (in-process)
  - Phase1GrpcServer on port 50051
  - EdaService SDK connected to the simulator
  - FastAPI MCP Playground on http://127.0.0.1:53080

Usage:
    uv run python mcp_demo.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from pathlib import Path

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
from mcp_server.stdio_server import TOOL_DESCRIPTIONS, TOOL_SCHEMAS
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

# ---------------------------------------------------------------------------
# Global state (set up before uvicorn starts)
# ---------------------------------------------------------------------------

_adapter: EdaMcpAdapter | None = None
_loop: asyncio.AbstractEventLoop | None = None


def _get_adapter() -> EdaMcpAdapter:
    if _adapter is None:
        raise RuntimeError("MCP adapter not initialised")
    return _adapter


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
    registry = adapter.tool_registry()
    if req.name not in registry:
        raise HTTPException(status_code=404, detail=f"unknown tool: {req.name}")
    try:
        result = await registry[req.name](**req.arguments)
        return {"result": result, "isError": False}
    except McpAdapterError as exc:
        return {"result": None, "isError": True, "error": str(exc)}
    except Exception as exc:
        return {"result": None, "isError": True, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return _FRONTEND_HTML


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

def _bootstrap() -> tuple[Phase1Simulator, Phase1GrpcServer, EdaService]: # type: ignore
    """Start simulator + gRPC server + SDK. Run in a dedicated asyncio thread."""
    global _adapter, _loop

    _loop = asyncio.new_event_loop()

    async def _run() -> None:
        global _adapter
        simulator = Phase1Simulator()
        grpc_server = Phase1GrpcServer(simulator, port=50051)
        grpc_server.start()
        sdk = EdaService(
            e132_endpoint=grpc_server.endpoint,
            e134_endpoint=grpc_server.endpoint,
        )
        await sdk.start_phase1_default_collection(sampling_interval_seconds=1.0)
        _adapter = EdaMcpAdapter(sdk)
        print(f"[mcp_demo] Simulator gRPC running on {grpc_server.endpoint}")
        print("[mcp_demo] SDK connected and collecting data")
        print("[mcp_demo] MCP adapter ready — open http://127.0.0.1:53080")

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
# Frontend HTML
# ---------------------------------------------------------------------------

_FRONTEND_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EDA MCP Playground — Phase 1</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Segoe UI',system-ui,sans-serif;background:#0d1117;color:#c9d1d9;min-height:100vh}
  header{background:#161b22;border-bottom:1px solid #30363d;padding:16px 24px;display:flex;align-items:center;gap:12px}
  header h1{font-size:1.1rem;font-weight:600;color:#58a6ff}
  header .badge{font-size:.7rem;background:#1f6feb33;border:1px solid #1f6feb;color:#58a6ff;padding:2px 8px;border-radius:10px}
  .warn-banner{background:rgba(255,152,0,.1);border:1px solid rgba(255,152,0,.4);color:#ffcc02;padding:10px 24px;font-size:.82rem;line-height:1.5}
  .layout{display:flex;height:calc(100vh - 90px)}
  .sidebar{width:260px;border-right:1px solid #30363d;background:#161b22;overflow-y:auto;flex-shrink:0}
  .sidebar-title{padding:12px 16px;font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;color:#8b949e;border-bottom:1px solid #30363d}
  .tool-item{padding:10px 16px;cursor:pointer;border-bottom:1px solid #21262d;transition:background .15s}
  .tool-item:hover{background:#1f2937}
  .tool-item.active{background:#1f6feb22;border-left:3px solid #58a6ff}
  .tool-item .name{font-size:.85rem;color:#c9d1d9;font-weight:500}
  .tool-item .desc{font-size:.73rem;color:#8b949e;margin-top:3px;line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .main{flex:1;display:flex;flex-direction:column;overflow:hidden}
  .pane{flex:1;padding:20px;overflow-y:auto}
  .pane h2{font-size:1rem;color:#58a6ff;margin-bottom:4px}
  .pane .tool-desc{color:#8b949e;font-size:.83rem;margin-bottom:16px;line-height:1.5}
  .form-group{margin-bottom:12px}
  .form-group label{display:block;font-size:.78rem;color:#8b949e;margin-bottom:4px}
  .form-group input,.form-group textarea{width:100%;background:#0d1117;border:1px solid #30363d;border-radius:6px;color:#c9d1d9;padding:7px 10px;font-size:.85rem;font-family:inherit}
  .form-group input:focus,.form-group textarea:focus{outline:none;border-color:#58a6ff}
  .form-group textarea{height:80px;resize:vertical}
  .form-group .hint{font-size:.72rem;color:#6e7681;margin-top:3px}
  .btn{background:#238636;border:1px solid #2ea043;color:#fff;border-radius:6px;padding:8px 20px;font-size:.85rem;cursor:pointer;font-weight:600}
  .btn:hover{background:#2ea043}
  .btn:disabled{opacity:.5;cursor:not-allowed}
  .divider{border:none;border-top:1px solid #30363d;margin:16px 0}
  .result-box{background:#161b22;border:1px solid #30363d;border-radius:6px;padding:14px;margin-top:12px}
  .result-box .result-label{font-size:.72rem;text-transform:uppercase;letter-spacing:.07em;color:#8b949e;margin-bottom:8px}
  .result-box pre{font-size:.78rem;line-height:1.6;white-space:pre-wrap;word-break:break-word;font-family:'Cascadia Code','Fira Code',monospace;color:#c9d1d9}
  .result-box.error{border-color:#f85149;background:rgba(248,81,73,.06)}
  .result-box.error pre{color:#f85149}
  .result-box.success{border-color:#2ea04333}
  .empty{color:#8b949e;font-size:.88rem;padding:40px;text-align:center}
  .tag{display:inline-block;background:#1f6feb22;border:1px solid #1f6feb55;color:#79c0ff;border-radius:4px;font-size:.7rem;padding:1px 6px;margin-right:4px;font-family:monospace}
  @media(max-width:640px){.layout{flex-direction:column}.sidebar{width:100%;height:200px}}
</style>
</head>
<body>
<header>
  <h1>EDA MCP Playground</h1>
  <span class="badge">Phase 1</span>
</header>
<div class="warn-banner">
  ⚠ <strong>In-memory mode (Phase 1):</strong> All simulator state and SDK history are held in process memory. Restarting the server clears all data.
</div>
<div class="layout">
  <div class="sidebar">
    <div class="sidebar-title">Tools</div>
    <div id="tool-list"></div>
  </div>
  <div class="main">
    <div class="pane" id="pane">
      <div class="empty">← Select a tool from the list to call it.</div>
    </div>
  </div>
</div>
<script>
const $ = id => document.getElementById(id);
let tools = [];
let activeTool = null;

async function loadTools() {
  const res = await fetch('/api/tools/list');
  const data = await res.json();
  tools = data.tools;
  renderToolList();
  if (tools.length) selectTool(tools[0].name);
}

function renderToolList() {
  const list = $('tool-list');
  list.innerHTML = tools.map(t => `
    <div class="tool-item" id="ti-${t.name}" onclick="selectTool('${t.name}')">
      <div class="name">${t.name}</div>
      <div class="desc">${t.description.slice(0,60)}…</div>
    </div>`).join('');
}

function selectTool(name) {
  activeTool = tools.find(t => t.name === name);
  document.querySelectorAll('.tool-item').forEach(el => el.classList.remove('active'));
  const el = document.getElementById('ti-' + name);
  if (el) el.classList.add('active');
  renderPane();
}

function renderPane() {
  if (!activeTool) return;
  const t = activeTool;
  const props = t.inputSchema.properties || {};
  const fields = Object.entries(props).map(([key, schema]) => {
    const hint = schema.description ? `<div class="hint">${schema.description}</div>` : '';
    if (schema.type === 'array') {
      return `<div class="form-group">
        <label>${key} <span class="tag">array</span></label>
        <textarea id="arg-${key}" placeholder='e.g. ["BondForce","HeadTemperature"]'></textarea>
        ${hint}
      </div>`;
    }
    return `<div class="form-group">
      <label>${key} <span class="tag">${schema.type||'any'}</span></label>
      <input id="arg-${key}" type="text" placeholder="${schema.description||''}">
      ${hint}
    </div>`;
  });

  $('pane').innerHTML = `
    <h2>${t.name}</h2>
    <div class="tool-desc">${t.description}</div>
    ${fields.length ? fields.join('') : '<p style="color:#8b949e;font-size:.83rem;margin-bottom:12px">No parameters required.</p>'}
    <button class="btn" id="call-btn" onclick="callTool()">Call Tool</button>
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
    box.innerHTML = `<div class="result-label">${label}</div><pre>${escHtml(content)}</pre>`;
    const resultDiv = $('result');
    resultDiv.innerHTML = '';
    resultDiv.appendChild(box);
  } catch (e) {
    $('result').innerHTML = `<div class="result-box error"><pre>${escHtml(String(e))}</pre></div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = 'Call Tool';
  }
}

function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

loadTools();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    _bootstrap()
    uvicorn.run(app, host="127.0.0.1", port=53080, log_level="warning")


if __name__ == "__main__":
    main()
