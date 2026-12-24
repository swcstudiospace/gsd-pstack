<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"a1e8a3d624ed0e22b59599e01e64bd3858a0a3dcddc66da17064f83f7b5d3a1c","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone scripts for explaining, orchestrating, merging, and checking `/gsd-poteto` phase work.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, positional `PROMPT`; exported `explain()`, `workbook_decision()`, `lifecycle_decision()`, `selection_view()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `dumps()`, `main()`. Prints one sorted JSON object.
- `omp-plugin/scripts/poteto_flow.py`: CLI `status`, `run`, `report`, `--self-test`; exported `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, `sync_items()`, `main()`. `run()` accepts injected `work`, `linear`, `notion`, `pr_client`, `guard`, `sleep`, `git_runner` callables.
- `omp-plugin/scripts/pr_merge.py`: CLI `branch`, `evaluate`, `body`, `--self-test`; exported `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, `save_state()`, `append_audit()`, `redact()`, `main()`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input`, `--max-files`, `--max-diff`, `--self-test`; exported `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, `is_source()`, `main()`.
- `omp-plugin/scripts/preflight.py`: CLI `check`, `--self-test`; exported `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`, `main()`.
- `omp-plugin/scripts/progress_report.py`: CLI `--root`, `--self-test`; exported `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, `parse_state_blocker_bullets()`, `main()`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, and always emits `would_write: []` and `would_persist: False`. `NAME_RE` is `^[a-z0-9][a-z0-9_-]{0,40}$`, `PHASE_RE` is `^[0-9]{1,3}(\.[0-9]{1,3})?$`, prompts over 4000 chars, empty, or containing NUL raise `UsageError`. Exits: 0 clean, 1 parked/inconsistent, 2 usage, 3 degraded lifecycle. Decimal phases convert via `int(phase.split(".", 1)[0])` for `lifecycle_next.select`.
- `omp-plugin/scripts/poteto_flow.py` exits 0/1/2/3/5. `load_state()` raises `FlowError` on unreadable JSON, wrong `schema_version`, or non-object `phases`; status is overlaid from the phase graph in `_overlay()`. `run()` returns findings before mutation on preflight failure, no-ops with no outstanding phase and no open intents, and holds `.gsd/_flow/run.lock` non-blocking. A phase lands only via the verification gate; missing verification state holds it `verification_failed` with exit 5. `save_state()` writes atomically via temp file and `os.replace`.
- `omp-plugin/scripts/pr_merge.py` exits 0/1/2. `branch_name()` enforces `KEY_RE` and ≤100 chars. `evaluate()` blocks on invalid 40-hex `head_sha`, conflicts, open HITL, invalid bypass, missing/red required checks on the exact head SHA, and Muse score/head/comments/armed failures unless a valid bypass applies. Bypass scope must equal `branch:<​head_ref>` and `check` must be the Muse check and a required check. `merge_pr()` refuses on `already_merged` or unrestored protection intents; state and audit are written under `.gsd/_pr/`.
- `omp-plugin/scripts/pr_tidy_check.py` exits 0/1/2. Defaults are 20 files and 400 diff lines. Blockers: `too_many_files`, `diff_too_large`, `generated_only_diff`, `missing_test_change`; other findings are warnings. `validate_pr()` rejects non-object fixtures, missing keys, blank paths, negative counts, and booleans as integers.
- `omp-plugin/scripts/preflight.py` exits 0/1/2, checks `roadmap`, `state`, `registry`, `credentials`, `pr_path`, `worktree`, truncates details to 240 chars, validates env names against `^[A-Za-z_][A-Za-z0-9_]*$`, and runs `git status --porcelain --untracked-files=no` with a 15-second timeout only when `require_clean` is set.
- `omp-plugin/scripts/progress_report.py` exits 0/1/2. Missing `ROADMAP.md`/`STATE.md`, blocker bullets, orphan phase directories, completed phases without directories, and stale unchecked phases populate sorted `blockers`; any blocker yields exit 1.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` at import, reusing its `tool_registry` and `suite_route`, and optionally loads `lifecycle_next` if present beside it.
- `omp-plugin/scripts/poteto_flow.py` inserts its directory on `sys.path`, imports `fsio`, and lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and `substrate_*.py` siblings. It reads `.planning/ROADMAP.md` and writes `.gsd/_flow/run.json`.
- `omp-plugin/scripts/pr_merge.py` depends only on `fsio` plus injected PR client and branch-protection guard objects.
- `omp-plugin/scripts/preflight.py` lazily loads `skill_chains.py` and reads `omp-plugin/registry/tools.json` and `skill-chains.json`.
- `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/progress_report.py` use only the standard library; the latter reads `.planning/ROADMAP.md`, `STATE.md`, and `phases/`.

## Review notes

- Check exit-code remapping at every boundary, especially `_flow_exit()` in `omp-plugin/scripts/poteto_flow.py` and degraded/parked precedence in `explain()`.
- Check that new code paths in `omp-plugin/scripts/poteto_explain.py` keep `dry_run=True`, `would_write: []`, and no filesystem writes.
- Check lock acquisition, atomic writes, graph overlay, and HITL resume logic in `omp-plugin/scripts/poteto_flow.py` when status values or `POINT_ORDER` change.
- Check bypass scope, head-SHA binding, protection intent write/restore, and audit records in `omp-plugin/scripts/pr_merge.py` when merge policy changes.
- Check case-insensitive path classification and blocker/warning split in `omp-plugin/scripts/pr_tidy_check.py`, and phase-number parsing overlap between `omp-plugin/scripts/preflight.py`, `omp-plugin/scripts/poteto_flow.py`, and `omp-plugin/scripts/progress_report.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
