<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/19)","sourcesHash":"f10c90dc2980e427836789b1335de252f1b4feffb0ea444d080c913fc18217b7","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (13/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python command-line checks and state machines for documentation consistency, repository quality, bounded milestone loops, run-record migration, and review-evidence scoring.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs(root)`, `main()`, and `--root`/`--self-test`; it emits `{"counts": {"by_id": {...}}, "findings": [...]}` with findings sorted by `(id, path, detail)`.
- `omp-plugin/scripts/quality_gate.py` exports `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, `check_links(root, rels)`, `self_test()`, and `main()` with `yaml`, `secrets`, and `links` subcommands.
- `omp-plugin/scripts/ralph_milestone.py` exports `StateError`, `state_path()`, `plan_hash_for()`, `resume_key_for()`, `init_state()`, `step_state()`, `complete_state()`, `status_state()`, and CLI subcommands `init`, `step`, `complete`, and `status`.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, `run_milestone_tool()`, `self_test()`, and a `run` CLI subcommand.
- `omp-plugin/scripts/record_migrations.py` exports `MIGRATIONS`, `record_version()`, `migrate_record()`, `store_counts()`, `migrate_store()`, and CLI modes `--version`, `--counts`, `--migrate`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py` exports `redact()`, `classify_items()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, `fetch_pr_files()`, and `main()` using `--body`, optional `--summary`, `--checks-json`, `--required`, and `--live-pr`/`--repo`.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py` returns exit `0` without findings, `1` with findings, and `2` for usage errors; it reports dangling links/anchors, count-claim mismatches, unknown or renamed slash commands, unknown `subagent_type` values, model references absent from the setup skill, and inventory entries absent from `README.md`.
- `omp-plugin/scripts/quality_gate.py` returns `0`, `1`, or `2` for success, violations, or usage/IO errors; secret violations contain only `file:line` and a pattern name, link checks reject absolute and outside-repository targets, and YAML workflow checks require `name`, `on`, and `jobs`.
- `omp-plugin/scripts/ralph_milestone.py` computes `plan_hash` as the first 12 hex characters of `sha256(milestone_id + goal)`, derives `resume_key` as `plan_hash:iteration`, exits `0` for `NEXT`, `3` for `BLOCKED`, `4` for `COMPLETE`, and `2` for missing or invalid state input; `init_state()` rejects empty identifiers/goals, empty unit lists, and bounds below `1`.
- `omp-plugin/scripts/ralph_milestone_tool.py` raises `RalphMilestoneError` for malformed criteria, phase statuses, workbook triples, bounds, and timestamps before creation where applicable; unhardened judgement criteria produce `escalated_hitl` before the body runs, non-complete loop outcomes persist as `failed`, and workbook or verdict failures after loop completion produce `rework_required` rather than `done`.
- `omp-plugin/scripts/record_migrations.py` treats an unstamped record as version `1`, only registers migration `(1, 2)`, deep-copies during `migrate_record()`, raises `ValueError` for chain gaps, and refuses an existing, identical, or source-nested destination in `migrate_store()`; its receipt sets `reconciled` only when record and transition counts are unchanged.
- `omp-plugin/scripts/review_gate.py` uses ten fixed item ids; an item is checked only when every matching checkbox occurrence is ticked; score `5` requires all items checked and, when check evidence exists, all required checks to be `success` on one valid head SHA; otherwise the score is capped at `4`; exits are `0` for score `5`, `1` below `5`, `2` for usage errors, and `3` for degraded live lookup.

## Connections

- `omp-plugin/scripts/pstack_docs_check.py` reads a `pstack/` tree, `pstack/README.md`, guide documents, skill and agent directories, and `cursor-team-kit/skills` relative to the resolved plugins root.
- `omp-plugin/scripts/quality_gate.py` imports `omp-plugin/scripts/core_contract.py`, enumerates files with `git ls-files -z`, excludes top-level `gsd-core` and `plugins`, and uses PyYAML when importable with a minimal fallback otherwise.
- `omp-plugin/scripts/ralph_milestone.py` persists state at `.gsd/ralph-milestone/state.json` through `omp-plugin/scripts/fsio.py`.
- `omp-plugin/scripts/ralph_milestone_tool.py` dynamically loads sibling modules for loop execution, run records, verdict gating, and workbook verification, reads `.planning/phases/` state, defaults runs under the run-record module's directory, and defaults registry lookup to `registry/tools.json` beside the scripts' parent.
- `omp-plugin/scripts/review_gate.py` imports `omp-plugin/scripts/core_contract.py` for secret scrubbing, invokes `gh` only after explicit live flags, and dynamically loads diff-risk and substrate-verdict siblings for optional routing and recording.

## Review notes

- Check exit-code changes against every caller-visible status, especially `BLOCKED` versus `COMPLETE` and review-gate degraded mode.
- Check regex changes against seeded self-test cases, because slash-command, count-claim, checkbox, secret, and link detection are pattern-driven.
- Check state-transition changes for pointer, iteration, stall, and `resume_key` consistency across repeated `step` and `complete` calls.
- Check migration changes for exact up/down round-trips, non-mutation of inputs, verbatim copying of non-records, and destination-refusal cases.
- Check any ordering, sorting, or receipt-field change, because outputs are JSON payloads with deterministic ordering in several tools.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
