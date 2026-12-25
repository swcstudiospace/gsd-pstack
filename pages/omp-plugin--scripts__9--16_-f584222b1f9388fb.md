<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"aa5897010ae8b2ba2efa432ccc8045f2c5130a3023a7cc055929fb7a96d908b2","sourceSha":"b6ae35aff12fd697015539351504df10d29cc20f","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the command-line and library entry points in `omp-plugin/scripts/` for explaining tool selection, driving phase runs, gating pull-request merges, and reporting preflight, PR-tidiness, and planning progress.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: `main()` parses `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and a prompt, then calls `explain()`. `explain()` combines `selection_view()`, `workbook_decision()`, and `lifecycle_decision()` into one sorted JSON payload; `validate_name()`, `validate_phase()`, and `validate_prompt()` enforce argument shapes.
- `omp-plugin/scripts/poteto_flow.py`: `main()` dispatches the `status`, `run`, and `report` subcommands to `status()`, `run()`, and `report_worker()`. `run()` calls `discover_phases()` and `_run_phase()` per phase; `load_state()`, `save_state()`, `sync_items()`, and `_verification_lines()` support the per-phase records.
- `omp-plugin/scripts/pr_merge.py`: `main()` exposes `branch`, `evaluate`, and `body` subcommands over `branch_name()`, `evaluate()`, and `render_pr_body()`. `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, and `save_state()` are called by `poteto_flow.py` and by the module's own self-test.
- `omp-plugin/scripts/pr_tidy_check.py`: `main()` reads one JSON fixture and calls `check_pr()`, which uses `validate_pr()`, `is_generated()`, `is_test()`, and `is_source()`.
- `omp-plugin/scripts/preflight.py`: `main()` calls `check_root()` for the `check` subcommand; `preflight.py` is also loaded by `poteto_flow.py`, which calls `check_root()`. `parse_roadmap_phases()` and `validate_env_names()` are its exported helpers.
- `omp-plugin/scripts/progress_report.py`: `main()` calls `compute_report()`, built on `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()`.

## Contracts

- `poteto_explain.py` sets `sys.dont_write_bytecode = True`, always emits `"would_write": []`, and calls `runner.dispatch(..., dry_run=True)`. `--tool` must match `^[a-z0-9][a-z0-9_-]{0,40}$` and be a registry member; `--phase` must match `^[0-9]{1,3}(\.[0-9]{1,3})?$`; prompts with NUL bytes, blank text, or over 4000 characters raise `UsageError`. Exit codes are 0 (clean pick), 1 (parked or inconsistent), 2 (usage), and 3 (degraded lifecycle), via `explain()` and `main()`.
- `poteto_flow.py` requires state `schema_version` 1 and a `phases` object in `load_state()`; unknown schema or unreadable JSON raises `FlowError`. `run()` returns exit 1 before phase work when preflight fails, holds `.gsd/_flow/run.lock` non-blockingly during `_drive()`, and maps step failures through `_flow_exit()` to 0, 1, 2, 3, or 5. A phase with no verification state returns exit 5 from `_run_phase()`; a landed phase whose accepted-risk digest no longer matches also fails verification.
- `pr_merge.py` validates milestone/phase keys against `KEY_RE` and caps branch names at 100 characters in `branch_name()`. `evaluate()` blocks on invalid 40-hex head SHA, conflicts, open HITL keys, missing required checks, invalid bypass, red or missing checks on the exact head SHA, and Muse score/head/comment/armed failures. `validate_bypass()` only accepts the Muse check scoped to `branch:<​head_ref>`.
- `pr_tidy_check.py` rejects non-object fixtures, missing keys, blank paths, and negative, non-integer, or boolean counts in `validate_pr()`. `check_pr()` returns blockers for file/diff ceilings, generated-only diffs, and source changes without test changes; title/body/TL;DR/test-plan/empty-diff findings are warnings. `main()` exits 1 only when blockers exist, 2 on malformed input.
- `preflight.py` raises `PreflightError` when the root is not a directory or an env name fails `ENV_NAME_RE`; individual check failures are collected in `check_root()` as findings with remedies and return exit 1 rather than raising.
- `progress_report.py` returns sorted `blockers`, `completed`, `in_progress`, and a `next` entry naming the lowest incomplete phase with action `plan-phase`, `execute-plan`, or `complete-phase`; `main()` exits 1 when blockers are non-empty and 2 for a missing root.

## Connections

- `poteto_explain.py` loads siblings with `_load_sibling()` via `importlib.util`, binding `runner`, `tool_registry`, and `suite_route` from `runner.py`, and optionally `lifecycle_next.py`.
- `poteto_flow.py` inserts its script directory on `sys.path`, imports `fsio`, and lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and the `substrate_*.py` modules through `_module()`. Callers inject the worker callable, Linear/Notion clients, PR client, guard, and sleep function through the `context` dict.
- `pr_merge.py` imports `fsio` for its protection lock and receives git-host and guard behaviour entirely through the injected `client` and `guard` objects passed to `ensure_pr()` and `merge_pr()`; its state lives under `.gsd/_pr/`.
- `preflight.py` lazily loads `skill_chains.py` and runs `git status --porcelain` only via `_git_status()` when `require_clean` is set; `progress_report.py` and `pr_tidy_check.py` use only local filesystem reads in their non-self-test paths (`subprocess` appears only in their self-tests).

## Review notes

- For `poteto_explain.py`, check that new code paths preserve the `dry_run=True` dispatch, empty `would_write`, sorted deterministic output, and the exit-1 versus exit-3 precedence in `explain()`; note that `workbook_decision()` reads the private `suite_route._BY_ENTRY`.
- For `poteto_flow.py`, check `_overlay()` and `_node_status()` precedence between the phase graph and stored records, the graph/`hitl_queue` ordering inside `_block_phase()`, digest comparison for accepted-risk phases, and that `_drive()` stops at the first non-zero phase.
- For `pr_merge.py`, check that `merge_pr()` recovers open protection intents before evaluating, that `_merge_locked()` writes the relax intent before calling `guard.relax()`, restores in `finally`, and only unlinks the intent when `_same_protection()` confirms restoration; verify bypass scope stays bound to the evaluated head.
- For `pr_tidy_check.py` and `progress_report.py`, check case-insensitive path classification and heading/checklist parsing against mixed-case and malformed fixtures.
- For `preflight.py`, check that env values are never printed, detail strings stay truncated by `_truncate()`, and new checks fail closed without writing files.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
