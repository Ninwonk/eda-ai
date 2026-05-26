# Python SDK Phase 1 - Smallest MVP Design

## 1. Goal

Phase 1 delivers a Python SDK that can initialize the simulator data loop, manage DCPs, receive DCR/event/exception data, and serve MCP historical queries from memory.

The SDK owns Phase 1 bootstrap: it starts its Consumer receiver, establishes the E132 session, defines the default DCP, activates it, and keeps the received history in memory. MCP validates the query interface after SDK bootstrap has populated history.

Long term, the SDK still owns a persistence-capable data-store abstraction. Phase 1 intentionally does not write SDK data to disk. It defines the persistence interface and ships an in-memory implementation only.

## 2. Phase 1 Scope

| Area | Included in Phase 1 | Deferred |
|---|---|---|
| Connection | Configure simulator endpoint, open gRPC channel, health/discovery | Multi-equipment failover |
| Authentication | E132 challenge authentication with configured credentials | Vault provider, certificate-bound identity |
| Session | Establish/close session, maintain local session state in memory | Durable session checkpoint |
| DCP | Define, activate, deactivate, delete, list/get plans | Advanced reconciliation after unknown mutation outcome |
| Consumer | Host E134 Consumer receiver for DCRs and notifications | Full E125/E132 Consumer services |
| History | In-memory historical data, event, exception, notification stores | SQLite/InfluxDB durable store |
| Persistence | Define `SdkPersistencePort` | Durable implementation |
| Query API | Query in-memory history by equipment, time range, plan, parameter, event, exception | Downsampling and long-range aggregate query |
| Governance | Basic adapter identity metadata pass-through | Full approval/rate-limit engine |

## 3. SDK Runtime Components

| Component | Phase 1 Responsibility |
|---|---|
| `EdaService` | Public async facade for connection, DCP, Consumer status, and history query |
| `EdaClient` | E132 session calls and E134 DCP management calls |
| `EdaConsumer` | gRPC server receiving simulator-pushed DCRs/events/exceptions |
| `SdkBootstrap` | Phase 1 startup orchestration for connect, default DCP definition, activation, and receive readiness checks |
| `InMemoryHistoryStore` | Keeps recent `DataRecord`, `EventRecord`, `ExceptionRecord`, and `NotificationRecord` objects |
| `SdkPersistencePort` | Stable storage interface reserved for later durable backends |
| `models` | Domain records independent of protobuf |
| `transforms` | Protobuf-to-domain conversion |

## 4. Persistence Port

The SDK must code against this abstraction from Phase 1:

```python
class SdkPersistencePort:
    async def append_data(self, record: DataRecord) -> None: ...
    async def append_event(self, record: EventRecord) -> None: ...
    async def append_exception(self, record: ExceptionRecord) -> None: ...
    async def append_notification(self, record: NotificationRecord) -> None: ...
    async def query_data(self, query: DataQuery) -> list[DataRecord]: ...
    async def query_events(self, query: EventQuery) -> list[EventRecord]: ...
    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]: ...
    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]: ...
```

Phase 1 implementation:

- `InMemorySdkPersistence`: bounded in-memory history store.
- No SQLite, InfluxDB, durable queue, downsampling, or startup warming.

This keeps the API stable while avoiding storage complexity in the first MVP.

## 5. Public API for Phase 1

### Connection

- `connect(equipment_name)`
- `disconnect(equipment_name)`
- `health_check(equipment_name)`
- `discover_interfaces(equipment_name)`
- `get_equipment_info(equipment_name)`
- `list_connections()`

### Bootstrap

- `start_phase1_default_collection(equipment_name)`
- `stop_phase1_default_collection(equipment_name)`
- `wait_for_records(equipment_name, min_records, timeout)`

### DCP Management

- `define_plan(equipment_name, plan_def)`
- `activate_plan(equipment_name, plan_id)`
- `deactivate_plan(equipment_name, plan_id)`
- `delete_plan(equipment_name, plan_id)`
- `list_defined_plans(equipment_name)`
- `list_active_plans(equipment_name)`
- `get_plan_definition(equipment_name, plan_id)`

### Data Reception and Query

- `get_consumer_status(equipment_name?)`
- `query_collected_data(equipment_name, plan_id?, time_range?, param_names?)`
- `query_events(equipment_name, time_range?, event_type?)`
- `query_exceptions(equipment_name, time_range?, severity?)`
- `query_notifications(equipment_name, time_range?, type?)`

## 6. In-Memory History Behavior

- Retain records for a configurable window and maximum count.
- Default retention: `window_minutes: 60`, `max_records_per_class: 10000`.
- Queries return typed domain records sorted by `equipment_time` by default.
- Duplicate suppression uses the identity keys from the root data contract where fields are available.
- Records lost on SDK restart are acceptable in Phase 1 and must be surfaced in `get_consumer_status()`.

## 7. Acceptance Criteria

- SDK can connect to the simulator using E132 auth.
- SDK can define and activate a DCP.
- SDK bootstrap can start the default Phase 1 collection without MCP intervention.
- SDK Consumer receives simulator-pushed DCRs.
- SDK records DCRs, events, and exceptions in memory.
- SDK query APIs return historical records to the MCP Adapter.
- SDK restart clears in-memory history in Phase 1 and this limitation is explicit.
- No SDK code depends directly on InfluxDB or SQLite in Phase 1.
