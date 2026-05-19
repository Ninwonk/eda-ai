# EDA & AI Integration Project

This project bridges SEMI Equipment Data Acquisition (EDA) standards with AI-facing tooling. It defines a SEMI EDA simulator, a language-neutral SDK contract, a Python SDK reference implementation, governed MCP access, and a conceptual AI agent path.

The current repository is primarily architecture and scaffold. Implementation should follow the contracts in `docs/` and the module-local plans under each module's `docs/` folder rather than inferring behavior from placeholder folders.

## Phase 1 MVP Boundary

The first MVP is intentionally smaller than the production target:

- **Simulator**: implements authentication, ACL checks, in-memory session state, in-memory DCP state, generated DCR/event/exception push, and a reserved persistence interface.
- **Python SDK**: initializes the Phase 1 loop by establishing the connection, defining/activating default DCPs, receiving Consumer data, keeping in-memory historical data/event/exception storage, and reserving a persistence interface. It does not write SDK data to disk in Phase 1.
- **MCP Adapter**: exposes read-only historical query tools over SDK memory for data, events, exceptions, notifications, and Consumer status. It does not initialize connections or DCPs in Phase 1.
- **Agent**: remains an exploration/demo path for read-only historical questions; proactive streaming requires a later Agent Client/Runtime.

## Architecture

```text
AI Client / Agent / Future REST or CLI
        |
        v
MCP Adapter / Agent Wrappers
        |
        v
Governed SDK Facade
        |
        v
Language-Neutral SDK Contract
        |
        v
Python SDK Reference Implementation
        |
        v
SEMI EDA Equipment or Simulator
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
├── protos/                 # SEMI EDA proto definitions
├── pdfs/                   # SEMI standard reference PDFs
├── docs/                   # Architecture, contracts, and conformance docs
├── simulator/              # Python EDA server simulator scaffold
│   ├── docs/
│   ├── generated/
│   ├── services/
│   ├── security/
│   ├── model/
│   ├── persistence/
│   ├── simulation/
│   ├── web/                 # Simulator diagnostics demo web app
│   └── config/
├── sdks/
│   ├── contract/           # Shared SDK schemas, golden files, conformance fixtures
│   ├── python/             # Python SDK reference implementation scaffold
│   │   ├── docs/
│   │   ├── eda_sdk/
│   │   │   ├── client/
│   │   │   ├── consumer/
│   │   │   ├── governance/
│   │   │   ├── models/
│   │   │   ├── security/
│   │   │   ├── store/
│   │   │   └── transforms/
│   │   ├── web/             # SDK demo web app
│   │   └── config/
│   ├── csharp/             # Future C# SDK implementation
│   └── cpp/                # Future C++ SDK implementation
├── mcp-server/             # MCP adapter scaffold
│   ├── docs/
│   ├── tools/
│   ├── resources/
│   └── config/
├── agent/                  # Python AI agent exploration path
│   ├── docs/
│   ├── tools/
│   ├── agents/
│   ├── chains/
│   └── notebooks/
└── tests/
    ├── test_eda_sdk/
    ├── test_simulator/
    ├── test_mcp_server/
    └── test_integration/
```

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
| [simulator/docs/phase1-smallest-mvp.md](simulator/docs/phase1-smallest-mvp.md) | Simulator Phase 1 MVP design |
| [simulator/docs/phase2-durable-baseline.md](simulator/docs/phase2-durable-baseline.md) | Simulator Phase 2 durable baseline design |
| [simulator/docs/phase3-delivery-reliability.md](simulator/docs/phase3-delivery-reliability.md) | Simulator Phase 3 delivery reliability design |
| [simulator/docs/phase4-scenario-richness.md](simulator/docs/phase4-scenario-richness.md) | Simulator Phase 4 scenario richness design |
| [simulator/docs/phase5-production-readiness.md](simulator/docs/phase5-production-readiness.md) | Simulator Phase 5 production readiness design |
| [simulator/docs/delivery-roadmap.md](simulator/docs/delivery-roadmap.md) | Simulator staged delivery plan |
| [sdks/python/docs/phase1-smallest-mvp.md](sdks/python/docs/phase1-smallest-mvp.md) | Python SDK Phase 1 MVP design |
| [sdks/python/docs/phase2-metadata-query-completeness.md](sdks/python/docs/phase2-metadata-query-completeness.md) | Python SDK Phase 2 metadata and query completeness design |
| [sdks/python/docs/phase3-durable-persistence.md](sdks/python/docs/phase3-durable-persistence.md) | Python SDK Phase 3 durable persistence design |
| [sdks/python/docs/phase4-runtime-reliability.md](sdks/python/docs/phase4-runtime-reliability.md) | Python SDK Phase 4 runtime reliability design |
| [sdks/python/docs/phase5-governance-multilanguage.md](sdks/python/docs/phase5-governance-multilanguage.md) | Python SDK Phase 5 governance and multi-language readiness design |
| [sdks/python/docs/delivery-roadmap.md](sdks/python/docs/delivery-roadmap.md) | Python SDK staged delivery plan |
| [mcp-server/docs/phase1-smallest-mvp.md](mcp-server/docs/phase1-smallest-mvp.md) | MCP Adapter Phase 1 MVP design |
| [mcp-server/docs/phase2-operational-tooling.md](mcp-server/docs/phase2-operational-tooling.md) | MCP Adapter Phase 2 operational tooling design |
| [mcp-server/docs/phase3-transport-identity-hardening.md](mcp-server/docs/phase3-transport-identity-hardening.md) | MCP Adapter Phase 3 transport and identity hardening design |
| [mcp-server/docs/phase4-notify-then-query.md](mcp-server/docs/phase4-notify-then-query.md) | MCP Adapter Phase 4 notify-then-query design |
| [mcp-server/docs/phase5-production-integration.md](mcp-server/docs/phase5-production-integration.md) | MCP Adapter Phase 5 production integration design |
| [mcp-server/docs/delivery-roadmap.md](mcp-server/docs/delivery-roadmap.md) | MCP Adapter staged delivery plan |
| [agent/docs/phase1-smallest-mvp.md](agent/docs/phase1-smallest-mvp.md) | Agent Phase 1 demo-path design |
| [agent/docs/delivery-roadmap.md](agent/docs/delivery-roadmap.md) | Agent staged delivery plan |

## Roadmap

The detailed roadmap is maintained in [docs/00-overview.md](docs/00-overview.md). The current architectural milestones are:

| Milestone | Scope |
|---|---|
| Phase 1 | Smallest MVP: simulator auth/ACL + in-memory session/DCP, SDK bootstrap connection/DCP/Consumer + in-memory history, MCP historical query validation |
| Phase 2 | Metadata and query completeness, controlled operator tooling, simulator durable baseline |
| Phase 3 | Durable SDK persistence, data delivery reliability, transport/identity hardening |
| Phase 4 | Scenario richness, notify-then-query support, SDK runtime recovery, and optional future Agent Client compatibility notes |
| Phase 5 | Production security, governance, conformance evidence, and multi-language SDK readiness |

## Development Quick Start

Phase 1 now has a runnable Python reference loop. It uses one project-level `uv`
environment. E132 authentication, ACL visibility, interface discovery, and
session registry access run through generated SEMI E132 gRPC stubs. Phase 1
metadata reads run through generated SEMI E125 gRPC stubs. The Phase 1 E134 DCP
lifecycle and Consumer data push path also run through generated SEMI E134 gRPC
stubs for the default collection loop, with the SDK Consumer endpoint passed
through the E132 session request.

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
```

The proto generation command writes Python outputs to `protos/generated/`. These
generated files are used by the E125, E132, and E134 gRPC implementation and
remain the protocol baseline for deeper service coverage.

### Run the Phase 1 MCP stdio Server

For local MCP-client validation, start the stdio server with the project module
paths on `PYTHONPATH`:

```powershell
$env:PYTHONPATH=".;sdks/python;mcp-server"
uv run python -m mcp_server.stdio_server
```

The server bootstraps a Phase 1 simulator and SDK collection automatically, then
serves these read-only MCP tools:

- `eda_list_connections`
- `eda_get_consumer_status`
- `eda_query_collected_data`
- `eda_query_events`
- `eda_query_exceptions`
- `eda_query_notifications`

## Current Status

- Architecture contracts and module-local Phase 1 plans remain the source of truth.
- Python proto generation from checked-in SEMI proto files is working.
- Simulator Phase 1 has E125 gRPC metadata reads, E132 gRPC auth, ACL visibility, interface discovery, in-memory session registry, E134 gRPC DCP management, E134 Consumer push, in-memory DCP state, generated data/event/exception/notification records, and a reserved persistence port.
- Python SDK Phase 1 can establish the E132 session through gRPC, pass its E134 Consumer endpoint through the E132 session request, read metadata through E125 gRPC, define/activate the default DCP through E134 gRPC, receive E134 Consumer pushes, keep in-memory history, and expose typed query APIs.
- MCP Adapter Phase 1 exposes read-only historical query methods over SDK memory and keeps no adapter-local data store.
- Integration tests validate E125 gRPC metadata reads, E132 gRPC authentication, ACL and active-session registry reads, E134 gRPC DCP/Consumer push with automatic Consumer endpoint propagation, SDK-owned bootstrap, simulator push, SDK memory history, MCP historical query, MCP stdio JSON-RPC handling, DCP lifecycle, query filters, ACL denial, restart memory loss, generated proto imports, and invalid-principal rejection.

## Phase 1 Implementation Boundary

Phase 1 is complete as a local reference implementation for the agreed MVP
boundary. E125 metadata reads, E132 authentication/ACL/interface discovery/
session registry, and E134 DCP management/Consumer data push are implemented
over generated SEMI gRPC stubs for the default collection loop. Broader E125
metadata coverage, broader E134 report semantics, vendor equipment interop,
durable SDK persistence, and proactive Agent streaming remain later roadmap
items.

## License

TBD
