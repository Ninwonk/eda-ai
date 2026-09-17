"""Transport-neutral MCP JSON-RPC layer.

The tool catalogue and the JSON-RPC dispatcher are shared by every transport:
the stdio server (one process per client) and the Streamable HTTP service (one
process serving many clients). Nothing here knows how bytes arrive.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.identity import CallIdentity, anonymous_identity


JsonRpcTool = Callable[..., Awaitable[dict[str, Any]]]

# Plan activated at startup. Named distinctly so it is recognisable in the
# simulator diagnostics UI next to any plan the SDK demo created.
DEMO_PLAN_NAME = "McpDemoCollection"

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
    # Alert policies
    "eda_create_alert_policy": (
        "Create an alert policy: a rule that fires when a matching event, exception (alarm) or "
        "parameter threshold arrives, and says how the alert agent should notify people. "
        "Workflow: (1) confirm the event/exception/parameter name exists with eda_get_events / "
        "eda_get_exceptions / eda_get_parameters (names are case-sensitive); (2) call "
        "eda_test_alert_policy with the same trigger to preview how often it would have fired in the "
        "last hour, and suggest cooldown_seconds or sustain_seconds if that is too often; (3) put the "
        "user's own words in natural_language_source; (4) if the user did not say how to be notified, "
        "use action.channels=['log'] and tell them the policy is in record-only mode. Email requires "
        "action.channels to include 'email' and action.recipients to list the addresses the user gave. "
        "Relay every entry of the returned warnings list to the user."
    ),
    "eda_update_alert_policy": (
        "Partially update an alert policy. Pass only the fields to change; trigger/decision/action "
        "objects are merged field by field. Returns the new version and any validation warnings."
    ),
    "eda_delete_alert_policy": "Delete an alert policy by policy_id.",
    "eda_set_alert_policy_enabled": "Enable or disable an alert policy without deleting it.",
    "eda_get_alert_policy": "Return one alert policy by policy_id.",
    "eda_list_alert_policies": "List alert policies, optionally for one equipment and only enabled ones.",
    "eda_test_alert_policy": (
        "Dry-run a trigger against stored history (default: last hour) without saving anything. "
        "Returns how many times it would have fired and up to 20 sample triggers. Use it before "
        "eda_create_alert_policy so the user sees whether the rule is too noisy or never fires. "
        "History is a bounded window, so 0 hits can also mean the name has not occurred recently."
    ),
    "eda_poll_alert_triggers": (
        "Fetch policy triggers with sequence greater than after_sequence, oldest first. Used by the "
        "alert agent as a cursor; also useful to see which policies fired recently."
    ),
    "eda_ack_alert_triggers": "Mark triggers as processed by the alert agent.",
    "eda_record_alert_decision": (
        "Store the alert agent's decision for a trigger (notify or not, why, evidence, delivery status)."
    ),
    "eda_query_alert_decisions": (
        "Query what the alert agent decided: whether it notified, which model or rule decided, the "
        "reasoning, the evidence it looked at and the delivery status. Use this to answer 'why was I "
        "(not) notified about X'."
    ),
}

# ---------------------------------------------------------------------------
# Tool input schemas
# ---------------------------------------------------------------------------

_EQ_PARAM = {"type": "string", "description": "Equipment identifier (e.g. 'HB-C2W-9000-A'). Optional."}
_START_PARAM = {"type": "string", "format": "date-time", "description": "ISO 8601 start timestamp."}
_END_PARAM = {"type": "string", "format": "date-time", "description": "ISO 8601 end timestamp."}
_LIMIT_PARAM = {"type": "integer", "description": "Maximum number of records to return."}
_TIME_BASIS_PARAM = {"type": "string", "enum": ["equipment_time", "received_at"], "description": "Time basis for ordering results."}

_ALERT_TRIGGER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": (
        "What has to arrive for the policy to fire. kind='event': event_name (+ optional attribute_filters). "
        "kind='exception': exception_name and/or severity_min (info|warning|error|critical), state "
        "(set|cleared|any, default set). kind='data_threshold': parameter_name, operator, threshold "
        "(+ threshold_high for outside/inside), optional sustain_seconds for 'held for N seconds'."
    ),
    "properties": {
        "kind": {"type": "string", "enum": ["event", "exception", "data_threshold"]},
        "event_name": {"type": "string"},
        "attribute_filters": {"type": "object", "additionalProperties": {"type": "string"}},
        "exception_name": {"type": "string"},
        "severity_min": {"type": "string", "enum": ["info", "warning", "error", "critical"]},
        "state": {"type": "string", "enum": ["set", "cleared", "any"]},
        "parameter_name": {"type": "string"},
        "operator": {"type": "string", "enum": [">", ">=", "<", "<=", "==", "!=", "outside", "inside"]},
        "threshold": {"type": "number"},
        "threshold_high": {"type": "number"},
        "sustain_seconds": {"type": "number", "minimum": 0},
    },
    "required": ["kind"],
    "additionalProperties": False,
}

_ALERT_DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": (
        "How a trigger is decided. notify_always: notify on every (non-suppressed) trigger. "
        "llm_decide: the alert agent asks an LLM, which may query recent data before deciding; put the "
        "user's judgement rules in llm_instructions. log_only: record, never notify."
    ),
    "properties": {
        "mode": {"type": "string", "enum": ["notify_always", "llm_decide", "log_only"]},
        "llm_instructions": {"type": "string"},
        "context_window_minutes": {"type": "integer", "minimum": 1},
        "context_parameters": {"type": "array", "items": {"type": "string"}},
    },
    "additionalProperties": False,
}

_ALERT_ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "How and how often to notify. channels: log and/or email; email needs recipients.",
    "properties": {
        "channels": {"type": "array", "items": {"type": "string", "enum": ["log", "email"]}},
        "recipients": {"type": "array", "items": {"type": "string"}, "description": "Email addresses."},
        "severity": {"type": "string", "enum": ["info", "warning", "error", "critical"]},
        "message_template": {"type": "string"},
        "cooldown_seconds": {"type": "integer", "minimum": 0, "description": "Minimum seconds between two notifications of this policy (default 300)."},
        "max_notifications_per_hour": {"type": "integer", "minimum": 1},
    },
    "additionalProperties": False,
}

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
    # alert_policies
    "eda_create_alert_policy": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Short human-readable policy name."},
            "equipment_name": _EQ_PARAM,
            "trigger": _ALERT_TRIGGER_SCHEMA,
            "decision": _ALERT_DECISION_SCHEMA,
            "action": _ALERT_ACTION_SCHEMA,
            "description": {"type": "string"},
            "natural_language_source": {
                "type": "string",
                "description": "The user's original request, verbatim, so the policy can be audited and re-interpreted later.",
            },
        },
        "required": ["name", "trigger"],
        "additionalProperties": False,
    },
    "eda_update_alert_policy": {
        "type": "object",
        "properties": {
            "policy_id": {"type": "string"},
            "changes": {
                "type": "object",
                "description": "Fields to change. Top-level: name, description, enabled, natural_language_source, trigger, decision, action. Nested objects are merged field by field.",
            },
        },
        "required": ["policy_id", "changes"],
        "additionalProperties": False,
    },
    "eda_delete_alert_policy": {
        "type": "object",
        "properties": {"policy_id": {"type": "string"}},
        "required": ["policy_id"],
        "additionalProperties": False,
    },
    "eda_set_alert_policy_enabled": {
        "type": "object",
        "properties": {"policy_id": {"type": "string"}, "enabled": {"type": "boolean"}},
        "required": ["policy_id", "enabled"],
        "additionalProperties": False,
    },
    "eda_get_alert_policy": {
        "type": "object",
        "properties": {"policy_id": {"type": "string"}},
        "required": ["policy_id"],
        "additionalProperties": False,
    },
    "eda_list_alert_policies": {
        "type": "object",
        "properties": {"equipment_name": _EQ_PARAM, "enabled_only": {"type": "boolean"}},
        "additionalProperties": False,
    },
    "eda_test_alert_policy": {
        "type": "object",
        "properties": {
            "trigger": _ALERT_TRIGGER_SCHEMA,
            "equipment_name": _EQ_PARAM,
            "name": {"type": "string"},
            "decision": _ALERT_DECISION_SCHEMA,
            "action": _ALERT_ACTION_SCHEMA,
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "limit": {"type": "integer", "description": "Maximum number of history records to scan."},
        },
        "required": ["trigger"],
        "additionalProperties": False,
    },
    "eda_poll_alert_triggers": {
        "type": "object",
        "properties": {
            "after_sequence": {"type": "integer", "description": "Return triggers with sequence > this value. 0 = from the beginning."},
            "limit": {"type": "integer", "description": "Maximum triggers to return (1-500)."},
            "equipment_name": _EQ_PARAM,
        },
        "additionalProperties": False,
    },
    "eda_ack_alert_triggers": {
        "type": "object",
        "properties": {"trigger_ids": {"type": "array", "items": {"type": "string"}}},
        "required": ["trigger_ids"],
        "additionalProperties": False,
    },
    "eda_record_alert_decision": {
        "type": "object",
        "properties": {
            "decision": {
                "type": "object",
                "description": "AlertDecision object: trigger_id, policy_id, equipment_name, decided_by, notify, severity, summary, reasoning, suppression_reason, channels, recipients, evidence, confidence, delivery_status, dry_run.",
            }
        },
        "required": ["decision"],
        "additionalProperties": False,
    },
    "eda_query_alert_decisions": {
        "type": "object",
        "properties": {
            "equipment_name": _EQ_PARAM,
            "policy_id": {"type": "string"},
            "start_time": _START_PARAM,
            "end_time": _END_PARAM,
            "notify_only": {"type": "boolean", "description": "Only decisions that resulted in a notification."},
            "limit": _LIMIT_PARAM,
        },
        "additionalProperties": False,
    },
}


class McpJsonRpcHandler:
    def __init__(self, adapter: EdaMcpAdapter) -> None:
        self._adapter = adapter
        self._tools: dict[str, JsonRpcTool] = adapter.tool_registry()

    def _refresh_tools(self) -> None:
        self._tools = self._adapter.tool_registry()

    async def handle(
        self,
        request: dict[str, Any],
        identity: CallIdentity | None = None,
    ) -> dict[str, Any] | None:
        """Dispatch one JSON-RPC request.

        *identity* is the authenticated caller; HTTP transports pass the one
        extracted from the request headers so audit and rate limiting can tell
        callers apart. stdio has a single implicit caller and leaves it unset.
        """
        method = request.get("method")
        request_id = request.get("id")
        # JSON-RPC notifications carry no id and must never be answered.
        if request_id is None:
            return None
        try:
            if method == "ping":
                return self._response(request_id, {})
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
                caller = identity or anonymous_identity(name)
                result = await self._adapter.call_tool_with_audit(name, identity=caller, **arguments)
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
