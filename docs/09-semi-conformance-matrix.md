# Part 9 - SEMI Conformance Matrix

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
> - **09-semi-conformance-matrix.md** - SEMI Conformance Matrix *(this file)*
> - [10-sdk-contract.md](10-sdk-contract.md) - Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) - Demo Web Applications

## 11.1 Objective

This document is the standard-by-standard checklist used to verify that the simulator, SDK, MCP adapter, and agent-facing governance stay aligned with the selected SEMI EDA freeze/version set.

The matrix is not a legal certification claim. It is an engineering acceptance checklist for implementation, tests, and profile-specific behavior.

All language SDK implementations must satisfy the required SDK rows through the shared SDK contract in [10-sdk-contract.md](10-sdk-contract.md). The Python SDK is the initial reference implementation, not the only implementation target.

## 11.2 Selected Freeze Set

The project baseline uses the following local standard artifacts:

| Standard | Local PDF | Proto File | Role |
|---|---|---|---|
| SEMI E179-1225 | `SEMI-E179` reference through proto | `semi_e179-1225.proto` | Common data types |
| SEMI E120-1225 / E120.2-1225 | `SEMI-E120-00-1225`, `SEMI-E120-02-1225` | `semi_e120-02-1225.proto` | Common Equipment Model and protobuf mapping |
| SEMI E125-1225 / E125.2-1225 | `SEMI-E125-00-1225`, `SEMI-E125-02-1225` | `semi_e125-02-1225.proto` | Equipment self-description and metadata services |
| SEMI E132-1225 / E132.2-1225 | `SEMI-E132-00-1225`, `SEMI-E132-02-1225` | `semi_e132-02-1225.proto` | Equipment client authentication, authorization, session, Consumer confirmation, interface discovery |
| SEMI E134-1225 / E134.2-1225 | `SEMI-E134-00-1225`, `SEMI-E134-02-1225` | `semi_e134-02-1225.proto` | Data collection management and Consumer data collection |
| SEMI E164-0414 reapproved 0721 | `SEMI-E164-00-0414 (Reapproved 0721)` | N/A | EDA common metadata rules |
| SEMI E178-1125 | `SEMI-E178-00-1125` | N/A | EDA freeze/version set guide |

Implementation code must expose the active `semi_standard_information` values from generated proto descriptors where available.

## 11.3 Conformance Status Legend

| Status | Meaning |
|---|---|
| `Required` | Must be implemented for the production baseline |
| `Profiled` | Behavior varies by compatibility profile |
| `Deferred` | Explicitly out of initial scope |
| `Extension` | Project feature outside the SEMI message shape |
| `Evidence Needed` | Design exists, but implementation/test evidence must be added |

## 11.4 E120 / E120.2 Matrix

| Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| CEM root structure | Represent equipment through E120 `EquipmentElementType` and specialized equipment/module/subsystem/material/logical/execution/software module structures | Required | Simulator equipment model tests |
| Protobuf inheritance mapping | Respect E120.2 oneof patterns and comments where proto uses base `EquipmentElementType` for specialized subclasses | Required | Proto transform tests |
| Stable node identity | Preserve UID/name/description and generate stable SDK `node_id` for query/storage use | Required | SDK transform tests |
| Extensions | Treat project-specific equipment metadata as extensions, not as standard E120 fields | Profiled | `simulator_extended` profile tests |

## 11.5 E125 / E125.2 Matrix

| RPC / Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| `GetUnits` | Return E179 unit definitions exposed by equipment metadata | Required | Service/RPC test |
| `GetTypeDefinitions` | Return custom type definitions | Required | Service/RPC test |
| `GetStateMachines` | Return state machine definitions and associated metadata | Required | Service/RPC test |
| `GetSEMIObjTypes` | Return SEMI object type definitions and references | Required | Service/RPC test |
| `GetExceptions` | Return exception definitions | Required | Service/RPC test |
| `GetParameters` | Return parameter definitions with units, type, constraints, and transient nature where available | Required | Service/RPC test |
| `GetSimpleEvents` | Return event definitions | Required | Service/RPC test |
| `GetEquipmentStructure` | Return full E120 equipment structure | Required | Service/RPC test |
| `GetEquipmentNodeDescriptions` | Return node descriptions for requested nodes | Required | Service/RPC test |
| `GetLatestRevision` | Return current metadata revision | Required | Service/RPC test |
| `NotifyOnRevisions` | Allow client to request revision notifications | Required | Stream/revision test |
| `EquipmentMetadataNotificationUsageStream` | Client-side notification stream | Required | Stream test |
| `ConsumerEquipmentMetadataNotificationUsageStream` | Consumer-side notification stream opened by equipment | Required | Consumer stream test |
| Error mapping | Preserve standard `ErrorType` and `UnauthorizedOperationType` behavior | Required | Negative tests |

## 11.6 E132 / E132.2 Matrix

| RPC / Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| `GetEquipmentInformation` | Return salt and challenge token for authentication | Required | Auth flow test |
| `EstablishSession` | Accept equipment/client IDs, challenge hash, E132 operational/notification destinations, and endpoint | Required | Session test |
| `CloseSession` | Close session by ID with standard error mapping | Required | Session test |
| `ChangeACLPassword` | Change ACL password using standard request shape | Required | Security test |
| `IsEquipmentServerAlive` | Return equipment liveness | Required | Health test |
| `InitiateChangeSessionEndpoint` | Support endpoint change or profile-specific rejection | Profiled | Session endpoint test |
| `SessionUsageStream` | Maintain session ping and session notifications | Required | Stream test |
| `E132SecurityAdmin` RPCs | ACL, privilege, active-session, max-session, ping-setting, salt administration | Required | Security admin tests |
| `E132SessionConsumer.ConfirmConnection` | Treat as empty-message reachability check; do not infer identity from payload | Required | Consumer confirmation test |
| `ConsumerSessionUsageStream` | Consumer session notifications and ping stream | Required | Stream test |
| `E132InterfaceDiscovery.GetInterfaces` | Advertise supported EDA interfaces and versions without requiring a session | Required | Discovery test |
| mTLS identity | Validate from TLS channel and local registry, not from `ConfirmConnection` payload | Profiled | Security profile tests |

## 11.7 E134 / E134.2 Matrix

| RPC / Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| `DefinePlan` | Accept standard `DataCollectionPlanType` with plan name, plan ID, buffer time, persistence, description, and repeated `RequestType` | Required | DCP CRUD test |
| `RequestType` model | Support event, exception, trace, and cached-data request shapes according to proto/profile | Required | Transform tests |
| Routing | Resolve operational and notification routing from E132 session destinations, not from DCP definition | Required | Session/DCP integration test |
| `GetDefinedPlanIds` | Return defined plan IDs | Required | DCP CRUD test |
| `GetPlanDefinition` | Return standard plan definition | Required | DCP CRUD test |
| `ActivatePlan` | Activate standard DCP and emit activation notification | Required | DCP lifecycle test |
| `GetActivePlanIds` | Return active plan IDs | Required | DCP lifecycle test |
| `DeactivatePlan` | Deactivate plan and emit deactivation notification | Required | DCP lifecycle test |
| `DeletePlan` | Delete plan and emit deletion notification | Required | DCP lifecycle test |
| `GetParameterValues` | Return current values for `ParameterRequestType` | Required | Parameter read test |
| `GetObjTypeInstanceIds` | Return object type instances for requested source/object type | Required | ObjType test |
| `GetObjTypeAttributes` | Return object type attributes | Required | ObjType test |
| `GetCurrentPerformanceStatus` | Return `PerformanceStatusType` with threshold flag, active plans, jobs, and affected systems | Required | Performance test |
| `GetCurrentDateTime` | Return equipment current time | Required | Time test |
| `GetCurrentSetExceptions` | Return current set exceptions | Required | Exception test |
| `DataCollectionUsageStream` | Client-side operational data stream | Required | Stream test |
| `DataCollectionNotificationUsageStream` | Client-side DCP notification stream | Required | Stream test |
| `ConsumerDataCollectionUsageStream` | Consumer-side operational data stream opened by equipment | Required | Consumer stream test |
| `ConsumerDataCollectionNotificationUsageStream` | Consumer-side DCP notification stream opened by equipment | Required | Consumer stream test |
| DCP hibernation | Use standard `DCPHibernationType` notification where performance model triggers hibernation | Required | Hibernation test |
| SDK projection states | Keep `ACTIVATING`, `UNKNOWN`, and similar SDK states as local projections, not SEMI enum values | Extension | Runtime contract tests |

## 11.8 E164 Matrix

| Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| Naming | Enforce E164 naming conventions for standard metadata where applicable | Required | Metadata validation test |
| Required standard objects | Model relevant E30/E40/E87/E94/E157 objects for the selected hybrid bonding simulator scope | Required | Equipment model validation |
| State machine event ID format | Generate state-machine transition event IDs in E164 canonical format | Required | Event validation test |
| Empty value rules | Reject or flag forbidden empty standard metadata values | Required | Metadata validation test |
| Scope boundaries | Mark E90 and E116 as deferred extensions unless implemented | Deferred | Profile checklist |

## 11.9 E178 Matrix

| Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| Freeze/version set | Document the selected compatible standard version set | Required | This document |
| Runtime validation | Compare generated proto descriptor versions with configured freeze set | Evidence Needed | SDK startup test |
| Cross-language SDKs | Run required conformance cases against every supported language SDK | Evidence Needed | Shared conformance harness |
| Interface discovery | Do not attribute interface discovery to E178; use E132 `GetInterfaces` | Required | Documentation and discovery tests |

## 11.10 Adapter and Governance Conformance

Adapters do not change SEMI behavior. They must preserve SDK domain semantics and expose profile-labeled extensions clearly.

| Area | Required Behavior | Status | Evidence |
|---|---|---|---|
| MCP adapter | Map tools/resources to governed SDK methods without adding EDA business logic | Required | Adapter tests |
| Agent wrappers | Use `GovernedEdaService` for production tool execution | Required | Agent tool tests |
| Governance | Enforce AI-facing policy before SDK calls while leaving E132 as equipment authority | Required | Governance tests |
| Audit | Record governed calls without leaking secrets or raw high-volume payloads | Required | Audit tests |

## 11.11 Acceptance Rule

A milestone that claims SEMI-aligned behavior must include:

- service/RPC tests for every required row in this matrix;
- negative tests for standard error and unauthorized-operation paths;
- profile-specific tests for `strict_standard`, `simulator_extended`, `vendor_compat`, and `local_dev`;
- generated proto version evidence captured in test output or startup logs.
