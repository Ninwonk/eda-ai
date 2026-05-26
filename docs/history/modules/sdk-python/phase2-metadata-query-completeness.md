# Python SDK Phase 2 - Metadata and Query Completeness Design

## 1. Goal

Phase 2 completes the Python SDK's read-side domain coverage. The SDK must expose full E125 metadata query behavior through `EdaService`, normalize protobuf responses into stable SDK domain objects, and make historical in-memory queries expressive enough for MCP, demo UI, and direct Python callers.

Phase 2 still uses the Phase 1 in-memory `SdkPersistencePort` implementation. It does not introduce durable storage or replay.

Phase 2 does introduce a minimal governance facade skeleton because MCP Phase 2 operational tooling must be testable without waiting for the full Phase 5 production governance implementation. The Phase 2 skeleton classifies operations, enforces query/DCP bounds, propagates approval-required decisions, and writes audit stubs. Phase 5 completes production approval providers, rate limiting, decision caching, audit sinks, and multi-language governance fixtures.

## 2. Scope

| Area | Included in Phase 2 | Deferred |
|---|---|---|
| Metadata | Full E125 structure, node descriptions, parameters, state machines, events, exceptions, type definitions, SEMI object types, units, and latest revision | Durable metadata cache and offline metadata snapshots |
| Metadata notifications | Parse and store metadata revision notifications when the Consumer path receives them | Notify-then-query workflow automation |
| Transforms | Protobuf-to-domain transforms for all supported E125 read models | Vendor-specific transform plugins beyond the compatibility profile |
| Query filters | Locator, node ID, plan ID, parameter names, event type, exception severity, notification type, time range, and time basis | Aggregations, downsampling, and long-range query optimization |
| Diagnostics | Duplicate suppression diagnostics and query result metadata | Durable replay diagnostics |
| Governance skeleton | `GovernedEdaService` pass-through wrapper, operation classification, query/DCP bounds, approval-required result shape, audit stub | Production approval provider, full rate limiter, decision cache, durable audit sink |
| Contract tests | Serialization, optional-field handling, filter behavior, and identity-key behavior | Cross-language fixture publishing |

## 3. Design Points

### 3.1 Metadata Client Coverage

The Python `EdaClient` adds E125 client methods backing these facade operations:

- `get_equipment_structure(equipment_name)`
- `get_node_descriptions(equipment_name, locators)`
- `get_parameters(equipment_name, locator=None)`
- `get_state_machines(equipment_name, locator=None)`
- `get_events(equipment_name, locator=None)`
- `get_exceptions(equipment_name, locator=None)`
- `get_type_definitions(equipment_name)`
- `get_units(equipment_name)`
- `get_latest_metadata_revision(equipment_name)`

`GetSEMIObjTypes` is represented as either `get_semi_object_types(equipment_name)` or as a field on metadata discovery results, depending on the final public API shape chosen for the language-neutral SDK contract.

Every public result is an SDK domain model, not a protobuf object.

### 3.2 Metadata Revision Handling

The SDK tracks the latest observed metadata revision per equipment connection:

| Field | Meaning |
|---|---|
| `equipment_name` | SDK connection key |
| `revision` | Equipment-reported E125 metadata revision |
| `observed_at` | SDK receive time |
| `source` | `get_latest_revision`, `metadata_query`, or `notification` |
| `confidence` | `authoritative`, `derived`, or `stale` |

When a metadata revision notification is observed, cached metadata projections for that equipment are marked stale. Phase 2 does not need a durable metadata cache, but callers must be able to see that previously returned metadata may be stale.

### 3.3 Transform Rules

Transform modules preserve the data contract and compatibility profile rules:

- optional or missing standard fields become nullable fields rather than transform failures;
- unsupported vendor extensions are preserved as labeled diagnostic payloads where possible;
- typed parameter definitions and values preserve SEMI E179 value types;
- equipment locator paths are preserved exactly, with normalized `node_id` populated only when stable identity is available;
- E164 naming/conformance diagnostics are surfaced as warnings, not silently corrected.

Transform code should be table-driven where the protobuf model has repeated oneof or value-shape patterns. Ad hoc string parsing is only acceptable for documented compatibility-profile exceptions.

### 3.4 Query Filter Semantics

Phase 2 query APIs continue to read from the in-memory store but must implement the same filter semantics expected by later durable stores:

| Query | Required Filters |
|---|---|
| `query_collected_data` | equipment, time range, time basis, plan ID, parameter names, locator, node ID, quality |
| `query_events` | equipment, time range, time basis, event ID/type, locator, node ID, quality |
| `query_exceptions` | equipment, time range, time basis, exception ID/name, severity, state, quality |
| `query_notifications` | equipment, time range, time basis, notification type, plan ID, quality |

Queries default to `equipment_time` ordering. Callers may request `received_at` ordering for ingestion troubleshooting. The response must expose which time basis and sort key were used.

### 3.5 Duplicate Suppression Diagnostics

Duplicate suppression follows the identity keys in the root data contract. Phase 2 adds diagnostic visibility without changing Phase 1 storage durability:

- record identity source: `preferred` or `fallback`;
- duplicate action: `accepted`, `suppressed`, or `merged`;
- reason when fallback identity was required;
- count of suppressed duplicates in `get_consumer_status`.

Diagnostics are SDK-local and do not create synthetic equipment notifications.

### 3.6 Minimal Governance Skeleton

Phase 2 adds enough `GovernedEdaService` behavior for MCP operational tooling to be independently and cross-module validated:

| Capability | Phase 2 Behavior | Phase 5 Completion |
|---|---|---|
| Operation classification | Classify SDK methods as `read`, `diagnostic`, `data_collection_write`, `admin`, or `unsafe` | Shared fixture-backed classification across adapters and languages |
| Query bounds | Enforce configured time range, row limit, and parameter-count bounds | Per-user, per-agent, and workflow budgets |
| DCP risk attributes | Summarize plan ID, parameter count, sample interval, destination type, and mutation type | Full approval risk model and aggregate sampling budgets |
| Approval result shape | Return `approval_required` for gated write/admin calls without executing SDK operation | Scoped approval provider and token validation |
| Audit stub | Emit structured in-process audit events for allow, deny, approval-required, and SDK-error outcomes | Durable append-only audit sink with redaction tests |
| Rate limit | Optional no-op or local fixed-window limiter for tests | Production-grade rate limiter and decision cache |

The Phase 2 skeleton must fail closed for unknown operation classes. It must not bypass E132 authorization; governance only decides whether the SDK call may be attempted.

## 4. Interface and State Impact

### 4.1 Public API Additions

Phase 2 completes the metadata section of `EdaService` and may add these read-only helpers:

- `get_latest_metadata_revision(equipment_name)`
- `get_metadata_status(equipment_name)`
- `get_query_capabilities(equipment_name=None)`

Read and diagnostic Phase 2 methods do not require approval, but they may still pass through `GovernedEdaService` so MCP can verify operation classification, query bounds, identity propagation, correlation IDs, and audit stubs.

### 4.2 Domain Model Additions

Phase 2 introduces or completes:

- `EquipmentNode`
- `NodeDescription`
- `ParameterDef`
- `StateMachineDef`
- `EventDef`
- `ExceptionDef`
- `TypeDef`
- `UnitDef`
- `SemiObjectTypeDef`
- `MetadataRevisionStatus`
- `QueryResultMetadata`

All models must serialize to stable JSON field names so later C# and C++ SDK tests can compare behavior using shared fixtures.

### 4.3 Runtime State Impact

Phase 2 adds metadata projection state but does not change session authority. Equipment remains authoritative for metadata and latest revision. The SDK projection is local, may become stale, and must be refreshed through E125 RPCs.

### 4.4 Governance State Impact

Phase 2 may keep governance audit records in memory or test logs only. The state is intentionally lightweight:

- operation classification registry;
- query and DCP write bounds loaded from config;
- per-call governance decision record;
- correlation ID propagated from adapter or generated locally;
- approval-required scope summary for gated DCP writes.

This state is not durable and is not a substitute for Phase 5 governance audit.

## 5. Test and Acceptance Criteria

- E125 metadata facade methods return domain objects for all supported simulator metadata RPCs.
- Metadata transforms preserve optional fields, typed values, locators, and compatibility-profile labels.
- Metadata revision status changes when `GetLatestRevision` or metadata notifications report a newer revision.
- Query filters produce deterministic results for equipment, time range, time basis, plan, parameter, locator, node ID, event type, severity, notification type, and quality.
- Duplicate records are suppressed or merged according to data-contract identity rules and diagnostics show the identity source.
- Domain models serialize to stable JSON-compatible dictionaries without exposing protobuf classes.
- `GovernedEdaService` skeleton classifies operations, enforces read/query bounds, returns approval-required for gated DCP writes, and emits audit stubs without requiring production governance infrastructure.
- Phase 2 tests pass with the in-memory store and do not require SQLite, InfluxDB, or disk persistence.
