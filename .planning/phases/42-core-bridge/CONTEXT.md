# Phase 42 — Core bridge: registry-backed subcommands over Tornado

## Why
`core_app` (Tornado, pinned by v5 HITL decision 2) serves `POST /dispatch`, but its
subcommand registry (`core_app/dispatch.py`) only knows `help` and `version`. The real
dispatch chain (`omp-plugin/scripts/runner.py`, `fanout_dispatch.py`, `tools.json` with
78 tools, the phase 39 event log, the phase 38 trace) is unreachable over HTTP. A framework
layer that cannot see the chain gives no smoother transitions; this phase connects them.

## Locked inputs
- Tornado stays the framework: `tornado>=6.4.1,<6.6` (pyproject) / `==6.4.1` (requirements). No new dependency.
- `/dispatch` is unauthenticated today and must stay so for `help`/`version` (backward compatible).
- Checkpoint handlers use a fail-closed bearer token (`CORE_CHECKPOINT_TOKEN` | `CORE_API_TOKEN` | `CORE_AUTH_TOKEN`).
- Substrate rule (v5 decision 3): never fake a pass; an absent leg reports `unavailable` honestly.
- Merge gate: Muse 5/5 + green `foundation`.

## Assumptions (not blocking; recorded)
- "More subcommands" = expose the existing chain through the registry that `/dispatch` serves; no new tools are added to `tools.json`.
- Run data (prompts, unit ids, errors) is operator-sensitive, so every bridge subcommand requires the bearer token (fail closed when none configured).
- Bridge is READ-ONLY: it never creates runs, never writes `.gsd`, never executes a workbook.
- `omp-plugin/` is not shipped in the `core_app*` wheel, so the repo root is configured (`CORE_REPO_ROOT`, default cwd); a missing `omp-plugin/scripts` is reported as 503 `bridge_unavailable`.

## Data shape (contract)
See PLAN.md "Contract".
