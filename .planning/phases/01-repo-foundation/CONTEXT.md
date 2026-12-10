# Phase 1: Repo foundation — CONTEXT

Goal: Stand up the gsd-pstack repo skeleton (submodule layout, installer
entry points) so later phases have a stable base to build on.
Source: `.planning/ROADMAP.md`, Phase 1.

## Constraints

- `gsd-core/` and `plugins/` are git submodules and read-only in this repo:
  never edit or copy them (STATE.md Decisions 1 and 15).
- Updates flow via an automated bump-bot (`submodule-bump.yml`), not vendored
  copies (STATE.md Decision 1).
- gsd-pstack owns the repo skeleton and installer entry points; core install
  logic is not duplicated here (STATE.md Decision 2).
- Evidence: STATE.md PR table, Phase 1 row (`7a9ddc0`, initial commit).

## Acceptance

ROADMAP Phase 1 success criteria:

1. Repo layout with gsd-core + plugins referenced as submodules is in place.
2. Fresh-clone install path resolves both submodules without manual intervention.
3. Bump-bot decision (submodules vs. vendoring) is recorded in STATE.md.
