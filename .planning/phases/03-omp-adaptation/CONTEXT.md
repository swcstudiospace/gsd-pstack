# Phase 3: Omp adaptation — CONTEXT

Goal: Adapt the runner to the omp-plugin environment without forking
core behavior.
Source: `.planning/ROADMAP.md`, Phase 3.

## Constraints

- Omp adapter layer only: adapt behavior through a thin adapter layer in
  `omp-plugin/`; no fork of gsd-core or plugins (STATE.md Decision 3).
- `gsd-core/` and `plugins/` are read-only submodules: never edited or
  copied in this repo (STATE.md Decision 15).
- No duplicated core logic in the adapter (ROADMAP.md, Phase 3 success
  criterion 2).
- TS deviation recorded in STATE.md Decision 11: Omp skills are markdown
  + bash (`omp-plugin/skills/*/`, `omp-plugin/docs/*`, `scripts/*.sh` in
  that decision's wording); no TypeScript package was invented.
- Evidence: STATE.md PR table, Phases 2–4 row (`ccdb9a1`, PR #1).

## Acceptance

ROADMAP Phase 3 success criteria:

1. Adapter layer targets omp-plugin paths without modifying gsd-core or plugins.
2. No forked or duplicated core logic remains in the adapter.
3. Omp session runs the poteto flow end to end against the adapter.
