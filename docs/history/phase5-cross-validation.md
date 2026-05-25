# Phase 5 Cross-Module Validation Plan

> Historical document: retained for traceability. Current alpha scope and acceptance criteria live in [../../ALPHA.md](../../ALPHA.md).

## 1. Objective

Phase 5 validates production readiness evidence across Simulator, Python SDK, MCP Adapter, and shared SDK contract fixtures.

The goal is to prove that security, governance, compatibility profiles, conformance evidence, and multi-language readiness are documented and testable without depending on Agent module behavior.

## 2. Validation Boundary

| Component | Phase 5 Validation Responsibility |
|---|---|
| Simulator | Enforce production-like security profiles, mTLS, credential rotation, lockout, metrics/readiness, compatibility profiles, and SEMI conformance evidence |
| Python SDK | Implement governed facade, shared contract fixtures, packaging/versioning rules, profile handling, and cross-language conformance expectations |
| MCP Adapter | Use production transport/security posture, shared governance decisions, audit, rate limits, approval flow, and production deployment checks |
| Shared SDK Contract | Provide golden files, profile fixtures, governance examples, and replay/duplicate scenarios for future C# and C++ SDKs |

Agent module behavior is out of scope for Phase 5 cross-module validation. Governance fixtures should be reusable by a future Agent Runtime, but no Agent implementation or Agent test is required for Phase 5 pass/fail.

## 3. Production Profile Checks

| Check | Modules | Pass Criteria |
|---|---|---|
| mTLS enforcement | Simulator + SDK + MCP | Production profile rejects insecure simulator/SDK/MCP transport configuration |
| Credential rotation | Simulator + SDK | SDK rotates ACL password through provider abstraction; simulator audits rotation and never exposes secret material |
| Lockout and auth failures | Simulator + SDK | Failed authentication increments lockout counters; SDK maps errors to typed auth failures |
| Governance approval flow | MCP + SDK | Write/admin operations require scoped approval tokens; token reuse outside scope is rejected |
| Rate limits and budgets | MCP + SDK | Tool limits, query bounds, and workflow budgets are enforced and audited |
| Compatibility profile labels | Simulator + SDK + MCP | Strict, simulator extension, vendor compatibility, and local-dev behavior are labeled in outputs and evidence |
| SEMI conformance matrix | Simulator + SDK | Required service/RPC/test evidence is mapped back to `docs/09-semi-conformance-matrix.md` |
| Contract fixtures | SDK + future SDKs | Shared fixtures cover serialization, errors, projection, replay, duplicate suppression, governance, and profile behavior |

## 4. Cross-Language Readiness Checks

| Fixture | Required Evidence |
|---|---|
| Domain model JSON | Python output matches language-neutral field names and nullability rules |
| Error mapping | Standard auth, authorization, timeout, profile, and policy failures have stable error codes |
| DCP projection sequences | Projection state transitions match runtime contract for reconnect, hibernation, unknown mutation outcome, and reconciliation |
| Data replay | Replayed records preserve identity, timestamps, and quality markers |
| Governance decisions | Approval-required, deny, rate-limited, degraded read-only, and allow responses are serialized consistently |
| Compatibility profiles | Strict and simulator-extension fixtures demonstrate labeled extensions and rejected unsupported behavior |

## 5. Operational Readiness Checks

| Check | Pass Criteria |
|---|---|
| Health/readiness | Simulator, SDK, and MCP expose startup/readiness/degraded states with actionable diagnostics |
| Metrics | Auth failures, active sessions, active DCPs, delivery lag, queue depth, dropped/replayed records, tool calls, and policy decisions are observable |
| Audit retention | Security, DCP, governance, and adapter audit events are append-only and redact secrets |
| Deployment profiles | Local-dev settings cannot be accidentally used as production defaults |
| Documentation traceability | Phase documents, validation plans, conformance matrix, and SDK contract fixtures cross-reference the same phase boundaries |

## 6. Negative Tests

| Scenario | Expected Result |
|---|---|
| Production profile uses insecure gRPC | Startup or readiness check fails with explicit configuration error |
| MCP admin tool lacks approval token | Governance returns `approval_required`; no SDK or simulator mutation occurs |
| Approval token is replayed with modified DCP definition | Governance rejects due to normalized argument hash mismatch |
| Simulator extension is requested under strict profile | SDK surfaces profile error and MCP returns safe tool error |
| Audit record contains credential material | Test fails; secret redaction is mandatory |

## 7. Evidence

Phase 5 validation produces:

- production profile configuration examples;
- security and governance audit samples with redaction checks;
- conformance matrix evidence links;
- shared SDK contract fixture set under `sdks/contract`;
- deployment readiness checklist results;
- cross-language readiness report for Python, C#, and C++ implementation planning.

## 8. Pass/Fail Criteria

Phase 5 passes when:

- production profiles enforce secure defaults and reject local-dev shortcuts;
- governance behavior is shared by MCP and SDK rather than duplicated in adapters;
- conformance and compatibility evidence can be traced to the selected SEMI freeze/version set;
- future C# and C++ SDK work can start from stable fixtures instead of Python internals.

Phase 5 fails when:

- production deployment depends on insecure defaults;
- audit records leak secrets or omit governance decisions;
- simulator extensions are indistinguishable from strict SEMI behavior;
- language-neutral SDK fixtures are missing for critical runtime, data, governance, and compatibility contracts.
