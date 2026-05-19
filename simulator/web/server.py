"""SimulatorWebServer - FastAPI-based diagnostic web application for Phase1Simulator.

Runs on a background thread so it does not interfere with the simulator's asyncio loop.
All endpoints are read-only.
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from simulator.services.phase1 import Phase1Simulator
from simulator.web.snapshot import RuntimeSnapshotService

_FRONTEND_DIR = Path(__file__).parent / "frontend"
_INDEX_HTML = _FRONTEND_DIR / "index.html"


def _ok(data: Any, request_id: str | None = None) -> JSONResponse:
    return JSONResponse(
        {
            "request_id": request_id or str(uuid.uuid4()),
            "status": "ok",
            "data": data,
        }
    )


def _build_app(snapshot: RuntimeSnapshotService) -> FastAPI:
    app = FastAPI(title="EDA Simulator Diagnostics", version="1.0.0")

    # ------------------------------------------------------------------ #
    # Static frontend
    # ------------------------------------------------------------------ #

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(str(_INDEX_HTML), media_type="text/html")

    # ------------------------------------------------------------------ #
    # REST API
    # ------------------------------------------------------------------ #

    @app.get("/api/runtime/summary")
    async def runtime_summary() -> JSONResponse:
        data = await snapshot.get_summary()
        return _ok(data)

    @app.get("/api/model/tree")
    async def model_tree() -> JSONResponse:
        return _ok(snapshot.get_model_tree())

    @app.get("/api/parameters/current")
    async def parameters_current() -> JSONResponse:
        return _ok(snapshot.get_current_parameters())

    @app.get("/api/run/events")
    async def run_events(limit: int = 100) -> JSONResponse:
        data = await snapshot.get_events(limit=limit)
        return _ok(data)

    @app.get("/api/run/exceptions")
    async def run_exceptions(limit: int = 100) -> JSONResponse:
        data = await snapshot.get_exceptions(limit=limit)
        return _ok(data)

    @app.get("/api/run/dcrs")
    async def run_dcrs(limit: int = 50) -> JSONResponse:
        data = await snapshot.get_dcrs(limit=limit)
        return _ok(data)

    @app.get("/api/debug/sessions")
    async def debug_sessions() -> JSONResponse:
        return _ok(snapshot.get_sessions())

    @app.get("/api/debug/dcps")
    async def debug_dcps() -> JSONResponse:
        return _ok(snapshot.get_dcps())

    @app.get("/api/model/extended")
    async def model_extended() -> JSONResponse:
        return _ok(snapshot.get_model_extended())

    @app.get("/api/debug/audit")
    async def debug_audit(limit: int = 100, category: str | None = None) -> JSONResponse:
        data = await snapshot.get_audit_records(limit=limit, category=category or None)
        return _ok(data)

    @app.get("/api/debug/delivery")
    async def debug_delivery() -> JSONResponse:
        return _ok(snapshot.get_delivery_metrics())

    # ------------------------------------------------------------------ #
    # WebSocket – real-time snapshot push every 2 seconds
    # ------------------------------------------------------------------ #

    @app.websocket("/ws/runtime")
    async def ws_runtime(websocket: WebSocket) -> None:
        await websocket.accept()
        seq = 0
        try:
            while True:
                seq += 1
                payload = await snapshot.get_summary()
                msg = {
                    "type": "snapshot",
                    "sequence": seq,
                    "sent_at": datetime.now(UTC).isoformat(),
                    "payload": payload,
                }
                await websocket.send_json(msg)
                await asyncio.sleep(2)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass

    return app


class SimulatorWebServer:
    """Diagnostic HTTP server for Phase1Simulator.

    Starts uvicorn in a daemon background thread; does not block the caller.
    The simulator continues running normally on its own asyncio loop.
    """

    def __init__(
        self,
        simulator: Phase1Simulator,
        host: str = "127.0.0.1",
        port: int = 51080,
    ) -> None:
        self._simulator = simulator
        self._host = host
        self._port = port
        self._run_id = str(uuid.uuid4())
        self._started_at = datetime.now(UTC)
        self._snapshot = RuntimeSnapshotService(simulator, self._run_id, self._started_at)
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None

    # ------------------------------------------------------------------ #
    # Public interface
    # ------------------------------------------------------------------ #

    def start(self) -> None:
        """Start the web server in a background daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            return  # already running

        app = _build_app(self._snapshot)
        config = uvicorn.Config(
            app,
            host=self._host,
            port=self._port,
            log_level="warning",
            loop="asyncio",
            access_log=False,
        )
        self._server = uvicorn.Server(config)

        def _run() -> None:
            # Each background thread needs its own event loop
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._server.serve())  # type: ignore[union-attr]
            loop.close()

        self._thread = threading.Thread(target=_run, daemon=True, name="simulator-web")
        self._thread.start()

    def stop(self) -> None:
        """Signal the uvicorn server to shut down."""
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"
