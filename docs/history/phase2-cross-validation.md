# Phase 2 Cross-Module Validation Plan

> Historical document: retained for traceability. Current alpha scope and acceptance criteria live in [../../ALPHA.md](../../ALPHA.md).

## 1. Objective

Phase 2 validates the completeness baseline across Simulator, Python SDK, and MCP Adapter.

The goal is to prove that metadata, current-state reads, controlled operator tooling, and simulator durable baseline behavior are consistent across module boundaries without changing the Phase 1 ownership model:

```text
Simulator remains equipment authority
  -> SDK maps SEMI responses into domain objects
  -> MCP exposes governed read/operator tools
  -> validation verifies shared contract behavior
```

Agent behavior is out of scope for this validation plan.

## 2. Validation Boundary

| Component | Phase 2 Validation Responsibility |
|---|---|
| Simulator | Persist ACL, credential metadata, session/DCP snapshots, metadata revision, generated-record diagnostics, and audit events; expose broader E125 metadata reads |
| Python SDK | Implement full E125 metadata reads, richer transforms, query filters, duplicate diagnostics, contract serialization checks, and a minimal `GovernedEdaService` skeleton for adapter validation |
| MCP Adapter | Add governed operator/demo connection and DCP tools, metadata resources, query bounds, and tool response summaries |

## 3. Startup and Fixture Requirements

1. Start the simulator with SQLite-backed state enabled and the default Hybrid Bonding model.
2. Load a known principal/ACL fixture with one read-only principal and one operator principal.
3. Start SDK with `simulator_extended` or `local_dev` compatibility profile.
4. Start MCP in an operator demo profile that enables connection and DCP tools through the SDK Phase 2 governance skeleton.
5. Run all checks against a deterministic metadata revision and deterministic Phase 2 DCP fixture.

## 4. Required Cross-Checks

| Check | Modules | Pass Criteria |
|---|---|---|
| Metadata structure parity | Simulator -> SDK -> MCP | SDK `get_equipment_structure` and MCP resource output preserve equipment/module/subsystem hierarchy |
| Metadata catalog parity | Simulator -> SDK -> MCP | Parameters, events, exceptions, units, and type definitions are queryable and serialized with stable names and optional-field semantics |
| Authorization boundary | Simulator + SDK + MCP | Read-only principal can query metadata/history but cannot define or activate DCPs |
| Operator DCP tool governance | MCP -> SDK -> Simulator | Operator profile can define/activate/deactivate/delete a bounded DCP when skeleton policy allows it; approval-required and deny decisions do not execute the SDK operation |
| Query filter consistency | SDK + MCP | MCP filtered data/event/exception queries match SDK direct query results for the same arguments |
| Persistence baseline | Simulator | Simulator restart preserves ACL, metadata revision, audit records, and configured DCP definitions according to Phase 2 recovery rules |
| Audit correlation | MCP + SDK + Simulator | MCP tool correlation ID is reflected in governance audit and simulator-side auth/DCP audit where applicable |

## 5. Negative Tests

| Scenario | Expected Result |
|---|---|
| MCP submits unbounded query window | Governance or adapter validation rejects the call before SDK execution |
| Operator activates DCP above configured sample-rate bound | SDK governance skeleton returns approval-required or deny; simulator state remains unchanged |
| SDK receives simulator metadata with unsupported optional field | SDK preserves safe diagnostics and does not fail the whole metadata query |
| Simulator restarts during metadata query | SDK maps the failure to retryable status; follow-up query succeeds after reconnect |

## 6. Evidence

Phase 2 validation produces:

- metadata fixture snapshots from Simulator and SDK domain output;
- MCP tool/resource JSON examples;
- governance skeleton decision records for read and operator DCP tools;
- simulator audit records for session and DCP mutations;
- contract test output for SDK domain serialization.

## 7. Pass/Fail Criteria

Phase 2 passes when:

- metadata read coverage is available through SDK and MCP without protobuf leakage;
- controlled DCP tools pass through the SDK governance skeleton before simulator RPC execution;
- simulator durable baseline survives restart for configured state classes;
- query filters return consistent SDK and MCP results;
- audit records can correlate cross-module calls.

Phase 2 fails when:

- MCP stores or mutates EDA state outside the SDK path;
- SDK exposes raw protobuf objects as public query or metadata results;
- simulator persistence becomes required for SDK Phase 1-style in-memory history;
- governance skeleton and simulator authorization disagree silently without visible errors.
