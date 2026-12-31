<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/20)","sourcesHash":"9f87b574ae65251d4197a67219bbd4e6fd2f401824f2c5bb9013a81bea0c318e","sourceSha":"e72af1b35d42c46f1bef724ca95ce71f3fdab841","sources":["omp-plugin/scripts/review_gate.py","omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_memory.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py"]} -->
# omp-plugin/scripts (14/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide command-line tools for review-evidence gating, ROADMAP phase editing, and dependency, graph, memory, observability, and orphan-cleanup operations over Core run records.

## Interface

- `omp-plugin/scripts/review_gate.py`: CLI `main()` with `--body`, `--summary`, `--checks-json`, repeatable `--required`, `--live-pr`/`--repo`, and `--self-test`. Importable entry points include `classify_items`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, `run`, `redact`, and `has_secret`.
- `omp-plugin/scripts/roadmap_crud.py`: CLI commands `list|add|insert|remove|rename` through `main()`. The model API is `parse_roadmap`, `render_roadmap`, `to_model`, `add_phase`, `insert_phase`, `remove_phase`, and `rename_phase`; directory synchronisation uses `plan_phase_dir_renames` and `execute_phase_dir_renames`.
- `omp-plugin/scripts/run_dag.py`: `load_deps`, `declare`, and `check`, exposed as `declare` and `check` CLI subcommands.
- `omp-plugin/scripts/run_graph.py`: `build_graph` and `query_run`, exposed as `build` and `query` CLI subcommands.
- `omp-plugin/scripts/run_memory.py`: `outcome_entry`, `record_outcome`, `backfill`, `recall`, `uplift_packet`, and `compare_uplift`, exposed as `record`, `backfill`, `recall`, `uplift`, and `compare`.
- `omp-plugin/scripts/run_observability.py`: `health`, `costs`, and `query`, exposed under the same CLI names.
- `omp-plugin/scripts/run_reaper.py`: `scan`, `reap`, and `exercise`, exposed as `scan`, `reap`, and `exercise`.

## Contracts

In `review_gate.py`, an item is checked only if every matching checkbox occurrence is ticked; missing and partly ticked items remain distinct. `compute_score` uses integer `5 * checked / total`, capped at 4 unless all items are checked and supplied check evidence is green. Evidence is green only when every selected check reports `success`, all entries share one valid `headSha`, and that SHA matches the live head when one is supplied. Malformed checks, unreadable inputs, and files over `MAX_BYTES` raise `UsageError`; CLI exit codes are 5→0, below 5→1, usage→2, degraded live lookup→3.

In `roadmap_crud.py`, phase names reject empty values and any character split by `str.splitlines()`. `remove_phase` and `rename_phase` refuse phases whose directory contains PLAN or SUMMARY artifacts, and mutations refuse when Progress lists phase numbers with no corresponding heading. `insert_phase` rejects numbers outside `1..max+1`; `add_phase` rejects unknown milestone refs. Directory renumbering refuses existing targets, duplicate targets, existing temporary names, and missing directories for completed phases. Dry-run is the default path; `--write` and `--dry-run` together are a parser error, and refusal classes map to exit 2 while other `RoadmapError`s map to 1.

In `run_dag.py`, `declare` rejects self-dependency and any dependency that reaches back to the declared run; malformed deps data raises `DagError`. `check` returns `ready` only when prerequisites are `done`; `failed` or unrecognised states produce `blocked-failed`, while missing or unfinished prerequisites produce `waiting`.

In `run_graph.py`, unreadable or malformed records are collected in `skipped` rather than aborting `_records`; `query_run` raises `runner.RunnerError` when no readable record matches. Artefact evidence is resolved against the repository root and only digested when the resolved file remains inside that root and exists.

In `run_memory.py`, `record_outcome` accepts only `done` or `failed` runs and re-recording an already-acked duplicate returns without another push. `recall` rejects non-positive or boolean limits. `backfill` acks only a contiguous accepted prefix unless `skip_failed` is explicitly set, in which case failed entries are acked past and reported under `skipped`.

In `run_observability.py`, non-terminal runs with no recorded activity or a future-dated last stamp are classified `stalled`; `costs` reports `reconciled` only when attributed totals equal the independent raw recount. `query` raises `ValueError` for unparseable date filters. In `run_reaper.py`, files that do not parse as run records are classified `unrecognised`; `reap` reclassifies each orphan immediately before calling `runner.transition(..., "failed", expect_transitions=seen)` and records a skip when the fresh class is no longer `orphan`.

## Connections

`review_gate.py` imports `core_contract`, dynamically loads sibling `substrate_diff_risk` and `substrate_verdicts` modules, and invokes `gh` only through `fetch_live`/`fetch_pr_files` when live operation is requested. `run_dag.py` persists `<​state-dir>/run-deps.json` through `fsio.locked` and `fsio.atomic_write`, and reads records through `run_record`. `run_graph.py` and `run_observability.py` read `.gsd/*/runs/*.json` via paths derived from `runner.assert_state_path`; `run_observability.py` additionally reads `lifecycle_events`. `run_memory.py` combines `run_record.load_run`, `memory_fabric`, and `substrate_client.SubstrateClient.from_env`. `run_reaper.py` depends on `runner`, `lifecycle_events`, and `tool_registry`. `roadmap_crud.py` operates on `.planning/ROADMAP.md` and `.planning/phases/` by default.

## Review notes

Check score-boundary changes against unchecked, missing, skipped-check, and mixed-SHA cases. For ROADMAP edits, verify renumbering, Progress synchronisation, directory collision checks, two-phase rename execution, and rollback after a failed ROADMAP write together. For run-record tools, verify skipped-record handling does not widen into mutation, heartbeat definitions match the consuming view (`run_observability.py` filters to `run.checkpoint` events while `run_reaper.py` accepts any stamped event for a run), and memory ack ordering is not advanced past an unaccepted entry without `skip_failed`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/review_gate.py`
- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_memory.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
