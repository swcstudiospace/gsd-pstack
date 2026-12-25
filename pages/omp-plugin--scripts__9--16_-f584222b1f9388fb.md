<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"ff0edaa9c223fec3d231956a80ddd03267c84c3087ff4490ac8c8c2b4b912787","sourceSha":"693e14fe96146078bc7579a575ffa144b236b1ac","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python CLI scripts for explaining, orchestrating, gating, and reporting `/gsd-poteto` phase work.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: `main(argv)` / `build_parser()` parse `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and positional `PROMPT`. `explain(root, registry, prompt, phase, tool, require_lifecycle)` returns `(exit_code, payload)`; `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, and `dumps` are its helpers.
- `omp-plugin/scripts/poteto_flow.py`: `main(argv)` dispatches `status`, `run`, and `report` subcommands and `--self-test`. Exported entry points called internally and externally are `run(...)`, `status(root)`, `report_worker(root, phase_key)`, `discover_phases(root)`, `load_state(root)`, `save_state(root, state)`, `phase_key(number, title)`, and `sync_items(...)`.
- `omp-plugin/scripts/pr_merge.py`: `main(argv)` dispatches `branch`, `evaluate`, `body`, and `--self-test`. Functions include `branch_name`, `evaluate`, `validate_bypass`, `bypass_applies`, `render_pr_body`, `load_state`/`save_state`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, and `open_intents`.
- `omp-plugin/scripts/pr_tidy_check.py`: `main(argv)` handles `--input`, `--max-files`, `--max-diff`, `--self-test`; `check_pr(payload, max_files, max_diff_lines)`, `validate_pr`, `is_generated`, `is_test`, and `is_source` implement the check.
- `omp-plugin/scripts/preflight.py`: `main(argv)` dispatches `check` and `--self-test`; `check_root(...)`, `parse_roadmap_phases(text)`, and `validate_env_names(...)` are the callable surface.
- `omp-plugin/scripts/progress_report.py`: `main(argv)` handles `--root` and `--self-test`; `compute_report(root)`, `parse_roadmap`, `parse_state_phase_headings`, and `parse_state_blocker_bullets` produce the report.

## Contracts

- In `omp-plugin/scripts/poteto_explain.py`, `explain` always sets `would_write` to `[]` and `selection_view` sets `would_persist` to `False`; it calls `runner.dispatch(..., dry_run=True)`. Tool names must match `^[a-z0-9][a-z0-9_-]{0,40}$` and exist in the registry, phases must match `^[0-9]{1,3}(\.[0-9]{1,3})?$`, prompts must be non-empty, NUL-free, and at most 4000 chars. Exit codes are `0` clean, `1` parked/inconsistent or disagreeing routes, `2` `UsageError`/`ValueError`, `3` degraded lifecycle when required or when loading fails beyond simple absence.
- In `omp-plugin/scripts/poteto_flow.py`, `load_state` raises `FlowError` on unreadable JSON, unknown `schema_version`, or non-dict `phases`. `run` returns `1` on preflight failure, `3` on lock contention or unrestored protection, and `_drive` stops at the first non-zero phase. `_run_phase` returns `5` via `_flow_exit`/gate paths when no verification state exists or the gate fails, `3` when blocked or awaiting a worker, and only lands a phase after `agentic_verify.gate` returns `EXIT_OK` or an accepted HITL risk matches the recorded digest.
- In `omp-plugin/scripts/pr_merge.py`, `branch_name` validates keys against `^[a-z0-9][a-z0-9._-]{0,60}$` and caps the result at 100 chars. `evaluate` emits named blockers for invalid head SHA, conflicts, open HITL, invalid bypass, missing/red required checks on the exact head SHA, and Muse score/head/comments/armed failures. `merge_pr` refuses with `protection_unrestored` while relax intents remain, and `_merge_locked` restores protection in a `finally` block and reports `restore_failed` if the snapshot differs afterwards.
- In `omp-plugin/scripts/pr_tidy_check.py`, `validate_pr` raises `ValueError` for non-dict fixtures, missing keys, blank paths, non-int or negative `added`/`deleted` (booleans rejected). `check_pr` returns blocker findings for file/diff ceilings, generated-only diffs, and source changes without test changes; `main` returns `1` only when blockers exist, else `0`, and `2` for negative ceilings or unreadable/malformed input.
- In `omp-plugin/scripts/preflight.py`, `check_root` raises `PreflightError` for a non-directory root or invalid env names; otherwise it returns `1` if any of roadmap, state, registry, credentials, `pr_path`, or worktree checks fail. In `omp-plugin/scripts/progress_report.py`, `compute_report` records blockers for missing ROADMAP/STATE, state blocker bullets, orphan phase dirs, completed phases without dirs, and stale unchecked phases; `main` returns `1` when blockers are non-empty and `2` for missing/non-directory roots.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` as `poteto_explain_runner` via `_load_sibling`, reusing `runner.tool_registry` and `runner.suite_route`, and optionally loads sibling `lifecycle_next.py` for its `observe`/`select` calls. It sets `sys.dont_write_bytecode = True` before imports.
- `omp-plugin/scripts/poteto_flow.py` imports `fsio` and lazily loads siblings via `_module`: `core_contract`, `preflight`, `phase_loop`, `agentic_verify`, `hitl_queue`, `phase_graph`, six `substrate_*` modules, `issue_sync`, and `pr_merge`. It calls `preflight.check_root`, `phase_loop.dispatch_point`/`run_with_retry`/`classify_worker_failure`, `agentic_verify.load_state`/`gate`/`resume`/`compute_digest`, `hitl_queue.enqueue`/`pause`/`queue_state`, and `pr_merge.ensure_pr`/`merge_pr`/`open_intents`/`recover_protection`. It persists `.gsd/_flow/run.json` via `fsio.atomic_write` and takes `.gsd/_flow/run.lock` via `fsio.locked`.
- `omp-plugin/scripts/pr_merge.py` imports `fsio` only for `_protection_lock`; clients and guards are injected parameters to `ensure_pr` and `merge_pr`. It writes `.gsd/_pr/<​phase_key>.json`, appends `.gsd/_pr/audit.jsonl`, and stores relax intents under `.gsd/_pr/relax/`.
- `omp-plugin/scripts/preflight.py` lazily loads sibling `skill_chains.py` and calls its `check(root)`; it reads `omp-plugin/registry/tools.json` and `.planning/ROADMAP.md`/`STATE.md`, and invokes `git status --porcelain` only via `_git_status` when required. `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/progress_report.py` use only stdlib file/JSON/regex operations outside their `--self-test` tempfile fixtures.

## Review notes

- For `omp-plugin/scripts/poteto_explain.py`, check that new code paths still go through `dry_run=True`, keep `would_write` empty, preserve the decimal-phase-to-int conversion in `lifecycle_decision`, and keep exit-code precedence in `explain` (problems before degraded).
- For `omp-plugin/scripts/poteto_flow.py`, check `_node_status`/`_overlay` when graph states change, the `_resume_blocked` human-only `accept` condition, digest comparison for `partial` phases, and that `hold()` does not overwrite a landed status.
- For `omp-plugin/scripts/pr_merge.py`, check `evaluate` blocker codes and exact-head-SHA matching, bypass scope construction in `validate_bypass`, and intent removal only after `_same_protection` succeeds in `merge_pr`, `_recover_locked`, and `clear_intent`.
- For the check/report scripts, check classification changes in `is_generated`/`is_test`/`is_source` (all lowercased), ceiling comparisons in `check_pr`, phase regexes in `parse_roadmap`/`parse_roadmap_phases`, and blocker-bullet heading scoping in `parse_state_blocker_bullets`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
