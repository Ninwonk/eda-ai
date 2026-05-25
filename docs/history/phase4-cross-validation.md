# Phase 4 Cross-Module Validation Plan

> Historical document: retained for traceability. Current alpha scope and acceptance criteria live in [../../ALPHA.md](../../ALPHA.md).

## 1. Objective

Phase 4 validates realistic simulation scenarios, manufacturing context, performance degradation, and notify-then-query behavior across Simulator, Python SDK, and MCP Adapter.

The goal is to prove that richer simulator behavior remains contract-driven: high-volume operational data still flows through the SDK Consumer and store, while MCP notifications remain lightweight prompts to query.

Agent behavior is out of scope for this validation plan.

## 2. Validation Boundary

| Component | Phase 4 Validation Responsibility |
|---|---|
| Simulator | Run deterministic scenarios, emit E164-aligned events, model manufacturing context, threshold exceptions, DCP hibernation, and performance state |
| Python SDK | Preserve manufacturing context fields, expose quality markers, reconcile DCP projection after scenario-driven state changes, support degraded read-only recovery, and support multi-equipment connections |
| MCP Adapter | Emit lightweight resource/tool notifications when supported and require follow-up query tools for details |

## 3. Scenario Set

| Scenario | Required Cross-Module Observation |
|---|---|
| `NormalOperation` | Continuous DCRs, healthy Consumer status, no critical exceptions |
| `AlignmentDrift` | Gradual parameter trend plus warning exception when threshold is crossed |
| `ParticleContamination` | Alarm exception, event sequence, and manufacturing context fields in SDK query output |
| `BondForceAnomaly` | Bond force deviation records, warning exception, and recovery/clear event |
| `AlarmStorm` | Bounded notification behavior, query result pagination or row limits, no MCP high-throughput streaming |
| `DcpPerformanceDegradation` | Simulator hibernates or degrades DCP; SDK projection reconciles and MCP status/query surfaces the state |

## 4. Required Cross-Checks

| Check | Modules | Pass Criteria |
|---|---|---|
| Scenario determinism | Simulator + SDK | Re-running a seeded scenario produces stable event/exception ordering and comparable parameter trends |
| Manufacturing context preservation | Simulator -> SDK -> MCP | Lot, carrier, slot, wafer, job, recipe, and step fields are preserved as fields, not default high-cardinality tags |
| E164 event identity | Simulator + SDK | State-machine transition events use canonical event IDs and SDK preserves raw/source identity |
| DCP projection reconciliation | Simulator + SDK | Hibernation/performance notifications move SDK plan projection to the correct state or `UNKNOWN` pending reconciliation |
| Notify-then-query | MCP + SDK | MCP notification payload contains only a small summary and correlation/reference data; detail retrieval uses query tools |
| Degraded read-only mode | MCP + SDK | During unresolved SDK recovery, governed local durable reads may succeed with `local_only` markers while DCP write/admin tools are blocked |
| Multi-equipment isolation | Simulator + SDK + MCP | Queries and notifications for one equipment do not leak records from another equipment connection |

## 5. Negative Tests

| Scenario | Expected Result |
|---|---|
| MCP notification payload attempts to include full alarm history | Adapter rejects or truncates to configured lightweight payload |
| Scenario emits context fields not in whitelist | SDK stores them as fields and labels profile/source behavior |
| DCP state changes while SDK is disconnected | SDK marks projection stale or unknown, then reconciles after reconnect |
| MCP attempts DCP write while SDK projection is `UNKNOWN` | Governance returns degraded read-only, deny, or recovery-in-progress error; no simulator mutation occurs |
| Multiple equipment run same scenario | Query filters isolate records by `equipment_name` |

## 6. Evidence

Phase 4 validation produces:

- scenario run manifests and seeds;
- SDK query samples for data, events, exceptions, notifications, and projection status;
- MCP notification and follow-up query transcripts;
- multi-equipment query comparison output;
- performance/hibernation status snapshots.

## 7. Pass/Fail Criteria

Phase 4 passes when:

- realistic scenarios generate explainable data through the same SDK ingestion path;
- manufacturing context and quality markers survive through MCP serialization;
- notify-then-query behavior does not turn MCP into a primary data stream;
- SDK projection recovery and degraded read-only behavior remain correct under scenario-driven DCP changes.

Phase 4 fails when:

- MCP notifications carry high-volume data payloads;
- scenario extensions are exposed as strict SEMI behavior without profile labels;
- SDK loses manufacturing context needed by downstream analysis;
- MCP write tools remain available during unresolved SDK recovery;
- multi-equipment data isolation is ambiguous.
