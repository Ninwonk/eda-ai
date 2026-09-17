# Part 3 — MCP Adapter (`mcp-server/`)

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: Python SDK Reference Implementation
> - **03-mcp-adapter.md** — Part 3: MCP Adapter *(this file)*
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)
> - [05-runtime-contracts.md](05-runtime-contracts.md) — Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) — Data Contract
> - [07-governance-contract.md](07-governance-contract.md) — Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) — Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) — SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) — Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) — Demo Web Applications

## 5.1 Objective

Implement a thin **MCP adapter layer** on top of the EDA SDK (Part 2). It maps MCP tool calls and resource reads into governed SDK method invocations. The adapter contains no EDA business logic; it owns only MCP protocol mechanics and identity/argument mapping for the shared governance layer.

Phase 1 is read-only and query-focused. It exposes historical data, event, exception, notification, and Consumer-status tools over the SDK in-memory history store. DCP write tools are part of the target adapter design, but they are disabled by default in the smallest MVP unless an operator demo profile explicitly enables them. Historical per-phase design notes are archived under [./history/modules/mcp-server/](./history/modules/mcp-server/).

## 5.2 Technology Stack

| Component | Choice | Rationale |
|---|---|---|
| MCP SDK | `mcp` (official Python SDK) | Standard MCP server implementation |
| Transport | stdio / SSE / Streamable HTTP | Support multiple MCP transport modes |

**Future Adapters (reserved):**

| Adapter | Status | Notes |
|---|---|---|
| REST API (FastAPI) | Planned | RESTful endpoints mapping to SDK operations |
| CLI | Planned | Command-line interface for scripted automation |
| LangChain Tools | Part 4 | Direct Python import of SDK in agent tools |

## 5.3 MCP Adapter Overview

**MCP adapter responsibilities:**

- Registers MCP tools and resources with the MCP SDK.
- Parses MCP tool call arguments into the parameters expected by `EdaService` methods.
- Calls the corresponding `GovernedEdaService` method in production, or `EdaService` in explicitly trusted test contexts.
- Serializes the returned domain objects into MCP-compatible JSON tool results.
- Maps SDK exceptions to MCP error responses.
- Calls `GovernedEdaService` in production so policy, approval, rate limiting, and audit behavior follow [07-governance-contract.md](07-governance-contract.md).
- Maps governance denials, approval requirements, and rate limits into MCP error responses.

**Out of scope for the MCP adapter:**

- Manage gRPC connections, sessions, or streams (that's the SDK).
- Parse protobuf messages (that's the SDK).
- Access InfluxDB, hot cache, or SDK history storage (that's the SDK).
- Implement any EDA-standard-specific logic.
- Implement adapter-private governance rules that diverge from MCP, Agent, REST, or CLI behavior.

**Governance Model:**

MCP tools are grouped by operational risk:

| Class | Examples | Policy |
|---|---|---|
| Read-only | metadata reads, current values, query stored data | Allowed for principals with read policy |
| Data-collection write | define/activate/deactivate/delete DCP | Requires write policy, rate limit, and optional approval hook |
| Admin | future ACL/session/security tooling | Requires admin policy and mandatory approval hook |

The MCP adapter does not replace E132 authorization. It passes MCP client identity, user identity, tool name, equipment name, and argument summaries to `GovernedEdaService`. The shared governance layer makes the AI-facing decision before SDK calls reach equipment; E132 authorization remains authoritative on the simulator/equipment side.

Policy evaluation uses MCP client identity, user identity when available, tool name, equipment name, requested parameters, DCP sampling frequency, E132 session routing type, query bounds, and current approval state.

The decision is one of `allow`, `deny`, `approval_required`, `rate_limited`, or `degraded_read_only`. Denials are returned as MCP errors and logged to the shared audit sink. Calls that require approval are not executed until an external approval provider returns a scoped approval token.

## 5.4 MCP Tool Mapping

Each MCP tool maps directly to an `EdaService` method:

The tables below describe the target MCP adapter surface. In Phase 1, MCP validation enables only the read-only connection/status and historical query subset; SDK bootstrap owns connection establishment, DCP definition, and DCP activation.

**Connection & Session Tools:**

| MCP Tool | `EdaService` Method |
|---|---|
| `eda_connect` | `service.connect(equipment_name)` |
| `eda_disconnect` | `service.disconnect(equipment_name)` |
| `eda_health_check` | `service.health_check(equipment_name)` |
| `eda_get_equipment_info` | `service.get_equipment_info(equipment_name)` |
| `eda_discover_interfaces` | `service.discover_interfaces(equipment_name)` |

**Metadata Tools:**

| MCP Tool | `EdaService` Method |
|---|---|
| `eda_get_equipment_structure` | `service.get_equipment_structure(equipment_name)` |
| `eda_get_node_descriptions` | `service.get_node_descriptions(equipment_name, locators)` |
| `eda_get_parameters` | `service.get_parameters(equipment_name, locator)` |
| `eda_get_state_machines` | `service.get_state_machines(equipment_name, locator)` |
| `eda_get_events` | `service.get_events(equipment_name, locator)` |
| `eda_get_exceptions` | `service.get_exceptions(equipment_name, locator)` |
| `eda_get_type_definitions` | `service.get_type_definitions(equipment_name)` |
| `eda_get_units` | `service.get_units(equipment_name)` |

**Data Collection Tools:**

| MCP Tool | `EdaService` Method |
|---|---|
| `eda_read_parameters` | `service.read_parameters(equipment_name, param_names)` |
| `eda_define_collection_plan` | `service.define_plan(equipment_name, plan_def)` |
| `eda_activate_plan` | `service.activate_plan(equipment_name, plan_id)` |
| `eda_deactivate_plan` | `service.deactivate_plan(equipment_name, plan_id)` |
| `eda_delete_plan` | `service.delete_plan(equipment_name, plan_id)` |
| `eda_list_defined_plans` | `service.list_defined_plans(equipment_name)` |
| `eda_list_active_plans` | `service.list_active_plans(equipment_name)` |
| `eda_get_plan_definition` | `service.get_plan_definition(equipment_name, plan_id)` |
| `eda_get_current_performance_status` | `service.get_current_performance_status(equipment_name)` |
| `eda_get_current_exceptions` | `service.get_current_exceptions(equipment_name)` |
| `eda_get_equipment_time` | `service.get_equipment_time(equipment_name)` |

Tool classes:

| MCP Tool | Class |
|---|---|
| `eda_read_parameters` | Read-only |
| `eda_list_defined_plans` / `eda_list_active_plans` / `eda_get_plan_definition` / `eda_get_current_performance_status` / `eda_get_current_exceptions` / `eda_get_equipment_time` | Read-only |
| `eda_define_collection_plan` / `eda_activate_plan` / `eda_deactivate_plan` / `eda_delete_plan` | Data-collection write |

**Data Query Tools:**

| MCP Tool | `EdaService` Method |
|---|---|
| `eda_query_collected_data` | `service.query_collected_data(equipment_name, ...)` |
| `eda_query_events` | `service.query_events(equipment_name, ...)` |
| `eda_query_exceptions` | `service.query_exceptions(equipment_name, ...)` |
| `eda_query_notifications` | `service.query_notifications(equipment_name, ...)` |
| `eda_get_consumer_status` | `service.get_consumer_status(equipment_name)` |

**Alert Policy Tools** (tool group `alert_policies`, enabled by default; see `agent/docs/alert-agent-design.md`):

| MCP Tool | `EdaService` Method | Class | Used by |
|---|---|---|---|
| `eda_create_alert_policy` | `service.create_alert_policy(policy)` | diagnostic (not approval-gated) | MCP client (natural language → policy) |
| `eda_update_alert_policy` | `service.update_alert_policy(policy_id, changes)` | diagnostic | MCP client |
| `eda_delete_alert_policy` | `service.delete_alert_policy(policy_id)` | diagnostic | MCP client |
| `eda_set_alert_policy_enabled` | `service.set_alert_policy_enabled(policy_id, enabled)` | diagnostic | MCP client |
| `eda_get_alert_policy` / `eda_list_alert_policies` | `service.get_alert_policy` / `service.list_alert_policies` | read | both |
| `eda_test_alert_policy` | `service.test_alert_policy(policy, time_range)` | read (query bounds apply) | MCP client, before creating |
| `eda_poll_alert_triggers` | `service.poll_alert_triggers(after_sequence, limit)` | read | alert agent (cursor) |
| `eda_ack_alert_triggers` | `service.ack_alert_triggers(trigger_ids)` | diagnostic | alert agent |
| `eda_record_alert_decision` | `service.record_alert_decision(decision)` | diagnostic | alert agent |
| `eda_query_alert_decisions` | `service.query_alert_decisions(...)` | read (query bounds apply) | both ("why was I not notified?") |

Policies, triggers and decisions persist in a separate SQLite file (`EDA_MCP_ALERT_DB`,
default `data/mcp_alerts.sqlite`), independent of the bounded history deque. The
`eda_create_alert_policy` description instructs the client model to validate names
against E125 metadata, preview with `eda_test_alert_policy`, and store the user's
wording in `natural_language_source`.

## 5.5 MCP Resource Mapping

MCP resources provide read-only context to AI clients. Each resource URI maps to an `EdaService` method:

| Resource URI | `EdaService` Method |
|---|---|
| `eda://connections` | `service.list_connections()` |
| `eda://{equipment_name}/structure` | `service.get_equipment_structure(equipment_name)` |
| `eda://{equipment_name}/parameters` | `service.get_parameters(equipment_name)` |
| `eda://{equipment_name}/parameters/{name}/value` | `service.read_parameters(equipment_name, [name])` |
| `eda://{equipment_name}/state-machines` | `service.get_state_machines(equipment_name)` |
| `eda://{equipment_name}/exceptions/current` | `service.get_current_exceptions(equipment_name)` |
| `eda://{equipment_name}/plans/defined` | `service.list_defined_plans(equipment_name)` |
| `eda://{equipment_name}/plans/active` | `service.list_active_plans(equipment_name)` |
| `eda://{equipment_name}/consumer/status` | `service.get_consumer_status(equipment_name)` |

## 5.6 MCP Adapter Configuration

The MCP adapter keeps its own configuration small: MCP transport settings and identity mapping. EDA, SDK, and governance configuration is loaded through the SDK configuration path:

```yaml
mcp_server:
  transport: "stdio"           # or "sse", "streamable-http"
  port: 8080                    # for HTTP-based transports
  identity:
    client_id_header: "x-mcp-client-id"
    user_id_header: "x-user-id"

# SDK configuration is loaded from eda-sdk config file or inline:
eda_sdk:
  governance:
    # ... (see 07-governance-contract.md)
  # ... (see 02-eda-sdk.md §4.9)
```

## 5.7 MCP Adapter Startup

```python
# mcp-server/server.py (conceptual)
from eda_sdk import EdaService, GovernedEdaService, load_config
from mcp import Server

sdk_config = load_config("config/eda_sdk.yaml")
eda_service = GovernedEdaService(EdaService(sdk_config), sdk_config.governance)

mcp_server = Server("eda-mcp-server")

@mcp_server.tool("eda_connect")
async def eda_connect(equipment_name: str):
    result = await eda_service.connect(equipment_name)
    return result.to_dict()

@mcp_server.tool("eda_get_equipment_structure")
async def eda_get_equipment_structure(equipment_name: str):
    result = await eda_service.get_equipment_structure(equipment_name)
    return result.to_dict()

# ... (remaining tools follow the same pattern)
```

## 5.7.1 Deployment Shapes: stdio vs shared HTTP service

The JSON-RPC layer (`mcp_server/jsonrpc.py`) and the bootstrap
(`mcp_server/bootstrap.py`) are transport-neutral. Two entrypoints use them:

| | `python -m mcp_server.stdio_server` | `python mcp_service.py` |
|---|---|---|
| Transport | stdio (JSON-RPC over stdin/stdout) | Streamable HTTP (`POST /mcp`) |
| Processes | one per MCP client | one, shared by all clients |
| E132 sessions | one per client | one, total |
| Collection plans | one per client | one, total |
| Identity | anonymous (single implicit caller) | per-request, from headers |
| Auth / rate limit | n/a | bearer or trusted-header; per-caller token bucket |

Load is the reason the shared service exists. Each stdio server defines and
activates its own DCP, so with *N* clients the equipment generates *N* times the
records and fans each one out to *N* Consumers — **O(N²) delivery**. Against the
shared service that is constant regardless of how many clients attach.

Start it:

```powershell
uv run python mcp_service.py                 # in-process simulator
# or attach to a running simulator_demo.py:
$env:EDA_MCP_DEMO_CONFIG = "config/local_dev.yaml"
uv run python mcp_service.py --port 53100
```

Point clients at it (Claude Code / Claude Desktop `.mcp.json`):

```json
{ "mcpServers": { "eda": { "type": "http", "url": "http://127.0.0.1:53100/mcp" } } }
```

The service must be running before a client starts; there is no auto-spawn as
with stdio. `GET /health` reports readiness.

Shared state is the trade-off: a write tool invoked by one client (defining or
activating a plan) is visible to all of them. Write operations stay behind the
governance approval gate, and the audit log records the calling identity —
which, unlike stdio, is now distinguishable per client.

`POST /mcp/call` on the same server is the project's own diagnostic REST API
(`{"tool_name": ..., "arguments": ...}`), not part of the MCP wire protocol.
MCP clients use `POST /mcp`.

## 5.8 Implementation Phases

**Phase 1 — Read-Only Query MVP:**
MCP server scaffold with stdio transport. Historical query tools for collected data, events, exceptions, notifications, connection list, and Consumer status. End-to-end testing with Simulator ↔ SDK in-memory history ↔ MCP ↔ AI Client. No adapter-local persistence and no unrestricted DCP write tools.

**Phase 2 — Operator Tooling and Governance:**
Controlled connection/DCP tools for operator profiles, read/write/admin policy classes, approval-token flow, rate-limit responses, and cross-adapter governance contract tests.

**Phase 3 — Transport and Identity Hardening:**
SSE / Streamable HTTP transport, authenticated MCP identity mapping, degraded read-only behavior during SDK recovery, and deployment security hardening.

**Phase 4 — Notify-Then-Query:**
Optional lightweight notifications for clients that support them. Notifications announce that new alarm/event data is available; detail retrieval still uses query tools. MCP is not the primary high-throughput data stream.
