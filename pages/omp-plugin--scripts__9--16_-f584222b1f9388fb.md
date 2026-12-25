<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"ad19deeaf9c91c525c98940b9736c12a432da211041c9f96151c44ea6891ef56","sourceSha":"bb8098b86cec64e4b1a7d341081e4c8b750297c5","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `/gsd-poteto` orchestration, PR-merge policy, and read-only reporting scripts under `omp-plugin/scripts`.

## Interface

`omp-plugin/scripts/poteto_explain.py` exports `explain()`, `workbook_decision()`, `selection_view()`, `lifecycle_decision()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `dumps()`, `build_parser()`, and `main()`; its CLI accepts `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and positional prompt tokens. `omp-plugin/scripts/poteto_flow.py` exports `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `sync_items()`, `phase_key()`, and `FlowError`; its CLI provides `status`, `run`, and `report` subcommands. `omp-plugin/scripts/pr_merge.py` exports `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `load_state()`, `save_state()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, and `PRMergeError`; its CLI provides `branch`, `evaluate`, and `body`. `omp-plugin/scripts/pr_tidy_check.py` exports `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, and `is_source()`. `omp-plugin/scripts/preflight.py` exports `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`, and `PreflightError`. `omp-plugin/scripts/progress_report.py` exports `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()`.

## Contracts

`poteto_explain.py` sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, always emits `"would_write": []`, sorts JSON keys, validates tool names against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership, phases against `^[0-9]{1,3}(\.[0-9]{1,3})?$`, and prompts for NUL, emptiness, and 4000 characters; it returns 0, 1 for parked or inconsistent results, 2 for usage errors, and 3 for degraded lifecycle handling. `poteto_flow.py` returns 0, 1, 2, 3, or 5, derives phase status in `load_state()` by overlaying the phase graph, holds `.gsd/_flow/run.lock` non-blockingly during `run()` and `report_worker()`, persists state by atomic write, and in `_run_phase()` requires verification state and a passing gate before landing a phase. `pr_merge.py` makes `evaluate()` return named blockers for invalid head SHA, conflicts, open HITL, missing required checks, invalid bypass, red or missing checks on the exact head SHA, and Muse record failures; `merge_pr()` refuses when protection intents remain unrestored and records `restore_ok` after a bypass merge. `pr_tidy_check.py` raises `ValueError` for malformed fixtures, including boolean counts, negative counts, blank paths, and missing keys, and returns blockers versus warnings with sorted findings. `preflight.py` builds six check records and returns 1 when any check fails. `progress_report.py` returns sorted `blockers`, `completed`, and `in_progress` lists and a `next` object or `None`.

## Connections

`poteto_explain.py` loads `runner` from the same directory at import time, uses its `tool_registry` and `suite_route`, and optionally loads `lifecycle_next.py` only through `observe` and `select` when present. `poteto_flow.py` imports `fsio` and lazily loads sibling modules including `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and substrate modules. `pr_merge.py` imports `fsio` for its protection lock and receives PR clients and branch-protection guards from callers. `preflight.py` lazily loads `skill_chains.py` and optionally runs `git status` through `subprocess`. `pr_tidy_check.py` and `progress_report.py` use only standard-library parsing of their input fixture or `.planning/` files in the shown code.

## Review notes

Check changes to exit-code mapping in every `main()` and in `poteto_flow.py` helpers such as `_flow_exit()` and `_worse_exit()`. Check that `poteto_explain.py` still passes `dry_run=True`, keeps `would_write` empty, and converts decimal phases before calling lifecycle `select`. Check that `poteto_flow.py` graph operations, HITL resume handling, verification digest comparison, lock handling, and `save_state()` calls remain ordered so persisted records match graph state. Check that `pr_merge.py` still binds checks and Muse records to the exact head SHA, validates bypass scope as `branch:<​head_ref>`, restores protection in `finally`, and removes relax intents only after snapshot comparison succeeds. Check path classification changes in `pr_tidy_check.py` for lowercasing, generated, test, and source precedence, and check `progress_report.py` when roadmap, STATE, or phase-directory parsing changes affect blockers or the `next` action.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
