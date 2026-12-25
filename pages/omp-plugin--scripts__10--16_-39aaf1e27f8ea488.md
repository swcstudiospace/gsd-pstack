<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"65c8b4227d161d0ab6bbd1b64df5b61ad2b0089f38c51e3d5046090a0b008565","sourceSha":"f0e1fea16a4ea621b41ea238d3be4af741a3b628","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone, mostly stdlib-only command-line checkers, gates, and bounded loop/state tools for the `omp-plugin` tree, its documentation, run records, and review evidence.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs(root)` returns `{"counts": {"by_id": {...}}, "findings": [...]}`; `main()` exposes `--root` and `--self-test`. Its self-test calls `check_docs` directly and via the CLI.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, and `check_links(root, rels)` return violation strings; `main()` dispatches the `yaml`, `secrets`, and `links` subcommands and `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py`: `plan_hash_for`, `resume_key_for`, `state_path`, `load_state`, `save_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, and `status_state`; `main()` dispatches `init`, `step`, `complete`, and `status`, plus `--self-test`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main()`; `main()` exposes `run --repo/--max-iterations/--stall-limit/--run-id/--runs-dir`.
- `omp-plugin/scripts/record_migrations.py`: `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, and `migrate_store`; `main()` exposes `--version`, `--counts`, `--migrate` with `--store/--to/--out/--receipt`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py`: `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, and `run(args)`; `main()` requires `--body` and accepts `--summary`, `--checks-json`, `--required`, `--live-pr` with `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py`: findings are `{"detail", "id", "path"}` sorted by `(id, path, detail)`; exit is 0 with no findings, 1 with findings, 2 for usage errors. It flags missing trees/README/setup skill, dangling links/anchors, unknown or renamed slash commands, count-claim mismatches, unknown `subagent_type` values, model ids/prose not present in the setup skill text, and skills/playbooks/agents absent from README links. Markdown is matched via `name.lower().endswith(".md")`.
- `omp-plugin/scripts/quality_gate.py`: exit is 0, 1 for violations, or 2 for usage/IO errors. Submodule roots `gsd-core` and `plugins` are excluded from tracked files. Secret violations report only `file:line` and pattern name.
- `omp-plugin/scripts/ralph_milestone.py`: `plan_hash` is `sha256(milestone_id + goal)[:12]`, fixed at `init_state`; `resume_key` is `plan_hash:iteration`. `init_state` rejects empty milestone/goal, empty units, and bounds below 1. Exit is 0, 3 for `BLOCKED` from cap or stall, 4 for `COMPLETE`, and 2 for missing/unreadable/incomplete state via `StateError`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: malformed bounds, statuses, criteria, hardeners, and workbook shapes raise `RalphMilestoneError`. A judgement criterion without a hardener is returned in `hitl_required` before looping; the run record is created and moved to `running` before work, and non-`done` terminal paths persist it as `failed`.
- `omp-plugin/scripts/record_migrations.py`: `migrate_record` deep-copies and never mutates its input; a missing chain step raises `ValueError`. `migrate_store` refuses an existing, identical, or source-nested destination, copies non-record JSON verbatim, removes a partially written destination on exception, and sets `reconciled` only when record and transition counts are unchanged.
- `omp-plugin/scripts/review_gate.py`: score 5 requires all ten `ITEM_IDS` checked and, when checks are supplied, every required check `success` on one valid head SHA; otherwise the score is `floor(5 * checked / total)` capped at 4. Exit is 0 at score 5, 1 below 5, 2 for usage errors, and 3 when `--live-pr` was requested but degraded.

## Connections

- `omp-plugin/scripts/pstack_docs_check.py` reads the `pstack/` tree, `pstack/README.md`, `pstack/docs/guide/`, `skills/setup-pstack/SKILL.md`, and `cursor-team-kit/skills` under the plugins root.
- `omp-plugin/scripts/quality_gate.py` shells out to `git ls-files` and `git rev-parse`, and uses PyYAML when importable, otherwise its minimal workflow check.
- `omp-plugin/scripts/ralph_milestone.py` imports the sibling `fsio` module for state writes under `.gsd/ralph-milestone/state.json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` modules by path, reads `.planning/phases/*/`, and defaults its registry to `registry/tools.json`.
- `omp-plugin/scripts/review_gate.py` imports `core_contract` for scrubbing, shells out to `gh` only for `--live-pr`, and optionally loads `substrate_diff_risk` and `substrate_verdicts` siblings in `omp-plugin/scripts/review_gate.py`.

## Review notes

- Check regex or word-number changes in `omp-plugin/scripts/pstack_docs_check.py` against count claims, slash-command, link, anchor-slug, and model-prose cases, including renamed and external commands.
- Check scope changes in `omp-plugin/scripts/quality_gate.py` for submodule exclusion, placeholder handling in secret scanning, and YAML 1.1 handling of the `on` key.
- Check `omp-plugin/scripts/ralph_milestone.py` for pointer/iteration/stall updates on every `step` and `complete` path, and that state is saved before a `BLOCKED` stall return.
- Check `omp-plugin/scripts/ralph_milestone_tool.py` for sibling exception identity through its module cache, record creation before criteria derivation, and that workbook failure reaches `rework_required`, not `done`.
- Check new entries in `omp-plugin/scripts/record_migrations.py` for exact up/down inverse behaviour and receipt counts on mixed-version stores.
- Check `omp-plugin/scripts/review_gate.py` for redaction on every output path, single-SHA enforcement, and that diff-risk routing only lowers a score.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
