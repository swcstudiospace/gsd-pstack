<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/19)","sourcesHash":"05bd719df5de60252da35efea1d74feaab75f3a519b36a8742a09cb87beaecf5","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (12/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase drives outstanding roadmap phases end-to-end and provides the PR, preflight, and progress checks used around that flow.

## Interface

- `omp-plugin/scripts/poteto_flow.py`: exports `run`, `status`, `report_worker`, `discover_phases`, `load_state`, `save_state`, `phase_key`, `sync_items`, and `FlowError`; its CLI dispatches `status`, `run`, and `report` subcommands, plus `--self-test`. `run` accepts an injected `work` callable and injected `linear`, `notion`, `pr_client`, and `guard` objects; without `work`, `_run_phase` returns a work order that `report_worker` later completes.
- `omp-plugin/scripts/pr_merge.py`: exports `branch_name`, `evaluate`, `validate_bypass`, `bypass_applies`, `render_pr_body`, `redact`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, `open_intents`, `load_state`, `save_state`, and `PRMergeError`, with `PRClient` and `ProtectionGuard` as injected protocols; its CLI dispatches `branch`, `evaluate`, and `body`.
- `omp-plugin/scripts/pr_tidy_check.py`: exports `check_pr`, `validate_pr`, `is_generated`, `is_test`, and `is_source`; its CLI takes `--input`, `--max-files`, and `--max-diff`.
- `omp-plugin/scripts/preflight.py`: exports `check_root`, `parse_roadmap_phases`, `validate_env_names`, and `PreflightError`; its CLI dispatches `check`.
- `omp-plugin/scripts/progress_report.py`: exports `compute_report`, `parse_roadmap`, `parse_state_phase_headings`, and `parse_state_blocker_bullets`; its CLI takes `--root`.

## Contracts

- In `omp-plugin/scripts/poteto_flow.py`, `run` calls `preflight.check_root` before acquiring the lock and returns exit 1 on preflight failure; an empty phase list with no open PR-protection intents returns exit 0 without calling `_drive`. `fsio.LockBusy` from the non-blocking `run.lock` maps to exit 3. Exit codes are 0, 1, 2, 3, and 5, with `_flow_exit` collapsing other step codes to 1.
- Phase status in `load_state`/`_overlay` is overwritten from the `phase/<​key>` graph node when a node exists; `run.json` alone is not authoritative. A phase lands `complete` only after `agentic_verify.gate` returns OK for that phase, or `partial` only when a human-sourced `accept` answer at the verification gate matches the digest recorded in `blocked_digest` at block time; a changed or uncomputable digest re-blocks or holds instead. Missing verification state holds `verification_failed` and returns exit 5. Each attachment point and the worker step are skipped when already recorded `done`.
- `_block_phase` increments a block counter until its question key is absent from recorded answers, enqueues before gating the graph node, and on enqueue failure holds `verification_failed` without gating. `_resume_blocked` returns `None` while any question for the scope remains open.
- `report_worker` refuses with exit 1 unless the phase record exists, its status is `in_progress` or a hold status, and verification evidence is non-empty.
- In `omp-plugin/scripts/pr_merge.py`, `branch_name` rejects keys not matching `KEY_RE` and names over 100 characters. `evaluate` emits named blockers for a non-40-hex head SHA, unmergeable or `CONFLICTING`/`DIRTY` state, any open HITL key, missing or empty required checks, a bypass that fails `validate_bypass`, checks absent or non-success on the exact head SHA, and — unless a valid bypass applies — a Muse record that is missing, stale, below 5, has open comments, or is not armed. A valid bypass must name only the Muse check and scope `branch:<​head_ref>`.
- `merge_pr` recovers open protection intents first and refuses with `protection_unrestored` while any remain; with a bypass it writes the intent file before `guard.relax`, restores in a `finally`, and reports `restore_failed` when the post-restore snapshot differs. `ensure_pr` calls `find_pr` before `create_pr`, so re-runs adopt the existing PR for the deterministic branch.
- In `omp-plugin/scripts/pr_tidy_check.py`, `validate_pr` raises `ValueError` for missing keys, non-string title/body, blank paths, and boolean, non-integer, or negative counts. Blockers are `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`; the other findings are warnings and do not change the exit code.
- In `omp-plugin/scripts/preflight.py`, `check_root` raises `PreflightError` when the root is not a directory or an env name fails `ENV_NAME_RE`; otherwise each of the roadmap, state, registry, credentials, `pr_path`, and worktree checks contributes a finding string, and any failed check returns exit 1. The worktree check runs `git status` only when `require_clean` is set or a `git_runner` is injected.
- In `omp-plugin/scripts/progress_report.py`, missing `ROADMAP.md` or `STATE.md` become blocker strings rather than exceptions; `next` is `None` when no phase is incomplete.

## Connections

- `omp-plugin/scripts/poteto_flow.py` loads sibling modules by file path through `_module`: `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and seven `substrate_*.py` modules; it imports `fsio` directly. It reads `.planning/ROADMAP.md` and persists `.gsd/_flow/run.json` under a `.gsd/_flow/run.lock` lock.
- `omp-plugin/scripts/pr_merge.py` imports `core_contract` and `fsio` directly and persists `.gsd/_pr/<​phase_key>.json`, `.gsd/_pr/audit.jsonl`, and `.gsd/_pr/relax/<​phase_key>.json` intents under a `protection.lock`.
- `omp-plugin/scripts/preflight.py` loads `skill_chains.py` by path and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `omp-plugin/registry/tools.json`.
- `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/progress_report.py` use only the standard library; the latter reads the `.planning/` tree including `phases/` subdirectories.

## Review notes

- Check the three separate roadmap parsers when changing phase syntax: `OUTSTANDING_RE` in `omp-plugin/scripts/poteto_flow.py` matches only unchecked checklist lines, `ROADMAP_PHASE_RE` in `omp-plugin/scripts/preflight.py` also matches headings, and the regexes in `omp-plugin/scripts/progress_report.py` accept headings and checklist lines with or without a checkbox.
- In `omp-plugin/scripts/poteto_flow.py`, check `SYNC_STATUS` and `_node_status` mappings together when adding a phase status, and check `_scrub` call sites: `_pr_question` scrubs before truncating, while `_block_phase` scrubs statement, context, and option text separately.
- Check that substrate seams stay in their two categories: `substrate_seam` and `dependency_hold_seam` can block through `_block_phase`, while `phase_entry_seam`, `failure_preflight_seam`, `diff_risk_*`, `replay_seam`, `programme_seam`, and `subgraph_seam` only append records.
- In `omp-plugin/scripts/pr_merge.py`, check that any new blocker code is handled by callers: `poteto_flow.py` treats `already_merged` and `restore_failed` specially by scanning blocker codes after `merge_pr` returns.
- In `omp-plugin/scripts/pr_tidy_check.py`, check `is_generated` and `is_test` before `is_source`, since classification order determines the `missing_test_change` and `generated_only_diff` blockers.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
