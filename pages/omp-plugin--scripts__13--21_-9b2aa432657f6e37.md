<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/21)","sourcesHash":"05bd719df5de60252da35efea1d74feaab75f3a519b36a8742a09cb87beaecf5","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (13/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the executable orchestration, PR-merge policy, and read-only reporting scripts for a phase-based workflow under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/poteto_flow.py` exports `run`, `status`, `report_worker`, `discover_phases`, `load_state`, `save_state`, `phase_key`, and `sync_items`; its `main` dispatches the `status`, `run`, and `report` subcommands and `--self-test`. `run` accepts an injected `work` callable plus injected Linear, Notion, PR-client, and guard objects.
- `omp-plugin/scripts/pr_merge.py` exports `branch_name`, `validate_bypass`, `bypass_applies`, `evaluate`, `render_pr_body`, `blank_state`, `load_state`, `save_state`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, `open_intents`, and `redact`, with `PRClient` and `ProtectionGuard` protocols for injected collaborators. Its CLI provides `branch`, `evaluate`, and `body`.
- `omp-plugin/scripts/preflight.py` exports `check_root`, `parse_roadmap_phases`, and `validate_env_names`; its CLI provides `check` and `--self-test`. `poteto_flow.run` calls `check_root`.
- `omp-plugin/scripts/pr_tidy_check.py` exports `check_pr`, `validate_pr`, `is_generated`, `is_test`, and `is_source`; its CLI requires `--input` and accepts `--max-files` and `--max-diff`.
- `omp-plugin/scripts/progress_report.py` exports `compute_report`, `parse_roadmap`, `parse_state_phase_headings`, and `parse_state_blocker_bullets`; its CLI requires `--root`.

## Contracts

- `poteto_flow.py` uses exit codes `0`, `1`, `2`, `3`, and `5`. A failed preflight returns `1` before phase driving. `run` raises `FlowError` when `from_phase > to_phase`; `load_state` raises `FlowError` for unreadable JSON, a non-dict payload, wrong `schema_version`, or non-dict `phases`. A non-blocking `fsio` lock on `.gsd/_flow/run.lock` returns exit `3` on `LockBusy`.
- In `poteto_flow.py`, a phase with no verification state is held `verification_failed` and returns `5`; a gate block enqueues a HITL question and returns `3`; with no injected `work` callable and no recorded worker, the phase is held `awaiting_worker` and returns `3`. `report_worker` refuses unless the record is open and verification evidence exists. An accepted risk lands as `partial` only when the current digest equals the digest recorded with the question.
- `pr_merge.py` validates milestone and phase keys against `^[a-z0-9][a-z0-9._-]{0,60}$` and rejects branch names over 100 characters. `evaluate` emits named blockers for invalid head SHA, conflicts, open HITL, missing required checks, invalid bypass, checks not successful on the exact head SHA, and Muse record problems. `render_pr_body`, state writes, and audit appends pass text through `redact`.
- `pr_tidy_check.py` raises `ValueError` from `validate_pr` for missing keys, blank paths, non-integer or negative counts, and booleans as counts; blockers produce CLI exit `1`, warnings alone exit `0`, and malformed input exits `2`.
- `preflight.py` raises `PreflightError` for a non-directory root or invalid environment names, returns `1` when any check fails, and reports each check as `{id, ok, detail, remedy}`.
- `progress_report.py` returns sorted `blockers`, `completed`, and `in_progress` lists plus `next` as the lowest incomplete phase or `None`; CLI exit is `1` when blockers are non-empty and `2` for a missing or non-directory root.

## Connections

- `poteto_flow.py` loads sibling modules by file path through `_module`, including `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and seven `substrate_*.py` modules, and imports `fsio`. It reads `.planning/ROADMAP.md`, writes `.gsd/_flow/run.json` via `save_state`, and reads phase status back through the phase graph in `_overlay`.
- `pr_merge.py` imports `core_contract` and `fsio`, stores per-phase state under `.gsd/_pr/`, appends to `.gsd/_pr/audit.jsonl`, and persists protection-relax intents under `.gsd/_pr/relax/`.
- `preflight.py` loads `skill_chains.py` by path, reads `.planning/ROADMAP.md`, `.planning/STATE.md`, `omp-plugin/registry/tools.json`, and runs `git status --porcelain` only through `_check_worktree` when clean is required and no `git_runner` is injected.
- `pr_tidy_check.py` and `progress_report.py` use only the standard library in their shown code; `pr_tidy_check.py` reads one JSON fixture, and `progress_report.py` reads files under the `.planning/` tree.

## Review notes

- Check exit-code mapping in `poteto_flow._flow_exit`, `_worse_exit`, and `main`, especially where step codes are collapsed to `EXIT_FINDINGS`.
- Check ordering around persistence and graph moves in `_block_phase`, `_resume_blocked`, and `_run_phase`, including `blocked_digest` binding, scrub-before-truncate in `_pr_question`, and the `GATE_APPROVE`-before-landing sequence.
- Check `pr_merge.evaluate` for head-SHA binding of check runs and Muse records, bypass scope equality with `branch:<​head_ref>`, and the `finally` restore plus intent deletion in `_merge_locked`; a `restore_ok is False` result returns `EXIT_REFUSED` after the merge call.
- Check the three different roadmap parsers: `poteto_flow.OUTSTANDING_RE` matches only unchecked checklist lines, `preflight.ROADMAP_PHASE_RE` also matches headings and checked lines, and `progress_report.ROADMAP_PHASE_RE` matches headings and checklist lines with or without a checkbox.
- Check path classification changes in `pr_tidy_check.is_generated`, `is_test`, and `is_source` together, since `missing_test_change` and `generated_only_diff` both depend on them.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
