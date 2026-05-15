# Part 2 — EDA SDK & Service Adapters

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - **02-mcp-service-layer.md** — Part 2: EDA SDK & Service Adapters *(this file)*
> - [03-ai-agent-framework.md](03-ai-agent-framework.md) — Part 3: AI Agent Framework (Conceptual)

## 4.1 Objective

Build a **protocol-agnostic EDA business SDK** (`eda-sdk`) that encapsulates all EDA Client, Consumer, and data storage logic as a standalone Python package with zero dependency on any specific upper-layer protocol. On top of this SDK, implement thin **adapter layers** — starting with an MCP adapter — that map protocol-specific conventions (tool schemas, resource URIs, transport) onto the SDK's Python API.

This separation ensures that:

- The same EDA business logic can be consumed through MCP, REST, CLI, or direct Python import without code duplication.
- Switching or adding an upper-layer protocol (e.g., REST API, LangChain tool wrappers) requires only writing a new thin adapter, not reimplementing EDA interactions.
- The `agent/` module (Part 3) can import `eda-sdk` directly as a library, bypassing any protocol overhead entirely.

## 4.2 Technology Stack

**EDA SDK (core):**

| Component | Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Consistent with Part 1; strong async/gRPC support |
| gRPC | `grpcio` | Matches the EDA proto definitions |
| Time-Series DB | InfluxDB 2.x + `influxdb-client` | Purpose-built for time-series data; native retention policies, downsampling, and Flux query language |
| Data Models | `dataclasses` or `pydantic` | Typed, serializable domain objects independent of protobuf |

**MCP Adapter:**

| Component | Choice | Rationale |
|---|---|---|
| MCP SDK | `mcp` (official Python SDK) | Standard MCP server implementation |
| Transport | stdio / SSE / Streamable HTTP | Support multiple MCP transport modes |

**Future Adapters (reserved):**

| Adapter | Status | Notes |
|---|---|---|
| REST API (FastAPI) | Planned | RESTful endpoints mapping to SDK operations |
| CLI | Planned | Command-line interface for scripted automation |
| LangChain Tools | Part 3 | Direct Python import of SDK in agent tools |

## 4.3 Architecture

### 4.3.1 Layered Architecture Overview

The system follows a three-layer architecture where the EDA SDK sits at the center, and adapters are interchangeable thin shells on top:

```
┌─────────────────────────────────────────────────────────────────┐
│                        Adapter Layer                            │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐ │
│  │  MCP Adapter  │  │  REST Adapter│  │  Agent Tool Wrappers   │ │
│  │  (mcp-server/)│  │  (future)    │  │  (agent/tools/)        │ │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬─────────────┘ │
└─────────┼──────────────────┼────────────────────┼───────────────┘
          │                  │                    │
          ▼                  ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                      EDA SDK (eda-sdk/)                         │
│                                                                 │
│  ┌──────────────────────────────────────────────────┐           │
│  │               Service Façade                     │           │
│  │   High-level async Python API                    │           │
│  │   (connect, get_structure, define_plan,           │           │
│  │    query_collected_data, ...)                     │           │
│  └──────────┬───────────────────────┬───────────────┘           │
│             │                       │                            │
│  ┌──────────┴──────────┐  ┌────────┴──────────────┐            │
│  │   EDA Client        │  │   EDA Consumer        │            │
│  │   (gRPC client)     │  │   (gRPC server)       │            │
│  │   - E132 Session    │  │   - E134 Consumer     │            │
│  │   - E125 Metadata   │  │   - E132 Consumer     │            │
│  │   - E134 DCP Mgmt   │  │   - E125 Consumer     │            │
│  └──────────┬──────────┘  └────────┬──────────────┘            │
│             │                       │                            │
│             │    ┌──────────────────┘                            │
│             │    │                                               │
│  ┌──────────┴────┴──────────────┐                               │
│  │         Data Store           │                               │
│  │  InfluxDB + in-memory cache  │                               │
│  └──────────────────────────────┘                               │
│                                                                 │
│  ┌──────────────────────────────┐                               │
│  │         Data Models          │─── gRPC ──────► EDA Equipment │
│  │  (domain objects, transforms)│                (or Simulator)  │
│  └──────────────────────────────┘                               │
└─────────────────────────────────────────────────────────────────┘
```

### 4.3.2 Key Design Principles

- **SDK exposes pure Python API**: All public methods are async functions returning typed dataclass/pydantic objects — no protobuf messages, no MCP types in the public interface.
- **Protobuf isolation**: Protobuf message construction/parsing is encapsulated inside the SDK. Adapters and external callers never touch `_pb2` modules directly.
- **Adapter is a mapping layer**: Each adapter maps its protocol's request format (MCP tool call, HTTP request, function call) to an SDK method invocation, and maps the SDK's return objects back to the protocol's response format (MCP tool result, JSON response, Python object).
- **Configuration injection**: The SDK accepts a configuration dict/object at initialization. Adapters load their own protocol-specific config and pass the SDK portion through.

---

## Part 2A — EDA SDK (`eda-sdk/`)

### 4.4 Service Façade API

The SDK's public interface is a single `EdaService` class that provides high-level async methods. All methods return plain Python objects (dataclasses), not protobuf messages.

#### 4.4.1 Connection & Session Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `connect(equipment_name)` | equipment name or config | `SessionInfo` | Establish E132 session, start Consumer, confirm connection |
| `disconnect(equipment_name)` | equipment name | `None` | Close session, stop Consumer streams for this equipment |
| `health_check(equipment_name)` | equipment name | `HealthStatus` | Call `IsEquipmentServerAlive` |
| `get_equipment_info(equipment_name)` | equipment name | `EquipmentInfo` | Equipment identification details |
| `discover_interfaces(equipment_name)` | equipment name | `list[InterfaceInfo]` | Supported EDA interfaces |
| `list_connections()` | — | `list[ConnectionStatus]` | All configured equipment and their status |

#### 4.4.2 Metadata Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `get_equipment_structure(equipment_name)` | equipment name | `EquipmentNode` (tree) | Full E120 hierarchy |
| `get_node_descriptions(equipment_name, locators)` | equipment name, locator paths | `list[NodeDescription]` | Descriptions for specific nodes |
| `get_parameters(equipment_name, locator?)` | equipment name, optional locator | `list[ParameterDef]` | Parameter definitions |
| `get_state_machines(equipment_name, locator?)` | equipment name, optional locator | `list[StateMachineDef]` | State machine definitions |
| `get_events(equipment_name, locator?)` | equipment name, optional locator | `list[EventDef]` | Event definitions |
| `get_exceptions(equipment_name, locator?)` | equipment name, optional locator | `list[ExceptionDef]` | Exception definitions |
| `get_type_definitions(equipment_name)` | equipment name | `list[TypeDef]` | Custom type definitions |
| `get_units(equipment_name)` | equipment name | `list[UnitDef]` | Unit definitions |

#### 4.4.3 Data Collection Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `read_parameters(equipment_name, param_names)` | equipment name, parameter names | `list[ParameterValue]` | Current parameter values |
| `define_plan(equipment_name, plan_def)` | equipment name, plan definition | `PlanId` | Define a new DCP |
| `activate_plan(equipment_name, plan_id)` | equipment name, plan ID | `PlanStatus` | Activate a DCP |
| `deactivate_plan(equipment_name, plan_id)` | equipment name, plan ID | `PlanStatus` | Deactivate a DCP |
| `delete_plan(equipment_name, plan_id)` | equipment name, plan ID | `None` | Delete a DCP |
| `list_defined_plans(equipment_name)` | equipment name | `list[PlanId]` | All defined plan IDs |
| `list_active_plans(equipment_name)` | equipment name | `list[PlanId]` | All active plan IDs |
| `get_plan_definition(equipment_name, plan_id)` | equipment name, plan ID | `PlanDefinition` | Full plan details |
| `get_current_exceptions(equipment_name)` | equipment name | `list[ExceptionInstance]` | Currently set exceptions |
| `get_equipment_time(equipment_name)` | equipment name | `datetime` | Equipment clock |

#### 4.4.4 Data Query Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `query_collected_data(equipment_name, plan_id?, time_range?, param_names?)` | equipment name + filters | `list[DataRecord]` | Query stored DCRs |
| `query_events(equipment_name, time_range?, event_type?)` | equipment name + filters | `list[EventRecord]` | Query stored events |
| `query_exceptions(equipment_name, time_range?, severity?)` | equipment name + filters | `list[ExceptionRecord]` | Query stored exceptions |
| `query_notifications(equipment_name, time_range?, type?)` | equipment name + filters | `list[NotificationRecord]` | Query stored notifications |
| `get_consumer_status(equipment_name?)` | optional equipment name | `ConsumerStatus` | Store depth, stream health, message rates |

### 4.5 EDA Client Module

The Client module manages outbound gRPC connections to equipment EDA servers. It is internal to the SDK — the Service Façade delegates to it, but adapters never call it directly.

**Responsibilities:**

- Maintain a connection registry mapping equipment names to gRPC channels and session state.
- Implement E132 session lifecycle: establish, keepalive (SessionUsageStream ping), close, reconnect on failure.
- Implement E125 metadata queries: translate Façade calls into protobuf requests, parse responses into domain objects.
- Implement E134 DCP management: plan CRUD, parameter reads.
- Handle gRPC errors and translate them into typed SDK exceptions (`EdaSessionError`, `EdaTimeoutError`, etc.).

**Multi-Equipment Support:**

- The Client module holds one `EquipmentConnection` per configured equipment, each with its own gRPC channel and session.
- All Façade methods accept `equipment_name` as the first parameter. If omitted and only one equipment is connected, it is used as default; if multiple are connected, an `AmbiguousEquipmentError` is raised.
- Equipment connections can be added/removed at runtime via `connect()` / `disconnect()`.

**Session Lifecycle:**

1. **Auto-connect on first call**: If no session exists for the target equipment when a Façade method is called, automatically establish one.
2. **Connection confirmation**: After session establishment, if a Consumer endpoint is configured, the equipment calls `ConfirmConnection` on the Consumer.
3. **Session keep-alive**: Background task maintains `SessionUsageStream` ping per connection.
4. **Reconnection**: Detect lost connections and re-establish sessions automatically with exponential backoff.
5. **Graceful shutdown**: Close all sessions and channels on SDK shutdown.

### 4.6 EDA Consumer Module

The Consumer module hosts a gRPC server that equipment connects to for pushing operational data. Like the Client module, it is internal to the SDK.

**Consumer gRPC Services:**

| Consumer Service | Streams | Purpose |
|---|---|---|
| `E134DataCollectionConsumer` | `ConsumerDataCollectionUsageStream` | Receives collected data reports (DCRs) and operational data pushed from active DCPs |
| | `ConsumerDataCollectionNotificationUsageStream` | Receives DCP lifecycle notifications (plan activated, deactivated, etc.) |
| `E132SessionConsumer` | `ConsumerSessionUsageStream` | Receives session-related notifications from equipment |
| | `ConfirmConnection` | Equipment calls this to verify the Consumer endpoint is reachable |
| `E125EquipmentMetadataConsumer` | `ConsumerEquipmentMetadataNotificationUsageStream` | Receives metadata revision change notifications |

**Data Flow:**

1. **Session establishment**: The Client module calls `E132.EstablishSession` on the equipment, providing the Consumer's gRPC endpoint as the `operational_destination` and `notification_destination`.
2. **Connection confirmation**: The equipment calls `ConfirmConnection` on the Consumer endpoint to verify reachability.
3. **DCP activation**: The Client module defines and activates a DCP on the equipment.
4. **Data push**: The equipment opens `ConsumerDataCollectionUsageStream` on the Consumer endpoint and pushes `NewData` messages containing DCRs.
5. **Data storage**: The Consumer parses incoming protobuf messages into domain objects and writes them to the Data Store.
6. **Query**: Any caller (adapter or direct Python) invokes Façade query methods, which read from the Data Store.

### 4.7 Data Store

The Data Store provides persistent time-series storage (InfluxDB) with an in-memory hot cache for low-latency access to recent data. It is an internal SDK module consumed by both the Consumer (writes) and the Service Façade (reads).

#### 4.7.1 Why InfluxDB

EDA equipment data is inherently time-series — parameter values sampled at regular intervals, events timestamped to microsecond precision, DCPs producing periodic data reports. InfluxDB is purpose-built for this pattern and provides native support for retention policies (auto-expire old data), continuous downsampling (aggregate high-frequency data into lower-resolution summaries), and Flux queries optimized for time-window aggregation, filtering, and grouping.

#### 4.7.2 InfluxDB Data Model

| Bucket | Measurement | Tags | Fields | Retention |
|---|---|---|---|---|
| `eda_dcr` | `collected_data` | `equipment_name`, `plan_id`, `parameter_name`, `locator` | `value` (float/int/string/bool), `unit` | Configurable (default: 30 days) |
| `eda_events` | `equipment_events` | `equipment_name`, `event_id`, `event_type`, `scope` | `description`, `source_state`, `target_state` | Configurable (default: 90 days) |
| `eda_exceptions` | `equipment_exceptions` | `equipment_name`, `exception_name`, `severity` | `condition`, `state` (set/cleared) | Configurable (default: 90 days) |
| `eda_notifications` | `dcp_notifications` | `equipment_name`, `plan_id`, `notification_type` | `details` | Configurable (default: 30 days) |

Tags are indexed for fast filtering; fields store the actual measurement values. InfluxDB timestamps come from the equipment's own clock to preserve temporal accuracy.

#### 4.7.3 In-Memory Hot Cache

A bounded in-memory cache sits in front of InfluxDB for the most recent data window:

- Holds the latest N minutes of DCRs, events, and notifications (configurable, default: 5 minutes).
- Serves queries that target very recent data without hitting InfluxDB, reducing latency for real-time monitoring.
- Implements FIFO eviction when the cache window is exceeded.
- On SDK startup, the hot cache is warmed from InfluxDB by replaying the last N minutes of stored data.

#### 4.7.4 Write Path

1. Consumer receives `NewData` / event / notification from the equipment stream.
2. Data is written to the in-memory hot cache immediately (for instant query availability).
3. Data is asynchronously batched and written to InfluxDB via the `influxdb-client` write API with configurable batch size and flush interval.
4. Write failures are retried with exponential backoff; if InfluxDB is temporarily unavailable, the hot cache continues serving recent data while writes are queued.

#### 4.7.5 Query Path

1. Query methods determine if the requested time range falls entirely within the hot cache window.
2. If yes → serve from hot cache (fast path).
3. If no → query InfluxDB using Flux, optionally merging with hot cache data for the most recent portion of the range.
4. Results are returned as typed domain objects (`DataRecord`, `EventRecord`, etc.).

#### 4.7.6 Downsampling and Aggregation

InfluxDB tasks can be configured to continuously downsample high-frequency data:

- Raw data (e.g., 100ms samples) retained for a short window (e.g., 7 days).
- Downsampled summaries (e.g., 1-minute averages, min, max, stddev) retained for a longer window (e.g., 90 days).
- This allows queries against both high-resolution recent data and long-term trends without unbounded storage growth.

### 4.8 Data Models & Transformation

The SDK defines a set of **domain model classes** (Python dataclasses or pydantic models) that form the public contract between the SDK and all adapters. These models are independent of both protobuf and any upper-layer protocol:

- `EquipmentNode` — Equipment hierarchy tree node (name, type, children)
- `ParameterDef` / `ParameterValue` — Parameter definition and runtime value
- `StateMachineDef` / `StateMachineState` — State machine definition and current state
- `EventDef` / `EventRecord` — Event definition and stored event instance
- `ExceptionDef` / `ExceptionRecord` — Exception definition and stored exception instance
- `PlanDefinition` / `PlanStatus` — DCP definition and runtime status
- `DataRecord` — Collected data report (timestamp, parameter name, value, unit)
- `SessionInfo` / `ConnectionStatus` / `ConsumerStatus` — Session and connection metadata

**Protobuf ↔ Domain transformation** is handled by internal converter modules:

- `ParameterValueType` (protobuf) → `ParameterValue` (domain) → JSON/dict (adapter output)
- Equipment structure (protobuf) → `EquipmentNode` tree (domain) → nested JSON (adapter output)
- DCP reports (protobuf) → `DataRecord` list (domain) → tabular JSON (adapter output)
- Error types (protobuf) → SDK exceptions → adapter error format (MCP error, HTTP status, etc.)

### 4.9 SDK Configuration

```yaml
eda_sdk:
  equipment_connections:
    - name: "HB-C2W-9000-A"
      host: "localhost"
      port: 50051
      tls: false
      auto_connect: true
      session:
        notification_destination: "CONSUMER"
        operational_destination: "CONSUMER"
        ping_interval_seconds: 30
    - name: "HB-C2W-9000-B"
      host: "localhost"
      port: 50052
      tls: false
      auto_connect: false

  consumer:
    grpc_server:
      host: "0.0.0.0"
      port: 50100
      tls: false

  influxdb:
    url: "http://localhost:8086"
    org: "eda-ai"
    token: "${INFLUXDB_TOKEN}"
    buckets:
      dcr: "eda_dcr"
      events: "eda_events"
      exceptions: "eda_exceptions"
      notifications: "eda_notifications"
    retention:
      dcr_raw_days: 7
      dcr_downsampled_days: 90
      events_days: 90
      exceptions_days: 90
      notifications_days: 30
    write:
      batch_size: 500
      flush_interval_ms: 1000
    downsampling:
      enabled: true
      interval: "1m"
      aggregates: ["mean", "min", "max", "stddev"]

  hot_cache:
    window_minutes: 5
    warm_on_startup: true

  logging:
    level: "INFO"
    format: "json"
```

---

## Part 2B — MCP Adapter (`mcp-server/`)

### 4.10 MCP Adapter Overview

The MCP adapter is a **thin mapping layer** that translates MCP tool calls and resource reads into `EdaService` method invocations. It contains no EDA business logic — only MCP protocol mechanics.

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

### 4.11 MCP Tool Mapping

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

### 4.12 MCP Resource Mapping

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

### 4.13 MCP Adapter Configuration

The MCP adapter has its own minimal configuration — only MCP transport settings. All EDA/SDK config is passed through to the SDK:

```yaml
mcp_server:
  transport: "stdio"           # or "sse", "streamable-http"
  port: 8080                    # for HTTP-based transports

# SDK configuration is loaded from eda-sdk config file or inline:
eda_sdk:
  # ... (see §4.9)
```

### 4.14 MCP Adapter Startup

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

---

## 4.15 Implementation Phases

**Phase 1 — SDK Foundation:**
`eda-sdk` package scaffold. Domain model classes. EDA Client module with E132 session lifecycle (connect, disconnect, health check, interface discovery). SDK configuration loading.

**Phase 2 — SDK Metadata:**
E125 metadata operations in the Client module. Protobuf ↔ domain model transformers for equipment structure, parameters, state machines, events, exceptions.

**Phase 3 — SDK Data Collection:**
E134 DCP management in the Client module (define, activate, deactivate, delete, parameter reads). Service Façade wired to all Client operations.

**Phase 4 — SDK Consumer & Data Store:**
Consumer gRPC server module (E134, E132, E125 Consumer services). InfluxDB integration with in-memory hot cache. Data query methods in the Façade. Downsampling tasks.

**Phase 5 — MCP Adapter:**
MCP server scaffold with stdio transport. Tool and resource registration mapping to `EdaService` methods. MCP-specific configuration. End-to-end testing with Simulator ↔ SDK ↔ MCP ↔ AI Client.
