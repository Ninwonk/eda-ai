# EDA & AI Integration — Technical Requirements Document

## 1. Background

Semiconductor equipment exposes large amounts of operational data through the SEMI Equipment Data Acquisition (EDA) family of standards. These standards define gRPC-based interfaces for equipment metadata, session management, data collection, and security — providing a structured way for host systems to discover equipment capabilities, read parameters, subscribe to events, and collect manufacturing data.

The goal of this project is to bridge SEMI EDA with modern AI capabilities so that AI agents can directly interact with EDA-compatible equipment. This unlocks use cases such as intelligent equipment monitoring, automated root-cause analysis, predictive maintenance, and natural-language-driven data queries — all grounded in real-time equipment data.

The project is divided into three parts:

- **Part 1 — EDA Server Simulator**: A Python-based simulator that implements the EDA gRPC services, enabling development and testing without physical equipment.
- **Part 2 — MCP Service Layer**: A Model Context Protocol (MCP) server that translates AI tool calls into EDA gRPC operations, enabling any MCP-compatible AI client to communicate with EDA equipment.
- **Part 3 — AI Agent Framework (Conceptual)**: An exploration of directly building EDA-aware agents using LangChain or other agent frameworks.

## 2. SEMI EDA Standards Overview

This project targets the following SEMI standards, all using Protocol Buffers 3 (proto3) and gRPC for communication:

### 2.1 SEMI E179 — Common Data Types

Foundation standard defining shared data types used across all other EDA standards. Includes parameter value representations (`ParameterValueType`), type definitions (`TypeDefinitionType`), error handling (`ErrorType`), units (`UnitType`), and enumerated types. Does not define any gRPC services.

### 2.2 SEMI E120 — Equipment Model

Defines the equipment's hierarchical structure model. Core message types include `EquipmentType`, `ModuleType`, `SubsystemType`, `SubsystemComponentType`, `EquipmentElementType`, `MaterialLocationType`, `ExecutionElementType`, `LogicalElementType`, and `SoftwareModuleType`. This standard describes the physical and logical decomposition of equipment but does not expose gRPC services itself — it provides the model consumed by E125 and E134.

### 2.3 SEMI E125 — Equipment Metadata

Provides the interface for querying the equipment's self-description. Exposes a comprehensive metadata model including parameters, state machines, events, exceptions, type definitions, and the equipment node hierarchy.

**gRPC Services:**

- `E125EquipmentMetadataManagement` — Client-facing service for querying metadata:
  - `GetEquipmentStructure` — Retrieve the full equipment hierarchy
  - `GetEquipmentNodeDescriptions` — Get detailed descriptions for specific nodes
  - `GetParameters` — List all defined parameters
  - `GetStateMachines` — List state machine definitions
  - `GetSimpleEvents` — List event definitions
  - `GetExceptions` — List exception definitions
  - `GetTypeDefinitions` — Retrieve custom type definitions
  - `GetSEMIObjTypes` — List SEMI object types
  - `GetUnits` — Retrieve unit definitions
  - `GetLatestRevision` — Get current metadata revision number
  - `NotifyOnRevisions` — Subscribe to revision change notifications
  - `EquipmentMetadataNotificationUsageStream` — Bidirectional stream for metadata notifications
- `E125EquipmentMetadataConsumer` — Consumer-facing service (equipment pushes to consumer):
  - `ConsumerEquipmentMetadataNotificationUsageStream` — Bidirectional stream for push-based notifications

### 2.4 SEMI E132 — Session Management & Security

Manages client-equipment sessions, security, and interface discovery.

**gRPC Services:**

- `E132SessionManagement` — Session lifecycle:
  - `GetEquipmentInformation` — Query equipment identification
  - `IsEquipmentServerAlive` — Health check
  - `EstablishSession` — Open a new session with notification/operational destination settings
  - `CloseSession` — Terminate a session
  - `ChangeACLPassword` — Update access control password
  - `InitiateChangeSessionEndpoint` — Change message endpoint mid-session
  - `SessionUsageStream` — Bidirectional stream for session keep-alive (ping) and notifications
- `E132SecurityAdmin` — Access control administration:
  - `GetDefinedPrivileges` / `GetACL` / `AddACLEntry` / `DeleteACLEntry` — Manage access control lists
  - `GetActiveSessions` / `SetMaxSessions` / `GetMaxSessions` — Session limits
  - `SetSessionPingSettings` / `GetSessionPingSettings` — Keep-alive configuration
  - `GetNewSalt` — Retrieve cryptographic salt for authentication
- `E132SessionConsumer` — Consumer-side session handling:
  - `ConfirmConnection` — Confirm consumer endpoint reachability
  - `ConsumerSessionUsageStream` — Bidirectional stream for consumer notifications
- `E132InterfaceDiscovery` — Interface enumeration:
  - `GetInterfaces` — Discover which EDA interfaces the equipment supports

### 2.5 SEMI E134 — Data Collection

Manages the definition, activation, and collection of data from equipment. Supports event-triggered, exception-triggered, and trace-based data collection plans (DCPs).

**gRPC Services:**

- `E134DataCollectionManagement` — Client-facing DCP management:
  - `DefinePlan` / `GetDefinedPlanIds` / `GetPlanDefinition` — Manage plan definitions
  - `ActivatePlan` / `GetActivePlanIds` / `DeactivatePlan` / `DeletePlan` — Plan lifecycle
  - `GetParameterValues` — Read current parameter values
  - `GetObjTypeInstanceIds` / `GetObjTypeAttributes` — Query object type instances
  - `GetCurrentPerformanceStatus` — Retrieve active DCP performance status
  - `GetCurrentDateTime` — Get equipment clock
  - `GetCurrentSetExceptions` — Get currently set exceptions
  - `DataCollectionUsageStream` — Bidirectional stream for operational data (reports, collected data)
  - `DataCollectionNotificationUsageStream` — Bidirectional stream for DCP lifecycle notifications
- `E134DataCollectionConsumer` — Consumer-facing data push:
  - `ConsumerDataCollectionUsageStream` — Bidirectional stream for pushed operational data
  - `ConsumerDataCollectionNotificationUsageStream` — Bidirectional stream for pushed notifications

### 2.6 Supplementary Standards (Reference)

- **SEMI E164** — EDA Common Metadata. Referenced for context but not directly implemented as a gRPC service in this project.
- **SEMI E178** — EDA Interface Discovery. Referenced for understanding how equipment advertises available interfaces.

## 3. Part 1 — EDA Server Simulator

### 3.1 Objective

Build a software simulator in Python that implements the SEMI EDA gRPC services defined in E125, E132, and E134. The simulator emulates the behavior of a real semiconductor equipment's EDA server, enabling development and integration testing of AI clients without requiring access to physical equipment.

### 3.2 Technology Stack

| Component | Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Rapid prototyping, strong gRPC tooling, alignment with AI ecosystem |
| gRPC Framework | `grpcio` + `grpcio-tools` | Official Python gRPC implementation with proto compilation |
| Configuration | YAML or JSON | Equipment model and simulation scenarios defined declaratively |
| Logging | Python `logging` | Standard library, structured output |
| Testing | `pytest` + `grpcio-testing` | Unit and integration tests |

### 3.3 Architecture

```
┌─────────────────────────────────────────────────────┐
│                 EDA Server Simulator                 │
│                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────┐  │
│  │  E132 Session │  │ E125 Metadata│  │ E134 Data │  │
│  │  Management   │  │ Management   │  │ Collection│  │
│  │  & Security   │  │              │  │           │  │
│  └──────┬───────┘  └──────┬───────┘  └─────┬─────┘  │
│         │                 │                │         │
│  ┌──────┴─────────────────┴────────────────┴─────┐  │
│  │            Equipment Model Store               │  │
│  │   (In-memory representation of E120 model)     │  │
│  └────────────────────┬──────────────────────────┘  │
│                       │                              │
│  ┌────────────────────┴──────────────────────────┐  │
│  │           Simulation Engine                    │  │
│  │  - Parameter value generation (static/dynamic) │  │
│  │  - Event/exception triggering                  │  │
│  │  - State machine transitions                   │  │
│  │  - Scenario playback                           │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────┘
```

### 3.4 Core Components

#### 3.4.1 Proto Compilation & Code Generation

Compile the provided `.proto` files (E179, E120, E125, E132, E134) into Python modules using `grpcio-tools`. The generated code provides message classes and service stubs/servicers.

#### 3.4.2 Equipment Model Store

An in-memory representation of the E120 equipment hierarchy, populated from a configuration file at startup. This store holds:

- Equipment structure (Equipment → Modules → Subsystems → Components)
- Parameter definitions with metadata (type, unit, constraints, transient nature)
- State machine definitions and current states
- Event and exception definitions
- Type definitions and units

#### 3.4.3 gRPC Service Implementations

**E132 Session Management Services:**

- `E132SessionManagement` servicer: Implement `EstablishSession`, `CloseSession`, `IsEquipmentServerAlive`, `GetEquipmentInformation`, and session ping via `SessionUsageStream`.
- `E132InterfaceDiscovery` servicer: Return the list of supported EDA interfaces (E125, E132, E134).
- `E132SecurityAdmin` servicer: Simplified ACL management for development scenarios. Session tracking with configurable max sessions.

**E125 Equipment Metadata Services:**

- `E125EquipmentMetadataManagement` servicer: Serve equipment structure, parameters, state machines, events, exceptions, type definitions, and units from the model store. Support metadata revision tracking and notification via `EquipmentMetadataNotificationUsageStream`.

**E134 Data Collection Services:**

- `E134DataCollectionManagement` servicer: Full DCP lifecycle — define, activate, deactivate, delete plans. Provide `GetParameterValues` that returns simulated current values. Stream collected data reports via `DataCollectionUsageStream` when plans are active.

#### 3.4.4 Simulation Engine

The simulation engine makes the simulator behave like real equipment:

- **Parameter Value Simulation**: Generate realistic parameter values with configurable patterns (static, sinusoidal, random walk, step changes, drift). Support value types defined in E179 (`ParameterValueType`).
- **Event Generation**: Emit events at configured intervals or on trigger conditions. Map to E125 `SimpleEventType` definitions.
- **Exception Simulation**: Raise and clear exceptions based on parameter threshold conditions. Track exception states (`ExceptionState` from E134).
- **State Machine Transitions**: Simulate state transitions based on timers or external triggers. Track current state per `StateMachineInstanceType`.
- **Scenario Playback**: Load predefined scenarios (e.g., normal operation, chamber degradation, alarm storm) from configuration to produce realistic time-series behavior.

#### 3.4.5 Configuration Schema

Equipment model and simulation behavior are defined in a YAML configuration file:

```yaml
equipment:
  name: "SimEquip-001"
  vendor: "EDA-AI-Project"
  model: "Virtual-CVD-300"
  modules:
    - name: "ProcessModule"
      subsystems:
        - name: "GasDelivery"
          parameters:
            - name: "GasFlow_N2"
              type: "double"
              unit: "sccm"
              simulation:
                pattern: "sinusoidal"
                base: 500.0
                amplitude: 10.0
                period_seconds: 60
          events:
            - name: "GasFlowStabilized"
              trigger: "parameter_stable"
  scenarios:
    - name: "normal_operation"
      duration_seconds: 3600
      description: "Steady-state processing"
    - name: "chamber_degradation"
      duration_seconds: 1800
      description: "Gradual drift in temperature parameters"
```

### 3.5 Implementation Phases

**Phase 1 — Foundation:**
Proto compilation, E132 session management (establish/close/alive), E132 interface discovery, and basic equipment model loading.

**Phase 2 — Metadata Services:**
Full E125 metadata query implementation. Equipment model store populated from configuration.

**Phase 3 — Data Collection:**
E134 DCP lifecycle (define, activate, deactivate, delete). Parameter value reading. Collected data streaming.

**Phase 4 — Simulation Richness:**
Dynamic parameter simulation, event/exception generation, scenario playback, state machine transitions.

## 4. Part 2 — MCP Service Layer

### 4.1 Objective

Build a Model Context Protocol (MCP) server that acts as middleware between any MCP-compatible AI client and EDA-equipped semiconductor equipment. The MCP server translates high-level AI tool invocations into the appropriate EDA gRPC calls, abstracting the complexity of session management, protobuf serialization, and streaming protocols.

### 4.2 Technology Stack

| Component | Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Consistent with Part 1; strong MCP SDK support |
| MCP SDK | `mcp` (official Python SDK) | Standard MCP server implementation |
| gRPC Client | `grpcio` | Matches the EDA proto definitions |
| Transport | stdio / SSE / Streamable HTTP | Support multiple MCP transport modes |

### 4.3 Architecture

```
┌──────────────────────┐     MCP Protocol      ┌──────────────────────┐
│   AI Client          │ ◄─────────────────────►│   MCP Server         │
│  (Claude Desktop,    │   (stdio / SSE /       │   (eda-mcp-server)   │
│   Cursor, Cline,     │    Streamable HTTP)     │                      │
│   custom client)     │                        │  ┌────────────────┐  │
└──────────────────────┘                        │  │  Tool Registry  │  │
                                                │  │  (MCP Tools)    │  │
                                                │  └───────┬────────┘  │
                                                │          │           │
                                                │  ┌───────┴────────┐  │
                                                │  │ EDA gRPC Client│  │
                                                │  │ (Session Mgmt, │  │
                                                │  │  Metadata,     │  │
                                                │  │  Data Collect.) │  │
                                                │  └───────┬────────┘  │
                                                └──────────┼───────────┘
                                                           │ gRPC
                                                ┌──────────┴───────────┐
                                                │  EDA Equipment       │
                                                │  (or Simulator)      │
                                                └──────────────────────┘
```

### 4.4 MCP Tool Design

The MCP server exposes EDA capabilities as a set of tools that AI agents can invoke. Tools are grouped by functional domain.

#### 4.4.1 Connection & Session Tools

| Tool Name | Description | Mapped EDA Operations |
|---|---|---|
| `eda_connect` | Connect to an EDA equipment server and establish a session | `E132.EstablishSession` |
| `eda_disconnect` | Close the current session | `E132.CloseSession` |
| `eda_health_check` | Check if the equipment server is alive | `E132.IsEquipmentServerAlive` |
| `eda_get_equipment_info` | Get equipment identification details | `E132.GetEquipmentInformation` |
| `eda_discover_interfaces` | List EDA interfaces supported by the equipment | `E132InterfaceDiscovery.GetInterfaces` |

#### 4.4.2 Equipment Model & Metadata Tools

| Tool Name | Description | Mapped EDA Operations |
|---|---|---|
| `eda_get_equipment_structure` | Retrieve the equipment hierarchy | `E125.GetEquipmentStructure` |
| `eda_get_node_descriptions` | Get descriptions for specific equipment nodes | `E125.GetEquipmentNodeDescriptions` |
| `eda_get_parameters` | List all parameter definitions | `E125.GetParameters` |
| `eda_get_state_machines` | List state machine definitions | `E125.GetStateMachines` |
| `eda_get_events` | List event definitions | `E125.GetSimpleEvents` |
| `eda_get_exceptions` | List exception definitions | `E125.GetExceptions` |
| `eda_get_type_definitions` | Get custom type definitions | `E125.GetTypeDefinitions` |
| `eda_get_units` | Get unit definitions | `E125.GetUnits` |

#### 4.4.3 Data Collection Tools

| Tool Name | Description | Mapped EDA Operations |
|---|---|---|
| `eda_read_parameters` | Read current values of specified parameters | `E134.GetParameterValues` |
| `eda_define_collection_plan` | Define a new data collection plan | `E134.DefinePlan` |
| `eda_activate_plan` | Activate a defined DCP | `E134.ActivatePlan` |
| `eda_deactivate_plan` | Deactivate an active DCP | `E134.DeactivatePlan` |
| `eda_delete_plan` | Delete a defined DCP | `E134.DeletePlan` |
| `eda_list_defined_plans` | List all defined plan IDs | `E134.GetDefinedPlanIds` |
| `eda_list_active_plans` | List all active plan IDs | `E134.GetActivePlanIds` |
| `eda_get_plan_definition` | Retrieve full plan definition | `E134.GetPlanDefinition` |
| `eda_get_current_exceptions` | Get currently set exceptions | `E134.GetCurrentSetExceptions` |
| `eda_get_equipment_time` | Get current equipment datetime | `E134.GetCurrentDateTime` |

#### 4.4.4 Monitoring & Streaming Tools

| Tool Name | Description | Mapped EDA Operations |
|---|---|---|
| `eda_subscribe_data` | Start streaming collected data from active plans | `E134.DataCollectionUsageStream` |
| `eda_subscribe_notifications` | Subscribe to DCP lifecycle notifications | `E134.DataCollectionNotificationUsageStream` |
| `eda_subscribe_metadata_changes` | Subscribe to metadata revision notifications | `E125.EquipmentMetadataNotificationUsageStream` |

### 4.5 MCP Resource Design

In addition to tools, the MCP server exposes EDA data as MCP resources for context-loading scenarios:

| Resource URI | Description |
|---|---|
| `eda://equipment/structure` | Current equipment hierarchy as structured data |
| `eda://equipment/parameters` | Full parameter catalog |
| `eda://equipment/parameters/{name}/value` | Current value of a specific parameter |
| `eda://equipment/state-machines` | State machine definitions and current states |
| `eda://equipment/exceptions/current` | Currently active exceptions |
| `eda://plans/defined` | List of defined data collection plans |
| `eda://plans/active` | List of active data collection plans |

### 4.6 Session Lifecycle Management

The MCP server manages EDA sessions transparently:

1. **Auto-connect on first tool call**: If no session exists when a tool is invoked, automatically establish one.
2. **Session keep-alive**: Maintain session ping via `SessionUsageStream` in the background.
3. **Graceful disconnect**: Close the EDA session when the MCP server shuts down.
4. **Reconnection**: Detect lost connections and re-establish sessions automatically.
5. **Multi-equipment support**: Allow configuration of multiple equipment endpoints; tools accept an optional `equipment_id` parameter to target a specific device.

### 4.7 Data Transformation

EDA gRPC responses use protobuf message types that are complex and nested. The MCP server transforms these into AI-friendly JSON representations:

- `ParameterValueType` → flattened JSON with `name`, `value`, `type`, `unit`, `timestamp`
- Equipment structure → nested JSON tree with node names, types, and children
- DCP reports → tabular JSON with parameter names, values, and collection timestamps
- Error types → standardized error objects with code and description

### 4.8 Configuration

```yaml
mcp_server:
  transport: "stdio"           # or "sse", "streamable-http"
  port: 8080                    # for HTTP-based transports

equipment_connections:
  - id: "equip-001"
    host: "localhost"
    port: 50051
    tls: false
    auto_connect: true
    session:
      notification_destination: "CLIENT"
      operational_destination: "CLIENT"
      ping_interval_seconds: 30

logging:
  level: "INFO"
  format: "json"
```

### 4.9 Implementation Phases

**Phase 1 — MCP Skeleton:**
MCP server scaffold with stdio transport. Connection/session tools (`eda_connect`, `eda_disconnect`, `eda_health_check`).

**Phase 2 — Metadata Tools:**
Equipment model and metadata query tools. Resource endpoints for equipment structure and parameters.

**Phase 3 — Data Collection Tools:**
DCP management tools. Parameter value reading. Plan lifecycle.

**Phase 4 — Streaming & Monitoring:**
Bidirectional streaming integration for real-time data, notifications, and metadata change subscriptions.

## 5. Part 3 — AI Agent Framework (Conceptual)

### 5.1 Objective

Explore building autonomous AI agents that can directly interact with EDA-compatible equipment using LangChain or other agent frameworks. Unlike the MCP approach (Part 2) where the AI client drives tool invocations, this part envisions agents that can autonomously plan multi-step EDA interactions, maintain conversational context about equipment state, and execute complex analysis workflows.

### 5.2 Motivation

While the MCP service layer (Part 2) enables any MCP-compatible AI client to call EDA tools, it relies on the AI client to orchestrate multi-step workflows. An agent framework allows:

- **Autonomous planning**: The agent decides which EDA calls to make and in what order based on a high-level goal (e.g., "investigate why wafer defects increased on chamber 3").
- **Stateful reasoning**: The agent maintains context across multiple EDA interactions within a single investigation.
- **Chain-of-thought analysis**: Combine EDA data retrieval with analytical reasoning in a single pipeline.
- **Reusable workflows**: Define common equipment interaction patterns as agent tools or chains.

### 5.3 Candidate Frameworks

| Framework | Strengths | Considerations |
|---|---|---|
| LangChain / LangGraph | Mature ecosystem, tool abstraction, graph-based workflows | Complexity; Python-native |
| CrewAI | Multi-agent collaboration, role-based design | Higher-level abstraction; less control |
| AutoGen | Multi-agent conversation, code execution | Microsoft ecosystem |
| Custom (LLM + Tool loop) | Full control, minimal dependencies | More development effort |

### 5.4 Conceptual Architecture

```
┌────────────────────────────────────────────────────────┐
│                    EDA AI Agent                         │
│                                                        │
│  ┌──────────────┐  ┌────────────────┐  ┌────────────┐  │
│  │  LLM Engine  │  │  Agent State   │  │  Memory /  │  │
│  │  (Claude,    │  │  (Equipment    │  │  History   │  │
│  │   GPT, etc.) │  │   context,     │  │            │  │
│  │              │  │   session)     │  │            │  │
│  └──────┬───────┘  └───────┬────────┘  └─────┬──────┘  │
│         │                  │                 │          │
│  ┌──────┴──────────────────┴─────────────────┴───────┐  │
│  │              Tool / Action Layer                   │  │
│  │                                                    │  │
│  │  ┌─────────────┐ ┌──────────────┐ ┌─────────────┐ │  │
│  │  │ EDA Tools   │ │ Analysis     │ │ Reporting   │ │  │
│  │  │ (reuse from │ │ Tools        │ │ Tools       │ │  │
│  │  │  Part 2)    │ │ (pandas,     │ │ (charts,    │ │  │
│  │  │             │ │  numpy, SPC) │ │  summaries) │ │  │
│  │  └──────┬──────┘ └──────────────┘ └─────────────┘ │  │
│  └─────────┼─────────────────────────────────────────┘  │
└────────────┼────────────────────────────────────────────┘
             │ gRPC (via EDA client from Part 2)
   ┌─────────┴──────────┐
   │  EDA Equipment     │
   │  (or Simulator)    │
   └────────────────────┘
```

### 5.5 Example Agent Workflows

**Equipment Health Check Agent:**
1. Connect to equipment and discover interfaces
2. Retrieve equipment structure and active exceptions
3. Read key performance parameters
4. Analyze parameter trends against normal baselines
5. Generate a health summary report

**Root Cause Analysis Agent:**
1. Receive a problem statement (e.g., "particle count is elevated")
2. Identify relevant parameters and equipment nodes
3. Create and activate a focused data collection plan
4. Collect data over a monitoring window
5. Correlate parameters to identify contributing factors
6. Generate a root-cause hypothesis with supporting data

**SPC Monitoring Agent:**
1. Define data collection plans for critical parameters
2. Continuously collect parameter values
3. Apply Statistical Process Control rules (Western Electric, Nelson)
4. Alert on out-of-control conditions with context

### 5.6 Integration with Part 2

The agent framework layer reuses the EDA gRPC client code developed in Part 2. Rather than duplicating the gRPC integration, the agent wraps the same tool functions as LangChain tools or uses the MCP client SDK to connect to the Part 2 MCP server as a tool provider.

### 5.7 Status

Part 3 is currently in the conceptual design phase. Implementation will begin after Parts 1 and 2 reach a functional baseline. Key decisions (framework selection, specific agent patterns, LLM provider) will be made based on learnings from the first two parts.

## 6. Cross-Cutting Concerns

### 6.1 Proto File Management

All `.proto` files are maintained in the `protos/` directory. The project uses the following SEMI standard proto definitions:

| File | Standard | Role |
|---|---|---|
| `semi_e179-1225.proto` | SEMI E179 | Common data types, value representations |
| `semi_e120-02-1225.proto` | SEMI E120 | Equipment model structure |
| `semi_e125-02-1225.proto` | SEMI E125 | Equipment metadata services |
| `semi_e132-02-1225.proto` | SEMI E132 | Session management, security, discovery |
| `semi_e134-02-1225.proto` | SEMI E134 | Data collection services |

Proto compilation generates Python modules for both message types and gRPC service stubs/servicers.

### 6.2 Error Handling

All EDA gRPC responses include error information via `oneof error_information` patterns. The system must:

- Map EDA `ErrorType` to structured error responses in both MCP and agent contexts.
- Handle `UnauthorizedOperationType` by triggering re-authentication or reporting permission issues.
- Surface errors clearly to the AI layer so the LLM can reason about failures and retry or adjust.

### 6.3 Security Considerations

- **Session authentication**: E132 provides ACL-based security with hashed session IDs and salt-based password management. The simulator implements a simplified version; production deployments must implement full E132 security.
- **TLS**: gRPC channels should support TLS for production use. The simulator defaults to insecure channels for development.
- **MCP transport security**: When using SSE or Streamable HTTP transport, apply standard API security practices (authentication tokens, HTTPS).

### 6.4 Logging & Observability

- Structured logging (JSON format) across all components.
- Log all gRPC calls with request/response summaries (not full payloads for performance).
- MCP tool invocations logged with parameters and results.
- Configurable log levels per component.

### 6.5 Testing Strategy

- **Unit tests**: Individual gRPC servicer methods, data transformations, simulation logic.
- **Integration tests**: MCP server ↔ EDA Simulator end-to-end tool invocations.
- **Scenario tests**: Run simulation scenarios and verify AI agent behavior.
- **Proto compatibility tests**: Ensure generated code matches expected service interfaces.

## 7. Project Structure (Proposed)

```
eda-ai-project/
├── protos/                          # SEMI EDA proto definitions
│   ├── semi_e179-1225.proto
│   ├── semi_e120-02-1225.proto
│   ├── semi_e125-02-1225.proto
│   ├── semi_e132-02-1225.proto
│   └── semi_e134-02-1225.proto
├── docs/                            # Project documentation
│   └── eda&ai-technical-requirements-document.md
├── pdfs/                            # SEMI standard reference PDFs
├── simulator/                       # Part 1 — EDA Server Simulator
│   ├── generated/                   # Auto-generated protobuf Python code
│   ├── services/                    # gRPC servicer implementations
│   │   ├── e132_session.py
│   │   ├── e132_security.py
│   │   ├── e132_discovery.py
│   │   ├── e125_metadata.py
│   │   └── e134_data_collection.py
│   ├── model/                       # Equipment model store
│   │   ├── equipment_store.py
│   │   └── config_loader.py
│   ├── simulation/                  # Simulation engine
│   │   ├── parameter_simulator.py
│   │   ├── event_generator.py
│   │   └── scenario_runner.py
│   ├── config/                      # Equipment configuration files
│   │   └── default_equipment.yaml
│   ├── server.py                    # Main server entry point
│   └── requirements.txt
├── mcp-server/                      # Part 2 — MCP Service
│   ├── tools/                       # MCP tool definitions
│   │   ├── connection_tools.py
│   │   ├── metadata_tools.py
│   │   ├── data_collection_tools.py
│   │   └── monitoring_tools.py
│   ├── resources/                   # MCP resource definitions
│   ├── eda_client/                  # EDA gRPC client wrapper
│   │   ├── session_manager.py
│   │   ├── metadata_client.py
│   │   └── data_collection_client.py
│   ├── transforms/                  # Protobuf → JSON transformations
│   ├── config/                      # MCP server configuration
│   │   └── default_config.yaml
│   ├── server.py                    # MCP server entry point
│   └── requirements.txt
├── agent/                           # Part 3 — AI Agent (conceptual)
│   ├── tools/                       # LangChain tool wrappers
│   ├── agents/                      # Agent definitions
│   ├── chains/                      # Reusable analysis chains
│   └── notebooks/                   # Exploration notebooks
└── tests/                           # Test suite
    ├── test_simulator/
    ├── test_mcp_server/
    └── test_integration/
```

## 8. Milestones & Roadmap

| Milestone | Scope | Dependencies |
|---|---|---|
| M1 — Proto Build | Compile all proto files, verify generated Python code | None |
| M2 — Simulator Foundation | E132 session management, E132 interface discovery, basic equipment model | M1 |
| M3 — Simulator Metadata | E125 metadata services fully operational | M2 |
| M4 — Simulator Data Collection | E134 DCP lifecycle, parameter value reading | M3 |
| M5 — MCP Server Foundation | MCP scaffold, connection/session tools, end-to-end with simulator | M2 |
| M6 — MCP Metadata & Data Tools | Full metadata and data collection tool set | M3, M4 |
| M7 — Simulation Richness | Dynamic parameter simulation, events, scenarios | M4 |
| M8 — MCP Streaming | Real-time data and notification subscriptions | M6, M7 |
| M9 — Agent Exploration | LangChain integration proof-of-concept | M6 |
| M10 — Agent Workflows | Multi-step autonomous agent workflows | M8, M9 |

## 9. Open Questions

1. **Multi-equipment orchestration**: Should the MCP server support simultaneous connections to multiple pieces of equipment? If so, how should AI tool calls disambiguate target equipment?
2. **Streaming data buffering**: For bidirectional gRPC streams, how should the MCP server buffer and serve streaming data to AI clients that use request-response patterns?
3. **Agent framework selection**: LangChain vs. LangGraph vs. lighter-weight custom approach — to be decided after Part 1 & 2 prototyping.
4. **Historical data persistence**: Should the simulator or MCP server persist collected data to a time-series database for historical analysis, or keep everything in memory?
5. **Equipment model complexity**: How detailed should the simulated equipment model be? Minimal (one module, a few parameters) or realistic (full CVD/etch tool hierarchy)?
