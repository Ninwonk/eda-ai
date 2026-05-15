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
        FutureAdapters[Future Adapters<br/>REST API / CLI]
    end

    %% SDK layer
    subgraph L2[EDA SDK Core]
        Service[EdaService Facade <br/> Async Python API]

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

        subgraph Store[Data Store]
            HotCache[In-memory Hot Cache<br/>recent DCR / events / exceptions]
            Influx[(InfluxDB 2.x<br/>time-series persistence)]
        end

        Models[Domain Models & Transforms<br/>protobuf ↔ dataclass/pydantic]
    end

    %% Simulator layer
    subgraph L1[EDA Server Simulator]
        SimServer[gRPC Server]

        E132[E132 Session Management<br/>Security / Interface Discovery]
        E125[E125 Equipment Metadata<br/>E120 hierarchy / E164 metadata]
        E134[E134 Data Collection<br/>DCP lifecycle / streams / performance]

        ModelStore[Equipment Model Store<br/>Hybrid Bonding C2W model]
        SimEngine[Simulation Engine<br/>parameters / events / exceptions / scenarios]
        SessionStore[Persistent Session Store<br/>file / SQLite]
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
    MCP -->|calls async SDK API| Service
    FutureAdapters -->|calls async SDK API| Service
    Agent -->|direct Python import| Service

    %% SDK internals
    Service --> SessionClient
    Service --> MetadataClient
    Service --> DcpClient
    Service --> Store
    Service --> Models

    ConsumerServer --> E134Consumer
    ConsumerServer --> E132Consumer
    ConsumerServer --> E125Consumer
    E134Consumer --> HotCache
    E134Consumer --> Influx
    E132Consumer --> HotCache
    E125Consumer --> HotCache
    HotCache --> Influx

    %% gRPC connections
    SessionClient <-->|E132 gRPC| E132
    MetadataClient <-->|E125 gRPC| E125
    DcpClient <-->|E134 gRPC| E134

    E132 -->|ConfirmConnection / session notices| E132Consumer
    E134 -->|ConsumerDataCollectionUsageStream<br/>ConsumerDataCollectionNotificationUsageStream| E134Consumer
    E125 -->|metadata revision notifications| E125Consumer

    %% Simulator internals
    SimServer --> E132
    SimServer --> E125
    SimServer --> E134

    E132 --> SessionStore
    E125 --> ModelStore
    E134 --> ModelStore
    E134 --> SimEngine
    ModelStore --> SimEngine

    %% Standards dependency
    Protos -.-> SimServer
    Protos -.-> Models
    E164 -.-> ModelStore

```