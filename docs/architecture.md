```mermaid
---
title:
    EDA & AI Integration System Architecture
config:
    theme: dark
---
flowchart TD
    
    %% User / AI layer
    subgraph L4[AI / User Layer]
        AIClient[MCP-compatible AI Client<br/>Claude Desktop / Codex / Other Clients]
        Agent[EDA AI Agent<br/>LangChain / LangGraph / Custom Agent]
        User[Engineer / Developer]
    end

    %% Adapter layer
    subgraph L3[Adapter Layer]
        MCP[MCP Adapter<br/>mcp-server]
        SDKWeb[SDK Demo Web App<br/>connect / DCP / DCR / history query]
        SimWeb[Simulator Demo Web App<br/>runtime diagnostics]
        Governance[GovernedEdaService<br/>shared policy / approval / audit]
        Policy[Policy Engine<br/>read / write / admin governance]
        McpAudit[Governance Audit Sink]
        FutureAdapters[Future Adapters<br/>REST API / CLI]
    end

    %% SDK layer
    subgraph L2[EDA SDK Contract + Python Reference]
        Contract[Language-neutral SDK Contract<br/>shared behavior / fixtures / conformance]
        Service[EdaService Facade <br/> Python async reference API]
        Creds[Credential Provider<br/>Vault / env / file]
        TlsSdk[TLS/mTLS Config<br/>certs / CA / server name]

        subgraph Client[EDA Client Module]
            SessionClient[E132 Session Client<br/>connect / keepalive / reconnect]
            MetadataClient[E125 Metadata Client<br/>structure / params / events]
            DcpClient[E134 Data Collection Client<br/>DCP CRUD / parameter reads]
        end

        subgraph Consumer[EDA Consumer Module]
            ConsumerServer[Consumer gRPC Server]
            E134Consumer[E134 DataCollectionConsumer<br/>DCR + DCP notifications]
            E132Consumer[E132 SessionConsumer<br/>ConfirmConnection / session notices]
            E125Consumer[E125 MetadataConsumer<br/>revision notifications]
        end

        subgraph Store[SDK History / Persistence Port]
            MemoryHistory[Phase 1 In-memory History<br/>DCR / events / exceptions]
            Queue[Target Durable Write Queue<br/>SQLite replay buffer]
            Influx[(Target InfluxDB 2.x<br/>time-series persistence)]
        end

        Models[Domain Models & Transforms<br/>contract models ↔ Python dataclass/pydantic]
    end

    %% Simulator layer
    subgraph L1[EDA Server Simulator]
        SimServer[gRPC Server]

        E132[E132 Session Management<br/>Security / Interface Discovery]
        Auth[Auth + ACL Services<br/>principal / role / privilege]
        SimAudit[Simulator Audit Log]
        E125[E125 Equipment Metadata<br/>E120 hierarchy / E164 metadata]
        E134[E134 Data Collection<br/>DCP lifecycle / streams / performance]

        ModelStore[Equipment Model Store<br/>Hybrid Bonding C2W model]
        SimEngine[Simulation Engine<br/>parameters / events / exceptions / scenarios]
        SimPersistence[Simulator Persistence Port<br/>Phase 1 memory / target SQLite]
        AclStore[ACL + Credential Store<br/>Phase 1 config / target SQLite]
    end

    %% Standards / proto
    subgraph STD[SEMI EDA Standards]
        Protos[Proto Definitions<br/>E179 / E120 / E125 / E132 / E134]
        E164[E164 Common Metadata Rules]
    end

    %% User interactions
    User --> AIClient
    User --> Agent

    AIClient -->|MCP tools/resources| MCP
    MCP --> Governance
    User --> SDKWeb
    User --> SimWeb
    SDKWeb -->|SDK facade API| Governance
    FutureAdapters --> Governance
    Agent -->|direct Python import| Governance
    Governance --> Policy
    Policy --> McpAudit
    Governance -->|calls SDK contract API| Service

    %% SDK internals
    Service --> Contract
    Contract -.-> Service
    Service --> SessionClient
    Service --> Creds
    Service --> TlsSdk
    Service --> MetadataClient
    Service --> DcpClient
    Service --> Store
    Service --> Models

    ConsumerServer --> E134Consumer
    ConsumerServer --> E132Consumer
    ConsumerServer --> E125Consumer
    E134Consumer --> MemoryHistory
    E134Consumer -. target .-> Queue
    Queue --> Influx
    E134Consumer -. target .-> Influx
    E132Consumer --> MemoryHistory
    E125Consumer --> MemoryHistory
    MemoryHistory -. target warm/merge .-> Influx

    %% gRPC connections
    SessionClient <-->|E132 gRPC over mTLS| E132
    MetadataClient <-->|E125 gRPC over mTLS| E125
    DcpClient <-->|E134 gRPC over mTLS| E134

    E132 -->|ConfirmConnection / session notices over mTLS| E132Consumer
    E134 -->|ConsumerDataCollectionUsageStream<br/>ConsumerDataCollectionNotificationUsageStream over mTLS| E134Consumer
    E125 -->|metadata revision notifications over mTLS| E125Consumer

    %% Simulator internals
    SimServer --> E132
    SimWeb -->|diagnostics snapshot API| ModelStore
    SimWeb -->|current values / run records| SimEngine
    SimWeb -->|session debug| E132
    SimWeb -->|DCP debug| E134
    E132 --> Auth
    Auth --> AclStore
    Auth --> SimAudit
    SimServer --> E125
    SimServer --> E134

    E132 --> SimPersistence
    E125 --> ModelStore
    E134 --> ModelStore
    E134 --> SimEngine
    ModelStore --> SimEngine

    %% Standards dependency
    Protos -.-> SimServer
    Protos -.-> Models
    E164 -.-> ModelStore

```
