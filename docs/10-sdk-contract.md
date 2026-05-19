# Part 10 - Language-Neutral SDK Contract

> **Document set navigation:**
> - [00-overview.md](00-overview.md) - Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) - Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) - Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) - Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) - Part 4: AI Agent Framework
> - [05-runtime-contracts.md](05-runtime-contracts.md) - Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) - Data Contract
> - [07-governance-contract.md](07-governance-contract.md) - Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) - Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) - SEMI Conformance Matrix
> - **10-sdk-contract.md** - Language-Neutral SDK Contract *(this file)*
> - [11-web-demo-apps.md](11-web-demo-apps.md) - Demo Web Applications

## 12.1 Objective

This document defines the language-neutral SDK contract for all EDA SDK implementations.

Python, C#, C++, and future language SDKs may use different runtime libraries, async models, storage clients, and type systems. They must expose equivalent domain behavior, error semantics, governance integration, runtime recovery, data contracts, compatibility profiles, and conformance evidence.

The Python `eda-sdk` is the first reference implementation. It is not the normative source for C# or C++ internals.

## 12.2 Contract vs Implementation

| Layer | Normative? | Description |
|---|---:|---|
| SEMI proto files | Yes | Source of gRPC service and message shape |
| Runtime contract | Yes | Session, DCP projection, Consumer stream, ack, ordering, replay |
| Data contract | Yes | Domain records, identity keys, timestamps, quality, query guarantees |
| Governance contract | Yes | Policy, approval, rate limit, audit semantics |
| Compatibility profile | Yes | Strict, simulator, vendor, and local development behavior |
| SEMI conformance matrix | Yes | Required service/RPC/test evidence |
| Python package layout | No | Reference implementation detail |
| Python dataclasses/pydantic | No | Python-specific domain type representation |
| Python asyncio model | No | Python-specific concurrency model |

## 12.3 Required SDK Components

Every language SDK implementation provides:

| Component | Required Responsibility |
|---|---|
| Service facade | High-level EDA domain operations |
| Governed facade | Policy-enforcing wrapper for AI-facing and automation-facing callers |
| EDA Client | E132 session, E125 metadata, E134 data collection management |
| EDA Consumer | E132/E125/E134 Consumer services when the language runtime supports hosting gRPC servers |
| Runtime state manager | Session state, DCP projection, reconnect, reconciliation |
| Data store adapter | Stable persistence port; Phase 1 may use in-memory history, later phases add durable queue, hot cache, query store integration, replay |
| Credential/TLS providers | Secrets, certificate material, mTLS policy |
| Compatibility profile engine | Strict standard, simulator extension, vendor compatibility, local development |
| Domain model layer | Language-native representation of the data contract |
| Error mapper | Standardized SDK errors and warnings |
| Conformance test harness | Evidence for the SEMI conformance matrix |

If a target language cannot host a Consumer server in a deployment profile, that limitation must be declared as a profile constraint.

## 12.4 Public Service Surface

All SDKs expose equivalent operations. Names may follow language conventions, but semantics must match.

### Connection and Session

| Operation | Semantics |
|---|---|
| `connect` | Establish authenticated E132 session and prepare Consumer route if configured |
| `disconnect` | Close session and shutdown streams/channels for equipment |
| `health_check` | Call `IsEquipmentServerAlive` |
| `get_equipment_info` | Return equipment identity and authentication challenge metadata where applicable |
| `discover_interfaces` | Call E132 `GetInterfaces` |
| `list_connections` | Return configured/active equipment states |
| `rotate_acl_password` | Call `ChangeACLPassword` using credential provider |

### Metadata

| Operation | Semantics |
|---|---|
| `get_equipment_structure` | Return full E120 equipment tree |
| `get_node_descriptions` | Return E125 node descriptions |
| `get_parameters` | Return parameter definitions |
| `get_state_machines` | Return state machine definitions |
| `get_events` | Return simple event definitions |
| `get_exceptions` | Return exception definitions |
| `get_type_definitions` | Return custom type definitions |
| `get_units` | Return unit definitions |

### Data Collection

| Operation | Semantics |
|---|---|
| `read_parameters` | Call E134 `GetParameterValues` |
| `define_plan` | Define standard E134 `DataCollectionPlanType` |
| `activate_plan` | Activate DCP and update projection |
| `deactivate_plan` | Deactivate DCP and update projection |
| `delete_plan` | Delete DCP and update projection |
| `list_defined_plans` | Call `GetDefinedPlanIds` |
| `list_active_plans` | Call `GetActivePlanIds` |
| `get_plan_definition` | Return standard E134 plan definition |
| `get_current_performance_status` | Call `GetCurrentPerformanceStatus` |
| `get_current_exceptions` | Call `GetCurrentSetExceptions` |
| `get_equipment_time` | Call `GetCurrentDateTime` |

### Query

| Operation | Semantics |
|---|---|
| `query_collected_data` | Return stored `DataRecord` values |
| `query_events` | Return stored `EventRecord` values |
| `query_exceptions` | Return stored `ExceptionRecord` values |
| `query_notifications` | Return stored `NotificationRecord` values |
| `get_consumer_status` | Return Consumer stream and ingestion state |

## 12.5 Domain Model Requirements

Language SDKs use language-native types, but must preserve:

- stable field names when serialized to JSON;
- nullable/optional semantics for missing standard fields;
- typed parameter values;
- equipment and ingestion timestamps;
- quality markers;
- identity keys;
- profile labels for extensions;
- SDK projection confidence.

Examples:

| Contract Model | Python | C# | C++ |
|---|---|---|---|
| `EquipmentNode` | dataclass or pydantic model | record/class | struct/class |
| `ParameterValue` | union/typed value object | discriminated record or class hierarchy | variant-backed value type |
| `PlanDefinition` | dataclass wrapping E134 semantics | record/class | struct/class |
| `DataRecord` | dataclass or pydantic model | record/class | struct/class |
| SDK errors | exception classes | exception classes / result errors | exception classes / status result |

## 12.6 Concurrency and Lifecycle

Each language chooses its native async model:

| Language | Recommended Model |
|---|---|
| Python | `asyncio` + `grpc.aio` |
| C# | `Task`/`async` + `Grpc.Net.Client` / ASP.NET Core gRPC hosting |
| C++ | gRPC C++ async/callback API with explicit resource ownership |

Regardless of runtime model, SDKs must:

- provide cancellation and timeout control;
- close gRPC channels and Consumer servers cleanly;
- prevent write operations while affected equipment is in unresolved recovery;
- reconcile DCP projection after reconnect or unknown mutation outcome;
- Phase 1 may acknowledge Consumer ingestion after in-memory history acceptance;
- later durable profiles must never acknowledge Consumer ingestion before durable queue acceptance.

## 12.7 Storage Contract

The storage implementation can vary by language. Each SDK must implement the [Data Contract](06-data-contract.md):

- durable queue before hot cache visibility;
- idempotent replay;
- query-store abstraction;
- duplicate suppression by record identity;
- quality marker preservation;
- equipment-time and received-time query semantics.

Phase 1 Python uses an in-memory history implementation behind the SDK persistence port. InfluxDB + SQLite is the planned durable reference implementation for later phases. C# or C++ implementations may use equivalent storage libraries if the public query behavior remains compatible.

## 12.8 Governance Contract

Every production-facing SDK exposes a governed facade equivalent to `GovernedEdaService`.

Language-specific names may differ, but the facade must:

- evaluate policy before SDK execution;
- support approval tokens;
- enforce rate limits and workflow budgets;
- write governance audit events;
- preserve E132 authorization as equipment authority;
- return equivalent policy errors across languages.

## 12.9 Compatibility and Conformance

Every SDK implementation must:

- load a compatibility profile per equipment connection;
- expose generated proto version information where available;
- run the SEMI conformance matrix for supported profiles;
- label simulator or vendor extensions;
- keep SDK projection states separate from SEMI enum/message semantics.

## 12.10 Implementation Guidance

The Python reference implementation should drive early validation of this contract. C# and C++ implementations should be planned as peer SDKs, not wrappers over Python.

Recommended repository layout:

```text
sdks/
  contract/          # Shared schemas, examples, conformance fixtures
  python/            # Python reference implementation
  csharp/            # Future C# implementation
  cpp/               # Future C++ implementation
```

Shared conformance fixtures should include:

- proto descriptor version checks;
- request/response golden files;
- DCP projection event sequences;
- replay and duplicate suppression scenarios;
- governance decision examples;
- compatibility profile examples.
