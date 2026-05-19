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
from mcp_server.rate_limiter import RateLimiter


def _build_http_app(adapter: EdaMcpAdapter, config: McpServerConfig) -> FastAPI:
    app = FastAPI(title="EDA MCP HTTP Server", version="3.0.0")
    rate_limiter = RateLimiter(
        requests_per_minute=config.rate_limit.requests_per_minute,
        burst_size=config.rate_limit.burst_size,
    )

    @app.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "transport": "http"})

    @app.post("/mcp/call")
    async def mcp_call(request: Request) -> JSONResponse:
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)

        # Rate limit check
        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("unknown", "rate_limited", identity)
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
    async def mcp_audit(limit: int = 50) -> JSONResponse:
        events = adapter.get_audit_events()[-limit:]
        return JSONResponse(
            {
                "events": [
                    {
                        "event_id": e.event_id,
                        "tool_name": e.tool_name,
                        "outcome": e.outcome,
                        "client_id": e.client_id,
                        "user_id": e.user_id,
                        "created_at": e.created_at,
                    }
                    for e in events
                ]
            }
        )

    return app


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
