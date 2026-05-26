# MCP Adapter Phase 5 - Production Integration Design

## 1. Goal

Phase 5 hardens the MCP Adapter as a production AI-facing entry point over the governed SDK. It completes deployment security expectations, cross-adapter governance consistency, conformance evidence, operational observability, and integration readiness with future REST, CLI, C#, and C++ SDK paths. Agent Runtime compatibility is documented as a non-blocking future integration contract, not as a dependency for Phase 5 completion.

The adapter remains intentionally thin. Production readiness means the adapter is secure, observable, testable, and contract-aligned; it does not become an alternate SDK implementation.

## 2. Scope

| Area | Included in Phase 5 | Out of Scope |
|---|---|---|
| Production security | Authenticated transport, trusted identity mapping, deployment profile checks, secret redaction | Owning equipment credential storage outside SDK providers |
| Governance consistency | Shared operation classes, approval, rate limits, audit schema across MCP, REST, CLI, and future Agent paths | Adapter-specific policy divergence |
| Conformance evidence | MCP-to-SDK contract tests, governance tests, compatibility-profile behavior, SEMI evidence references | MCP claiming SEMI conformance independently of SDK/equipment |
| Observability | Health/readiness, structured logs, metrics, audit correlation, failure diagnostics | Full site reliability platform implementation |
| Integration | Future REST/CLI shape alignment, language-neutral SDK fixtures, non-blocking Agent Runtime compatibility notes | Implementing Agent Runtime or requiring Agent module tests |
| Release readiness | Config validation, deployment checklist, migration notes from local-dev to production | Custom customer deployment automation |

## 3. Design Points

### 3.1 Production Deployment Model

The production MCP Adapter process contains:

- MCP transport server (`streamable-http` preferred, SSE where required, stdio for local/dev only);
- MCP tool and resource registration;
- identity extraction and correlation ID middleware;
- governed SDK facade instance;
- structured logging and metrics emitters;
- audit sink integration through the SDK/governance layer;
- health and readiness endpoints for the adapter and SDK dependency state.

The adapter reads minimal local configuration. SDK equipment connections, credentials, TLS providers, compatibility profiles, persistence, and governance policy are loaded through the SDK configuration path.

### 3.2 Tool Surface Freezing

Phase 5 freezes the MCP tool names, argument schemas, operation classes, and response shapes used for production clients:

| Surface | Stability Rule |
|---|---|
| tool names | stable; breaking renames require versioned aliases |
| argument schemas | additive changes only unless a new tool version is introduced |
| response fields | SDK data-contract JSON fields remain stable |
| error codes | stable categories for validation, policy, approval, rate limit, SDK, and transport failures |
| resources | stable URI templates for connection, metadata, DCP, Consumer, and query context |

Tool schemas should be generated or validated against shared fixtures where possible so future adapters and language SDKs do not drift.

### 3.3 Future Agent Runtime Compatibility

Production proactive monitoring should use a dedicated Agent Client/Runtime when continuous stream processing is needed. That runtime is out of scope for MCP Adapter Phase 5. MCP provides:

- bounded read/query tools;
- governed operational tools;
- metadata and status resources;
- availability notifications;
- approval-token submission path where supported.

A future Agent Runtime should share:

- `GovernedEdaService` semantics;
- governance request fields;
- audit schema;
- approval provider;
- rate-limit/workflow-budget semantics;
- data-contract query result interpretation.

MCP Phase 5 must publish enough governance request and audit fixtures that a future Agent path can later prove equivalent decisions for equivalent operation, identity, equipment, and argument summaries. MCP Phase 5 does not require Agent module implementation or Agent Runtime tests.

### 3.4 Compatibility Profiles

The adapter honors SDK compatibility profiles without reinterpreting them:

| Profile | MCP Behavior |
|---|---|
| `strict_standard` | expose only standard-backed SDK behavior and reject extension-dependent arguments |
| `simulator_extended` | allow labeled simulator diagnostics and quality markers |
| `vendor_compat` | surface partial data warnings and typed SDK errors without fabricating state |
| `local_dev` | allow stdio or insecure local HTTP only with explicit opt-in |

Profile labels, quality markers, and SDK projection confidence must be preserved in MCP responses.

### 3.5 Observability and Operations

Production MCP deployments expose:

| Signal | Purpose |
|---|---|
| adapter health | process and transport availability |
| readiness | SDK configured, governance initialized, required tool groups loaded |
| request metrics | tool count, latency, failure class, rate-limit count |
| notification metrics | delivered, coalesced, dropped, per-client lag where available |
| governance metrics | allow, deny, approval required, rate limited, degraded read-only |
| SDK dependency metrics | surfaced SDK health, Consumer status, recovery state |
| structured logs | correlation ID, operation, identity summary, decision, safe result/error summary |

Metrics and logs must avoid raw credentials, certificate material, and unbounded payloads.

### 3.6 Release and Configuration Validation

Startup validation should fail fast for production profiles when:

- HTTP transport lacks authentication configuration;
- trusted header identity is enabled without trusted proxy configuration;
- write/admin tools are exposed without governance policy;
- local-dev security relaxations are selected for non-local hosts;
- query limits are missing;
- audit sink is unavailable when required;
- SDK configuration does not declare compatibility profiles.

Warnings are acceptable for optional tool groups, optional notifications, and absent Agent Runtime integration.

## 4. Governance and Security Impact

- MCP becomes a production AI-facing boundary and must treat identity mapping, request bounds, and audit as mandatory controls.
- Governance remains shared with REST, CLI, and future Agent paths; the adapter must not add hidden allowlists or bypasses.
- Write/admin tools require approval according to the governance contract and must fail closed if approval infrastructure is unavailable.
- Audit records must be complete enough to reconstruct who or what requested an action, what was requested, why it was allowed or denied, and what the SDK returned.
- Deployment profiles separate local development from production behavior.
- The adapter never stores equipment credentials or certificate private keys outside SDK credential/TLS providers.

## 5. Tests and Acceptance Criteria

Phase 5 is accepted when:

- Production startup validation fails closed for missing authentication, missing governance policy for writes, missing query bounds, or invalid local-dev exposure.
- Tool schemas, resource URIs, operation classes, and response fields are covered by contract fixtures.
- MCP governance fixtures are sufficient for future direct Agent tests to compare equivalent decisions for equivalent requests; Agent module tests are not required for MCP Phase 5 acceptance.
- Audit tests verify allowed, denied, approval-required, rate-limited, degraded-read-only, and failed SDK calls with redacted summaries.
- Compatibility-profile tests verify strict, simulator, vendor, and local-dev behavior at the MCP boundary.
- Observability tests verify health/readiness, metrics labels, correlation IDs, and safe logging.
- Notify-then-query tests remain bounded and do not convert MCP into a high-throughput stream.
- Conformance evidence links MCP behavior to SDK contract, data contract, governance contract, compatibility profile, and SEMI conformance matrix rather than duplicating EDA protocol logic in the adapter.
