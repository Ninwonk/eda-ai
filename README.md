# EDA & AI Integration Project

This project bridges SEMI Equipment Data Acquisition (EDA) standards with AI-facing tooling. It defines a SEMI EDA simulator, a language-neutral SDK contract, a Python SDK reference implementation, governed MCP access, and a conceptual AI agent path.

The current repository is primarily architecture and scaffold. Implementation should follow the contracts in `docs/` rather than inferring behavior from placeholder folders.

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
│   ├── generated/
│   ├── services/
│   ├── security/
│   ├── model/
│   ├── persistence/
│   ├── simulation/
│   └── config/
├── sdks/
│   ├── contract/           # Shared SDK schemas, golden files, conformance fixtures
│   ├── python/             # Python SDK reference implementation scaffold
│   │   ├── eda_sdk/
│   │   │   ├── client/
│   │   │   ├── consumer/
│   │   │   ├── governance/
│   │   │   ├── models/
│   │   │   ├── security/
│   │   │   ├── store/
│   │   │   └── transforms/
│   │   └── config/
│   ├── csharp/             # Future C# SDK implementation
│   └── cpp/                # Future C++ SDK implementation
├── mcp-server/             # MCP adapter scaffold
│   ├── tools/
│   ├── resources/
│   └── config/
├── agent/                  # Python AI agent exploration path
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

## Roadmap

The detailed roadmap is maintained in [docs/00-overview.md](docs/00-overview.md). The current architectural milestones are:

| Milestone | Scope |
|---|---|
| M1 | Proto build and verification |
| M2-M4 | Simulator security, metadata, and data collection |
| M5 | Language-neutral SDK contract and Python SDK foundation |
| M6-M9 | Runtime/data contracts, simulator richness, SDK data collection, Consumer store |
| M10-M13 | Shared governance, MCP adapter, agent exploration/workflows |
| M14 | SEMI conformance evidence |
| M15 | Multi-language SDK readiness for C# and C++ |

## Current Status

- Documentation and architecture contracts are the source of truth.
- Directory scaffolds are aligned with the proposed project structure.
- Most implementation files are placeholders; behavior should be added against the conformance matrix and SDK contract.

## License

TBD
