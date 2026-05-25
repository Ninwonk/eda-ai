from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Awaitable, Callable
from typing import Any

from eda_sdk.service import EdaService
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import DEFAULT_CONFIG, OPERATOR_CONFIG
from mcp_server.identity import anonymous_identity
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

try:
    from eda_sdk.governance.governed_service import GovernancePolicy, GovernedEdaService
    _GOVERNANCE_AVAILABLE = True
except ImportError:
    _GOVERNANCE_AVAILABLE = False


JsonRpcTool = Callable[..., Awaitable[dict[str, Any]]]

# ---------------------------------------------------------------------------
# Tool descriptions
# ---------------------------------------------------------------------------

TOOL_DESCRIPTIONS: dict[str, str] = {
    # Phase 1 read_queries
    "eda_list_connections": "List all equipment connections managed by the EDA SDK.",
    "eda_get_consumer_status": "Inspect the EDA Consumer receive health: record counts, last received timestamps.",
    "eda_query_collected_data": (
        "Retrieve historical DCR sensor values from SDK memory. "
        "Returns per-record detail and a summary (count, min, max, latest) per parameter. "
        "Check retention_limited in the response to detect queries outside the retention window."
    ),
    "eda_query_events": "Retrieve historical equipment events (state changes, process events) within a time range.",
    "eda_query_exceptions": "Retrieve historical equipment exceptions and alarms within a time range.",
    "eda_query_notifications": "Retrieve historical DCP or session notifications within a time range.",
    # Phase 2 connection
    "eda_connect": "Connect to equipment by establishing an E132 session with the given credentials.",
    "eda_disconnect": "Disconnect from equipment and close the current E132 session.",
    "eda_health_check": "Check whether the SDK is connected and the equipment is reachable.",
    "eda_get_equipment_info": "Return combined connection and health information for the equipment.",
    "eda_discover_interfaces": "Discover the E125/E132/E134 gRPC interface endpoints for the equipment.",
    # Phase 2 metadata
    "eda_get_equipment_structure": "Return the SEMI E125 equipment hierarchy (equipment/module/subsystem nodes).",
    "eda_get_node_descriptions": "Return descriptive text for specific equipment hierarchy nodes by node ID.",
    "eda_get_parameters": (
        "Return all parameter definitions (ID, type, unit, description) for the equipment. "
        "The locator field declares the intended filter scope but locator-based filtering is "
        "not yet applied server-side; all parameters are returned."
    ),
    "eda_get_state_machines": "Return all E125 state machine definitions (states, transitions) for the equipment.",
    "eda_get_events": (
        "Return all simple event definitions for the equipment. "
        "The locator field declares the intended filter scope but locator-based filtering is "
        "not yet applied server-side; all events are returned."
    ),
    "eda_get_exceptions": (
        "Return all exception (alarm) definitions with severity for the equipment. "
        "The locator field declares the intended filter scope but locator-based filtering is "
        "not yet applied server-side; all exceptions are returned."
    ),
    "eda_get_type_definitions": "Return SEMI scalar/complex type definitions used by this equipment.",
    "eda_get_units": "Return all unit definitions (ID, symbol, description) used by this equipment.",
    "eda_get_metadata_revision": "Return the latest E125 metadata revision and confidence status.",
    # Phase 2 dcp_read
    "eda_list_defined_plans": "List all defined Data Collection Plan IDs.",
    "eda_list_active_plans": "List currently active Data Collection Plan IDs.",
    "eda_get_plan_definition": "Return full definition for a given plan ID.",
    "eda_get_current_performance_status": "Return consumer status combined with list of active plans.",
    # Phase 2 dcp_write (operator profile)
    "eda_define_collection_plan": "Define a new Data Collection Plan. Requires operator profile.",
    "eda_activate_plan": "Activate an existing plan by ID. Requires operator profile.",
    "eda_deactivate_plan": "Deactivate an active plan by ID. Requires operator profile.",
    "eda_delete_plan": "Delete a plan by ID (deactivates first if active). Requires operator profile.",
    # Phase 4 notifications
    "eda_subscribe_notifications": (
        "Subscribe to lightweight EDA record-availability notifications. "
        "Returns a subscription_id. Notifications contain only hints (count, time window, resource URI) — "
        "never full record payloads. Use eda_get_notifications to poll pending hints."
    ),
    "eda_get_notifications": (
        "Retrieve pending lightweight notifications for a given client_id. "
        "Each notification tells you what kind of data is available and how to query it. "
        "Clients must query the actual data using eda_query_* tools."
    ),
    "eda_unsubscribe_notifications": "Cancel a notification subscription by subscription_id.",
}

# ---------------------------------------------------------------------------
# Tool input schemas
# ---------------------------------------------------------------------------

_EQ_PARAM = {"type": "string", "description": "Equipment identifier (e.g. 'HB-C2W-9000-A'). Optional."}
_START_PARAM = {"type": "string", "format": "date-time", "description": "ISO 8601 start timestamp."}
_END_PARAM = {"type": "string", "format": "date-time", "description": "ISO 8601 end timestamp."}
_LIMIT_PARAM = {"type": "integer", "description": "Maximum number of records to return."}
_TIME_BASIS_PARAM = {"type": "string", "enum": ["equipment_time", "received_at"], "description": "Time basis for ordering results."}

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    # read_queries
    "eda_list_connections": {"type": "object", "properties": {}, "additionalProperties": False},
    "eda_get_consumer_status": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_query_collected_data": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "plan_id": {"type": "string"},
            "parameter_names": {"type": "array", "items": {"type": "string"}},
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "time_basis": _TIME_BASIS_PARAM,
            "limit": _LIMIT_PARAM,
        },
        "additionalProperties": False,
    },
    "eda_query_events": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "event_name": {"type": "string"},
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "time_basis": _TIME_BASIS_PARAM,
            "limit": _LIMIT_PARAM,
        },
        "additionalProperties": False,
    },
    "eda_query_exceptions": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "severity": {"type": "string"},
            "state": {"type": "string", "enum": ["set", "cleared"], "description": "Filter by alarm state."},
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "time_basis": _TIME_BASIS_PARAM,
            "limit": _LIMIT_PARAM,
        },
        "additionalProperties": False,
    },
    "eda_query_notifications": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "notification_type": {"type": "string"},
            "plan_id": {"type": "string"},
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "time_basis": _TIME_BASIS_PARAM,
            "limit": _LIMIT_PARAM,
        },
        "additionalProperties": False,
    },
    # connection
    "eda_connect": {
        "type": "object",
        "properties": {
            "equipment_name": {"type": "string"},
            "principal_id": {"type": "string"},
            "password": {"type": "string"},
        },
        "required": ["equipment_name", "principal_id", "password"],
        "additionalProperties": False,
    },
    "eda_disconnect": {
        "type": "object",
        "properties": {"equipment_name": {"type": "string"}},
        "required": ["equipment_name"],
        "additionalProperties": False,
    },
    "eda_health_check": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_equipment_info": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_discover_interfaces": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    # metadata
    "eda_get_equipment_structure": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_node_descriptions": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "node_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of node IDs to describe. Empty returns all nodes.",
            },
        },
        "additionalProperties": False,
    },
    "eda_get_parameters": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "locator": {
                "type": "string",
                "description": "Intended E125 locator path (not yet applied server-side).",
            },
        },
        "additionalProperties": False,
    },
    "eda_get_state_machines": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_events": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "locator": {
                "type": "string",
                "description": "Intended E125 locator path (not yet applied server-side).",
            },
        },
        "additionalProperties": False,
    },
    "eda_get_exceptions": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "locator": {
                "type": "string",
                "description": "Intended E125 locator path (not yet applied server-side).",
            },
        },
        "additionalProperties": False,
    },
    "eda_get_type_definitions": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_units": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_metadata_revision": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    # dcp_read
    "eda_list_defined_plans": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_list_active_plans": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    "eda_get_plan_definition": {
        "type": "object",
        "properties": {
            "plan_id": {"type": "string"},
            "equipment_name": _EQ_PARAM,
        },
        "required": ["plan_id"],
        "additionalProperties": False,
    },
    "eda_get_current_performance_status": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM},
        "additionalProperties": False,
    },
    # dcp_write
    "eda_define_collection_plan": {
        "type": "object",
        "properties": {
            "plan_name": {"type": "string"},
            "parameters": {"type": "array", "items": {"type": "string"}, "description": "Parameter names to sample cyclically (SEMI E134 CachedDataRequest)."},
            "events": {"type": "array", "items": {"type": "string"}, "description": "Simple event names to subscribe to (SEMI E134 EventRequest). Per E134, events are delivered only when subscribed via an active DCP.", "default": []},
            "exceptions": {"type": "array", "items": {"type": "string"}, "description": "Exception/alarm names to subscribe to (SEMI E134 ExceptionRequest). Per E134, exceptions are delivered only when subscribed via an active DCP.", "default": []},
            "sampling_interval_seconds": {"type": "number"},
            "equipment_name": _EQ_PARAM,
            "approval_token": {"type": "string", "description": "Scoped approval token for pre-approved operations."},
        },
        "required": ["plan_name", "parameters", "sampling_interval_seconds"],
        "additionalProperties": False,
    },
    "eda_activate_plan": {
        "type": "object",
        "properties": {
            "plan_id": {"type": "string"},
            "equipment_name": _EQ_PARAM,
            "approval_token": {"type": "string", "description": "Scoped approval token for pre-approved operations."},
        },
        "required": ["plan_id"],
        "additionalProperties": False,
    },
    "eda_deactivate_plan": {
        "type": "object",
        "properties": {
            "plan_id": {"type": "string"},
            "equipment_name": _EQ_PARAM,
            "approval_token": {"type": "string", "description": "Scoped approval token for pre-approved operations."},
        },
        "required": ["plan_id"],
        "additionalProperties": False,
    },
    "eda_delete_plan": {
        "type": "object",
        "properties": {
            "plan_id": {"type": "string"},
            "equipment_name": _EQ_PARAM,
            "approval_token": {"type": "string", "description": "Scoped approval token for pre-approved operations."},
        },
        "required": ["plan_id"],
        "additionalProperties": False,
    },
    # Phase 4 notifications
    "eda_subscribe_notifications": {
        "type": "object",
        "properties": {
            "client_id": {"type": "string", "description": "Unique client identifier for notification delivery."},
            "equipment_name": _EQ_PARAM,
            "record_classes": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["data", "event", "exception", "notification", "consumer_status", "metadata", "plan_state"],
                },
                "description": "Record classes to receive notifications for. Empty = all classes.",
            },
        },
        "required": ["client_id"],
        "additionalProperties": False,
    },
    "eda_get_notifications": {
        "type": "object",
        "properties": {
            "client_id": {"type": "string", "description": "Client ID used when subscribing."},
            "max_count": {"type": "integer", "description": "Maximum number of notifications to return (default 10)."},
        },
        "required": ["client_id"],
        "additionalProperties": False,
    },
    "eda_unsubscribe_notifications": {
        "type": "object",
        "properties": {
            "subscription_id": {"type": "string", "description": "Subscription ID returned by eda_subscribe_notifications."},
        },
        "required": ["subscription_id"],
        "additionalProperties": False,
    },
}


class MinimalMcpStdioServer:
    def __init__(self, adapter: EdaMcpAdapter) -> None:
        self._adapter = adapter
        self._tools: dict[str, JsonRpcTool] = adapter.tool_registry()

    def _refresh_tools(self) -> None:
        self._tools = self._adapter.tool_registry()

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
                        "serverInfo": {"name": "eda-phase2-mcp-server", "version": "0.2.0"},
                        "capabilities": {"tools": {}, "resources": {}},
                    },
                )
            if method == "tools/list":
                active_tools = self._tools.keys()
                return self._response(
                    request_id,
                    {
                        "tools": [
                            {
                                "name": name,
                                "description": TOOL_DESCRIPTIONS.get(name, f"EDA tool: {name}"),
                                "inputSchema": TOOL_SCHEMAS.get(name, {"type": "object", "properties": {}}),
                            }
                            for name in active_tools
                            if name in TOOL_SCHEMAS
                        ]
                    },
                )
            if method == "resources/list":
                templates = self._adapter.resource_templates()
                return self._response(request_id, {"resources": templates})
            if method == "resources/read":
                params = request.get("params") or {}
                uri = params.get("uri", "")
                if not uri:
                    return self._error(request_id, -32602, "missing required param: uri")
                result = await self._adapter.read_resource(uri)
                return self._response(
                    request_id,
                    {"contents": [result]},
                )
            if method == "tools/call":
                params = request.get("params") or {}
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if name not in self._tools:
                    return self._error(request_id, -32602, f"unknown tool: {name}")
                identity = anonymous_identity(name)
                result = await self._adapter.call_tool_with_audit(name, identity=identity, **arguments)
                return self._response(
                    request_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                        "isError": False,
                    },
                )
            return self._error(request_id, -32601, f"method not found: {method}")
        except McpAdapterError as exc:
            if exc.kind in ("invalid_request", "bound_exceeded"):
                code = -32602
            elif exc.kind in ("policy_denied", "approval_required"):
                code = -32603
            elif exc.kind == "rate_limited":
                code = -32604
            else:
                code = -32000
            return self._error(request_id, code, str(exc))
        except Exception as exc:
            return self._error(request_id, -32000, f"internal error: {type(exc).__name__}")

    @staticmethod
    def _response(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


async def run_stdio() -> None:
    operator_profile = os.environ.get("EDA_MCP_OPERATOR_PROFILE", "").lower() in ("1", "true", "yes")
    base_config = OPERATOR_CONFIG if operator_profile else DEFAULT_CONFIG
    # Phase 4: enable notifications tool group
    from dataclasses import replace as _dc_replace
    config = _dc_replace(
        base_config,
        enabled_tool_groups=list(base_config.enabled_tool_groups) + ["notifications"],
    )

    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    await sdk.start_phase1_default_collection(sampling_interval_seconds=1.0)

    if _GOVERNANCE_AVAILABLE:
        policy = GovernancePolicy(
            max_time_range_hours=config.query_defaults.max_time_range_hours,
            max_query_limit=config.query_defaults.max_limit,
            default_query_limit=config.query_defaults.default_limit,
            max_parameters_per_query=config.query_defaults.max_parameters_per_call,
            require_approval_for_dcp_write=config.require_approval_for_dcp_write,
        )
        governed_sdk = GovernedEdaService(sdk, policy=policy)
        adapter = EdaMcpAdapter(governed_sdk, config=config)
    else:
        adapter = EdaMcpAdapter(sdk, config=config)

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
