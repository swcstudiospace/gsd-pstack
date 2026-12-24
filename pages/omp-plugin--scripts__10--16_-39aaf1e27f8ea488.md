<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"cc3db48da1f30f12633391905e7a0aa735bc72d0d0568ce4498e68015c021b45","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains standalone Python tools for documentation and quality checks, bounded milestone loops, run-record migration, and review-evidence verification.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs(root)` and `main()` with `--root` and `--self-test`; it checks `README.md` and `docs/guide/` against the `pstack/` tree.
- `omp-plugin/scripts/quality_gate.py` provides `tracked_files()`, `check_yaml()`, `check_secrets()`, `check_links()`, and CLI subcommands `yaml`, `secrets`, and `links`.
- `omp-plugin/scripts/ralph_milestone.py` provides `init_state()`, `step_state()`, `complete_state()`, `status_state()`, `load_state()`, `save_state()`, `plan_hash_for()`, and `resume_key_for()`, exposed through `init`, `step`, `complete`, and `status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, `run_milestone_tool()`, `self_test()`, and `main()`, plus `RalphMilestoneError` and `TOOL_NAME`.
- `omp-plugin/scripts/record_migrations.py` exports `MIGRATIONS`, `record_version()`, `migrate_record()`, `store_counts()`, and `migrate_store()`, with CLI modes for self-test, single-record version, store counts, and store migration.
- `omp-plugin/scripts/review_gate.py` provides `classify_items()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, and `run()`; its CLI requires `--body` unless `--self-test` is used.

## Contracts

- `pstack_docs_check.py` returns findings sorted by `(id, path, detail)` with counts by id; exit codes are `0` for no findings, `1` for findings, and `2` for usage errors.
- `quality_gate.py` exits `0` when a check passes, `1` for violations, and `2` for usage or I/O errors; secret violations contain file, line, and pattern name.
- `ralph_milestone.py` computes `plan_hash` as the first 12 hex characters of `sha256(milestone_id + goal)` and forms `resume_key` as `plan_hash:iteration`; `step_state()` and `complete_state()` return blocked results at stall or iteration caps, and missing or incomplete state raises `StateError`.
- `ralph_milestone_tool.py` validates bounds, phase statuses, workbook triples, criteria ids, and hardeners; judgement criteria without hardeners are returned as `escalated_hitl` before looping. Its result statuses include `complete`, `escalated_hitl`, `error`, and `rework_required`, with non-complete terminal paths persisted as `failed`.
- `record_migrations.py` treats unstamped records as version 1, migrates through registered steps without mutating the input record, and refuses an existing, identical, or nested destination. Its receipt sets `reconciled` only when record and transition counts are unchanged.
- `review_gate.py` marks an item checked only when every occurrence is ticked; score 5 requires all items checked and, when check evidence exists, all required checks successful on one valid head SHA. Degraded live-PR operation exits `3`.

## Connections

- `pstack_docs_check.py` reads `pstack/skills/`, `pstack/agents/`, `skills/setup-pstack/SKILL.md`, and `cursor-team-kit/skills` under the resolved plugins root.
- `quality_gate.py` depends on `git ls-files` and optionally imports PyYAML; without it, YAML checking uses its minimal parser.
- `ralph_milestone.py` stores state at `.gsd/ralph-milestone/state.json` and writes it through a same-directory temporary file, `fsync`, and `os.replace`.
- `ralph_milestone_tool.py` dynamically loads sibling `loop_wrapper.py`, `run_record.py`, `verdict_gate.py`, and `workbook_verifier.py`, reads `.planning/phases/`, and defaults its registry to `registry/tools.json`.
- `record_migrations.py` operates on JSON files recursively under a store directory and writes a separate migrated store plus receipt.
- `review_gate.py` can invoke `gh` for live PR data, load sibling `substrate_diff_risk.py`, and load `substrate_verdicts.py` when recording verdicts.

## Review notes

- Check regex and normalization changes against count claims, slash commands, links, anchors, model references, YAML scoping, secret placeholders, and markdown-link handling.
- Preserve exit-code distinctions and JSON field names; several tools distinguish findings, usage errors, blocked or complete states, and degraded operation.
- For milestone changes, verify stall reset on completion, iteration increments, resume-key stability within an iteration, and that the run record is created before loop work.
- For migration changes, verify both directions of each registered step, non-record files, destination refusal, and cleanup after a failed store copy.
- For review-gate changes, verify SHA consistency, non-`success` conclusions, redaction of token-shaped text, and the repeated `_record_verdicts` call in `main()`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
