# EDA & AI Integration Project

This project bridges SEMI Equipment Data Acquisition (EDA) standards with AI-facing tooling. It defines a SEMI EDA simulator, a language-neutral SDK contract, a Python SDK reference implementation, governed MCP access, and a conceptual AI agent path.

## Phase Status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Smallest MVP: simulator auth/ACL + in-memory session/DCP, SDK bootstrap + in-memory history, MCP read-only query tools | **Complete** |
| Phase 2 | Metadata/query completeness, SQLite durable persistence, MCP operational tooling | **Complete** |
| Phase 3 | HTTP transport, identity & rate limiting hardening, governance layer, delivery reliability | **Complete** |
| Phase 4 | Scenario richness, notify-then-query support, SDK runtime recovery | **Complete** |
| Phase 5 | Production security, governance hardening, compatibility profiles, shared SDK contract fixtures, multi-language readiness | **Complete** |

## Architecture

```text
AI Client / Agent / REST Client
        |
        v
MCP Adapter (stdio + HTTP transports, identity, rate limiting)
        |
        v
GovernedEdaService (operation classification, policy bounds, approval gating, audit)
        |
        v
Python SDK / EdaService (connection, session, DCP, Consumer receiver, history store)
        |
        v
SEMI EDA gRPC Services (E125 / E132 / E134 — generated stubs)
        |
        v
Simulator (Python gRPC server implementing EDA standards)
```

Key design rule: the Python SDK is the first reference implementation, not the normative implementation for every language. C# and C++ SDKs should implement the same SDK contract using native runtime patterns.

## Standards Baseline

The selected SEMI EDA freeze/version set is documented in [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md).

| Standard | Role |
|---|---|
| E179 | Common data types |
| E120 / E120.2 | Common Equipment Model and protobuf mapping |
| E125 / E125.2 | Equipment self-description and metadata services |
| E132 / E132.2 | Authentication, authorization, sessions, Consumer confirmation, interface discovery |
| E134 / E134.2 | Data collection plans, operational data streams, Consumer data collection |
| E164 | EDA common metadata conventions |
| E178 | EDA freeze/version set guide |

## Repository Structure

```text
eda-ai-project/
├── protos/                 # SEMI EDA proto definitions + generated Python stubs
├── pdfs/                   # SEMI standard reference PDFs (E120/E125/E132/E134/E164/E178)
├── docs/                   # Architecture, contracts, and conformance docs
├── simulator/              # Python EDA server simulator
│   ├── docs/               # Phase-specific delivery plans
│   ├── services/           # E125/E132/E134 gRPC servicers + gRPC runtime
│   ├── security/           # Auth/ACL logic (lockout, credential rotation, last-admin protection)
│   ├── model/              # Equipment definition (Hybrid Bonding C2W)
│   ├── persistence/        # PersistencePort interface + SQLite implementation
│   ├── scenario/           # Scenario engine + state machines + patterns
│   ├── scenarios/          # YAML scenario definitions (normal, drift, anomaly, alarm)
│   ├── web/                # Diagnostic web UI (FastAPI, port 51080)
│   └── config/             # Defaults + security profile definitions
├── sdks/
│   ├── contract/           # Shared language-neutral SDK contract fixtures (Phase 5)
│   │   ├── domain.json     # Domain model serialization examples
│   │   ├── error.json      # Typed error code mapping
│   │   ├── governance.json # Governance decision examples
│   │   ├── profile.json    # Compatibility profile examples
│   │   ├── replay.json     # Replay/duplicate suppression scenarios
│   │   └── manifest.json   # Fixture manifest and version
│   ├── python/             # Python SDK reference implementation
│   │   ├── docs/           # Phase-specific delivery plans
│   │   ├── eda_sdk/
│   │   │   ├── client/     # E125/E132/E134 gRPC clients
│   │   │   ├── consumer/   # E134 Consumer gRPC receiver
│   │   │   ├── governance/ # GovernedEdaService, GovernancePolicy, AuditEvent, ApprovalProvider, RateLimiter
│   │   │   ├── models/     # Domain records + metadata models
│   │   │   ├── runtime/    # ConnectionRegistry, runtime recovery state
│   │   │   ├── security/   # CredentialProvider abstraction
│   │   │   ├── store/      # SdkPersistencePort, in-memory + SQLite implementations
│   │   │   ├── transforms/ # Protobuf-to-domain-model conversion
│   │   │   ├── contract.py # SDK contract info, conformance status, fixture export
│   │   │   └── errors.py   # Typed SDK exception hierarchy
│   │   ├── web/            # SDK data explorer web UI (FastAPI, port 52080)
│   │   └── config/
│   ├── csharp/             # Future C# SDK
│   └── cpp/                # Future C++ SDK
├── mcp-server/             # MCP adapter
│   ├── docs/               # Phase-specific delivery plans
│   └── mcp_server/         # stdio_server, adapter, http_server, identity, rate_limiter, config
│                           # notification_manager (Phase 4 notify-then-query)
├── agent/                  # Python AI agent exploration path (placeholder)
│   ├── docs/
│   ├── tools/, agents/, chains/, notebooks/
└── tests/
    ├── test_integration/   # Full end-to-end tests (Phase 1–5 cross-validation)
    ├── test_eda_sdk/       # SDK unit/integration tests
    ├── test_simulator/     # Simulator-specific tests
    └── test_mcp_server/    # MCP adapter tests
```

## Development Quick Start

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
```

The proto generation command writes Python outputs to `protos/generated/`. These generated files are used by the E125, E132, and E134 gRPC implementation.

### Run the MCP stdio Server

For local MCP-client validation (e.g. Claude Desktop):

```powershell
$env:PYTHONPATH=".;sdks/python;mcp-server"
uv run python -m mcp_server.stdio_server
```

Bootstraps an in-process simulator and SDK, then serves read-only MCP query tools.

### Run Demo Web Applications

Three interactive demo servers are available:

```powershell
uv run python simulator_demo.py   # Simulator diagnostics UI  → http://localhost:51080
uv run python sdk_demo.py         # SDK data explorer UI      → http://localhost:52080
uv run python mcp_demo.py         # MCP HTTP playground       → http://localhost:53080
```

Each bootstraps an in-process simulator and exposes a web frontend for live exploration.

## Current Status

**Simulator** — Phase 1–5 complete:
- E132 gRPC: authentication, ACL, interface discovery, session registry
- E125 gRPC: full metadata coverage (structure, parameters, events, exceptions, type definitions, units, revisions)
- E134 gRPC: DCP lifecycle, Consumer push, generated data/event/exception/notification records
- SQLite persistence backend (Phase 2)
- Delivery reliability improvements (Phase 3)
- Scenario engine with YAML-defined scenarios: normal operation, bond force anomaly, alignment drift, particle event, high DCP load, multiple alarms (Phase 4)
- Security profiles: `strict_standard`, `simulator_extended`, `vendor_compat`, `local_dev` — with startup validation and non-local bind guards (Phase 5)
- Hardened auth/ACL: lockout thresholds, credential rotation hooks, last-admin protection (Phase 5)
- Diagnostic web UI with live WebSocket streaming

**Python SDK** — Phase 1–5 complete:
- E132/E125/E134 gRPC clients with full metadata query coverage
- Consumer gRPC server receiving simulator pushes
- In-memory and SQLite persistence backends
- `ConnectionRegistry` and runtime recovery state machine: reconnect, DCP reconciliation, degraded read-only (Phase 4)
- `GovernedEdaService` wrapping `EdaService`: operation classification (READ / DIAGNOSTIC / DATA_COLLECTION_WRITE / ADMIN / UNSAFE), `GovernancePolicy` bounds enforcement, `InMemoryApprovalProvider` with scoped token validation (argument hash, expiry, reuse), `WindowRateLimiter`, structured `AuditEvent` emission (Phase 3–5)
- Typed exception hierarchy: `EdaAuthenticationError`, `EdaAuthorizationError`, `EdaRateLimitedError`, `EdaApprovalRequiredError`, `EdaPolicyDeniedError`, etc. (Phase 5)
- `CredentialProvider` abstraction: `PlaintextCredentialProvider` (local-dev), `EnvCredentialProvider` (Phase 5)
- `get_sdk_contract_info()`, `get_conformance_status()`, `export_contract_fixture_set()` (Phase 5)
- SDK data explorer web UI

**MCP Adapter** — Phase 1–5 complete:
- stdio transport: read-only query tools and operational tools
- HTTP transport (`/health`, `/mcp/call`) with per-client token-bucket rate limiting and identity extraction
- Notify-then-query support via `NotificationManager` (Phase 4)
- Production startup validation: fails fast for missing auth, missing governance policy on writes, invalid local-dev exposure (Phase 5)
- MCP HTTP playground web demo

**Shared SDK Contract** (`sdks/contract/`) — Phase 5:
- Language-neutral JSON fixture set covering domain models, error codes, governance decisions, compatibility profiles, and replay/duplicate suppression scenarios
- Fixture manifest with version tracking (`SDK_CONTRACT_FIXTURE_VERSION`)
- Reusable by future C# and C++ SDK implementations

**Tests** — full integration + module-specific coverage across Phase 1–5:
- `test_phase5_governance.py` — approval scope, token expiry/reuse, rate limiting, audit redaction
- `test_phase5_readiness.py` — security profile validation, lockout audit, local-dev guard
- `test_phase5_production_boundary.py` — MCP startup validation, production profile checks
- `test_phase5_cross_validation.py` — cross-module governance and conformance evidence

## Documentation Map

| Document | Purpose |
|---|---|
| [docs/00-overview.md](docs/00-overview.md) | Project positioning, standards overview, structure, roadmap |
| [docs/01-eda-server-simulator.md](docs/01-eda-server-simulator.md) | Simulator design |
| [docs/02-eda-sdk.md](docs/02-eda-sdk.md) | Python SDK reference implementation |
| [docs/03-mcp-adapter.md](docs/03-mcp-adapter.md) | MCP adapter design |
| [docs/04-ai-agent-framework.md](docs/04-ai-agent-framework.md) | AI agent concept |
| [docs/05-runtime-contracts.md](docs/05-runtime-contracts.md) | Session, DCP projection, reconnect, ack, replay |
| [docs/06-data-contract.md](docs/06-data-contract.md) | Domain records, identity keys, timestamps, quality, query semantics |
| [docs/07-governance-contract.md](docs/07-governance-contract.md) | Shared policy, approval, rate limit, audit |
| [docs/08-compatibility-profile.md](docs/08-compatibility-profile.md) | Strict, simulator, vendor, and local-dev profiles |
| [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md) | SEMI conformance checklist |
| [docs/10-sdk-contract.md](docs/10-sdk-contract.md) | Language-neutral SDK contract for Python, C#, C++, and future SDKs |
| [docs/11-web-demo-apps.md](docs/11-web-demo-apps.md) | Simulator and SDK demo web application design |
| [docs/phase1-e2e-validation.md](docs/phase1-e2e-validation.md) | Phase 1 end-to-end validation plan |
| [docs/phase2-cross-validation.md](docs/phase2-cross-validation.md) | Phase 2 cross-module validation plan |
| [docs/phase3-cross-validation.md](docs/phase3-cross-validation.md) | Phase 3 cross-module validation plan |
| [docs/phase4-cross-validation.md](docs/phase4-cross-validation.md) | Phase 4 cross-module validation plan |
| [docs/phase5-cross-validation.md](docs/phase5-cross-validation.md) | Phase 5 cross-module validation plan |

Each module's `docs/` folder contains phase-specific delivery plans (`phase1-smallest-mvp.md` through `phase5-*.md`) and a `delivery-roadmap.md`.

## License

TBD
