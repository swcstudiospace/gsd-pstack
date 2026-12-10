# Phase 8: Core-tool tests + TS twin — CONTEXT

Goal: Core Python tools are covered by unittest (happy/edge/failure), with
one thin zero-dep TS twin at parity or a recorded non-viability decision.

## Constraints

- Python is canonical: stdlib-only, deterministic, no network installs.
- ONE thin zero-dependency TS twin via node type-stripping; no
  `package.json`, no TS toolchain additions.
- Data shape named first; smallest change; prove against the real artifact.
- This repo only; `gsd-core/` and `plugins/` are read-only submodules.
- No new subagents; one `/gsd-poteto` command, no new user syntax.

## Acceptance

1. `unittest` happy-path, edge-case, and failure-path suites for the core
   tools run green (commands + exit codes recorded in SUMMARY).
2. TS twin self-tests pass at parity with the Python canonical, or this
   phase's SUMMARY records a non-viability decision with evidence.
3. No secrets in code/docs/tests; no network installs introduced.
