# Phase 1 E2E Validation Plan

## 1. Objective

Phase 1 validates the smallest complete loop from simulator data generation to MCP query results.

The SDK owns initialization of the runtime loop. MCP is only an interface validation surface in Phase 1; it does not create connections, define DCPs, or activate plans.

## 2. Validation Boundary

```text
Simulator
  -> SDK bootstrap connects and activates DCP
  -> Simulator pushes DCR/event/exception data
  -> SDK Consumer receives and stores records in memory
  -> MCP Adapter queries SDK in-memory history
  -> AI Client/User verifies returned data
```

## 3. Component Responsibilities

| Component | Phase 1 E2E Responsibility |
|---|---|
| Simulator | Authenticate SDK, authorize RPCs, keep session/DCP state in memory, generate representative DCR/event/exception records, push them to SDK Consumer |
| SDK | Start Consumer, establish E132 session, define and activate default DCPs, receive pushed records, store history in memory, expose query APIs |
| MCP Adapter | Expose read-only query tools over SDK history and map SDK results to MCP responses |
| Agent | Optional manual/demo consumer of MCP query tools; not required for automated E2E validation |

## 4. Startup Sequence

1. Start the simulator with the Phase 1 equipment model and configured principals/ACL.
2. Start the SDK bootstrap process.
3. SDK starts its Consumer receiver.
4. SDK calls simulator E132 discovery/health/authentication and establishes a session.
5. SDK defines the default Phase 1 DCP.
6. SDK activates the default Phase 1 DCP.
7. Simulator begins pushing generated DCRs, events, and exceptions to the SDK Consumer.
8. SDK writes received records to `InMemorySdkPersistence`.
9. Start the MCP Adapter with access to the running SDK service instance or SDK service endpoint.
10. MCP tools query SDK memory and return results.

## 5. Default Phase 1 DCP

The default DCP should be deterministic enough for repeatable validation.

| Field | Value |
|---|---|
| `plan_name` | `Phase1DefaultCollection` |
| `equipment_name` | `HB-C2W-9000-A` |
| `sampling_interval` | `1s` or simulator-supported equivalent |
| `parameters` | `BondForce`, `HeadTemperature`, `AlignmentAccuracy`, `ParticleCount_Surface` |
| `events` | at least one periodic/simple event definition |
| `exceptions` | at least one warning/alarm condition |
| `duration_before_query` | minimum 10 seconds after activation |

## 5.1 Phase 1 Event and Exception Delivery Contract

Phase 1 includes the event/exception delivery shape as a required dependency for the web demo, SDK query API, and MCP query validation.

Required Phase 1 decision:

- The simulator emits events and exceptions through a clearly labeled simulator-extension operational envelope on the E134 Consumer delivery path.
- The envelope is allowed only under `simulator_extended` or explicit local demo profiles. It is not treated as strict SEMI standard behavior.
- Each event payload is normalized by the SDK Consumer into an `EventRecord`.
- Each exception payload is normalized by the SDK Consumer into an `ExceptionRecord`.
- Normalized records must populate `equipment_name`, `equipment_id` when available, `equipment_time`, `received_at`, `quality`, `sequence_number` when available, and `raw_type`.
- `raw_type` must distinguish `simulator_extension_event` from `simulator_extension_exception`.
- The SDK in-memory history store is the only Phase 1 query source for these normalized records.
- Simulator diagnostics may show the generated event/exception from its current-run buffer, but SDK/MCP/web query validation must use SDK-received records.

This decision keeps the first demo implementable while preserving the compatibility boundary. Later phases may replace or supplement this envelope with stricter SEMI-profile event, exception, or notification mappings.

## 6. Required MCP Query Checks

| Check | MCP Tool | Pass Criteria |
|---|---|---|
| Consumer status | `eda_get_consumer_status` | Status reports connected/receiving or equivalent healthy state |
| Collected data | `eda_query_collected_data` | Returns at least one `DataRecord` for the default DCP |
| Sensor range | `eda_query_collected_data` | Response or client-side summary can compute min/max/latest/count for one parameter |
| Events | `eda_query_events` | Returns at least one `EventRecord` |
| Exceptions/alarms | `eda_query_exceptions` | Returns at least one `ExceptionRecord` or a deterministic empty result when the selected scenario has no active exception |
| Notifications | `eda_query_notifications` | Returns DCP activation or data-collection notification when implemented in Phase 1 |

## 6.1 Optional Web Demo Checks

The demo web applications defined in [11-web-demo-apps.md](11-web-demo-apps.md) are optional visual validation surfaces for Phase 1. They do not replace the SDK bootstrap or MCP query checks above.

| Check | Web App | Pass Criteria |
|---|---|---|
| Simulator runtime visibility | Simulator Web App | Shows current equipment model parameter values from simulator runtime state |
| Simulator current-run records | Simulator Web App | Shows generated events and exceptions for the current simulator run |
| SDK connection | SDK Web App | User can enter simulator gRPC host/IP and port, then establish an SDK session |
| DCP operation | SDK Web App | User can define and activate a DCP through SDK APIs |
| DCR display | SDK Web App | Live DCR table updates after simulator pushes records to SDK Consumer |
| History query | SDK Web App | Data, event, and exception query results come from SDK in-memory history |

## 7. Pass/Fail Criteria

Phase 1 E2E passes when:

- SDK establishes an authenticated session against the simulator.
- SDK defines and activates the default DCP without manual MCP intervention.
- Simulator pushes records after DCP activation.
- SDK receives and stores records in memory.
- MCP query tools return records from SDK memory.
- Unauthorized simulator access is rejected in at least one negative test.
- Restart limitations are visible: SDK or simulator restart clears in-memory state/history in Phase 1.

Phase 1 E2E fails when:

- MCP is required to create the connection or DCP for the normal validation path.
- SDK query APIs return data that was not received through the Consumer path.
- MCP Adapter stores its own copy of DCR/event/exception history.
- Simulator and SDK disagree on event/exception record encoding.

## 8. Open Implementation Decisions

These decisions must be closed before coding the E2E test:

- Whether SDK and MCP run in the same process for Phase 1, or MCP calls an SDK service endpoint.
- The exact default DCP protobuf shape based on the selected E134 request types.
