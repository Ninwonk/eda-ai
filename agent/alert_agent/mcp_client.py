"""Minimal JSON-RPC client for the shared EDA MCP service.

The agent talks to the service the same way every other MCP client does:
``POST /mcp`` with ``tools/call``. Only the handful of tools the poll loop
needs are wrapped here; the decision model gets its own MCP toolset through
Pydantic AI and never goes through this class.
"""

from __future__ import annotations

import itertools
import json
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class McpToolError(RuntimeError):
    def __init__(self, tool: str, code: int | None, message: str) -> None:
        super().__init__(f"{tool}: {message} (code={code})")
        self.tool = tool
        self.code = code
        self.message = message


class McpClient:
    def __init__(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = url
        self._headers = {"content-type": "application/json", **(headers or {})}
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._owns_client = client is None
        self._ids = itertools.count(1)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def call_tool(self, name: str, **arguments: Any) -> dict[str, Any]:
        payload = {
            "jsonrpc": "2.0",
            "id": next(self._ids),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        response = await self._client.post(self._url, json=payload, headers=self._headers)
        if response.status_code == 429:
            raise McpToolError(name, 429, "rate limited by the MCP service")
        if response.status_code in (401, 403):
            raise McpToolError(
                name,
                response.status_code,
                "the MCP service requires a bearer token; set EDA_MCP_BEARER_TOKEN to the same value "
                "the service was started with",
            )
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            err = body["error"] or {}
            raise McpToolError(name, err.get("code"), str(err.get("message", "unknown error")))
        content = (body.get("result") or {}).get("content") or []
        for block in content:
            if block.get("type") == "text":
                return json.loads(block["text"])
        return {}

    # -- the tools the runner needs -------------------------------------------

    async def health(self) -> bool:
        """Reachability check. /health is unauthenticated, so this says nothing about the token."""
        base = self._url.rsplit("/mcp", 1)[0]
        try:
            response = await self._client.get(f"{base}/health", headers=self._headers)
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def probe_auth(self) -> None:
        """Make one cheap authenticated call so a wrong token fails at startup, not mid-loop."""
        await self.call_tool("eda_list_alert_policies", enabled_only=True)

    async def poll_triggers(self, after_sequence: int, limit: int, equipment_name: str | None) -> dict[str, Any]:
        args: dict[str, Any] = {"after_sequence": after_sequence, "limit": limit}
        if equipment_name:
            args["equipment_name"] = equipment_name
        return await self.call_tool("eda_poll_alert_triggers", **args)

    async def ack_triggers(self, trigger_ids: list[str]) -> int:
        if not trigger_ids:
            return 0
        result = await self.call_tool("eda_ack_alert_triggers", trigger_ids=trigger_ids)
        return int(result.get("acked", 0))

    async def get_policy(self, policy_id: str) -> dict[str, Any] | None:
        try:
            result = await self.call_tool("eda_get_alert_policy", policy_id=policy_id)
        except McpToolError as exc:
            if "not found" in exc.message:
                return None
            raise
        return result.get("policy")

    async def record_decision(self, decision: dict[str, Any]) -> str:
        result = await self.call_tool("eda_record_alert_decision", decision=decision)
        return str(result.get("decision_id", ""))

    async def latest_sequence(self) -> int:
        """Sequence of the newest trigger, so a fresh agent can skip the backlog."""
        result = await self.poll_triggers(after_sequence=0, limit=1, equipment_name=None)
        latest = 0
        while True:
            triggers = result.get("triggers") or []
            if triggers:
                latest = int(triggers[-1]["sequence"])
            if not result.get("has_more"):
                return latest
            result = await self.poll_triggers(after_sequence=latest, limit=500, equipment_name=None)
