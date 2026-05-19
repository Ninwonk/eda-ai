# Simulator Phase 2 - Durable Baseline Design

## 1. Goal

Phase 2 turns the Phase 1 in-memory simulator into a restart-tolerant simulator baseline without changing the external E125/E132/E134 service boundaries.

The simulator remains the equipment-side authority for session and DCP state. Durable storage is introduced for simulator-owned state so SDK reconnect and projection reconciliation can be tested against stable equipment behavior.

Phase 2 is not the full delivery-reliability phase. It provides durable security, metadata, sessions, DCP definitions, audit records, and diagnostics history. Replay, Consumer reconnect buffering, and delivery failure policy are completed in Phase 3.

## 2. Phase 2 Scope

| Area | Included in Phase 2 | Deferred |
|---|---|---|
| Persistence backend | SQLite-backed implementation of `SimulatorPersistencePort` | External database clusters or time-series optimization |
| Security state | Durable principals, credential metadata, ACL entries, role assignments, lockout counters | Vault integration and certificate-bound identity |
| Sessions | Durable session snapshots and conservative restart recovery | Full transparent session resume under all failure modes |
| DCP state | Durable plan definitions, active flags, owner session reference, definition revision | Durable delivery replay and queue overflow policy |
| Metadata | Config-loaded equipment model, full baseline E125 read RPCs, metadata revision persistence | Dynamic metadata editing UI |
| Diagnostics | Persistence-backed simulator diagnostics queries for recent generated records and state | SDK public historical query semantics |
| Audit | Append-only audit records for auth, authorization, ACL, session, metadata revision, and DCP mutation events | Centralized SIEM export |

## 3. Design Points

### 3.1 Storage Layout

The default durable backend is SQLite in the simulator process. The backend is selected through configuration and must be replaceable behind `SimulatorPersistencePort`.

Required logical tables:

| Table | Primary Key | Purpose |
|---|---|---|
| `principals` | `principal_id` | Principal identity, salt, password hash metadata, lockout state |
| `roles` | `role_id` | Role catalog |
| `privileges` | `privilege_id` | Privilege catalog exposed by E132 SecurityAdmin |
| `role_assignments` | `principal_id`, `role_id` | Principal-to-role mapping |
| `privilege_assignments` | assignment key | Direct or role-based privilege assignment |
| `sessions` | `session_id` | Session lifecycle snapshot |
| `plans` | `plan_id` | Serialized E134 plan definition and definition revision |
| `plan_state` | `plan_id` | Active/inactive/deleted state and owner session |
| `metadata_revision` | singleton key | Latest metadata revision and config fingerprint |
| `generated_records` | `record_id` | Recent simulator-generated DCR/event/exception diagnostics |
| `audit_records` | `audit_id` | Append-only security and mutation audit trail |

Serialized protobuf payloads should be stored with schema/version metadata so future migrations can distinguish generated-code changes from equipment-model changes.

### 3.2 Startup Recovery

Startup loads durable state in this order:

1. validate configured compatibility profile and equipment identity;
2. open or migrate SQLite schema;
3. load privilege catalog and bootstrap security state;
4. load equipment model and metadata revision;
5. restore session records as `FROZEN` or `DISCONNECTED`;
6. restore DCP definitions and mark active plans as suspended until session and destination reconciliation completes;
7. expose readiness only after metadata and security stores are available.

Conservative recovery is required. A plan that was active before restart must not resume data delivery until its owning session and destination have been revalidated.

### 3.3 Metadata Completion

Phase 2 completes the baseline E125 read surface for the configured Hybrid Bonding model:

- `GetEquipmentStructure`
- `GetEquipmentNodeDescriptions`
- `GetParameters`
- `GetStateMachines`
- `GetSimpleEvents`
- `GetExceptions`
- `GetTypeDefinitions`
- `GetSEMIObjTypes`
- `GetUnits`
- `GetLatestRevision`
- `NotifyOnRevisions`

All metadata read and subscription paths require `metadata.read` or `metadata.subscribe` as applicable. E164 naming, empty-value, finite-array, and state-machine event ID validations run when the model is loaded.

### 3.4 Security and Audit Baseline

The E132 security store moves from config-only bootstrap to durable state. Phase 2 must support:

- configured emergency admin bootstrap with explicit local-only enablement;
- durable principal and ACL changes through SecurityAdmin RPCs already in scope;
- password hash metadata, salt version, failed-attempt counters, and lockout state;
- authorization checks before protected metadata or DCP data is returned;
- audit records that omit plaintext secrets and full payload bodies.

Audit records use stable categories: `auth`, `authorization`, `acl`, `session`, `metadata`, `dcp`, and `persistence`.

## 4. Interface and State Impact

### 4.1 Service Interface Impact

Phase 2 does not add non-standard gRPC service methods to E125/E132/E134. Standard RPCs become backed by durable state.

Simulator-only diagnostics may be exposed through module-local admin/debug surfaces, but those diagnostics must be labeled as simulator extensions and must not be required by SDK conformance behavior.

### 4.2 State Model Impact

New durable state:

| State | Owner | Notes |
|---|---|---|
| `CredentialRecord` | `CredentialStore` | Salt/hash metadata and lockout counters |
| `PersistentAclRecord` | `AclStore` | Role and privilege assignment source of truth |
| `PersistentSessionRecord` | `SessionRegistry` | Restored as `FROZEN`/`DISCONNECTED` after restart |
| `PersistentPlanRecord` | `DcpRegistry` | Plan definition and last known active flag |
| `MetadataRevisionRecord` | `EquipmentModelStore` | Revision, config fingerprint, validation status |
| `AuditRecord` | `AuditLogger` | Append-only, queryable by diagnostics |

Existing Phase 1 in-memory registries become caches over durable state, not independent sources of truth.

### 4.3 Runtime Contract Impact

Phase 2 satisfies the simulator side of the runtime contract for startup reconciliation:

- previous sessions are visible as frozen/disconnected rather than silently lost;
- DCP definitions can be queried after restart;
- write operations are rejected or delayed until session and DCP reconciliation completes;
- metadata revision remains stable across restart when the config fingerprint is unchanged.

## 5. Testing and Acceptance Criteria

Phase 2 is accepted when these tests pass:

- SQLite schema initializes from an empty database and migrates from the previous schema version.
- Principals, roles, privileges, ACL assignments, failed-attempt counters, and lockout state survive simulator restart.
- `GetACL`, `AddACLEntry`, `DeleteACLEntry`, and `GetDefinedPrivileges` operate on durable state with authorization checks.
- Metadata load validates E164 rules and all baseline E125 read RPCs return deterministic results.
- Metadata revision persists across restart and changes when the equipment model config changes.
- Sessions restored after restart are reported as `FROZEN` or `DISCONNECTED`; protected mutations require reconciliation first.
- DCP definitions survive restart, while previously active plans do not resume delivery until destination validation succeeds.
- Audit records are written for authentication success/failure, authorization denial, ACL mutation, session lifecycle, metadata revision changes, and DCP mutation.
- Simulator diagnostics can query recent generated records from the durable backend.

