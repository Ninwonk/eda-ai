# SDK API Surface

This document describes the current `v0.2.0-alpha` Python SDK boundary.

## Public API

`eda_sdk.interfaces.PublicEdaService` is the public protocol for local alpha
users and smoke tests. It covers:

- connection lifecycle: `connect`, `disconnect`, `health_check`, `list_connections`
- default collection: `start_default_collection`, `stop_default_collection`
- history queries: `query_collected_data`, `query_events`, `query_exceptions`, `query_notifications`
- status: `get_consumer_status`, `get_runtime_status`

Code outside the SDK should target this protocol or `GovernedEdaService`, not
internal dictionaries such as `_sessions`, `_connections`, `_e134_clients`, or
`_registry`.

## Experimental API

Metadata, live-state reads, DCP write operations, reconciliation, clock drift,
stream status, and security-admin helpers remain experimental for alpha. Demo
write paths must go through `GovernedEdaService` with approval gating.

## Internal API

Generated protobuf modules, persistence ports, simulator registries, runtime
manager state, and raw mutation helpers are internal implementation details.
They may change before beta.

## Runtime Managers

`EdaService` now owns managers instead of directly owning all runtime state:

- `ConnectionManager`: equipment connection config, credentials, E132/E125 clients
- `SessionManager`: E132 sessions, connection registry, reconnect threads
- `ConsumerManager`: E134 Consumer server, stream state, clock drift samples
- `DcpManager`: E134 clients, active plans, plan projections
- `HistoryService`: query store reference and fallback signals
- `RuntimeDiagnostics`: read-only composition over runtime diagnostic state

The old private attributes remain as aliases during alpha to preserve existing
tests and internal compatibility, but manager instances own the data.

## Fallback Signals

Live-to-history or live-to-projection fallbacks are observable through:

```python
signals = sdk.get_fallback_signals()
```

Each signal includes operation, equipment name, fallback source, reason, and
timestamp. Call `sdk.clear_fallback_signals()` to reset the in-process list.
