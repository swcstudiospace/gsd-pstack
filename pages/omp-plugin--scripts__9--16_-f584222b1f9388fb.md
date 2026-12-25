<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"c8c039432df1d6ad7a0807b18b147cdc19cf853c84ca670e97feb6b485d0d869","sourceSha":"1f9cf3e3648c6ef92a1a0fddca122c51a8cba4b5","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the `omp-plugin/scripts/` command-line orchestration, merge policy, and read-only reporting tools for `/gsd-poteto` runs.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: `main()` parses `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and prompt tokens; `explain()` is called by `main()` and `self_test()`; `validate_name()`, `validate_phase()`, and `validate_prompt()` enforce argument shapes; `workbook_decision()`, `selection_view()`, and `lifecycle_decision()` build the payload.
- `omp-plugin/scripts/poteto_flow.py`: `main()` dispatches `status`, `run`, and `report` subcommands; `run()` drives phases, `status()` reads recorded state, and `report_worker()` records worker completion; exported helpers include `discover_phases()`, `phase_key()`, `load_state()`, `save_state()`, and `sync_items()`.
- `omp-plugin/scripts/pr_merge.py`: `main()` dispatches `branch`, `evaluate`, and `body`; callers use `branch_name()`, `validate_bypass()`, `bypass_applies()`, `evaluate()`, `render_pr_body()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, and `save_state()`.
- `omp-plugin/scripts/pr_tidy_check.py`: `main()` reads `--input`, `--max-files`, and `--max-diff`; `check_pr()` is the main entry over `validate_pr()`, with `is_generated()`, `is_test()`, and `is_source()` classifying paths.
- `omp-plugin/scripts/preflight.py`: `main()` dispatches `check`; `check_root()` returns checks for roadmap, state, registry, credentials, PR path, and worktree; helpers include `parse_roadmap_phases()` and `validate_env_names()`.
- `omp-plugin/scripts/progress_report.py`: `main()` requires `--root`; `compute_report()` aggregates `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()`.

## Contracts

- `poteto_explain.py` sets `sys.dont_write_bytecode`, always emits `would_write: []`, sorts JSON keys, rejects NUL and prompts over 4000 characters, and validates names against `^[a-z0-9][a-z0-9_-]{0,40}$` and phases against `^[0-9]{1,3}(\.[0-9]{1,3})?$`; `explain()` returns 1 for problems, 3 for degraded lifecycle when required or unexpectedly failed, otherwise 0, while usage errors return 2.
- `poteto_flow.py` raises `FlowError` for unreadable or wrong-schema state, derives phase status from the phase graph in `_overlay()`, completes a phase only after a passing verification gate, returns 5 when no verification state exists, returns 3 for HITL blocks, lock contention, and awaiting-worker holds, and returns 1 when preflight fails.
- `pr_merge.py` validates branch keys, rejects branch names over 100 characters, requires a 40-hex head SHA, blocks on conflicts, open HITL, invalid bypass, missing or non-success required checks on the exact head SHA, and Muse score, staleness, open comments, or arming failures; bypass applies only to the Muse check and exact `branch:<​head_ref>` scope.
- `pr_tidy_check.py` rejects non-object fixtures, missing keys, blank paths, boolean counts, and negative counts; blockers drive exit 1, warnings alone keep exit 0, and malformed input returns 2 with stdout empty.
- `preflight.py` raises `PreflightError` for a non-directory root or invalid environment names; failed checks produce findings and exit 1, while `check_root()` never prints credential values.
- `progress_report.py` sorts blockers, completed, and in-progress phases; `next` is the lowest incomplete phase or `null`, with action `plan-phase`, `execute-plan`, or `complete-phase` derived from PLAN and SUMMARY presence.

## Connections

- `poteto_explain.py` loads `runner` as a sibling, then uses `runner.tool_registry`, `runner.suite_route`, and optionally `lifecycle_next.observe`/`select`.
- `poteto_flow.py` lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, substrate modules, and `fsio`; it reads `.planning/ROADMAP.md` and persists `.gsd/_flow/run.json` and graph state.
- `pr_merge.py` depends on injected PR clients and branch-protection guards, plus `fsio` locking; it persists `.gsd/_pr/<​phase_key>.json`, `audit.jsonl`, and `relax/` intents.
- `preflight.py` lazily loads `skill_chains.py`, reads `.planning/` and `omp-plugin/registry/`, checks `gh` resolution, and optionally runs `git status`.
- `pr_tidy_check.py` and `progress_report.py` use only the standard library over supplied JSON or a `.planning/` tree.

## Review notes

- Check exit-code mapping stays distinct across usage, findings, blocked, degraded, and verification failures, especially where `_flow_exit()` collapses step codes.
- Check `poteto_explain.py` keeps `dry_run=True`, converts decimal phases to the integer parent phase, and treats lifecycle load failures as degraded rather than exceptions.
- Check `poteto_flow.py` preserves graph authority over `run.json`, redaction before truncation, HITL answer source checks, digest comparison after accepted risk, and lock handling.
- Check `pr_merge.py` persists the protection intent before relaxing, restores in `finally`, deletes the intent only after verified restoration, and audits refusals, failures, merges, and recoveries.
- Check path classification, boolean rejection, sorted deterministic JSON, and case-insensitive matching in `pr_tidy_check.py` and `progress_report.py` when ceilings, suffixes, or heading patterns change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
