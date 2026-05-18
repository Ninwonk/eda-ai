# Simulator Phase 1 - Smallest MVP Design

## 1. Goal

Phase 1 delivers the smallest simulator that can support an end-to-end EDA-to-AI query loop:

1. authenticate an SDK client with user identity and ACL checks;
2. maintain sessions and DCP state in memory;
3. generate representative DCRs, events, and exceptions;
4. push collected data to the SDK Consumer after SDK bootstrap defines and activates the default DCP;
5. expose enough E125/E132/E134 behavior for SDK and MCP query validation.

The simulator remains the equipment-side authority for session and DCP state. Durable production-grade recovery is not required in Phase 1, but persistence interfaces must be defined so later phases can add durable storage without changing service boundaries.

## 2. Phase 1 Scope

| Area | Included in Phase 1 | Deferred |
|---|---|---|
| Proto build | Generate Python gRPC code from checked-in SEMI proto files | Cross-language generation |
| Equipment model | Static Hybrid Bonding C2W model loaded from config | Full scenario authoring UI |
| E132 auth | Principal lookup, password/challenge validation, ACL privilege checks | mTLS, credential vault, password rotation workflow hardening |
| Sessions | In-memory active session registry, ping timeout, close session | Durable session recovery after simulator restart |
| DCP | Define, activate, deactivate, delete, list, get definition in memory | Durable DCP recovery and complex hibernation policies |
| Data generation | Periodic DCRs, simple events, simple exceptions | Full process scenario engine and manufacturing context |
| Push path | Push DCR/event/exception payloads through E134 Consumer stream | Durable buffering, replay, backpressure policy matrix |
| Persistence | Define `SimulatorPersistencePort` and provide a no-op/in-memory implementation | SQLite/InfluxDB-backed persistence implementation |
| Observability | Structured logs and simple counters | Metrics endpoint, alerting, audit export |

## 3. Runtime State Model

Phase 1 keeps these records in memory:

| Record | Owner | Key | Notes |
|---|---|---|---|
| `PrincipalRecord` | Auth service | `principal_id` | Loaded from config at startup |
| `AclEntry` | Authorization service | `principal_id`, `privilege_id` | Loaded from config; mutable admin RPCs may be stubbed |
| `SessionRecord` | Session registry | `session_id` | Contains client ID, principal, endpoint, destination settings |
| `PlanRecord` | DCP registry | `plan_id` | Contains E134 plan definition, owner session, active state |
| `GeneratedRecord` | Simulation engine | `record_id` | DCR/event/exception records emitted during runtime |

The simulator may optionally write generated records through `SimulatorPersistencePort`, but Phase 1 behavior must not depend on a durable backend.

## 4. Persistence Port

Define a simulator-side persistence interface early:

```python
class SimulatorPersistencePort:
    async def save_generated_record(self, record: GeneratedRecord) -> None: ...
    async def save_session_snapshot(self, session: SessionRecord) -> None: ...
    async def save_plan_snapshot(self, plan: PlanRecord) -> None: ...
    async def query_generated_records(self, query: SimulatorRecordQuery) -> list[GeneratedRecord]: ...
```

Phase 1 implementation:

- `InMemorySimulatorPersistence`: stores recent generated records in process memory.
- `NoopSimulatorPersistence`: useful for unit tests focused only on push behavior.

Later phases can add SQLite or time-series persistence behind the same port.

## 5. Minimum EDA Service Behavior

### E132

- `GetInterfaces`: returns E125, E132, and E134 service descriptors.
- `GetEquipmentInformation`: returns equipment identity and challenge metadata.
- `EstablishSession`: validates principal credentials and required `session.establish` privilege.
- `CloseSession`: closes the caller session.
- `IsEquipmentServerAlive`: health response.
- `SessionUsageStream`: basic ping/pong and session liveness.
- ACL checks: all metadata and DCP RPCs must verify effective privileges.

### E125

- `GetEquipmentStructure`
- `GetParameters`
- `GetSimpleEvents`
- `GetExceptions`
- `GetLatestRevision`

Phase 1 can return a fixed metadata revision and static model.

### E134

- `DefinePlan`
- `ActivatePlan`
- `DeactivatePlan`
- `DeletePlan`
- `GetDefinedPlanIds`
- `GetActivePlanIds`
- `GetPlanDefinition`
- `GetParameterValues`
- `GetCurrentSetExceptions`
- `ConsumerDataCollectionUsageStream` push path for active plans

## 6. Data Push Model

Phase 1 supports three record classes:

| Record | Trigger | Required Fields |
|---|---|---|
| DCR | Active DCP sampling interval | equipment name, plan ID, parameter name, typed value, equipment time, sequence |
| Event | Periodic/simple condition | event ID, description, equipment time, sequence |
| Exception | Threshold/simple scenario | exception ID, severity, set/cleared state, equipment time, sequence |

Generated records are published to the SDK Consumer when the owning session routes operational data to Consumer. The simulator also records them through `SimulatorPersistencePort` so future query and replay behavior can be added without changing the generator.

In Phase 1, the normal validation path assumes the SDK creates the session and default DCP. MCP does not call simulator connection or DCP management RPCs directly.

## 7. Acceptance Criteria

- SDK can establish a session using configured principal credentials.
- Unauthorized client cannot read metadata or manage DCPs.
- SDK can define and activate a DCP.
- Simulator pushes DCRs to the SDK Consumer for an active plan.
- Simulator emits at least one event and one exception scenario.
- Session and DCP state are observable through logs or debug/admin methods.
- Restarting simulator clears in-memory sessions and DCPs in Phase 1, and this limitation is documented.
