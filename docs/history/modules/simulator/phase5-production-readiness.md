# Simulator Phase 5 - Production Readiness Design

## 1. Goal

Phase 5 turns the simulator into a production-like reference target for SDK, MCP, and future language implementation conformance work.

The simulator is still a simulator, not a certification authority or physical equipment adapter. Its role is to provide security, observability, compatibility-profile behavior, conformance evidence, operational controls, and repeatable tests that are close enough to production equipment to expose integration defects early.

## 2. Phase 5 Scope

| Area | Included in Phase 5 | Deferred |
|---|---|---|
| Transport security | TLS/mTLS enforcement profiles, certificate identity checks, insecure local-dev guardrails | Enterprise certificate lifecycle platform |
| Credential operations | Password rotation, stronger lockout policy, credential hash migration hooks | External vault implementation as default |
| Authorization evidence | Privilege matrix tests across E125/E132/E134 | Site-specific access policy authoring UI |
| Observability | Metrics, health/readiness, structured logs, audit export format | Full monitoring stack deployment |
| Compatibility profiles | `strict_standard`, `simulator_extended`, `vendor_compat`, `local_dev` behavior checks | Vendor-specific certification claims |
| Conformance evidence | SEMI freeze-set service/RPC coverage tests and generated-proto version evidence | Legal SEMI compliance certification |
| Operations | Config validation, migration checks, backup/restore procedure, failure injection controls | High-availability clustered simulator |
| Multi-language readiness | Shared simulator fixtures for Python, C#, and C++ SDK contract tests | Implementing those SDKs inside simulator module |

## 3. Design Points

### 3.1 Security Profiles

Security behavior is controlled by explicit profile:

| Profile | Simulator Behavior |
|---|---|
| `strict_standard` | Standards-aligned responses, strict proto validation, no simulator-only response fields |
| `simulator_extended` | Enables diagnostics, failure injection, scenario labels, replay markers, and richer audit payloads |
| `vendor_compat` | Allows configured tolerance tests for missing optional fields and stream behavior deviations |
| `local_dev` | Allows insecure gRPC and small local stores only for local endpoints |

`local_dev` must be opt-in and must fail startup for non-local bind addresses unless explicitly overridden for tests.

### 3.2 TLS and mTLS

Production-like profiles require:

- server certificate configuration for inbound simulator gRPC services;
- client certificate verification for SDK and Consumer connections when mTLS is enabled;
- certificate subject/SAN mapping to principal or endpoint policy;
- expiration and handshake failure metrics;
- negative tests for missing, expired, untrusted, or mismatched certificates.

Insecure gRPC remains available only in `local_dev`.

### 3.3 Credential and ACL Operations

Phase 5 hardens E132 security operations:

- password rotation through `ChangeACLPassword`;
- hash algorithm versioning and migration hooks;
- lockout thresholds and lockout audit records;
- protection against deleting the last active admin path unless break-glass mode is explicitly enabled;
- complete privilege checks for SecurityAdmin RPCs;
- audit records for all security mutations.

No plaintext secret, full password hash, private key material, or high-volume payload body is written to normal logs.

### 3.4 Observability and Operations

Required endpoints or diagnostic surfaces:

| Surface | Purpose |
|---|---|
| Liveness | Process is running and event loop is responsive |
| Readiness | Metadata, security store, persistence, and gRPC services are initialized |
| Metrics | Prometheus-compatible or structured metrics export |
| Audit export | Append-only audit query/export for operational review |
| Config validation | Fail-fast validation for equipment model, security profile, persistence, TLS, and scenario config |
| Migration status | Current schema version and pending migration check |

Required metric families:

- active sessions by state and principal;
- authentication successes, failures, and lockouts;
- authorization denials by privilege;
- active, suspended, hibernated, and failed DCP count;
- generated, delivered, replayed, dropped, and duplicate delivery counts;
- delivery buffer depth and stream lag;
- metadata revision and validation status;
- persistence errors and migration status;
- TLS certificate expiration and handshake failures.

### 3.5 Conformance Evidence

Phase 5 creates repeatable evidence aligned to the repository conformance matrix:

- generated proto version or descriptor evidence for the selected freeze set;
- service/RPC tests for required E125, E132, and E134 rows;
- negative tests for standard `ErrorType` and `UnauthorizedOperationType`;
- E164 metadata validation results for the Hybrid Bonding model;
- compatibility-profile tests for strict, simulator-extended, vendor-compatible, and local-dev behavior;
- runtime contract tests for reconnect, DCP reconciliation, replay, duplicate identity, and overflow;
- audit and metrics coverage tests.

Evidence should be produced by tests and startup logs, not by hand-maintained claims.

### 3.6 Multi-Language SDK Readiness

The simulator must be usable as a stable target for Python, C#, C++, and future SDK implementations of the language-neutral SDK contract.

Requirements:

- deterministic fixtures for metadata, auth, DCP lifecycle, generated data, failure injection, and scenario playback;
- stable configuration names and equipment identities;
- profile-specific expected outputs documented in simulator tests;
- no Python SDK-specific assumptions in simulator behavior;
- generated records and notifications that include enough identity for SDK duplicate and replay tests.

## 4. Interface and State Impact

### 4.1 Service Interface Impact

The standards-facing gRPC surface remains E125/E132/E134. Phase 5 improves strictness, security, and evidence rather than adding new SEMI service shapes.

Operational endpoints such as metrics, readiness, audit export, and config validation are simulator operations surfaces and must be documented as non-SEMI extensions.

### 4.2 State Model Impact

New or hardened state:

| State | Meaning |
|---|---|
| `SecurityProfileState` | Active profile, TLS mode, local-dev guardrails |
| `CertificateIdentityPolicy` | Mapping rules from certificate identity to principal or endpoint |
| `CredentialPolicyState` | Hash version, rotation age, lockout thresholds |
| `ConformanceRunRecord` | Test run metadata and generated evidence pointers |
| `OperationalHealthState` | Readiness checks, dependency status, migration status |
| `FailureInjectionState` | Explicitly enabled simulator fault controls |

These states must be visible through diagnostics or logs without exposing secrets.

### 4.3 Compatibility Impact

Strict profile behavior cannot rely on simulator extensions. Simulator-extended profile can expose richer diagnostics, but each extension must be labeled so SDK tests can verify that public SDK APIs do not mistake extensions for SEMI standard fields.

Vendor-compat profile is for tolerance testing. It may simulate incomplete optional fields or stream-close behavior, but it must not silently redefine protobuf message shapes.

## 5. Testing and Acceptance Criteria

Phase 5 is accepted when these tests and evidence paths pass:

- TLS/mTLS positive and negative tests cover trusted, untrusted, expired, missing, and identity-mismatched certificates.
- `local_dev` insecure mode fails startup for non-local bind addresses unless an explicit test override is present.
- Password rotation, hash-version migration hook, lockout, and last-admin protection behave as configured.
- Every protected E125/E132/E134 RPC has an authorization positive and negative test.
- Health/readiness reports fail when persistence, metadata, security store, or TLS configuration is invalid.
- Metrics expose the required security, session, DCP, delivery, metadata, persistence, and TLS signals.
- Audit records exist for auth, authorization, ACL, session, DCP, metadata, persistence, and failure-injection events.
- Conformance test output includes generated proto/freeze-set evidence and service/RPC coverage for required matrix rows.
- Compatibility-profile tests prove strict behavior, simulator extension labeling, vendor tolerance, and local-dev restrictions.
- Shared simulator fixtures can run against at least the Python SDK contract tests without Python-specific simulator assumptions.

