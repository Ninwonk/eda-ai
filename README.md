# EDA & AI Integration Project

Bridging SEMI Equipment Data Acquisition (EDA) standards with modern AI capabilities — enabling AI agents to directly interact with semiconductor equipment through standardized gRPC interfaces.

## Overview

Semiconductor equipment exposes operational data through the SEMI EDA family of standards (E120, E125, E132, E134). This project builds the complete stack from equipment simulation to AI integration:

| Part | Component | Description | Status |
|------|-----------|-------------|--------|
| 1 | **EDA Server Simulator** | Python gRPC server simulating a Hybrid Bonding C2W equipment | In Design |
| 2A | **EDA SDK** | Protocol-agnostic EDA business library (Client + Consumer + Data Store) | In Design |
| 2B | **MCP Adapter** | Thin MCP shell mapping tools/resources to EDA SDK | In Design |
| 3 | **AI Agent Framework** | Autonomous agents importing EDA SDK directly | Conceptual |

## Equipment Model

The simulator models a **Hybrid Bonding Chip-to-Wafer (HB-C2W-9000)** equipment with two core modules:

```
Equipment: HB-C2W-9000
├── EFEM (Equipment Front-End Module)
│   ├── WaferLoadPort_1/2/3
│   ├── AtmosphericRobot
│   └── PreAligner
└── BondingModule
    ├── DiePickAndPlace
    ├── AlignmentSystem
    ├── BondHead
    ├── BondStage
    └── PreBondInspection
```

## Architecture

```
                   ┌──────────────────────────────────┐
                   │         Adapter Layer             │
                   │                                   │
┌───────────┐     │  ┌─────────┐  ┌──────┐  ┌──────┐ │
│ AI Client │◄MCP►│  │  MCP    │  │ REST │  │Agent │ │
│ (Claude,  │     │  │ Adapter │  │(future)│ │Tools │ │
│  Cursor)  │     │  └────┬────┘  └──┬───┘  └──┬───┘ │
└───────────┘     └───────┼──────────┼─────────┼─────┘
                          │          │         │
                          ▼          ▼         ▼
                   ┌──────────────────────────────────┐
                   │        EDA SDK (eda-sdk/)         │
                   │  Service Façade (async Python API)│
                   │                                   │
                   │  ┌───────────┐  ┌──────────────┐ │
                   │  │EDA Client │  │ EDA Consumer  │ │
                   │  │(gRPC out) │  │ (gRPC in)     │ │
                   │  └─────┬─────┘  └──────▲───────┘ │
                   │        │               │         │
                   │  ┌─────┴───────────────┘         │
                   │  │  Data Store (InfluxDB + cache) │
                   │  └───────────────────────────────┘│
                   └──────────┬────────────────────────┘
                              │ gRPC
                    ┌─────────┴──────────┐
                    │  EDA Equipment     │
                    │  (or Simulator)    │
                    └────────────────────┘
```

The **EDA SDK** is a standalone Python package encapsulating all EDA business logic. Adapters (MCP, REST, Agent tools) are thin shells that map their protocol onto the SDK's async API.

## SEMI Standards

| Standard | Role |
|----------|------|
| E179 | Common data types (ParameterValueType, ErrorType, UnitType) |
| E120 | Equipment hierarchy model (Equipment → Module → Subsystem → Component) |
| E125 | Equipment metadata services (parameters, state machines, events, exceptions) |
| E132 | Session management, security (ACL), interface discovery |
| E134 | Data collection plans (DCP), collected data reports, Consumer services |
| E164 | Common metadata conventions (CamelCase naming, event ID format, required state machines) |

## Project Structure

```
eda-ai-project/
├── protos/              # SEMI EDA .proto definitions (E179, E120, E125, E132, E134)
├── pdfs/                # SEMI standard reference PDFs
├── docs/                # Technical requirements documents
│   ├── 00-overview.md       # Background, standards, cross-cutting concerns, roadmap
│   ├── 01-eda-server-simulator.md   # Part 1 requirements
│   ├── 02-mcp-service-layer.md      # Part 2 requirements (SDK + adapters)
│   └── 03-ai-agent-framework.md     # Part 3 requirements
├── simulator/           # Part 1 — EDA Server Simulator
│   ├── generated/           # Auto-generated protobuf Python code
│   ├── services/            # gRPC servicer implementations (E125, E132, E134)
│   ├── model/               # Equipment model store & config loader
│   ├── simulation/          # Parameter simulation, event generation, scenarios
│   ├── config/              # Equipment YAML configuration
│   └── server.py            # Main entry point
├── eda-sdk/             # Part 2A — EDA Business SDK (protocol-agnostic)
│   ├── eda_sdk/
│   │   ├── service.py       # Service Façade (high-level async API)
│   │   ├── client/          # EDA Client module (gRPC client → equipment)
│   │   ├── consumer/        # EDA Consumer module (gRPC server ← equipment)
│   │   ├── store/           # Data Store (InfluxDB + in-memory hot cache)
│   │   ├── models/          # Domain model classes (dataclasses)
│   │   └── transforms/      # Protobuf ↔ domain model converters
│   ├── config/
│   └── pyproject.toml
├── mcp-server/          # Part 2B — MCP Adapter (thin shell over eda-sdk)
│   ├── tools/               # MCP tool → EdaService method mapping
│   ├── resources/           # MCP resource → EdaService method mapping
│   ├── config/              # MCP-specific configuration
│   └── server.py            # MCP server entry point
├── agent/               # Part 3 — AI Agent (imports eda-sdk directly)
│   ├── tools/               # LangChain tool wrappers → EdaService
│   ├── agents/              # Agent definitions
│   ├── chains/              # Reusable analysis chains
│   └── notebooks/           # Exploration notebooks
└── tests/               # Test suite
    ├── test_eda_sdk/
    ├── test_simulator/
    ├── test_mcp_server/
    └── test_integration/
```

## Tech Stack

| Component | Choice |
|-----------|--------|
| Language | Python 3.11+ |
| gRPC | grpcio + grpcio-tools |
| MCP | Official Python MCP SDK |
| Time-Series DB | InfluxDB 2.x + influxdb-client |
| Configuration | YAML |
| Testing | pytest + grpcio-testing |
| Proto definitions | Protocol Buffers 3 (proto3) |

## Roadmap

| Milestone | Scope |
|-----------|-------|
| M1 | Proto compilation & verification |
| M2 | Simulator: E132 session management, interface discovery |
| M3 | Simulator: E125 metadata services |
| M4 | Simulator: E134 DCP lifecycle & data collection |
| M5 | SDK: Package scaffold, domain models, EDA Client with E132 session lifecycle |
| M6 | SDK: E125 metadata + E134 DCP management |
| M7 | Simulator: Dynamic simulation, events, scenarios |
| M8 | SDK: Consumer gRPC server, InfluxDB integration, data queries |
| M9 | MCP Adapter: Tool/resource registration, end-to-end testing |
| M10 | Agent: LangChain integration importing eda-sdk directly |
| M11 | Agent: Multi-step autonomous workflows |

## Documentation

Full technical requirements are in the `docs/` folder:

- [Overview & Standards](docs/00-overview.md) — Background, SEMI EDA standards reference, cross-cutting concerns, project structure, milestones
- [EDA Server Simulator](docs/01-eda-server-simulator.md) — Equipment model, gRPC services, simulation engine, E164 compliance
- [EDA SDK & Service Adapters](docs/02-mcp-service-layer.md) — SDK Façade API, Client/Consumer modules, data store, MCP adapter mapping
- [AI Agent Framework](docs/03-ai-agent-framework.md) — Conceptual design, candidate frameworks, direct SDK integration

## License

TBD
