"""SimulatorWebServer - FastAPI-based diagnostic web application for Phase1Simulator.

Runs on a background thread so it does not interfere with the simulator's asyncio loop.
All endpoints are read-only.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.requests import Request
from fastapi.responses import FileResponse, JSONResponse

from simulator.services.eda_simulator import Phase1Simulator
from simulator.web.snapshot import RuntimeSnapshotService

_FRONTEND_DIR = Path(__file__).parent / "frontend"
_INDEX_HTML = _FRONTEND_DIR / "index.html"

logger = logging.getLogger(__name__)

# A browser tab that the OS suspended (laptop asleep, background tab throttled)
# stops answering uvicorn's keepalive pings, so the server closes the socket with
# code 1011 after ws_ping_interval + ws_ping_timeout. That is the transport doing
# its job, but websockets raises it inside an asyncio.shield()ed task, whose done
# callback hands it to the loop exception handler — which prints a full traceback.
# Over a night of sleep/wake cycles the console fills with alarming stack traces
# for what is simply a dead tab being reaped.
try:  # websockets ships with uvicorn's standard extra, but is not guaranteed.
    from websockets.exceptions import ConnectionClosed as _ConnectionClosed

    _DISCONNECT_ERRORS: tuple[type[BaseException], ...] = (_ConnectionClosed, ConnectionResetError)
except ImportError:  # pragma: no cover - only when uvicorn has no websockets impl
    _DISCONNECT_ERRORS = (ConnectionResetError,)


def _quiet_client_disconnects(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """Log client disconnects at debug level; hand everything else to asyncio.

    Deliberately narrow: only the exception types a vanished peer produces are
    demoted. Anything else still gets the default traceback, because a silenced
    server is worse than a noisy one.
    """
    exc = context.get("exception")
    if isinstance(exc, _DISCONNECT_ERRORS):
        logger.debug("websocket client went away: %s", exc)
        return
    loop.default_exception_handler(context)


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

    # The diagnostic frontend is edited during development and reloaded from
    # disk on every request; without an explicit directive browsers apply
    # heuristic caching and keep serving a stale page (surviving reboots),
    # which looks exactly like "the change was lost".
    _NO_CACHE = {"Cache-Control": "no-cache, must-revalidate"}

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(str(_INDEX_HTML), media_type="text/html", headers=_NO_CACHE)

    # ------------------------------------------------------------------ #
    # REST API
    # ------------------------------------------------------------------ #

    @app.get("/api/runtime/summary")
    async def runtime_summary() -> JSONResponse:
        data = await snapshot.get_summary()
        return _ok(data)

    @app.get("/api/phase5/status")
    async def phase5_status() -> JSONResponse:
        summary = await snapshot.get_summary()
        scenario = summary.get("scenario_status") or {}
        return _ok(
            {
                "readiness": "ready",
                "diagnostics_api": True,
                "compatibility_profile": scenario.get("profile", "simulator_extended"),
                "governance_boundary": "simulator diagnostics only",
                "query_bounds": {"default_limit": 100, "max_debug_limit": 100},
                "standard_api": False,
            }
        )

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

    @app.get("/api/runtime/readiness")
    async def runtime_readiness() -> JSONResponse:
        return _ok(await snapshot.get_readiness())

    @app.get("/api/runtime/metrics")
    async def runtime_metrics() -> JSONResponse:
        return _ok(await snapshot.get_metrics())

    @app.get("/api/runtime/conformance-evidence")
    async def runtime_conformance_evidence() -> JSONResponse:
        return _ok(await snapshot.get_conformance_evidence())

    @app.get("/api/runtime/compatibility-profile")
    async def runtime_compatibility_profile() -> JSONResponse:
        return _ok(snapshot.get_compatibility_profile())

    @app.get("/api/debug/security")
    async def debug_security() -> JSONResponse:
        return _ok(snapshot.get_security_diagnostics())

    # ------------------------------------------------------------------ #
    # Phase 4: Scenario control endpoints
    # ------------------------------------------------------------------ #

    @app.get("/api/scenario/status")
    async def scenario_status() -> JSONResponse:
        """Return the current scenario runtime status."""
        return _ok(snapshot.get_scenario_status())

    @app.get("/api/scenario/list")
    async def scenario_list() -> JSONResponse:
        """Return all loaded scenario definitions."""
        return _ok(snapshot.get_scenario_list())

    @app.post("/api/scenario/start")
    async def scenario_start(request: Request) -> JSONResponse:
        """Start a scenario. Body: {scenario_id: str, seed?: int, loop?: bool}

        ``loop`` is optional; omitting it keeps the simulator's configured
        default, so switching scenarios from the UI inherits ``scenario_loop``
        from the demo config rather than silently reverting to run-once.
        """
        rid = str(uuid.uuid4())
        try:
            body = await request.json()
            scenario_id = str(body.get("scenario_id", ""))
            seed = body.get("seed", None)
            if seed is not None:
                seed = int(seed)
            loop = body.get("loop", None)
            if loop is not None:
                loop = bool(loop)
            if not scenario_id:
                return JSONResponse(
                    {"request_id": rid, "status": "error", "error": "scenario_id is required"},
                    status_code=400,
                )
            status = snapshot._sim.start_scenario(scenario_id, seed=seed, loop=loop)
            return _ok(status, request_id=rid)
        except KeyError as exc:
            return JSONResponse(
                {"request_id": rid, "status": "error", "error": str(exc)},
                status_code=404,
            )
        except Exception as exc:
            return JSONResponse(
                {"request_id": rid, "status": "error", "error": str(exc)},
                status_code=500,
            )

    @app.post("/api/scenario/stop")
    async def scenario_stop(request: Request) -> JSONResponse:
        """Stop the active scenario. Body: {scenario_id?: str}"""
        rid = str(uuid.uuid4())
        try:
            body: dict[str, Any] = {}
            try:
                body = await request.json()
            except Exception:
                pass
            scenario_id = body.get("scenario_id", None)
            snapshot._sim.stop_scenario(scenario_id)
            return _ok({"stopped": True}, request_id=rid)
        except Exception as exc:
            return JSONResponse(
                {"request_id": rid, "status": "error", "error": str(exc)},
                status_code=500,
            )

    @app.get("/api/runtime/exceptions/current")
    async def runtime_exceptions_current() -> JSONResponse:
        """Return the currently set exceptions from the active scenario engine."""
        return _ok(snapshot.get_current_exceptions())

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
                # get_summary() already includes scenario_status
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
        except _DISCONNECT_ERRORS:
            # Peer vanished between two snapshots; nothing to report.
            pass
        except Exception:
            # Anything else is a real fault in snapshot building or serialisation.
            # Swallowing it silently would freeze the UI with an empty log, so the
            # handler still exits, but it says why.
            logger.warning("runtime snapshot stream stopped", exc_info=True)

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
            loop.set_exception_handler(_quiet_client_disconnects)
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
