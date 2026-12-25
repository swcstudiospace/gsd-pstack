<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"4ea64a0023e2067e2b837372f2e8bd1d0108d77363374ced2696775e17f1e8a6","sourceSha":"28a30cfb6b6d3350f7fab11c39d1cebfd9da493e","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides the command-line orchestration, explanation, preflight, and PR-policy tooling for `/gsd-poteto` phase runs.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `--root R [--phase N] [--tool NAME] [--require-lifecycle] [--self-test] PROMPT...`; `main()` validates input, then calls `explain()`, which prints one sorted JSON object with `selection`, `workbook`, `lifecycle`, `would_write`, `notes`, and `problems`.
- `omp-plugin/scripts/poteto_flow.py`: CLI subcommands `status`, `run`, and `report --phase KEY`, plus `--self-test`. Exported entry points include `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, and `save_state()`.
- `omp-plugin/scripts/pr_merge.py`: CLI subcommands `branch`, `evaluate`, and `body`, plus `--self-test`. Main functions are `branch_name()`, `evaluate()`, `validate_bypass()`, `render_pr_body()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, and `open_intents()`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input FILE [--max-files N] [--max-diff N] [--self-test]`. Main functions are `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, and `is_source()`.
- `omp-plugin/scripts/preflight.py`: CLI `check [--root R] [--require-env NAME ...] [--require-clean] [--gh-bin PATH] [--skip-gh]` and `--self-test`. Main function is `check_root()`, supported by `parse_roadmap_phases()` and `validate_env_names()`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, always emits `would_write: []`, rejects NUL or prompts over 4000 characters, and validates `--tool` against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership and `--phase` against `^[0-9]{1,3}(\.[0-9]{1,3})?$`. Exit codes are 0, 1 for parked or inconsistent results, 2 for usage errors, and 3 for degraded lifecycle handling.
- `omp-plugin/scripts/poteto_flow.py` derives phase status from `phase_graph` nodes overlaid onto `.gsd/_flow/run.json`, holds `.gsd/_flow/run.lock` non-blockingly during runs, holds phases without a worker as `awaiting_worker`, and does not land a phase without passing or explicitly accepted verification for the current digest. Exit codes are 0, 1, 2, 3 for blocked, and 5 for verification failure.
- `omp-plugin/scripts/pr_merge.py` requires milestone and phase keys matching `^[a-z0-9][a-z0-9._-]{0,60}$`, caps branch names at 100 characters, requires a 40-hex head SHA, and blocks merges for conflicts, open HITL, missing or red required checks, stale or below-5 Muse records, and invalid bypasses. A bypass is valid only for `Ultrathink Muse Review` scoped exactly to `branch:<​head_ref>`.
- `omp-plugin/scripts/pr_tidy_check.py` defaults to ceilings of 20 files and 400 changed lines. Blockers include `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`; title, description, TL;DR, test-plan, and empty-diff issues are warnings. Malformed fixtures raise `ValueError` and map to exit 2.
- `omp-plugin/scripts/preflight.py` returns findings for missing or empty roadmap/state files, invalid registry data, missing required environment variables, unavailable `gh`, and dirty worktrees when `--require-clean` is set.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` at import time via `importlib`, reuses its `tool_registry` and `suite_route`, and optionally loads sibling `lifecycle_next` for `observe`/`select`.
- `omp-plugin/scripts/poteto_flow.py` lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, substrate modules, `issue_sync.py`, and `pr_merge.py`, and imports `fsio` directly for locking and atomic writes.
- `omp-plugin/scripts/pr_merge.py` imports `core_contract` for scrubbing and `fsio` for atomic JSON writes and locks; PR clients and protection guards are injected parameters.
- `omp-plugin/scripts/preflight.py` lazily loads sibling `skill_chains.py` and otherwise reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `omp-plugin/registry/tools.json` from the target root.
- `omp-plugin/scripts/pr_tidy_check.py` uses only the standard library and consumes a JSON fixture rather than git or network state.

## Review notes

- Check exit-code changes across all five files together, especially the mapping in `poteto_flow.py` between step codes and flow codes 0, 1, 2, 3, and 5.
- In `omp-plugin/scripts/poteto_explain.py`, verify any new argument still passes `validate_name()`, `validate_phase()`, or `validate_prompt()` before reaching `runner.dispatch()` or filesystem-derived values.
- In `omp-plugin/scripts/poteto_flow.py`, trace status changes through both `run.json` records and `phase_graph` node state, and check HITL resume paths against `blocked_digest` before accepting risk.
- In `omp-plugin/scripts/pr_merge.py`, review bypass scope, head-SHA binding, protection relax/restore, and intent cleanup together; a merge path that restores protection must also delete or preserve the correct relax intent.
- In `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/preflight.py`, keep finding IDs, severities, and check IDs stable, since callers and tests match on those strings.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
