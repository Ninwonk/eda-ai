# Part 8 - Compatibility Profile

> **Document set navigation:**
> - [00-overview.md](00-overview.md) - Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) - Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) - Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) - Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) - Part 4: AI Agent Framework
> - [05-runtime-contracts.md](05-runtime-contracts.md) - Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) - Data Contract
> - [07-governance-contract.md](07-governance-contract.md) - Governance Contract
> - **08-compatibility-profile.md** - Compatibility Profile *(this file)*
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) - SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) - Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) - Demo Web Applications

## 10.1 Objective

This document defines compatibility profiles that prevent the SDK from being overfit to the project simulator.

The simulator should be useful and standards-aligned, but the SDK must also handle real equipment behavior, incomplete optional fields, vendor-specific errors, and stream behavior differences.

## 10.2 Profiles

| Profile | Purpose |
|---|---|
| `strict_standard` | Exercise SEMI proto compatibility and standard behavior as closely as possible |
| `simulator_extended` | Enable project-specific simulator features used for testing, observability, and AI workflows |
| `vendor_compat` | Tolerate real equipment deviations through explicit mapping rules |
| `local_dev` | Disable production-only security requirements for local development only |

Every equipment connection declares a profile. The profile affects validation strictness, error mapping, retry behavior, and extension handling.

Profiles are evaluated against the freeze/version set and service coverage checklist in [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md). A profile can relax validation behavior, but it cannot silently redefine a SEMI message shape. Profile-specific extensions must remain labeled as extensions.

## 10.3 Strict Standard Profile

`strict_standard` is used for conformance-oriented tests.

Rules:

- use generated proto classes without SDK-specific extensions;
- prefer standard E125/E132/E134 error fields;
- reject malformed or missing required protocol fields;
- avoid simulator-only state values in external responses;
- verify metadata against E164 rules where applicable.

This profile is the baseline for proto compatibility tests.

## 10.4 Simulator Extended Profile

`simulator_extended` enables features that make the simulator useful for development and failure testing.

Allowed extensions:

- internal DCP states such as `ACTIVATING` and SDK-projected `HIBERNATED`;
- data quality markers such as `simulated`, `replayed`, and `estimated`;
- scenario-driven performance degradation;
- deterministic failure injection;
- rich audit and diagnostic payloads;
- local projection diagnostics.

Extensions must not leak into SDK public APIs as if they were SEMI standard fields. They are exposed as SDK domain metadata with profile labels.

## 10.5 Vendor Compatibility Profile

`vendor_compat` handles real equipment differences through explicit adapters and mapping rules.

Potential differences:

- optional fields omitted or inconsistently populated;
- incomplete error information;
- non-standard error messages;
- stream close without final notification;
- sequence numbers missing or scoped differently;
- metadata locator naming differences;
- mTLS certificate identity patterns that differ by deployment;
- DCP hibernation or performance status not implemented.

The SDK response to vendor differences is:

- preserve raw diagnostic information in internal logs;
- map known deviations into typed SDK warnings or partial quality markers;
- avoid fabricating authoritative equipment state;
- reconcile via standard query RPCs where possible;
- expose `UNKNOWN` projection state when confidence is insufficient.

## 10.6 Local Development Profile

`local_dev` allows:

- insecure gRPC;
- file/env credentials;
- simplified ACL bootstrap;
- disabled certificate validation;
- smaller durable queues;
- in-memory stores for tests.

`local_dev` must be opt-in per config. It must not be selected by default for non-local hosts.

## 10.7 Error Mapping Contract

SDK errors include:

| Error | Use |
|---|---|
| `EdaAuthenticationError` | Authentication failed or credentials rejected |
| `EdaAuthorizationError` | E132 authorization or governance denial |
| `EdaProtocolError` | Malformed or incompatible protocol response |
| `EdaUnsupportedFeatureError` | Equipment lacks required interface or feature |
| `EdaPartialDataWarning` | Response accepted with missing optional fields |
| `EdaStateUnknownError` | Operation outcome cannot be determined without reconciliation |
| `EdaTransportError` | gRPC transport, TLS, DNS, or connectivity failure |

When vendor responses lack enough detail, SDK chooses the least specific correct error and preserves details in diagnostics.

## 10.8 Configuration

Example:

```yaml
eda_sdk:
  equipment_connections:
    - name: "HB-C2W-9000-A"
      compatibility_profile: "simulator_extended"
      freeze_set: "eda-1225"
      strict_proto_validation: true
      allow_profile_extensions: true
    - name: "VendorTool-01"
      compatibility_profile: "vendor_compat"
      vendor:
        name: "example-vendor"
        error_mapping: "./config/vendor/example-vendor-errors.yaml"
        locator_mapping: "./config/vendor/example-vendor-locators.yaml"
```

## 10.9 Test Matrix

| Test Type | strict_standard | simulator_extended | vendor_compat | local_dev |
|---|---:|---:|---:|---:|
| Proto compatibility | Required | Required | Required | Optional |
| E164 metadata validation | Required | Required | Advisory | Optional |
| Security/mTLS | Required | Required | Required when configured | Optional |
| Failure injection | Optional | Required | Optional | Optional |
| Partial field handling | Reject | Accept if extension allows | Required | Optional |
| Projection reconciliation | Required | Required | Required | Required |

## 10.10 Test Obligations

Compatibility tests must cover:

- strict profile rejecting malformed required fields;
- simulator profile exposing extensions only as profile-labeled metadata;
- vendor profile accepting missing optional fields with warnings;
- error mapping when `UnauthorizedOperationType` or `ErrorType` is incomplete;
- stream break without terminal notification;
- missing sequence numbers and fallback duplicate identity.
