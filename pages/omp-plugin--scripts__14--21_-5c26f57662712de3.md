<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/21)","sourcesHash":"c345f2539fc10dc4df887a3207f9bf5fc1bbb603090205cefce8c4024b645c2f","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (14/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide provenance and quality checks, bounded milestone-loop machinery, and run-record migration for the `omp-plugin` tooling.

## Interface

- `omp-plugin/scripts/provenance_graph.py`: `chain()`, `chain_for_ref()`, and `loop_health()`; CLI subcommands `chain`, `chain-for-ref`, and `loop-health`.
- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs(root)`; CLI `--root` and `--self-test`.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files()`, `check_yaml()`, `check_secrets()`, and `check_links()`; CLI subcommands `yaml`, `secrets`, and `links`.
- `omp-plugin/scripts/ralph_milestone.py`: `plan_hash_for()`, `resume_key_for()`, `load_state()`, `save_state()`, `init_state()`, `step_state()`, `complete_state()`, and `status_state()`; CLI `init`, `step`, `complete`, and `status`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exported `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, `run_milestone_tool()`, `self_test()`, and `main()`; CLI `run` and `--self-test`.
- `omp-plugin/scripts/record_migrations.py`: `MIGRATIONS`, `record_version()`, `migrate_record()`, `store_counts()`, and `migrate_store()`; CLI `--version`, `--counts`, and `--migrate`.
- `omp-plugin/scripts/review_gate.py`: `classify_items()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, and `run()`; CLI `--body`, `--summary`, `--checks-json`, `--required`, and `--live-pr`.

## Contracts

- `chain()` sets `end_to_end` only when `problems` is empty; it names missing selection, transitions, or verdict provenance, an unverified bus hash chain, and unresolved artefact evidence.
- `chain_for_ref()` matches a reference as a whole token in selection rationale, transition notes, or verdict evidence, not as a raw substring.
- `loop_health()` computes `round(100 * completion_rate - 50 * failure_rate - 25 * stall_rate, 3)`, clamped to `[0, 100]`; a tool with no runs is absent, and the pooled score uses the same formula.
- `check_docs()` returns findings sorted by `(id, path, detail)` with `counts.by_id`; exit codes are `0` for no findings, `1` for findings, and `2` for usage errors.
- `check_yaml()`, `check_secrets()`, and `check_links()` in `quality_gate.py` return violation strings and never include secret values in secret violations.
- `ralph_milestone.py` freezes `plan_hash` as `sha256(milestone_id + goal)[:12]`, derives `resume_key` as `plan_hash:iteration`, returns `3` for `BLOCKED` and `4` for `COMPLETE`, and raises `StateError` for missing, unreadable, or incomplete state.
- `run_milestone_tool()` creates and saves a running record before looping; judgement criteria without a hardener return `escalated_hitl` before the body runs; a failed workbook verdict after loop completion returns `rework_required`, while `done` is reached only through the verdict-gate path.
- `migrate_record()` does not mutate its input and raises `ValueError` when a migration step is missing; `migrate_store()` refuses an existing, identical, or nested destination and lists non-record JSON files under `verbatim`.
- `review_gate.py` gives score `5` only when all ten checklist items are checked and supplied check evidence is green on one head SHA; otherwise the score is `floor(5 * checked / total)` capped at `4`.

## Connections

- `provenance_graph.py` imports `lifecycle_events`, `run_graph`, and `runner`, and reads run JSON under `.gsd/*/runs/*.json`.
- `quality_gate.py` imports `core_contract` and obtains tracked files through `git ls-files`, excluding `gsd-core` and `plugins`.
- `ralph_milestone.py` persists state through `fsio.atomic_write_json` under `.gsd/ralph-milestone/state.json`.
- `ralph_milestone_tool.py` dynamically loads siblings `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier`, and reads the registry at `registry/tools.json` by default.
- `review_gate.py` imports `core_contract`, invokes `gh` only for `--live-pr`, and dynamically loads `substrate_diff_risk` and `substrate_verdicts` for optional routing and recording.
- `pstack_docs_check.py` and `record_migrations.py` use only the standard library in the shown code, apart from `pstack_docs_check.py` invoking itself via `subprocess` in its self-test.

## Review notes

- Check token-boundary, timestamp-parsing, heartbeat, and stall-threshold changes in `provenance_graph.py` against both transition stamps and lifecycle-bus event stamps.
- Check slug generation, count parsing, slash-command classification, and README inventory strings in `pstack_docs_check.py` when docs or tree layout changes.
- Check fence blanking, placeholder handling, YAML key detection, and link resolution in `quality_gate.py` against files outside the submodule exclusions.
- Check pointer, iteration, stall, and cap mutations in `ralph_milestone.py`, especially that state is saved before `BLOCKED` and `COMPLETE` returns.
- Check sibling requirement lists, record-first ordering, and every terminal path in `ralph_milestone_tool.py` so non-`done` outcomes persist as `failed`.
- Check that any new entry in `MIGRATIONS` in `record_migrations.py` is an exact inverse pair and that receipt reconciliation still compares record and transition counts.
- Check checkbox aggregation, required-check filtering, SHA consistency, and degraded `--live-pr` handling in `review_gate.py` when scoring or evidence inputs change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/provenance_graph.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
