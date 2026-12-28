<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/17)","sourcesHash":"05bd719df5de60252da35efea1d74feaab75f3a519b36a8742a09cb87beaecf5","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (10/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase drives outstanding roadmap phases through verification, human-in-the-loop resolution, issue synchronisation and pull-request merge, alongside standalone preflight, progress and PR-reviewability checks.

## Interface

- `omp-plugin/scripts/poteto_flow.py` exports `run`, `status`, `report_worker`, `discover_phases`, `load_state`, `save_state`, `phase_key` and `sync_items`; `main` provides `status`, `run`, `report` and `--self-test` subcommands. `run` accepts an injectable `work` callable, Linear/Notion clients, PR client, guard and environment overrides, returning `(exit_code, report)`.
- `omp-plugin/scripts/pr_merge.py` exports `branch_name`, `evaluate`, `validate_bypass`, `bypass_applies`, `render_pr_body`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, `open_intents`, `load_state` and `save_state`; its CLI provides `branch`, `evaluate`, `body` and `--self-test`. Forge and protection behaviour is supplied through the `PRClient` and `ProtectionGuard` protocols.
- `omp-plugin/scripts/pr_tidy_check.py` exports `check_pr`, `validate_pr`, `is_generated`, `is_test` and `is_source`; `main` reads a JSON fixture via `--input` with optional `--max-files` and `--max-diff`.
- `omp-plugin/scripts/preflight.py` exports `check_root`, `parse_roadmap_phases` and `validate_env_names`; `main` provides `check` and `--self-test`.
- `omp-plugin/scripts/progress_report.py` exports `compute_report`, `parse_roadmap`, `parse_state_phase_headings` and `parse_state_blocker_bullets`; `main` requires `--root` unless `--self-test` is used.

## Contracts

- `omp-plugin/scripts/poteto_flow.py` uses exit codes 0, 1, 2, 3 and 5, persists state as schema version 1 in `.gsd/_flow/run.json`, acquires `.gsd/_flow/run.lock` non-blocking, and derives phase status from the phase graph over the stored record in `load_state`. A phase is held as `verification_failed` when verification state is missing or unreadable, blocked via HITL when the gate is blocked, and landed as `complete` only after a passing gate or as `partial` only when a human `accept` answer matches the recorded phase digest; mismatched or uncomputable digests re-block or hold the phase. With no `work` callable the phase is held `awaiting_worker`, and `report_worker` only marks work done when the record is open and verification evidence exists.
- `omp-plugin/scripts/pr_merge.py` validates branch keys against `KEY_RE` and caps branch names at 100 characters. `evaluate` emits named blockers for invalid head SHA, conflicts, open HITL, missing required checks, checks not successful on the exact head SHA, Muse score/head/comments/armed failures, and invalid bypasses; a bypass is valid only for the Muse check, only when that check is required, and only with scope exactly `branch:<​head_ref>`. `merge_pr` refuses while protection intents remain unrestored, writes a relax intent before relaxing, restores in a `finally` block, and reports `restore_failed` when the post-restore snapshot differs; `ensure_pr` finds an existing PR for the deterministic branch before creating one.
- `omp-plugin/scripts/pr_tidy_check.py` rejects malformed fixtures with `ValueError`, including non-integer or negative line counts and boolean counts. Blockers are `too_many_files`, `diff_too_large`, `generated_only_diff` and `missing_test_change`; title, description, TL;DR, test-plan and empty-diff findings are warnings only. Defaults are 20 files and 400 changed lines.
- `omp-plugin/scripts/preflight.py` returns findings for roadmap, state, registry, credentials, PR path and worktree checks, raises `PreflightError` for a non-directory root or invalid environment names, and never prints credential values.
- `omp-plugin/scripts/progress_report.py` treats missing `ROADMAP.md` or `STATE.md`, blocker-section bullets, orphan phase directories, completed phases without directories and stale unchecked phases as blockers affecting the exit code.

## Connections

- `omp-plugin/scripts/poteto_flow.py` imports `fsio` directly and lazy-loads sibling modules by file path, including `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py` and several `substrate_*.py` modules. It reads `.planning/ROADMAP.md`, phase-graph state under `.gsd/_graph/`, flow state under `.gsd/_flow/`, and delegates issue sync and PR merge to the injected clients.
- `omp-plugin/scripts/pr_merge.py` imports `core_contract` and `fsio`, writes per-phase state and `audit.jsonl` under `.gsd/_pr/`, and calls only the injected client and guard for forge and protection operations.
- `omp-plugin/scripts/preflight.py` lazy-loads `skill_chains.py`, reads `.planning/ROADMAP.md`, `.planning/STATE.md` and registry JSON under `omp-plugin/registry/`, locates `gh` via `shutil.which`, and runs `git status --porcelain` only for the worktree check.
- `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/progress_report.py` use only the standard library; the latter reads `.planning/ROADMAP.md`, `.planning/STATE.md` and phase directories under `.planning/phases/`.

## Review notes

- Check changes to status sets and mappings in `omp-plugin/scripts/poteto_flow.py` (`PHASE_STATUSES`, `HOLD_STATUSES`, `SYNC_STATUS`) against graph node states in `_node_status` and every `_run_phase` exit path, and confirm `save_state`/`persist` ordering around graph transitions, especially gating, accepted-risk landing and worker reproposal.
- Verify secret handling stays scrub-before-truncate in `_block_phase`, `_pr_question` and PR-body rendering, and that new payload fields persisted to `run.json` are passed through `_scrub` where they can carry caller or worker text.
- In `omp-plugin/scripts/pr_merge.py`, review any change to `evaluate`, `validate_bypass` or `_merge_locked` for head-SHA binding, bypass scope, intent write/clear ordering under `_protection_lock`, and audit records on refusal, failure and merge.
- In `omp-plugin/scripts/pr_tidy_check.py`, check path-classification changes against case-insensitivity and the generated/test/source precedence in `is_source`, since `missing_test_change` and `generated_only_diff` depend on it.
- Compare roadmap-parsing changes across `omp-plugin/scripts/poteto_flow.py`, `omp-plugin/scripts/preflight.py` and `omp-plugin/scripts/progress_report.py`; each uses a different regular expression, so a format change accepted by one may be missed by another.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
