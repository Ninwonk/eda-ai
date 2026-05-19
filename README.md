# EDA & AI Integration Project

This project bridges SEMI Equipment Data Acquisition (EDA) standards with AI-facing tooling. It defines a SEMI EDA simulator, a language-neutral SDK contract, a Python SDK reference implementation, governed MCP access, and a conceptual AI agent path.

## Phase Status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Smallest MVP: simulator auth/ACL + in-memory session/DCP, SDK bootstrap + in-memory history, MCP read-only query tools | **Complete** |
| Phase 2 | Metadata/query completeness, SQLite durable persistence, MCP operational tooling | **Complete** |
| Phase 3 | HTTP transport, identity & rate limiting hardening, governance layer, delivery reliability | **First version complete** |
| Phase 4 | Scenario richness, notify-then-query support, SDK runtime recovery | Planned |
| Phase 5 | Production security, conformance evidence, multi-language SDK readiness | Planned |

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
│   ├── security/           # Auth/ACL logic
│   ├── model/              # Equipment definition (Hybrid Bonding C2W)
│   ├── persistence/        # PersistencePort interface + SQLite implementation
│   ├── web/                # Diagnostic web UI (FastAPI, port 51080)
│   └── config/             # Defaults
├── sdks/
│   ├── contract/           # Shared SDK schemas and conformance fixtures (future)
│   ├── python/             # Python SDK reference implementation
│   │   ├── docs/           # Phase-specific delivery plans
│   │   ├── eda_sdk/
│   │   │   ├── client/     # E125/E132/E134 gRPC clients
│   │   │   ├── consumer/   # E134 Consumer gRPC receiver
│   │   │   ├── governance/ # GovernedEdaService, GovernancePolicy, AuditEvent
│   │   │   ├── models/     # Domain records + metadata models
│   │   │   ├── store/      # SdkPersistencePort, in-memory + SQLite implementations
│   │   │   └── transforms/ # Protobuf-to-domain-model conversion
│   │   ├── web/            # SDK data explorer web UI (FastAPI, port 52080)
│   │   └── config/
│   ├── csharp/             # Future C# SDK
│   └── cpp/                # Future C++ SDK
├── mcp-server/             # MCP adapter
│   ├── docs/               # Phase-specific delivery plans
│   └── mcp_server/         # stdio_server, adapter, http_server, identity, rate_limiter, config
├── agent/                  # Python AI agent exploration path (placeholder)
│   ├── docs/
│   ├── tools/, agents/, chains/, notebooks/
└── tests/
    ├── test_integration/   # Full end-to-end tests (Phase 1/2/3 cross-validation)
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

**Simulator** — Phase 1/2/3 complete:
- E132 gRPC: authentication, ACL, interface discovery, session registry
- E125 gRPC: full metadata coverage (structure, parameters, events, exceptions, type definitions, units, revisions)
- E134 gRPC: DCP lifecycle, Consumer push, generated data/event/exception/notification records
- SQLite persistence backend (Phase 2)
- Delivery reliability improvements (Phase 3)
- Diagnostic web UI with live WebSocket streaming

**Python SDK** — Phase 1/2/3 complete:
- E132/E125/E134 gRPC clients with full metadata query coverage
- Consumer gRPC server receiving simulator pushes
- In-memory and SQLite persistence backends
- `GovernedEdaService` wrapping `EdaService`: operation classification (READ / DIAGNOSTIC / DATA_COLLECTION_WRITE / ADMIN / UNSAFE), `GovernancePolicy` bounds enforcement (time range, limit, parameter count), approval gating for DCP write operations, structured `AuditEvent` emission
- SDK data explorer web UI

**MCP Adapter** — Phase 1/2/3 complete:
- stdio transport: read-only query tools (`eda_list_connections`, `eda_get_consumer_status`, `eda_query_collected_data`, `eda_query_events`, `eda_query_exceptions`, `eda_query_notifications`)
- Phase 2 operational tools: plan management, metadata discovery, health checks
- Phase 3 HTTP transport (`/health`, `/mcp/call`) with per-client token-bucket rate limiting and identity extraction from trusted-proxy headers
- MCP HTTP playground web demo

**Tests** — full integration + module-specific coverage across Phase 1/2/3.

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
