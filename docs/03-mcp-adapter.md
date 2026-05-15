# Part 3 — MCP Adapter (`mcp-server/`)

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: EDA SDK
> - **03-mcp-adapter.md** — Part 3: MCP Adapter *(this file)*
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)

## 5.1 Objective

Implement a thin **MCP adapter layer** on top of the EDA SDK (Part 2) that maps MCP tool calls and resource reads into `EdaService` method invocations. The adapter contains no EDA business logic — only MCP protocol mechanics.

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

**What the MCP adapter does:**

- Registers MCP tools and resources with the MCP SDK.
- Parses MCP tool call arguments into the parameters expected by `EdaService` methods.
- Calls the corresponding `EdaService` method.
- Serializes the returned domain objects into MCP-compatible JSON tool results.
- Maps SDK exceptions to MCP error responses.

**What the MCP adapter does NOT do:**

- Manage gRPC connections, sessions, or streams (that's the SDK).
- Parse protobuf messages (that's the SDK).
- Access InfluxDB or the hot cache (that's the SDK).
- Implement any EDA-standard-specific logic.

## 5.4 MCP Tool Mapping

Each MCP tool is a one-to-one mapping to an `EdaService` method:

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
| `eda_get_current_exceptions` | `service.get_current_exceptions(equipment_name)` |
| `eda_get_equipment_time` | `service.get_equipment_time(equipment_name)` |

**Data Query Tools:**

| MCP Tool | `EdaService` Method |
|---|---|
| `eda_query_collected_data` | `service.query_collected_data(equipment_name, ...)` |
| `eda_query_events` | `service.query_events(equipment_name, ...)` |
| `eda_query_exceptions` | `service.query_exceptions(equipment_name, ...)` |
| `eda_query_notifications` | `service.query_notifications(equipment_name, ...)` |
| `eda_get_consumer_status` | `service.get_consumer_status(equipment_name)` |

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

The MCP adapter has its own minimal configuration — only MCP transport settings. All EDA/SDK config is passed through to the SDK:

```yaml
mcp_server:
  transport: "stdio"           # or "sse", "streamable-http"
  port: 8080                    # for HTTP-based transports

# SDK configuration is loaded from eda-sdk config file or inline:
eda_sdk:
  # ... (see 02-eda-sdk.md §4.9)
```

## 5.7 MCP Adapter Startup

```python
# mcp-server/server.py (conceptual)
from eda_sdk import EdaService, load_config
from mcp import Server

sdk_config = load_config("config/eda_sdk.yaml")
eda_service = EdaService(sdk_config)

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

## 5.8 Implementation Phases

**Phase 1 — MCP Adapter:**
MCP server scaffold with stdio transport. Tool and resource registration mapping to `EdaService` methods. MCP-specific configuration. End-to-end testing with Simulator ↔ SDK ↔ MCP ↔ AI Client.
