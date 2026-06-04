from __future__ import annotations

import asyncio
import threading
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import McpServerConfig
from mcp_server.identity import extract_identity_from_headers
from mcp_server.notification_manager import NotificationPayload
from mcp_server.rate_limiter import RateLimiter


def _build_http_app(adapter: EdaMcpAdapter, config: McpServerConfig) -> FastAPI:
    config.validate_startup()
    app = FastAPI(title="EDA MCP HTTP Server", version="5.0.0")
    rate_limiter = RateLimiter(
        requests_per_minute=config.rate_limit.requests_per_minute,
        burst_size=config.rate_limit.burst_size,
    )

    @app.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "transport": "http",
                "deployment_profile": config.deployment_profile,
                "compatibility_profile": config.compatibility_profile,
            }
        )

    @app.get("/readiness")
    async def readiness(request: Request) -> JSONResponse:
        access_error = _check_http_access(request, config, adapter, rate_limiter, "readiness")
        if access_error is not None:
            return access_error
        data = await adapter.readiness()
        status_code = 200 if data["status"] == "ready" else 503
        return JSONResponse(data, status_code=status_code)

    @app.get("/metrics")
    async def metrics(request: Request) -> JSONResponse:
        access_error = _check_http_access(request, config, adapter, rate_limiter, "metrics")
        if access_error is not None:
            return access_error
        return JSONResponse(adapter.get_metrics())

    @app.get("/mcp/tools/schema")
    async def tool_schema(request: Request) -> JSONResponse:
        access_error = _check_http_access(request, config, adapter, rate_limiter, "mcp_tools_schema")
        if access_error is not None:
            return access_error
        return JSONResponse(adapter.tool_schema_snapshot())

    @app.post("/mcp/call")
    async def mcp_call(request: Request) -> JSONResponse:
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("unknown", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return JSONResponse({"error": "unauthorized", "message": auth_error}, status_code=401)

        # Rate limit check
        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("unknown", "rate_limited", identity)
            adapter._increment_metric("governance_decisions", "rate_limited")
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 1},
                status_code=429,
            )

        body = await request.json()
        tool_name = body.get("tool_name", "")
        arguments = body.get("arguments", {})
        identity.tool_name = tool_name

        try:
            result = await adapter.call_tool_with_audit(tool_name, identity=identity, **arguments)
            return JSONResponse({"status": "ok", "result": result, "correlation_id": identity.correlation_id})
        except McpAdapterError as e:
            return JSONResponse({"error": e.kind, "message": str(e)}, status_code=400)
        except Exception as e:
            return JSONResponse({"error": "internal_error", "message": type(e).__name__}, status_code=500)

    @app.get("/mcp/audit")
    async def mcp_audit(request: Request, limit: int = 50) -> JSONResponse:
        access_error = _check_http_access(request, config, adapter, rate_limiter, "mcp_audit")
        if access_error is not None:
            return access_error
        return JSONResponse({"events": adapter.get_audit_snapshot(limit)})

    # ------------------------------------------------------------------
    # Phase 4: Notification endpoints
    # ------------------------------------------------------------------

    @app.post("/mcp/subscribe")
    async def mcp_subscribe(request: Request) -> JSONResponse:
        """Create a notification subscription (governed read operation)."""
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("eda_subscribe_notifications", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return JSONResponse({"error": "unauthorized", "message": auth_error}, status_code=401)

        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("eda_subscribe_notifications", "rate_limited", identity)
            adapter._increment_metric("governance_decisions", "rate_limited")
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 1},
                status_code=429,
            )

        body = await request.json()
        client_id = body.get("client_id") or identity.client_id
        equipment_name: str | None = body.get("equipment_name")
        record_classes: list[str] = body.get("record_classes") or []

        try:
            result = await adapter.eda_subscribe_notifications(
                client_id=client_id,
                equipment_name=equipment_name,
                record_classes=record_classes,
            )
            return JSONResponse({"status": "ok", "result": result, "correlation_id": identity.correlation_id})
        except McpAdapterError as e:
            return JSONResponse({"error": e.kind, "message": str(e)}, status_code=400)
        except Exception as e:
            return JSONResponse({"error": "internal_error", "message": type(e).__name__}, status_code=500)

    @app.get("/mcp/notifications/{client_id}")
    async def mcp_get_notifications(client_id: str, request: Request, max_count: int = 10) -> JSONResponse:
        """Get pending notifications for a client."""
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("eda_get_notifications", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return JSONResponse({"error": "unauthorized", "message": auth_error}, status_code=401)

        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("eda_get_notifications", "rate_limited", identity)
            adapter._increment_metric("governance_decisions", "rate_limited")
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 1},
                status_code=429,
            )

        try:
            result = await adapter.eda_get_notifications(client_id=client_id, max_count=max_count)
            return JSONResponse({"status": "ok", "result": result, "correlation_id": identity.correlation_id})
        except McpAdapterError as e:
            return JSONResponse({"error": e.kind, "message": str(e)}, status_code=400)
        except Exception as e:
            return JSONResponse({"error": "internal_error", "message": type(e).__name__}, status_code=500)

    @app.delete("/mcp/subscribe/{subscription_id}")
    async def mcp_unsubscribe(subscription_id: str, request: Request) -> JSONResponse:
        """Cancel a notification subscription."""
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("eda_unsubscribe_notifications", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return JSONResponse({"error": "unauthorized", "message": auth_error}, status_code=401)

        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("eda_unsubscribe_notifications", "rate_limited", identity)
            adapter._increment_metric("governance_decisions", "rate_limited")
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 1},
                status_code=429,
            )

        try:
            result = await adapter.eda_unsubscribe_notifications(subscription_id=subscription_id)
            return JSONResponse({"status": "ok", "result": result, "correlation_id": identity.correlation_id})
        except McpAdapterError as e:
            return JSONResponse({"error": e.kind, "message": str(e)}, status_code=400)
        except Exception as e:
            return JSONResponse({"error": "internal_error", "message": type(e).__name__}, status_code=500)

    return app


def _check_auth(headers: dict[str, str], config: McpServerConfig) -> str | None:
    if not config.auth.required:
        return None
    if config.auth.mode == "static_bearer":
        expected = f"Bearer {config.auth.bearer_token}"
        if headers.get("authorization") != expected:
            return "missing or invalid bearer token"
        return None
    if config.auth.mode == "trusted_header":
        if not config.transport.trusted_proxy or not config.auth.trusted_proxy_configured:
            return "trusted header auth requires trusted proxy"
        if not headers.get("x-client-id"):
            return "missing trusted client identity"
        return None
    return "unsupported authentication mode"


def _check_http_access(
    request: Request,
    config: McpServerConfig,
    adapter: EdaMcpAdapter,
    rate_limiter: RateLimiter,
    endpoint_name: str,
) -> JSONResponse | None:
    if config.deployment_profile != "production" and not config.auth.required:
        return None

    headers = dict(request.headers)
    identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
    auth_error = _check_auth(headers, config)
    if auth_error is not None:
        adapter._record_audit(endpoint_name, "denied", identity, {"error": auth_error})
        adapter._increment_metric("governance_decisions", "denied")
        return JSONResponse({"error": "unauthorized", "message": auth_error}, status_code=401)

    if not rate_limiter.check(identity.client_id):
        adapter._record_audit(endpoint_name, "rate_limited", identity)
        adapter._increment_metric("governance_decisions", "rate_limited")
        return JSONResponse({"error": "rate_limited", "retry_after_seconds": 1}, status_code=429)
    return None


class McpHttpServer:
    def __init__(self, adapter: EdaMcpAdapter, config: McpServerConfig) -> None:
        self._adapter = adapter
        self._config = config
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None

    def start(self) -> None:
        app = _build_http_app(self._adapter, self._config)
        uv_config = uvicorn.Config(
            app,
            host=self._config.transport.http_host,
            port=self._config.transport.http_port,
            log_level="warning",
            loop="asyncio",
            access_log=False,
        )
        self._server = uvicorn.Server(uv_config)

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._server.serve())  # type: ignore[union-attr]
            loop.close()

        self._thread = threading.Thread(target=_run, daemon=True, name="mcp-http")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread:
            self._thread.join(timeout=5)

    @property
    def url(self) -> str:
        return f"http://{self._config.transport.http_host}:{self._config.transport.http_port}"
