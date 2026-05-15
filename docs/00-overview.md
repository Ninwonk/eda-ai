# EDA & AI Integration — Technical Requirements Document

> **Document set navigation:**
> - **00-overview.md** — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones *(this file)*
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: EDA SDK
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)

## 1. Background

Semiconductor equipment exposes large amounts of operational data through the SEMI Equipment Data Acquisition (EDA) family of standards. These standards define gRPC-based interfaces for equipment metadata, session management, data collection, and security — providing a structured way for host systems to discover equipment capabilities, read parameters, subscribe to events, and collect manufacturing data.

The goal of this project is to bridge SEMI EDA with modern AI capabilities so that AI agents can directly interact with EDA-compatible equipment. This unlocks use cases such as intelligent equipment monitoring, automated root-cause analysis, predictive maintenance, and natural-language-driven data queries — all grounded in real-time equipment data.

### Project Positioning

This project is an **EDA Simulator + AI Integration Validation Platform** — a development and verification environment for exploring how AI agents interact with SEMI EDA interfaces. It is **not** a production-grade EDA application.

Key characteristics of the current scope:

- The EDA server is a **simulator**, not a real equipment adapter.
- E132 security is simplified (basic ACL, no TLS by default, no certificate management).
- E90 (Substrate Tracking) and E116 (EPT) are deferred.
- Manufacturing context (lot/carrier/slot/wafer/substrate/die tracing) is limited to PJ/CJ/RCID/StepID.
- Agent-level permission boundaries, audit logging, and approval workflows are not yet implemented.

**Production Hardening Roadmap** (out of current scope, to be addressed before connecting to real equipment):

| Area | Gap | Required Work |
|---|---|---|
| Security & Auth | Simplified ACL, no TLS | Full E132 security, mTLS, certificate rotation, credential vault |
| Manufacturing Context | Limited PJ/CJ/RCID/StepID | E90 Substrate Tracking, E116 EPT, full lot/carrier/wafer/die tracing |
| Agent Governance | No permission model | Read/write tool separation, approval workflows, rate limiting, audit trail |
| Data Integrity | Single-type `value` field | InfluxDB field type separation, dual timestamps, data quality markers |
| Compliance | No formal validation | E164 conformance test suite, interoperability testing with real equipment |

The project is divided into four parts:

- **Part 1 — EDA Server Simulator**: A Python-based simulator that implements the EDA gRPC services, enabling development and testing without physical equipment. → See [01-eda-server-simulator.md](01-eda-server-simulator.md)
- **Part 2 — EDA SDK**: A protocol-agnostic Python SDK that encapsulates EDA Client, Consumer, and data storage logic as a standalone package. → See [02-eda-sdk.md](02-eda-sdk.md)
- **Part 3 — MCP Adapter**: A thin MCP adapter layer on top of the SDK that maps MCP tool calls and resource reads into SDK method invocations. → See [03-mcp-adapter.md](03-mcp-adapter.md)
- **Part 4 — AI Agent Framework (Conceptual)**: An exploration of directly building EDA-aware agents using LangChain or other agent frameworks. → See [04-ai-agent-framework.md](04-ai-agent-framework.md)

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

- **SEMI E164** — EDA Common Metadata. Specifies naming conventions (CamelCase), forbidden empty values, state-machine event ID format, and mandatory metadata for standard objects (E30 ControlState, E40 ProcessJob, E87 LoadPort, E94 ControlJob, E157 Module Process Tracking). The simulator's metadata model conforms to E164 requirements — see [01-eda-server-simulator.md §3.4.5](01-eda-server-simulator.md#345-e164-compliance--common-metadata-guidelines).
- **SEMI E178** — EDA Interface Discovery. Referenced for understanding how equipment advertises available interfaces.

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
│   ├── 00-overview.md               # Background, Standards, Cross-Cutting
│   ├── 01-eda-server-simulator.md   # Part 1 requirements
│   ├── 02-eda-sdk.md                # Part 2 requirements (EDA SDK)
│   ├── 03-mcp-adapter.md            # Part 3 requirements (MCP Adapter)
│   └── 04-ai-agent-framework.md     # Part 4 requirements (AI Agent)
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
├── eda-sdk/                         # Part 2 — EDA Business SDK (protocol-agnostic)
│   ├── eda_sdk/
│   │   ├── __init__.py              # Public API: EdaService, load_config
│   │   ├── service.py               # Service Façade (high-level async API)
│   │   ├── client/                  # EDA Client module (gRPC client)
│   │   │   ├── session_manager.py   # E132 session lifecycle
│   │   │   ├── metadata_client.py   # E125 metadata queries
│   │   │   └── data_collection_client.py  # E134 DCP management
│   │   ├── consumer/                # EDA Consumer module (gRPC server)
│   │   │   ├── consumer_server.py   # Consumer gRPC server entry point
│   │   │   ├── e134_consumer.py     # E134DataCollectionConsumer servicer
│   │   │   ├── e132_consumer.py     # E132SessionConsumer servicer
│   │   │   └── e125_consumer.py     # E125EquipmentMetadataConsumer servicer
│   │   ├── store/                   # Data Store (InfluxDB + hot cache)
│   │   │   ├── influxdb_store.py    # InfluxDB write/query wrapper
│   │   │   └── hot_cache.py         # In-memory hot cache
│   │   ├── models/                  # Domain model classes (dataclasses)
│   │   │   ├── equipment.py         # EquipmentNode, ParameterDef, etc.
│   │   │   ├── session.py           # SessionInfo, ConnectionStatus
│   │   │   └── data.py              # DataRecord, EventRecord, etc.
│   │   └── transforms/              # Protobuf ↔ domain model converters
│   │       ├── e120_transforms.py
│   │       ├── e125_transforms.py
│   │       ├── e132_transforms.py
│   │       └── e134_transforms.py
│   ├── config/
│   │   └── default_config.yaml      # Default SDK configuration
│   ├── pyproject.toml               # Package metadata
│   └── requirements.txt
├── mcp-server/                      # Part 3 — MCP Adapter (thin shell)
│   ├── tools/                       # MCP tool registrations
│   │   ├── connection_tools.py      # → EdaService.connect/disconnect/...
│   │   ├── metadata_tools.py        # → EdaService.get_structure/params/...
│   │   ├── data_collection_tools.py # → EdaService.define_plan/activate/...
│   │   └── data_query_tools.py      # → EdaService.query_collected_data/...
│   ├── resources/                   # MCP resource registrations
│   ├── config/                      # MCP-specific configuration
│   │   └── default_config.yaml
│   ├── server.py                    # MCP server entry point
│   └── requirements.txt             # mcp SDK + eda-sdk dependency
├── agent/                           # Part 4 — AI Agent (imports eda-sdk directly)
│   ├── tools/                       # LangChain tool wrappers → EdaService
│   ├── agents/                      # Agent definitions
│   ├── chains/                      # Reusable analysis chains
│   └── notebooks/                   # Exploration notebooks
└── tests/                           # Test suite
    ├── test_eda_sdk/                # SDK unit tests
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
| M5 — SDK Foundation | `eda-sdk` package scaffold, domain models, EDA Client with E132 session lifecycle | M2 |
| M6 — SDK Metadata & Data Collection | E125 metadata + E134 DCP management in SDK Client module | M3, M4 |
| M7 — Simulation Richness | Dynamic parameter simulation, events, scenarios | M4 |
| M8 — SDK Consumer & Data Store | Consumer gRPC server, InfluxDB integration, data query methods | M6, M7 |
| M9 — MCP Adapter | MCP tool/resource registration, end-to-end with Simulator ↔ SDK ↔ MCP | M8 |
| M10 — Agent Exploration | LangChain integration importing eda-sdk directly | M6 |
| M11 — Agent Workflows | Multi-step autonomous agent workflows | M8, M10 |
