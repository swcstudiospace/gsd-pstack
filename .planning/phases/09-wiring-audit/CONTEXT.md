# Phase 9: Cross-project wiring + audit — CONTEXT

Goal: Cross-project counts and catalog wiring cannot drift silently, and
every v2 acceptance criterion maps to evidence.

## Constraints

- Smallest change; deletion before addition; prove against the real artifact.
- `gsd-core/` and `plugins/` are read-only submodules: audit reads them,
  never edits or copies them. This repo only.
- Counts must be generated or checked — hand-maintained numbers that can
  drift silently are the defect this phase removes.
- Deterministic, stdlib-only where Python; no network installs; no secrets.
- No new subagents; one `/gsd-poteto` command, no new user syntax.

## Acceptance

1. Counts are drift-proof: a seeded drift fails the count/catalog check
   (evidence recorded).
2. `catalog_lint` exits 0.
3. The wiring audit maps every v2 acceptance criterion (phases 6–9) to
   evidence (file/command output) with zero unmapped criteria.
4. Submodule contents untouched (`git status` clean under `gsd-core/` and
   `plugins/`).
