<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/17)","sourcesHash":"f10c90dc2980e427836789b1335de252f1b4feffb0ea444d080c913fc18217b7","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (11/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone, mostly read-only Python checkers, gates, and bounded milestone-loop state machines run as command-line scripts.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs(root)` returns `{"counts": {"by_id": {...}}, "findings": [...]}`; `main()` parses `--root`/`--self-test`. Its `_self_test()` calls `check_docs()` directly and through the CLI.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, and `check_links(root, rels)` return violation strings; `main()` dispatches `yaml`/`secrets`/`links` or `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py`: `plan_hash_for()`, `resume_key_for()`, `load_state()`, `save_state()`, `init_state()`, `step_state()`, `complete_state()`, and `status_state()` return `(exit_code, payload)`; `main()` exposes `init`/`step`/`complete`/`status`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exported names are listed in `__all__`, chiefly `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, and `run_milestone_tool()`; `main()` exposes `run` and `--self-test`.
- `omp-plugin/scripts/record_migrations.py`: `record_version()`, `migrate_record()`, `store_counts()`, and `migrate_store()`; `main()` exposes `--version`, `--counts`, `--migrate`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py`: `classify_items()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, and `run()`; `main()` takes `--body`, optional `--summary`, `--checks-json`, `--required`, and `--live-pr`/`--repo`.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py` emits findings sorted by `(id, path, detail)` with ids including `dangling_link`, `dangling_anchor`, `unknown_slash_command`, `renamed_slash_command`, `count_claim_mismatch`, `unknown_agent`, `unknown_model`, `model_prose_mismatch`, and `*_not_in_readme`. Exit codes are 0 for no findings, 1 for findings, 2 for usage errors.
- `omp-plugin/scripts/quality_gate.py` exits 0, 1, or 2 for clean, violations, or usage/IO errors. Secret violations contain only `file:line` and pattern name. Link checking strips anchors, skips listed external schemes, and reports `absolute-link`, `outside-repo-link`, and `broken-link`.
- `omp-plugin/scripts/ralph_milestone.py` computes `plan_hash` as the first 12 hex characters of `sha256(milestone_id + goal)` and `resume_key` as `plan_hash:iteration`. `init_state()` raises `StateError` for empty milestone/goal, no units, or bounds below 1. `step_state()`/`complete_state()` return exit 3 for `BLOCKED` cap/stall and exit 4 for `COMPLETE`; missing state raises `StateError`, mapped by `main()` to exit 2.
- `omp-plugin/scripts/ralph_milestone_tool.py` raises `RalphMilestoneError` for malformed bounds, statuses, workbook shapes, criteria, or hardeners. Unhardened judgement criteria produce `escalated_hitl` before looping; a non-complete loop, workbook failure, or gate error persists the run record as `failed`, with workbook failure returned as `rework_required`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version 1, registers only `(1, 2)` in `MIGRATIONS`, and raises `ValueError` when no step reaches the target. `migrate_store()` raises `ValueError` if the destination exists, equals the source, or is inside the source; non-record JSON files are copied and listed under `verbatim`.
- `omp-plugin/scripts/review_gate.py` scores 5 only when all ten `ITEM_IDS` are checked and supplied check evidence is green on one head SHA; otherwise the score is capped at 4. It returns exit 0 for score 5, 1 below 5, 2 for usage errors, and 3 when `--live-pr` degrades.

## Connections

- `omp-plugin/scripts/pstack_docs_check.py` reads the `pstack/` tree, `pstack/README.md`, `pstack/docs/guide/`, and `cursor-team-kit/skills` relative to the resolved root.
- `omp-plugin/scripts/quality_gate.py` imports sibling `core_contract`, enumerates files with `git ls-files`, resolves the root with `git rev-parse`, and uses PyYAML when importable, otherwise its minimal checker.
- `omp-plugin/scripts/ralph_milestone.py` persists state through sibling `fsio.atomic_write_json` at `.gsd/ralph-milestone/state.json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` by file path and checks their required attributes; its default registry is `registry/tools.json` beside the parent directory.
- `omp-plugin/scripts/record_migrations.py` depends only on the standard library and on JSON files under the given store directories.
- `omp-plugin/scripts/review_gate.py` imports sibling `core_contract`, invokes `gh` only for `--live-pr`, and dynamically loads `substrate_diff_risk` and `substrate_verdicts` siblings.

## Review notes

- Check changes to sort keys, count tables, regexes, and exit-code mapping in `omp-plugin/scripts/pstack_docs_check.py` and `omp-plugin/scripts/quality_gate.py`, since outputs are string- and ordering-sensitive.
- In `omp-plugin/scripts/ralph_milestone.py` and `omp-plugin/scripts/ralph_milestone_tool.py`, verify `iteration`, `pointer`, `stall`, and `resume_key` transitions together, and that every terminal path persists the run record.
- In `omp-plugin/scripts/record_migrations.py`, verify `migrate_record()` does not mutate its input and that receipt counts reconcile before and after migration.
- In `omp-plugin/scripts/review_gate.py`, check `redact()`/`has_secret()` coverage, single-SHA enforcement, and that degraded live mode still emits the offline result with exit 3.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
