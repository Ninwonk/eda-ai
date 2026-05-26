# MCP Adapter Delivery Roadmap

## Phase 1 - Smallest MVP

Deliver the read-only query adapter described in [phase1-smallest-mvp.md](phase1-smallest-mvp.md):

- stdio MCP server;
- read-only historical query tools;
- connection and Consumer status resources;
- SDK exception-to-MCP error mapping;
- no adapter-local persistence.

## Phase 2 - Operational Tooling

Detailed design: [phase2-operational-tooling.md](phase2-operational-tooling.md)

- Add controlled connection and DCP setup tools for operator/demo contexts.
- Add policy classes for read, data-collection write, and admin tools.
- Add argument validation and query-window bounds.
- Add tool response summaries for trend/range queries.
- Keep all production calls behind `GovernedEdaService`.

## Phase 3 - Transport and Identity Hardening

Detailed design: [phase3-transport-identity-hardening.md](phase3-transport-identity-hardening.md)

- Add Streamable HTTP/SSE transport.
- Add authenticated user/client identity mapping.
- Add rate-limit behavior and storage-degraded status propagation.
- Add audit records for every tool call.
- Reject untrusted identity headers and non-local insecure transport in production profiles.

## Phase 4 - Notify-Then-Query Support

Detailed design: [phase4-notify-then-query.md](phase4-notify-then-query.md)

- Add lightweight MCP notifications for "new alarm available" or "resource updated" where the chosen MCP client supports them.
- Keep notification payloads small and require follow-up query tools for details.
- Do not use MCP as the primary high-throughput data stream.
- Coalesce and rate-limit notifications so SDK ingestion is never blocked by MCP clients.

## Phase 5 - Production Integration

Detailed design: [phase5-production-integration.md](phase5-production-integration.md)

- Harden MCP as a production AI-facing boundary with startup validation, secure transport, identity, audit, and observability.
- Document non-blocking compatibility with a dedicated Agent Client/Runtime when proactive stream processing is required.
- Use MCP for tools/resources and a separate event stream for long-running subscriptions.
- Keep governance decisions consistent with future REST/CLI paths and publish fixtures that future Agent paths can reuse.
- Preserve language-neutral SDK contract behavior for future C# and C++ SDK implementations.
