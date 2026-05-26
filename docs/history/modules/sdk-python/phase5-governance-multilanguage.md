# Python SDK Phase 5 - Governance and Multi-Language Readiness Design

## 1. Goal

Phase 5 completes production-facing SDK behavior: `GovernedEdaService`, shared policy enforcement, approval, rate limiting, audit records, packaging/versioning rules, and conformance artifacts that allow future C# and C++ SDKs to implement the same language-neutral contract.

The Python SDK remains the first reference implementation, not the normative source for other languages. Normative behavior comes from the root SDK, runtime, data, governance, compatibility, and conformance contracts.

## 2. Scope

| Area | Included in Phase 5 | Deferred |
|---|---|---|
| Governed facade | Full `GovernedEdaService` wrapper over `EdaService` | Adapter-specific policy forks |
| Policy | Operation classification, risk attributes, default deny/allow rules, degraded read-only behavior | Site-specific policy authoring UI |
| Approval | Approval provider interface, scoped approval tokens, expiry and argument hash checks | Human workflow product integration |
| Rate limits | User, agent, operation, equipment, and workflow budget limits | Distributed global quota service |
| Audit | Append-only governance audit sink with redaction and result summaries | Enterprise SIEM deployment details |
| Multi-language | Shared fixtures, JSON schema/examples, conformance harness expectations | Full C# and C++ SDK implementation |
| Packaging | Python package metadata, versioning, compatibility labels, generated proto version checks | Public package registry release process |

## 3. Design Points

### 3.1 GovernedEdaService Placement

`GovernedEdaService` wraps `EdaService` and is the production entry point for MCP, agent, REST, CLI, and automation callers. It evaluates governance before invoking the SDK operation:

1. Build a governance request from caller identity, operation, equipment, and arguments.
2. Redact secrets and summarize large arguments.
3. Evaluate policy and rate limits.
4. Validate approval token if required.
5. Execute the underlying `EdaService` call only on `allow`.
6. Write audit record with decision and result/error summary.

E132 authorization still remains equipment authority after governance allows a call.

### 3.2 Operation Classification

Python SDK operations use the root governance classes:

| Class | SDK Examples |
|---|---|
| `read` | metadata reads, historical queries, current values |
| `diagnostic` | health, connection status, Consumer status, projection diagnostics, reconciliation without equipment mutation |
| `data_collection_write` | define, activate, deactivate, delete DCP |
| `admin` | ACL password rotation, security/session administration where exposed |
| `unsafe` | raw protobuf calls, arbitrary endpoint changes, unbounded queries |

Unknown operations default to `unsafe` or `deny` until explicitly classified.

### 3.3 Approval and Rate Limit Rules

Approval is required for:

- DCP writes above configured sampling or parameter-count thresholds;
- deletion of active plans;
- endpoint changes;
- admin/security operations;
- autonomous-agent write/admin requests without a workflow-specific allow policy.

Approval tokens are scoped to operation, equipment, caller, normalized argument hash, expiry, and execution count.

Rate limits apply independently by:

- user ID;
- agent ID or workflow ID;
- operation name and class;
- equipment name;
- query time range and result size;
- DCP aggregate sampling budget.

### 3.4 Audit and Redaction

The SDK writes governance audit records containing:

- timestamp and correlation ID;
- caller type, user ID, and agent ID where available;
- operation name and class;
- equipment name;
- redacted argument summary;
- risk attributes;
- decision and approval ID;
- SDK result summary or error summary;
- duration.

Audit records must not include plaintext credentials, challenge hashes, private keys, certificate material, full high-volume payloads, or raw unbounded query results.

### 3.5 Degraded Read-Only Governance

When Phase 4 runtime state reports unresolved recovery, governance can return `degraded_read_only`. In that mode:

- local durable reads may continue if results are labeled `local_only`;
- metadata/status diagnostics may be allowed;
- DCP writes and admin operations are denied or held until the equipment returns to a stable state;
- audit records must show degraded mode as part of the decision context.

### 3.6 Multi-Language Readiness

Python Phase 5 produces artifacts under the shared SDK contract area, but this document only defines the Python obligations:

- exported JSON examples for all public domain models;
- request/response golden files for representative SDK operations;
- DCP projection event sequences;
- durable replay and duplicate suppression scenarios;
- governance decision examples;
- compatibility profile examples;
- proto version reporting checks.

These artifacts allow C# and C++ SDKs to prove equivalent behavior without copying Python implementation details.

### 3.7 Packaging and Versioning

Python package versioning must identify:

- SDK package version;
- supported SEMI proto freeze/version set;
- generated protobuf code version;
- SDK contract fixture version;
- compatibility profile version;
- storage schema version for durable queue/checkpoint/query store.

Breaking changes to public domain field names, query semantics, governance decisions, or runtime recovery behavior require a contract version update and fixture refresh.

## 4. Interface and State Impact

### 4.1 Public API Additions

Phase 5 completes:

- `GovernedEdaService`
- `PolicyEngine`
- `ApprovalProvider`
- `RateLimiter`
- `AuditSink`
- `ArgumentSummarizer`
- `DecisionCache`

It may also add:

- `get_sdk_contract_info()`
- `get_conformance_status()`
- `export_contract_fixture_set()`

### 4.2 Configuration Additions

Phase 5 adds configuration for:

- governance enablement and default decision;
- operation classification overrides;
- approval provider type and token validation settings;
- per-caller and per-equipment rate limits;
- query bounds and workflow budgets;
- audit sink destination and redaction policy;
- contract fixture version and compatibility profile version.

### 4.3 Error and Audit Impact

The SDK adds policy errors:

- `EdaPolicyDeniedError`
- `EdaApprovalRequiredError`
- `EdaRateLimitedError`
- `EdaGovernanceConfigurationError`

Every governed call produces an audit outcome, including denied calls and validation failures before SDK execution.

## 5. Test and Acceptance Criteria

- `GovernedEdaService` evaluates policy before every wrapped SDK operation.
- Read and diagnostic calls are allowed only within configured bounds.
- DCP write/admin calls require approval unless explicitly allowed by policy.
- Approval tokens cannot be reused across materially different arguments, equipment, caller, or expired scope.
- Rate limits apply by user, agent/workflow, operation class, and equipment.
- Audit records are written for allow, deny, approval-required, rate-limited, SDK-error, and degraded-read-only outcomes.
- Audit redaction tests prove secrets and high-volume payloads are not persisted.
- Degraded runtime state allows only governed local reads and diagnostics.
- Shared fixtures demonstrate domain model serialization, replay behavior, DCP projection sequences, governance decisions, and compatibility profile labels.
- Python package metadata reports SDK, proto, fixture, profile, and storage schema versions.
