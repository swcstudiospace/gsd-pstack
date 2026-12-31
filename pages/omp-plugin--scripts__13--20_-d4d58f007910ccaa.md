<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/20)","sourcesHash":"c345f2539fc10dc4df887a3207f9bf5fc1bbb603090205cefce8c4024b645c2f","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (13/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part contains standalone Python CLI scripts for provenance and health queries, documentation and quality checks, bounded milestone loops, run-record migration, and offline review-evidence scoring under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/provenance_graph.py`: exports `chain(repo, run_id)`, `chain_for_ref(repo, ref)`, `loop_health(repo, stall_after, now)`, and `DEFAULT_STALL_SECONDS`; `main()` dispatches `chain`, `chain-for-ref`, and `loop-health` subcommands and `--self-test`.
- `omp-plugin/scripts/pstack_docs_check.py`: exports `check_docs(root)`; `main()` accepts `--root` and `--self-test`.
- `omp-plugin/scripts/quality_gate.py`: exports `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, `check_links(root, rels)`, and `self_test()`; `main()` dispatches `yaml`, `secrets`, and `links`.
- `omp-plugin/scripts/ralph_milestone.py`: exports `StateError`, `plan_hash_for()`, `resume_key_for()`, `load_state()`, `save_state()`, `init_state()`, `step_state()`, `complete_state()`, and `status_state()`; `main()` dispatches `init`, `step`, `complete`, and `status`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, `run_milestone_tool()`, and `self_test()`; `main()` dispatches `run`.
- `omp-plugin/scripts/record_migrations.py`: exports `MIGRATIONS`, `record_version()`, `migrate_record()`, `store_counts()`, and `migrate_store()`; `main()` handles `--version`, `--counts`, `--migrate`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py`: exports `ITEM_IDS`, `classify_items()`, `redact()`, `has_secret()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, and `run()`; `main()` handles `--body`, `--summary`, `--checks-json`, `--required`, `--live-pr`, `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/provenance_graph.py`: `chain()` sets `end_to_end` only when `problems` is empty; it appends problems for a failed bus hash chain, missing selection mode, missing transitions, missing verdict provenance, and unresolved artefact evidence. `chain_for_ref()` matches `ref` with a whole-token regex over selection rationale, transition notes, and verdict evidence values. `loop_health()` clamps scores to `[0, 100]` via `round(100*completion - 50*failure - 25*stall, 3)`; a non-terminal run is stalled when its latest transition or bus timestamp is missing or older than `stall_after`.
- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs()` returns findings sorted by `(id, path, detail)` with per-id counts; a missing pstack tree returns a single `missing_pstack_tree` finding.
- `omp-plugin/scripts/quality_gate.py`: secret violations name only `file:line` and pattern name. Link checks reject absolute and outside-repo targets and report missing targets as `broken-link`. YAML minimal mode rejects tab indentation and requires workflow keys `name`, `on`, and `jobs`.
- `omp-plugin/scripts/ralph_milestone.py`: `init_state()` raises `StateError` for empty milestone or goal, empty units, or bounds below 1; `load_state()` raises `StateError` for missing, unreadable, non-dict, or incomplete state. `step_state()` returns `BLOCKED` on stall or cap and `COMPLETE` when the pointer passes the last unit.
- `omp-plugin/scripts/ralph_milestone_tool.py`: `run_milestone_tool()` raises `RalphMilestoneError` before record creation for malformed bounds, criteria, statuses, or workbook shapes; after creation, non-`done` terminal paths persist the record as `failed`. Judgement criteria without a hardener return `escalated_hitl` before the loop body runs. A workbook or verdict failure after loop completion returns `rework_required`, not `done`.
- `omp-plugin/scripts/record_migrations.py`: `migrate_record()` deep-copies its input and raises `ValueError` when no migration step reaches the target. `migrate_store()` raises `ValueError` when the destination exists, equals the source, or is inside the source, and removes the partial destination on exception; non-record JSON files are copied and listed in `verbatim`.
- `omp-plugin/scripts/review_gate.py`: `compute_score()` caps the score at 4 unless all items are checked and supplied check evidence is green; `evaluate_checks()` requires a single valid head SHA across entries and treats only `success` as green. Token-looking substrings are replaced by `redact()` on printed output.

## Connections

- `omp-plugin/scripts/provenance_graph.py` imports `lifecycle_events`, `run_graph`, and `runner` from the same directory.
- `omp-plugin/scripts/quality_gate.py` and `omp-plugin/scripts/review_gate.py` import `core_contract`; `omp-plugin/scripts/quality_gate.py` also shells out to `git` and optionally imports PyYAML.
- `omp-plugin/scripts/ralph_milestone.py` imports `fsio` for atomic state writes.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling modules `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` by file path and checks required attributes before use.
- `omp-plugin/scripts/review_gate.py` shells out to `gh` only when `--live-pr` is passed, and loads `substrate_diff_risk` and `substrate_verdicts` siblings for routing and verdict recording.
- `omp-plugin/scripts/pstack_docs_check.py` and `omp-plugin/scripts/record_migrations.py` use only standard-library imports shown in the source.

## Review notes

- Check changes to regexes and token boundaries in `chain_for_ref()`, slash/link/anchor extraction in `omp-plugin/scripts/pstack_docs_check.py`, and fence blanking in `omp-plugin/scripts/quality_gate.py`, since these determine what counts as a match.
- Check any change to stall thresholds, timestamp parsing, or the pooled-score aggregation in `omp-plugin/scripts/provenance_graph.py` against both per-tool and overall outputs.
- Check that `plan_hash` computation, `resume_key` derivation, and stall/cap ordering in `omp-plugin/scripts/ralph_milestone.py` stay unchanged unless state compatibility is addressed.
- Check that new terminal paths in `omp-plugin/scripts/ralph_milestone_tool.py` persist the run record and that `done` remains reachable only through the verdict gate.
- Check migration steps in `omp-plugin/scripts/record_migrations.py` for exact up/down reversibility and for the destination-refusal cases.
- Check that score, redaction, and degraded-live behaviour in `omp-plugin/scripts/review_gate.py` still cap non-green evidence at 4 and exit 3 when `--live-pr` was requested but unavailable.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/provenance_graph.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
