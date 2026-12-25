<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"36757599f96dace586cdbc8292cc7e746883a78d8aa9738bc68bccf1c0f879ca","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts implement the `/gsd-poteto` explain, phase-flow, PR-merge, preflight, and reporting commands under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `--root`, `--phase`, `--tool`, `--require-lifecycle`, `PROMPT...`, and `--self-test`. Exports `explain()`, `workbook_decision()`, `lifecycle_decision()`, `selection_view()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `dumps()`, `main()`, and exit constants `0/1/2/3`.
- `omp-plugin/scripts/poteto_flow.py`: CLI `status`, `run`, `report`, and `--self-test`. Exports `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, `sync_items()`, and `FlowError`; `run()` accepts injected `work`, `linear`, `notion`, `pr_client`, `guard`, `sleep`, and `git_runner` callables.
- `omp-plugin/scripts/pr_merge.py`: CLI `branch`, `evaluate`, `body`, and `--self-test`. Exports `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, `save_state()`, and `PRMergeError`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input`, `--max-files`, `--max-diff`, `--self-test`. Exports `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, and `is_source()`.
- `omp-plugin/scripts/preflight.py`: CLI `check` and `--self-test`. Exports `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`, and `PreflightError`.
- `omp-plugin/scripts/progress_report.py`: CLI `--root` and `--self-test`. Exports `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()`.

## Contracts

- `poteto_explain.py` sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, and always emits `would_write: []`. Prompts are rejected for NUL, blank content, or length over `4000`; `--tool` must match `^[a-z0-9][a-z0-9_-]{0,40}$` and exist in the registry; `--phase` must match `^[0-9]{1,3}(\.[0-9]{1,3})?$`. Exit `1` covers parked selection, autonomous selection/workbook disagreement, or inconsistent lifecycle; exit `3` covers degraded lifecycle when required or when loading failed beyond simple absence.
- `poteto_flow.py` persists state at `.gsd/_flow/run.json` with `schema_version: 1` and overlays phase status from `phase_graph` nodes. Outstanding phases come only from unchecked `ROADMAP.md` lines. Exits are `0` ok/no-op, `1` findings, `2` usage, `3` blocked/lock-busy, `5` verification failure. A phase lands only after the verification gate passes for its digest, except a human `accept` at the gate records `partial`; missing verification state is held as `verification_failed`.
- `pr_merge.py` requires 40-hex head SHAs, mergeable PR state, non-empty required checks, green checks on the exact head SHA, and either a Muse `5/5` armed record with zero open comments or a valid bypass. A bypass must use type `required-check-exclusion`, name only `Ultrathink Muse Review`, and scope exactly `branch:<​head_ref>`. State and audit records are written under `.gsd/_pr/`; unknown state schema raises `PRMergeError`.
- `pr_tidy_check.py` defaults to blockers above `20` files or `400` changed lines, plus `generated_only_diff` and `missing_test_change`; blank title/body, missing TL;DR/test plan, and empty diff are warnings. Malformed fixtures, including boolean counts, negative counts, or blank paths, raise `ValueError` and exit `2`.
- `preflight.py` returns findings for missing/unparseable `ROADMAP.md`, missing or heading-less `STATE.md`, invalid registry files, missing required environment names, unresolved `gh`, and dirty tracked worktree when `--require-clean` is set. Bad roots or environment names raise `PreflightError` for exit `2`.
- `progress_report.py` derives completed phases from checked roadmap entries, in-progress phases from plan artifacts or `STATE.md` headings, and `next` as the lowest incomplete phase with action `plan-phase`, `execute-plan`, or `complete-phase`. Missing files, blocker bullets, orphan phase directories, missing completed-phase directories, and stale unchecked entries become blockers and exit `1`.

## Connections

- `poteto_explain.py` loads sibling `runner` via `importlib`, then uses `runner.tool_registry`, `runner.suite_route`, and optionally `lifecycle_next.observe`/`select`.
- `poteto_flow.py` dynamically loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and substrate modules; it imports `fsio` for locking and atomic writes.
- `pr_merge.py` imports `core_contract` for scrubbing and `fsio` for atomic JSON and locks; PR clients and branch-protection guards are injected parameters.
- `preflight.py` lazily loads `skill_chains.py`, reads registry JSON under `omp-plugin/registry/`, checks environment mappings, resolves `gh` with `shutil.which`, and optionally runs `git status --porcelain`.
- `pr_tidy_check.py` and `progress_report.py` read only their input fixture or `.planning/` files in normal operation; their self-tests use `tempfile` and, for CLI checks, `subprocess`.

## Review notes

- Check any change to sibling loading in `poteto_explain.py`: module aliases, `dry_run=True`, phase string-to-int conversion, and lifecycle exception handling affect all three decision sections.
- In `poteto_flow.py`, verify graph transitions, `run.json` persistence order, HITL question keys, accepted-risk digest checks, and lock handling together; status is derived from both files.
- In `pr_merge.py`, scrutinize bypass validation, exact-SHA check matching, protection intent write/restore ordering, `restore_ok is False` handling, and audit/state updates.
- In `pr_tidy_check.py`, `preflight.py`, and `progress_report.py`, regex or classification changes alter findings without changing exit-code structure; test boundary counts, case handling, and malformed-input exits.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
