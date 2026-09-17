from __future__ import annotations

import asyncio
import threading
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import McpServerConfig
from mcp_server.identity import extract_identity_from_headers
from mcp_server.jsonrpc import McpJsonRpcHandler
from mcp_server.notification_manager import NotificationPayload
from mcp_server.rate_limiter import RateLimiter

# Header carrying the MCP session id (Streamable HTTP transport).
MCP_SESSION_HEADER = "mcp-session-id"


def _build_http_app(adapter: EdaMcpAdapter, config: McpServerConfig) -> FastAPI:
    config.validate_startup()
    app = FastAPI(title="EDA MCP HTTP Server", version="5.0.0")
    rate_limiter = RateLimiter(
        requests_per_minute=config.rate_limit.requests_per_minute,
        burst_size=config.rate_limit.burst_size,
    )

    # ------------------------------------------------------------------
    # OAuth discovery decoys
    #
    # A client that gets a 401 with no Authorization header configured assumes
    # OAuth and probes these paths. FastAPI's default 404 body is
    # {"detail":"Not Found"}, which the client echoes verbatim — so the
    # operator reads "Dynamic Client Registration rejected (HTTP 404):
    # {detail: Not Found}" and learns nothing about the static token they were
    # supposed to configure. These handlers keep the 404 (there really is no
    # authorization server) but replace the body with the instruction that
    # actually resolves it.
    # ------------------------------------------------------------------
    _NO_OAUTH = {
        "error": "no_authorization_server",
        "detail": (
            "This MCP server authenticates with a static bearer token, not OAuth. "
            "Configure the token as an Authorization header on the client: "
            '"headers": {"Authorization": "Bearer <token>"} in .mcp.json, or '
            '--header "Authorization: Bearer <token>" with `claude mcp add`. '
            "Ask whoever runs this service for the token."
        ),
    }

    @app.api_route("/.well-known/oauth-authorization-server", methods=["GET", "POST"])
    @app.api_route("/.well-known/oauth-protected-resource", methods=["GET", "POST"])
    @app.api_route("/register", methods=["GET", "POST"])
    async def _oauth_discovery_unavailable() -> JSONResponse:
        return JSONResponse(_NO_OAUTH, status_code=404)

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

    # ------------------------------------------------------------------
    # MCP Streamable HTTP transport
    #
    # This is the endpoint MCP clients (Claude Code, Claude Desktop, Codex)
    # attach to: JSON-RPC 2.0 over POST, sharing one adapter — and therefore
    # one E132 session and one DCP — across every connected client. The
    # ``/mcp/call`` REST endpoint below is the project's own diagnostic API and
    # is unrelated to the MCP wire protocol.
    # ------------------------------------------------------------------

    jsonrpc = McpJsonRpcHandler(adapter)
    mcp_sessions: set[str] = set()

    @app.post("/mcp")
    async def mcp_streamable_http(request: Request) -> Response:
        headers = dict(request.headers)
        identity = extract_identity_from_headers(
            headers, trusted_proxy=config.transport.trusted_proxy
        )
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("mcp", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return _unauthorized_response(auth_error, headers)
        if not rate_limiter.check(identity.client_id):
            adapter._record_audit("mcp", "rate_limited", identity)
            adapter._increment_metric("governance_decisions", "rate_limited")
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 1}, status_code=429
            )

        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                _jsonrpc_error(None, -32700, "parse error"), status_code=400
            )

        # A batch is a JSON array; a single request is an object.
        batch = body if isinstance(body, list) else [body]
        if not batch:
            return JSONResponse(
                _jsonrpc_error(None, -32600, "invalid request"), status_code=400
            )

        responses: list[dict[str, Any]] = []
        new_session_id: str | None = None
        for item in batch:
            if not isinstance(item, dict):
                responses.append(_jsonrpc_error(None, -32600, "invalid request"))
                continue
            if item.get("method") == "initialize":
                new_session_id = uuid.uuid4().hex
                mcp_sessions.add(new_session_id)
            response = await jsonrpc.handle(item, identity=identity)
            if response is not None:
                responses.append(response)

        # Notifications only: the spec wants 202 with no body.
        if not responses:
            return Response(status_code=202)

        payload: Any = responses if isinstance(body, list) else responses[0]
        response_headers = {}
        if new_session_id is not None:
            response_headers[MCP_SESSION_HEADER] = new_session_id
        return JSONResponse(payload, headers=response_headers)

    @app.get("/mcp")
    async def mcp_streamable_http_get() -> Response:
        # Server-initiated SSE is optional; this server never pushes on its own
        # (notifications are polled through /mcp/notifications).
        return Response(status_code=405, headers={"Allow": "POST, DELETE"})

    @app.delete("/mcp")
    async def mcp_streamable_http_delete(request: Request) -> Response:
        session_id = request.headers.get(MCP_SESSION_HEADER)
        if session_id:
            mcp_sessions.discard(session_id)
        return Response(status_code=204)

    @app.post("/mcp/call")
    async def mcp_call(request: Request) -> JSONResponse:
        headers = dict(request.headers)
        identity = extract_identity_from_headers(headers, trusted_proxy=config.transport.trusted_proxy)
        auth_error = _check_auth(headers, config)
        if auth_error is not None:
            adapter._record_audit("unknown", "denied", identity, {"error": auth_error})
            adapter._increment_metric("governance_decisions", "denied")
            return _unauthorized_response(auth_error, headers)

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
            return _unauthorized_response(auth_error, headers)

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
            return _unauthorized_response(auth_error, headers)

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
            return _unauthorized_response(auth_error, headers)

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


def _jsonrpc_error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


_AUTH_REALM = "eda-mcp"


def _unauthorized_response(message: str, headers: dict[str, str]) -> JSONResponse:
    """A 401 that names the authentication scheme it expects.

    Without a ``WWW-Authenticate`` header an MCP client cannot tell a
    static-token 401 from an OAuth-protected one. It assumes OAuth, probes
    ``/.well-known/oauth-*``, collects 404s, and reports "Dynamic Client
    Registration rejected" — which buries the actual problem, usually a
    mistyped or absent token. Naming Bearer keeps the diagnosis on the token.

    No ``resource_metadata`` is advertised on purpose: this deployment
    validates a shared static token and runs no authorization server, so
    pointing the client at OAuth discovery is the very dead end being avoided.
    """
    challenge = f'Bearer realm="{_AUTH_REALM}"'
    # RFC 6750 puts an error code on a *rejected* credential, not on a request
    # that carried none at all.
    if headers.get("authorization"):
        challenge += f', error="invalid_token", error_description="{message}"'
    return JSONResponse(
        {"error": "unauthorized", "message": message},
        status_code=401,
        headers={"WWW-Authenticate": challenge},
    )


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
        return _unauthorized_response(auth_error, headers)

    if not rate_limiter.check(identity.client_id):
        adapter._record_audit(endpoint_name, "rate_limited", identity)
        adapter._increment_metric("governance_decisions", "rate_limited")
        return JSONResponse({"error": "rate_limited", "retry_after_seconds": 1}, status_code=429)
    return None


def build_http_app(adapter: EdaMcpAdapter, config: McpServerConfig) -> FastAPI:
    """Public builder, for hosts that run uvicorn themselves.

    ``McpHttpServer`` below serves the app on its own background thread, which
    suits a demo embedded in another process. A standalone service should serve
    the app on the same event loop the SDK was connected on.
    """
    return _build_http_app(adapter, config)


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
