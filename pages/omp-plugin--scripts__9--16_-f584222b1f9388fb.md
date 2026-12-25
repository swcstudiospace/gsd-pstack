<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"325fad242f5fc60cf6f9ec9ad1dfe9d46d01680890425199200047ed00ead4d9","sourceSha":"0e0effe59689ecf53506c4c429caabf50e31cbd5","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone command-line tools for explaining, orchestrating, gating, and reporting `/gsd-poteto` phase work without a shared package import.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: `main()` parses `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and `PROMPT`; `explain()` returns `(exit_code, payload)`; `validate_name()`, `validate_phase()`, and `validate_prompt()` raise `UsageError`; `workbook_decision()`, `selection_view()`, `lifecycle_decision()`, and `dumps()` shape the single printed JSON object.
- `omp-plugin/scripts/poteto_flow.py`: `run()`, `status()`, and `report_worker()` return `(exit_code, dict)`; `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, and `sync_items()` are module-level helpers; `main()` dispatches `status`, `run`, and `report` subcommands.
- `omp-plugin/scripts/pr_merge.py`: `branch_name()`, `evaluate()`, `render_pr_body()`, `validate_bypass()`, `bypass_applies()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, and `save_state()`; `main()` dispatches `branch`, `evaluate`, and `body`.
- `omp-plugin/scripts/pr_tidy_check.py`: `check_pr()` and `validate_pr()` operate on a `{title, body, files}` fixture; `is_generated()`, `is_test()`, and `is_source()` classify lowercased paths; `main()` accepts `--input`, `--max-files`, and `--max-diff`.
- `omp-plugin/scripts/preflight.py`: `check_root()` returns `(exit_code, payload)` of per-check `{id, ok, detail, remedy}` entries; `parse_roadmap_phases()` and `validate_env_names()` are exported helpers; `main()` dispatches `check`.
- `omp-plugin/scripts/progress_report.py`: `compute_report()` returns `{blockers, completed, in_progress, next}`; `parse_roadmap()`, `parse_state_phase_headings()`, and `parse_state_blocker_bullets()` parse text inputs; `main()` requires `--root`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode`, always emits `would_write: []`, truncates prompts at 4000 characters, rejects NUL, and validates names against `^[a-z0-9][a-z0-9_-]{0,40}$` and phases against `^[0-9]{1,3}(\.[0-9]{1,3})?$`; exits are 0 clean, 1 parked/inconsistent, 2 usage, 3 degraded lifecycle.
- `omp-plugin/scripts/poteto_flow.py` validates state `schema_version`, derives phase status from the phase graph in `_overlay()`, holds `.gsd/_flow/run.lock` non-blockingly during `run()` and `report_worker()`, and maps step failures through `_flow_exit()`; exits are 0, 1, 2, 3 blocked, and 5 verification.
- `omp-plugin/scripts/pr_merge.py` requires 40-hex head SHAs, non-empty `required_checks`, and exact branch-scoped bypass records in `evaluate()`; `merge_pr()` refuses on `protection_unrestored` or `already_merged` blockers and records `restore_ok` after a bypass merge.
- `omp-plugin/scripts/pr_tidy_check.py` raises `ValueError` for non-object fixtures, missing keys, blank paths, boolean counts, or negative counts; blockers are `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`, while title/body findings are warnings.
- `omp-plugin/scripts/preflight.py` raises `PreflightError` for a non-directory root or invalid environment names, and returns exit 1 when any roadmap, state, registry, credentials, `gh`, or worktree check fails.
- `omp-plugin/scripts/progress_report.py` treats missing `ROADMAP.md`/`STATE.md`, blocker-section bullets, orphan phase directories, completed phases without directories, and stale unchecked phases as blockers; exit 1 follows any blocker.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` via `_load_sibling()`, reuses `runner.tool_registry` and `runner.suite_route`, and optionally loads `lifecycle_next.py` beside it, calling only `observe()` and `select()`.
- `omp-plugin/scripts/poteto_flow.py` lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and seven `substrate_*.py` modules, imports `fsio`, and reads `.planning/ROADMAP.md` while persisting `.gsd/_flow/run.json`.
- `omp-plugin/scripts/pr_merge.py` imports `fsio` for `protection.lock`, writes `.gsd/_pr/<​phase_key>.json`, `.gsd/_pr/audit.jsonl`, and `.gsd/_pr/relax/` intents, and calls injected `client` and `guard` objects rather than performing network calls itself.
- `omp-plugin/scripts/preflight.py` lazily loads `skill_chains.py`, reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `omp-plugin/registry/tools.json`, and runs `git status --porcelain` only when `require_clean` is set.
- `omp-plugin/scripts/progress_report.py` and `omp-plugin/scripts/pr_tidy_check.py` read only their input tree or fixture file; both use `subprocess` only inside self-tests.

## Review notes

- Check exit-code remapping when adding failures: `poteto_flow.py` collapses codes via `_flow_exit()` and `_worse_exit()`, `poteto_explain.py` gives `problems` precedence over degraded lifecycle, and `pr_merge.py` distinguishes refused (1) from usage (2).
- Check sibling loading changes: loaders cache or register modules under fixed aliases, convert decimal phases to parent integers in `poteto_explain.py`, and degrade on missing `observe`/`select`.
- Check persistence ordering in `poteto_flow.py` and `pr_merge.py`: state is saved before graph gating in `_block_phase()`, protection intents are written before `guard.relax()` and removed only after snapshot comparison, and `recover_protection()` is invoked before new merges.
- Check classifier and parser regex changes against case handling, duplicate phase numbers, and boundary ceilings in `pr_tidy_check.py`, `preflight.py`, and `progress_report.py`, plus the `--self-test` fixtures embedded in each file.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
