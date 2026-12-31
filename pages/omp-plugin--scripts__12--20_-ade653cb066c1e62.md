<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/20)","sourcesHash":"05bd719df5de60252da35efea1d74feaab75f3a519b36a8742a09cb87beaecf5","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py"]} -->
# omp-plugin/scripts (12/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This collection drives and gates `/gsd-poteto` phase execution, from workspace preflight through verification and merge, alongside read-only PR and progress checks.

## Interface

- `omp-plugin/scripts/poteto_flow.py` exports `run`, `status`, `report_worker`, `load_state`, `save_state`, `discover_phases`, `phase_key`, and `sync_items`; its CLI provides `run`, `status`, `report`, and `--self-test`. Callers may inject `work`, Linear/Notion clients, a PR client, a protection guard, required checks, sleep, environment, and git functions into `run`.
- `omp-plugin/scripts/pr_merge.py` exports `branch_name`, `evaluate`, `validate_bypass`, `bypass_applies`, `render_pr_body`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, and state/audit helpers. Its CLI provides `branch`, `evaluate`, `body`, and `--self-test`; `poteto_flow.py` calls `ensure_pr` and `merge_pr`.
- `omp-plugin/scripts/preflight.py` exports `check_root`, `parse_roadmap_phases`, and `validate_env_names`, with CLI `check` and `--self-test`; `poteto_flow.py` calls `check_root` before other work.
- `omp-plugin/scripts/pr_tidy_check.py` exports `check_pr`, `validate_pr`, `is_generated`, `is_test`, and `is_source`; its CLI requires `--input` unless `--self-test` is used.
- `omp-plugin/scripts/progress_report.py` exports `compute_report` and roadmap/STATE parsers; its CLI requires `--root` unless `--self-test` is used.

## Contracts

- `poteto_flow.py` returns `0` ok, `1` findings, `2` usage, `3` blocked, and `5` verification failure. Invalid phase ranges, unreadable state, unknown `schema_version`, or malformed phase storage raise `FlowError`. State is written to `.gsd/_flow/run.json`; global phase status is overlaid from the phase graph after loading.
- Phases are deduplicated unchecked ROADMAP entries. A phase lands only after the verification gate passes for its current digest, except that a human `accept` at the gate with an unchanged digest lands it as `partial`. Missing verification state holds the phase as `verification_failed`. Without an injected worker, the phase is held `awaiting_worker`; `report_worker` requires an open work order and recorded evidence.
- `poteto_flow.py` holds `.gsd/_flow/run.lock` non-blockingly during `run` and `report_worker`; contention returns blocked. The driver stops at the first non-zero phase.
- `pr_merge.py` validates keys with a fixed pattern and branch length at most 100. `evaluate` binds required checks and Muse evidence to the exact 40-hex head SHA, rejects conflicts, open HITL items, missing required-check configuration, and invalid bypasses. A bypass is valid only for the Muse check, exactly `branch:<​head_ref>`, with all required fields present.
- If protection restore produces a different snapshot, `merge_pr` records `restore_failed`; an unrestored intent blocks later merges as `protection_unrestored`.
- `preflight.py` fails when roadmap, STATE, registry, credentials, GitHub CLI, or a required-clean worktree check fails; invalid environment names or a non-directory root raise `PreflightError`.
- `pr_tidy_check.py` raises `ValueError` for malformed fixtures, including boolean or negative line counts. Blockers are file/diff ceilings, generated-only diffs, and source changes without test changes; title/body problems and empty diffs are warnings.
- `progress_report.py` derives completed, in-progress, and next phases from ROADMAP, STATE, and phase directories, returning sorted blockers for missing files, orphan directories, missing completed directories, and stale unchecked phases.

## Connections

- `poteto_flow.py` dynamically loads sibling modules for contracts, preflight, phase looping, verification, HITL, phase graph, issue sync, PR merge, and eight substrate checks; it also imports `fsio`.
- `pr_merge.py` depends on `core_contract.scrub` and `fsio`, while network and protection behavior are supplied through the `PRClient` and `ProtectionGuard` protocols.
- `preflight.py` dynamically loads `skill_chains.py`, reads registry and planning files, and optionally runs `git status`.
- `pr_tidy_check.py` and `progress_report.py` use only the standard library on local inputs; neither takes injected clients.

## Review notes

- Check changes to exit-code mapping, graph-derived status, lock scope, and save ordering around HITL enqueue, gate, approval, and landing.
- Verify digest handling when verification state disappears, changes after a question, or cannot be computed, especially for accepted-risk and recovered blocks.
- Check that substrate and dependency seams block only at their intended points and do not suppress later attachment, worker, or gate steps.
- For `pr_merge.py`, test stale-head checks, bypass scope and key validation, already-merged handling, restore failure, and intents left by interrupted merges.
- For the read-only checks, test boundary values, case-insensitive path classification, malformed inputs, and the blocker-versus-warning exit split.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
