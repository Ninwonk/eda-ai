"""SdkWebServer - FastAPI-based web server for EDA SDK Phase 1 operator console."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import uuid
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.governance.governed_service import (
    CallerIdentity,
    GovernedEdaService,
    GovernancePolicy,
    InMemoryApprovalProvider,
)
from eda_sdk.service import EdaService
from eda_sdk.store.sqlite_persistence import SqliteSdkPersistence

logger = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent / "frontend"
ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Global SDK registry - one EdaService per gRPC endpoint
# ---------------------------------------------------------------------------


class _SdkRegistry:
    """Holds a single EdaService instance (Phase 1: one endpoint at a time)."""

    def __init__(self) -> None:
        self._sdk: EdaService | None = None
        self._governed: GovernedEdaService | None = None
        self._endpoint: str | None = None
        self._compatibility_profile: str = "local_dev"
        self._lock = threading.Lock()

    def get_or_create(self, endpoint: str) -> EdaService:
        with self._lock:
            if self._sdk is None or self._endpoint != endpoint:
                if self._sdk is not None:
                    try:
                        self._sdk.close()
                    except Exception:
                        pass
                self._sdk = EdaService(
                    e132_endpoint=endpoint,
                    store=SqliteSdkPersistence(
                        db_path=str(_sdk_demo_db_path()),
                        max_rows_per_table=_sdk_demo_max_rows(),
                    ),
                )
                self._governed = GovernedEdaService(
                    self._sdk,
                    GovernancePolicy(require_approval_for_dcp_write=True),
                    approval_provider=InMemoryApprovalProvider(),
                    caller=CallerIdentity(caller_id="sdk-web-demo", caller_type="web_demo"),
                )
                self._endpoint = endpoint
        return self._sdk

    def set_compatibility_profile(self, profile: str) -> None:
        with self._lock:
            self._compatibility_profile = profile

    def phase5_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self._sdk is not None,
                "endpoint": self._endpoint,
                "compatibility_profile": self._compatibility_profile,
                "governance_boundary": "GovernedEdaService",
                "query_source": "SDK facade/history APIs",
                "writes_bypass_governance": False,
            }

    def get(self) -> EdaService | None:
        return self._sdk

    def get_governed(self) -> GovernedEdaService | None:
        return self._governed

    def close(self) -> None:
        with self._lock:
            if self._sdk is not None:
                try:
                    self._sdk.close()
                except Exception:
                    pass
                self._sdk = None
                self._governed = None
                self._endpoint = None


_sdk_registry = _SdkRegistry()


# The demo store is a scratch database, not an archive: cap it so it stays a
# few MB instead of accumulating every record of every past run.
_DEFAULT_DEMO_MAX_ROWS_PER_TABLE = 50_000


def _sdk_demo_max_rows() -> int | None:
    """Row cap per table for the demo store.

    ``EDA_AI_SDK_DEMO_MAX_ROWS=0`` disables pruning and keeps everything.
    """
    raw = os.environ.get("EDA_AI_SDK_DEMO_MAX_ROWS")
    if raw is None:
        return _DEFAULT_DEMO_MAX_ROWS_PER_TABLE
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Ignoring invalid EDA_AI_SDK_DEMO_MAX_ROWS=%r", raw)
        return _DEFAULT_DEMO_MAX_ROWS_PER_TABLE
    return value if value > 0 else None


def _sdk_demo_db_path() -> Path:
    configured = os.environ.get("EDA_AI_SDK_DEMO_DB")
    path = Path(configured) if configured else ROOT / ".eda-ai" / "sdk_demo.db"
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------------------
# Pydantic request models
# ---------------------------------------------------------------------------


class ConnectRequest(BaseModel):
    equipment_name: str = "HB-C2W-9000-A"
    grpc_host: str = "127.0.0.1"
    grpc_port: int = 50051
    principal_id: str = "phase1-sdk"
    password: str = "phase1-secret"
    consumer_host: str = "127.0.0.1"
    consumer_port: int = 50100
    compatibility_profile: str = "local_dev"
    request_id: str = ""


class DefineDcpRequest(BaseModel):
    plan_name: str
    parameters: list[str]
    sampling_interval_seconds: float = 1.0
    auto_activate: bool = False
    events: list[str] = []
    exceptions: list[str] = []
    request_id: str = ""


class ReconcileRequest(BaseModel):
    scope: str | None = None
    request_id: str = ""


# ---------------------------------------------------------------------------
# FastAPI app factory
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    from web.controllers import ConnectionController, DcpController, HistoryController, MetadataController
    from web.live_bridge import LiveUpdateBridge

    app = FastAPI(title="EDA SDK Web API", version="3.0.0")

    def _get_sdk() -> EdaService | None:
        return _sdk_registry.get()

    conn_ctrl = ConnectionController(_get_sdk)
    dcp_ctrl = DcpController(_get_sdk, _sdk_registry.get_governed)
    hist_ctrl = HistoryController(_get_sdk)
    meta_ctrl = MetadataController(_get_sdk)
    bridge = LiveUpdateBridge(_get_sdk, interval_seconds=2.0)

    # ------------------------------------------------------------------
    # Static frontend
    # ------------------------------------------------------------------

    # The diagnostic frontend is edited during development and reloaded from
    # disk on every request; without an explicit directive browsers apply
    # heuristic caching and keep serving a stale page (surviving reboots),
    # which looks exactly like "the change was lost".
    _NO_CACHE = {"Cache-Control": "no-cache, must-revalidate"}

    @app.get("/")
    @app.get("/index.html")
    async def serve_index() -> FileResponse:
        return FileResponse(
            str(FRONTEND_DIR / "index.html"), media_type="text/html", headers=_NO_CACHE
        )

    # ------------------------------------------------------------------
    # WebSocket
    # ------------------------------------------------------------------

    @app.websocket("/ws/sdk")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await bridge.handle_client(websocket)

    # ------------------------------------------------------------------
    # Connection endpoints
    # ------------------------------------------------------------------

    @app.get("/api/connections")
    async def list_connections(request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.list_connections(request_id or None)
        return JSONResponse(result)

    @app.get("/api/phase5/status")
    async def phase5_status(request_id: str = "") -> JSONResponse:
        from web.controllers import make_ok

        status = _sdk_registry.phase5_status()
        status["readiness"] = "ready" if status["connected"] else "not_connected"
        return JSONResponse(make_ok(status, request_id or None))

    @app.get("/api/governance/audit")
    async def governance_audit(limit: int = 50, request_id: str = "") -> JSONResponse:
        from web.controllers import make_ok

        governed = _sdk_registry.get_governed()
        if governed is None:
            return JSONResponse(make_ok([], request_id or None))
        events = governed.get_audit_events()
        last_events = events[-limit:] if len(events) > limit else events
        return JSONResponse(make_ok(
            [
                {
                    "timestamp": e.timestamp,
                    "operation": e.operation,
                    "operation_class": e.operation_class.value,
                    "decision": e.decision,
                    "equipment_name": e.equipment_name,
                    "correlation_id": e.correlation_id,
                    "caller": e.caller if isinstance(e.caller, dict) else vars(e.caller),
                    "approval_id": e.approval_id,
                    "duration_ms": e.duration_ms,
                    "details": e.details,
                }
                for e in reversed(last_events)
            ],
            request_id or None,
        ))

    @app.get("/api/governance/contract")
    async def governance_contract(request_id: str = "") -> JSONResponse:
        from eda_sdk import get_conformance_status, get_sdk_contract_info
        from web.controllers import make_ok

        return JSONResponse(make_ok(
            {
                "contract_info": get_sdk_contract_info(),
                "conformance_status": get_conformance_status(),
                "phase5_status": _sdk_registry.phase5_status(),
            },
            request_id or None,
        ))

    @app.get("/api/alpha/readiness")
    async def alpha_readiness(request_id: str = "") -> JSONResponse:
        """Composite Alpha Readiness panel endpoint.

        Returns a single snapshot covering:
          - active compatibility profile
          - session / connection status
          - total records collected
          - DCP active state (any plan active?)
          - latest smoke report path (if bootstrap_report.json exists)
        """
        import datetime as _dt
        from eda_sdk import get_conformance_status
        from web.controllers import make_ok

        sdk = _sdk_registry.get()
        p5 = _sdk_registry.phase5_status()
        eq = DEFAULT_EQUIPMENT_NAME

        session_status = "disconnected"
        records_count = 0
        dcp_active = False

        if sdk is not None:
            try:
                consumer_status = await sdk.get_consumer_status(eq)
                records_count = consumer_status.data_records
                session_status = "connected"
            except Exception:
                session_status = "degraded"

            try:
                active_plan_ids = await sdk.list_active_plans(eq)
                dcp_active = len(active_plan_ids) > 0
            except Exception:
                dcp_active = False

        # Check for latest smoke report
        smoke_report_path: str | None = None
        smoke_report_status: str | None = None
        report_candidates = [
            ROOT / "bootstrap_report.json",
            ROOT / "smoke_report.json",
        ]
        for candidate in report_candidates:
            if candidate.exists():
                smoke_report_path = str(candidate.relative_to(ROOT))
                try:
                    import json as _json
                    data = _json.loads(candidate.read_text(encoding="utf-8"))
                    smoke_report_status = (
                        data.get("status")
                        or data.get("overall_status")
                        or data.get("smoke_report", {}).get("status")
                    )
                except Exception:
                    pass
                break

        conformance = get_conformance_status()

        return JSONResponse(make_ok(
            {
                "checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                "active_profile": p5.get("compatibility_profile", "unknown"),
                "sdk_connected": p5.get("connected", False),
                "session_status": session_status,
                "records_count": records_count,
                "dcp_active": dcp_active,
                "equipment_name": eq,
                "conformance_status": conformance.get("status"),
                "conformance_scope": conformance.get("scope"),
                "smoke_report_path": smoke_report_path,
                "smoke_report_status": smoke_report_status,
                "governance_boundary": p5.get("governance_boundary"),
                "writes_bypass_governance": p5.get("writes_bypass_governance", True),
            },
            request_id or None,
        ))

    @app.post("/api/connections")
    async def connect(body: ConnectRequest) -> JSONResponse:
        result = await conn_ctrl.connect(
            equipment_name=body.equipment_name,
            grpc_host=body.grpc_host,
            grpc_port=body.grpc_port,
            principal_id=body.principal_id,
            password=body.password,
            consumer_host=body.consumer_host,
            consumer_port=body.consumer_port,
            compatibility_profile=body.compatibility_profile,
            request_id=body.request_id or str(uuid.uuid4()),
        )
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.delete("/api/connections/{equipment_name}")
    async def disconnect(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.disconnect(equipment_name, request_id or None)
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.get("/api/connections/{equipment_name}/health")
    async def health_check(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.health_check(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata")
    async def get_metadata(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_metadata(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/consumer/status")
    async def get_consumer_status(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_consumer_status(equipment_name, request_id or None)
        return JSONResponse(result)

    # ------------------------------------------------------------------
    # Metadata endpoints (Phase 2)
    # ------------------------------------------------------------------

    @app.get("/api/connections/{equipment_name}/metadata/structure")
    async def get_metadata_structure(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_structure(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/parameters")
    async def get_metadata_parameters(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_parameters(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/units")
    async def get_metadata_units(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_units(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/types")
    async def get_metadata_types(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_type_definitions(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/revision")
    async def get_metadata_revision(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_revision(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/events")
    async def get_metadata_events(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_events(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/metadata/exceptions")
    async def get_metadata_exceptions(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await meta_ctrl.get_exceptions(equipment_name, request_id or None)
        return JSONResponse(result)

    # ------------------------------------------------------------------
    # DCP endpoints
    # ------------------------------------------------------------------

    @app.get("/api/connections/{equipment_name}/dcps")
    async def list_dcps(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await dcp_ctrl.list_dcps(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.post("/api/connections/{equipment_name}/dcps")
    async def define_dcp(equipment_name: str, body: DefineDcpRequest) -> JSONResponse:
        result = await dcp_ctrl.define_dcp(
            equipment_name=equipment_name,
            plan_name=body.plan_name,
            parameters=body.parameters,
            sampling_interval_seconds=body.sampling_interval_seconds,
            auto_activate=body.auto_activate,
            events=body.events,
            exceptions=body.exceptions,
            request_id=body.request_id or str(uuid.uuid4()),
        )
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.get("/api/connections/{equipment_name}/dcps/{plan_id}")
    async def get_dcp(equipment_name: str, plan_id: str, request_id: str = "") -> JSONResponse:
        result = await dcp_ctrl.get_dcp(equipment_name, plan_id, request_id or None)
        return JSONResponse(result)

    @app.post("/api/connections/{equipment_name}/dcps/{plan_id}/activate")
    async def activate_dcp(equipment_name: str, plan_id: str, request_id: str = "") -> JSONResponse:
        result = await dcp_ctrl.activate_dcp(equipment_name, plan_id, request_id or None)
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.post("/api/connections/{equipment_name}/dcps/{plan_id}/deactivate")
    async def deactivate_dcp(equipment_name: str, plan_id: str, request_id: str = "") -> JSONResponse:
        result = await dcp_ctrl.deactivate_dcp(equipment_name, plan_id, request_id or None)
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.delete("/api/connections/{equipment_name}/dcps/{plan_id}")
    async def delete_dcp(equipment_name: str, plan_id: str, request_id: str = "") -> JSONResponse:
        result = await dcp_ctrl.delete_dcp(equipment_name, plan_id, request_id or None)
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    @app.post("/api/connections/{equipment_name}/dcps/approve")
    async def approve_dcp_write(equipment_name: str, request: Request) -> JSONResponse:
        body = await request.json()
        token = body.get("approval_token", "")
        approved = body.get("approved", True)
        original_args = body.get("args", {})
        result = await dcp_ctrl.approve_dcp_write(token, approved, original_args, str(uuid.uuid4()))
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    # ------------------------------------------------------------------
    # Phase 4: Runtime status endpoints
    # ------------------------------------------------------------------

    @app.get("/api/connections/{equipment_name}/runtime/status")
    async def get_runtime_status(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_runtime_status(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/runtime/projections")
    async def get_plan_projections(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_plan_projections(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/runtime/stream")
    async def get_stream_status(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_stream_status(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.get("/api/connections/{equipment_name}/runtime/clock-drift")
    async def get_clock_drift(equipment_name: str, request_id: str = "") -> JSONResponse:
        result = await conn_ctrl.get_clock_drift(equipment_name, request_id or None)
        return JSONResponse(result)

    @app.post("/api/connections/{equipment_name}/runtime/reconcile")
    async def reconcile(equipment_name: str, body: ReconcileRequest) -> JSONResponse:
        result = await conn_ctrl.reconcile(equipment_name, body.scope, body.request_id or str(uuid.uuid4()))
        status_code = 200 if result["status"] == "ok" else 400
        return JSONResponse(result, status_code=status_code)

    # ------------------------------------------------------------------
    # History endpoints
    # ------------------------------------------------------------------

    @app.get("/api/history/data")
    async def query_data(
        equipment_name: str | None = None,
        plan_id: str | None = None,
        parameter_names: str | None = None,
        limit: int = 100,
        request_id: str = "",
    ) -> JSONResponse:
        result = await hist_ctrl.query_data(equipment_name, plan_id, parameter_names, limit, request_id or None)
        return JSONResponse(result)

    @app.get("/api/history/events")
    async def query_events(
        equipment_name: str | None = None,
        event_name: str | None = None,
        limit: int = 100,
        request_id: str = "",
    ) -> JSONResponse:
        result = await hist_ctrl.query_events(equipment_name, event_name, limit, request_id or None)
        return JSONResponse(result)

    @app.get("/api/history/exceptions")
    async def query_exceptions(
        equipment_name: str | None = None,
        severity: str | None = None,
        limit: int = 100,
        request_id: str = "",
    ) -> JSONResponse:
        result = await hist_ctrl.query_exceptions(equipment_name, severity, limit, request_id or None)
        return JSONResponse(result)

    @app.get("/api/history/notifications")
    async def query_notifications(
        equipment_name: str | None = None,
        notification_type: str | None = None,
        limit: int = 100,
        request_id: str = "",
    ) -> JSONResponse:
        result = await hist_ctrl.query_notifications(equipment_name, notification_type, limit, request_id or None)
        return JSONResponse(result)

    return app


# ---------------------------------------------------------------------------
# SdkWebServer
# ---------------------------------------------------------------------------


class SdkWebServer:
    """Manages the FastAPI + uvicorn server in a background thread."""

    def __init__(self, host: str = "127.0.0.1", port: int = 52080) -> None:
        self._host = host
        self._port = port
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._app = create_app()

    @property
    def sdk(self) -> EdaService | None:
        return _sdk_registry.get()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        config = uvicorn.Config(
            app=self._app,
            host=self._host,
            port=self._port,
            log_level="warning",
            loop="asyncio",
        )
        self._server = uvicorn.Server(config)

        started = threading.Event()

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop

            async def _serve() -> None:
                started.set()
                await self._server.serve()  # type: ignore[union-attr]

            loop.run_until_complete(_serve())
            loop.close()

        self._thread = threading.Thread(target=_run, name="sdk-web-server", daemon=True)
        self._thread.start()
        started.wait(timeout=10.0)
        logger.info("SdkWebServer started at http://%s:%d", self._host, self._port)

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        _sdk_registry.close()
        logger.info("SdkWebServer stopped")

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"
