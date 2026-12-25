<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/16)","sourcesHash":"98097c42fd2f9ab74bedfa10df75cb328423ccfb9aad914e55efe5343c410615","sourceSha":"2f11a11b63c8d978d9bd862e832baaf73195ab2b","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (9/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides the `omp-plugin/scripts` command-line tools and orchestration logic for explaining, running, gating, and reporting `/gsd-poteto` phase work.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `main(argv)` with `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and positional `PROMPT`; internally `explain(root, registry, prompt, phase, tool, require_lifecycle)`, `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, and `dumps`.
- `omp-plugin/scripts/poteto_flow.py`: CLI subcommands `status`, `run`, and `report`; library entry points are `run(...)`, `status(root)`, `report_worker(root, phase_key)`, `discover_phases(root)`, `load_state(root)`, `save_state(root, state)`, `phase_key(number, title)`, and `sync_items(...)`.
- `omp-plugin/scripts/pr_merge.py`: CLI subcommands `branch`, `evaluate`, and `body`; exported functions include `branch_name`, `redact`, `validate_bypass`, `bypass_applies`, `evaluate`, `render_pr_body`, `load_state`, `save_state`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, and `open_intents`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input`, `--max-files`, `--max-diff`, `--self-test`; core functions are `validate_pr(payload)`, `check_pr(payload, max_files, max_diff_lines)`, `is_generated`, `is_test`, and `is_source`.
- `omp-plugin/scripts/preflight.py`: CLI `check` and `--self-test`; core entry point is `check_root(root, require_env, require_clean, gh_bin, skip_gh, git_runner, env)`, plus `parse_roadmap_phases` and `validate_env_names`.
- `omp-plugin/scripts/progress_report.py`: CLI `--root` and `--self-test`; core entry point is `compute_report(root)`, plus `parse_roadmap`, `parse_state_phase_headings`, and `parse_state_blocker_bullets`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode = True`, calls `runner.dispatch(..., dry_run=True)`, always emits `"would_write": []`, validates tools against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership, validates phases against `^[0-9]{1,3}(\.[0-9]{1,3})?$`, rejects NUL, empty, or over-4000-character prompts, and returns exit `0`, `1` for parked/inconsistent results, `2` for usage errors, or `3` for degraded lifecycle states.
- `omp-plugin/scripts/poteto_flow.py` uses schema version `1` for `.gsd/_flow/run.json`, rejects state with a mismatched `schema_version` or non-object `phases`, derives phase status from `phase_graph` nodes in `_overlay`, holds `.gsd/_flow/run.lock` non-blockingly during `run` and `report_worker`, and returns `0`, `1`, `2`, `3`, or `5` depending on findings, usage, blocking, or verification failure.
- `omp-plugin/scripts/poteto_flow.py` only marks a phase `complete`/`partial` after the verification-gate path in `_run_phase`; a missing verification state returns exit `5`, a blocked gate enqueues a HITL question, and an accepted risk is rechecked against the phase digest before reuse.
- `omp-plugin/scripts/pr_merge.py` requires milestone and phase keys matching `^[a-z0-9][a-z0-9._-]{0,60}$`, caps branch names at 100 characters, requires 40-hex head SHAs in `evaluate`, blocks on conflicts, open HITL, missing/red required checks, invalid bypasses, and Muse records that are stale, below 5, unarmed, invalid, or have open comments.
- `omp-plugin/scripts/pr_merge.py` persists branch-protection snapshots as intents under `.gsd/_pr/relax/` before relaxing, restores in a `finally` block, compares snapshots with `_same_protection`, and refuses merges while `open_intents` remain unrestored.
- `omp-plugin/scripts/pr_tidy_check.py` raises `ValueError` for non-object fixtures, missing keys, blank paths, boolean counts, non-integer counts, or negative counts; blockers drive exit `1`, warnings alone keep exit `0`, and malformed input drives exit `2`.
- `omp-plugin/scripts/preflight.py` raises `PreflightError` for a non-directory root or invalid environment-variable names, records each check as `{id, ok, detail, remedy?}`, and returns `0` only when all recorded checks have `ok` true.
- `omp-plugin/scripts/progress_report.py` returns sorted `blockers`, `completed`, `in_progress`, and `next`; exit is `1` when `blockers` is non-empty and `2` when `--root` is missing or not a directory.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` via `_load_sibling`, then uses `runner.tool_registry`, `runner.suite_route`, `runner.dispatch`, and optionally loads sibling `lifecycle_next` for `observe`/`select`.
- `omp-plugin/scripts/poteto_flow.py` lazy-loads siblings through `_module`: `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, several `substrate_*.py` modules, and imports `fsio`.
- `omp-plugin/scripts/poteto_flow.py` calls `preflight.check_root` before phase discovery, `agentic_verify.load_state`/`gate`/`compute_digest`/`resume` at the gate, `hitl_queue.enqueue`/`pause`/`queue_state` for blocks, `issue_sync.sync` when both Linear and Notion clients are present, and `pr_merge.load_state`/`render_pr_body`/`ensure_pr`/`merge_pr` when a PR client is present.
- `omp-plugin/scripts/pr_merge.py` imports `fsio` only for the protection lock; PR clients and branch-protection guards are injected parameters to `ensure_pr` and `merge_pr`, and it reads/writes JSON under `<​root>/.gsd/_pr/`.
- `omp-plugin/scripts/preflight.py` lazy-loads sibling `skill_chains.py` and calls its `check(root)`; it reads `.planning/ROADMAP.md`, `.planning/STATE.md`, `omp-plugin/registry/tools.json`, the environment, `shutil.which("gh")`, and optionally runs `git status --porcelain`.
- `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/progress_report.py` operate on caller-supplied JSON or filesystem trees; `omp-plugin/scripts/progress_report.py` reads only under the resolved `.planning/` directory, including `phases/` subdirectories.

## Review notes

- Check exit-code changes against every caller-visible branch, especially `poteto_explain.py:explain`, `poteto_flow.py:_flow_exit`/`_worse_exit`, `pr_merge.py:evaluate`/`_merge_locked`, and the `main` functions that translate exceptions into exit `2`.
- Check validation regexes, schema-version checks, and registry or file existence checks together; changing one without the others changes which inputs reach dispatch, merge, or phase execution.
- Check deterministic output: several files sort JSON keys, sort findings or phases, and derive names from `phase_key`, `branch_name`, roadmap order, or directory order.
- Check secret handling in `poteto_flow.py:_scrub` and `pr_merge.py:redact`/`SECRET_PATTERNS`, and confirm new persisted fields pass through those paths before `save_state`, PR body rendering, audit appends, or HITL question construction.
- Check lock and restore ordering in `poteto_flow.py:run`/`report_worker` and `pr_merge.py:merge_pr`/`recover_protection`/`clear_intent`, including intent files left behind by interrupted runs.
- Check path classification changes in `pr_tidy_check.py:is_generated`/`is_test`/`is_source` and roadmap/state parsing in `preflight.py:ROADMAP_PHASE_RE` and `progress_report.py:ROADMAP_PHASE_RE`/`CHECKLIST_RE`, including case handling and duplicate phase numbers.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
