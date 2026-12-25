<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"4e30f23ab73106fe44be4a965a992de0ba15f0b9fe8b55a0c79aa196c451c0e1","sourceSha":"f0e1fea16a4ea621b41ea238d3be4af741a3b628","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the `/gsd-poteto` explain, orchestration, PR-merge, and read-only reporting/checking commands under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `--root R [--phase N] [--tool NAME] [--require-lifecycle] [--self-test] PROMPT...`; exports `explain()`, `workbook_decision()`, `selection_view()`, `lifecycle_decision()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `build_parser()`, `main()`.
- `omp-plugin/scripts/poteto_flow.py`: CLI `status|run|report` plus `--self-test`; exports `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, `sync_items()`.
- `omp-plugin/scripts/pr_merge.py`: CLI `branch|evaluate|body` plus `--self-test`; exports `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `load_state()`, `save_state()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `open_intents()`, `clear_intent()`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input FILE [--max-files N] [--max-diff N] [--self-test]`; exports `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, `is_source()`, `main()`.
- `omp-plugin/scripts/preflight.py`: CLI `check [--root R] [--require-env NAME...] [--require-clean] [--gh-bin PATH] [--skip-gh]`; exports `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`.
- `omp-plugin/scripts/progress_report.py`: CLI `--root R [--self-test]`; exports `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, `parse_state_blocker_bullets()`, `main()`.

## Contracts

- `poteto_explain.py` sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, and always emits `would_write: []`; tool names must match `^[a-z0-9][a-z0-9_-]{0,40}$` and exist in the registry, phases must match `^[0-9]{1,3}(\.[0-9]{1,3})?$`, prompts must be non-empty, NUL-free, and ≤4000 chars. Exits: 0 clean, 1 parked/inconsistent, 2 usage, 3 degraded lifecycle when required or failed.
- `poteto_flow.py` holds `.gsd/_flow/run.lock` non-blockingly, persists `.gsd/_flow/run.json` via `fsio.atomic_write`, derives phase status from `phase_graph` nodes, and only lands a phase after `agentic_verify.gate()` passes for the current digest; accepted HITL `accept` lands `partial` only for the recorded digest. Exits: 0, 1, 2, 3 blocked, 5 verification-failed.
- `pr_merge.py` `evaluate()` blocks on invalid 40-hex `head_sha`, conflicts, open HITL, missing/non-green required checks on that SHA, Muse score/head/comments/armed failures, and malformed bypasses; a bypass must be type `required-check-exclusion`, check `Ultrathink Muse Review`, scope exactly `branch:<​head_ref>`. `merge_pr()` refuses while `open_intents()` remain unrestored and restores guard state in `finally`, reporting `restore_ok`.
- `pr_tidy_check.py` treats `too_many_files` (default 20), `diff_too_large` (default 400), `generated_only_diff`, `missing_test_change` as blockers (exit 1); title/body/TL;DR/test-plan/empty-diff are warnings (exit 0). Malformed fixtures raise `ValueError` → exit 2.
- `preflight.py` `check_root()` raises `PreflightError` for non-directory root or bad env names and returns exit 1 listing `{id, ok, detail, remedy}` failures for roadmap, state, registry, credentials, `gh` path, and optional clean worktree.
- `progress_report.py` returns sorted `blockers`, `completed`, `in_progress`, `next`; exit 1 iff blockers non-empty, 2 for missing/non-directory `--root`.

## Connections

- `poteto_explain.py` loads sibling `runner.py` as `poteto_explain_runner` for `tool_registry` and `suite_route`, and optionally loads `lifecycle_next.py` calling only `observe()`/`select()`.
- `poteto_flow.py` lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and `substrate_*.py` siblings; it imports `fsio` for locking/atomic writes and reads `.planning/ROADMAP.md`.
- `pr_merge.py` imports `core_contract` for scrubbing and `fsio` for the protection lock; clients and branch-protection guards are injected parameters.
- `preflight.py` lazily loads `skill_chains.py` and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, `omp-plugin/registry/tools.json`.
- `pr_tidy_check.py` and `progress_report.py` use stdlib only; the latter reads only the `.planning/` tree.

## Review notes

- Check exit-code mapping stays aligned across `poteto_explain.py`, `poteto_flow.py._flow_exit()`, and callers' expectations, especially 3 vs 5.
- Verify any new `poteto_flow.py` seam preserves ordering (pre-discuss → worker → post-plan/post-execute/phase-audit → gate → sync → PR), `points[point].done` idempotence, and HITL resume semantics in `_resume_blocked()`.
- For `pr_merge.py`, check SHA-bound evaluation, bypass scope validation, intent persistence before `guard.relax()`, and audit writes on refusal/failure/merge.
- For the read-only tools, confirm no new writes outside `--self-test` temp dirs, deterministic sorted JSON (`sort_keys=[redacted], and that path classification in `pr_tidy_check.py` lowercases before matching.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
