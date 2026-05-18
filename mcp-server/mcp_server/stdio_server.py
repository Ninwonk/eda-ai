from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from typing import Any

from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


JsonRpcTool = Callable[..., Awaitable[dict[str, Any]]]


TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "eda_list_connections": {"type": "object", "properties": {}, "additionalProperties": False},
    "eda_get_consumer_status": {
        "type": "object",
        "properties": {"equipment_name": {"type": "string"}},
        "additionalProperties": False,
    },
    "eda_query_collected_data": {
        "type": "object",
        "properties": {
            "equipment_name": {"type": "string"},
            "plan_id": {"type": "string"},
            "parameter_names": {"type": "array", "items": {"type": "string"}},
            "start_time": {"type": "string"},
            "end_time": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "eda_query_events": {
        "type": "object",
        "properties": {
            "equipment_name": {"type": "string"},
            "event_name": {"type": "string"},
            "start_time": {"type": "string"},
            "end_time": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "eda_query_exceptions": {
        "type": "object",
        "properties": {
            "equipment_name": {"type": "string"},
            "severity": {"type": "string"},
            "start_time": {"type": "string"},
            "end_time": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "eda_query_notifications": {
        "type": "object",
        "properties": {
            "equipment_name": {"type": "string"},
            "notification_type": {"type": "string"},
            "start_time": {"type": "string"},
            "end_time": {"type": "string"},
        },
        "additionalProperties": False,
    },
}


class MinimalMcpStdioServer:
    def __init__(self, adapter: EdaMcpAdapter) -> None:
        self._adapter = adapter
        self._tools: dict[str, JsonRpcTool] = adapter.tool_registry()

    async def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        method = request.get("method")
        request_id = request.get("id")
        try:
            if method == "notifications/initialized":
                return None
            if method == "initialize":
                return self._response(
                    request_id,
                    {
                        "protocolVersion": "2024-11-05",
                        "serverInfo": {"name": "eda-phase1-mcp-server", "version": "0.1.0"},
                        "capabilities": {"tools": {}},
                    },
                )
            if method == "tools/list":
                return self._response(
                    request_id,
                    {
                        "tools": [
                            {
                                "name": name,
                                "description": f"Phase 1 EDA read-only tool: {name}",
                                "inputSchema": schema,
                            }
                            for name, schema in TOOL_SCHEMAS.items()
                        ]
                    },
                )
            if method == "tools/call":
                params = request.get("params") or {}
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if name not in self._tools:
                    return self._error(request_id, -32602, f"unknown tool: {name}")
                result = await self._tools[name](**arguments)
                return self._response(
                    request_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                        "isError": False,
                    },
                )
            return self._error(request_id, -32601, f"method not found: {method}")
        except Exception as exc:
            return self._error(request_id, -32000, str(exc))

    @staticmethod
    def _response(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


async def run_stdio() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    await sdk.start_phase1_default_collection(sampling_interval_seconds=1.0)
    adapter = EdaMcpAdapter(sdk)
    server = MinimalMcpStdioServer(adapter)
    try:
        while line := await asyncio.to_thread(sys.stdin.readline):
            request = json.loads(line)
            response = await server.handle(request)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


def main() -> None:
    asyncio.run(run_stdio())


if __name__ == "__main__":
    main()
