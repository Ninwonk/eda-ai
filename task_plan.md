# Task Plan

## Goal

Update the architecture documentation to reflect the agreed Phase 1 MVP:

- SDK persistence is part of the long-term design, but Phase 1 only reserves persistence interfaces and keeps received history in memory.
- Simulator owns Phase 1 data generation, access control, user authentication, ACL, and in-memory session/DCP state.
- MCP Adapter Phase 1 exposes historical data/event/exception query capabilities only.
- Each major module gets local docs under its own `docs/` folder, including Phase 1 and staged delivery design.

## Phases

| Phase | Status | Scope |
|---|---|---|
| 1 | complete | Review existing architecture docs for conflicts |
| 2 | complete | Add module-local MVP and staged delivery docs |
| 3 | complete | Update README and root overview references |
| 4 | complete | Validate links and terminology consistency |

## Decisions

- Use `phase1-smallest-mvp.md` as the module-local MVP document name.
- Use `delivery-roadmap.md` as the module-local full delivery plan document name.
- Keep root docs as architecture contracts; module docs become implementation planning entry points.
