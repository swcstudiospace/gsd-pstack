<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/20)","sourcesHash":"c8aee8972759f8806f805e9565b6f540dd047365c4f44ced28b5f95c34fc8294","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/otel_trace.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py"]} -->
# omp-plugin/scripts (11/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone checkers and kernels for adapter contracts, run tracing and SLOs, phase state, phase-loop dispatch, snapshots, imported plans, and planning-tree health.

## Interface

- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree(root)` returns sorted adapters and findings; `main()` exposes `--root` and `--self-test`.
- `omp-plugin/scripts/otel_trace.py`: `trace_id_for(run_ids)`, `build_trace(repo, run_ids)`, and `slo_report(repo, success_target, wall_budget_seconds)`; its CLI exposes `trace`, `slo`, `--repo`, and `--self-test`.
- `omp-plugin/scripts/phase_graph.py`: `read_jsonl(path)`, `append_jsonl(path, records)`, `Node`, and `PhaseGraph` with `fold()`, `node()`, `send()`, `activate()`, `hold()`, `repropose()`, `land()`, and `begin_attempt()`; its CLI exposes `show` and `--self-test`.
- `omp-plugin/scripts/phase_loop.py`: `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`; its CLI exposes `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/phase_snapshot.py`: `snapshot()`, `verify()`, and `restore()`; its CLI exposes the same three commands plus `--self-test`.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, and `check_plan()`; its CLI exposes `--plan`, `--root`, and `--self-test`.
- `omp-plugin/scripts/planning_health.py`: `parse_roadmap_phases()`, `parse_state_refs()`, `consolidation_map_path()`, `build_consolidation_map()`, `write_consolidation_map()`, `check_planning_dir()`, and `check_repo()`; its CLI accepts a path, `--root`, `--repo`, `--planning`, `--write-consolidation-map`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/orchestrate_plan_check.py` prefers `contract.json` over source scanning, validates non-empty stdin/stdout strings and unique integer exit codes in `0..255`, and emits findings for missing or malformed contracts. Adapters and findings are sorted. CLI exit codes are `0` for no findings, `1` for findings, and `2` for usage errors.
- `omp-plugin/scripts/otel_trace.py` derives trace and span IDs deterministically from hashed inputs, requires every requested run record, and rejects missing runs with `runner.RunnerError`. `slo_report()` rejects `success_target` outside `(0, 1)`, counts only terminal runs, and sets `alert` when burn rate, wall-time, or skipped-file reasons exist.
- `omp-plugin/scripts/phase_graph.py` permits only transitions in `TRANSITIONS`; `LAND` requires a non-empty evidence reference, `RESUME` returns to the recorded hold origin, and `fold()` rejects out-of-sequence, mismatched, or illegal transitions as `GraphError`. Illegal events in `send()` raise `Refused` before appending.
- `omp-plugin/scripts/phase_loop.py` validates invocation points and positive phase numbers. Missing manifests produce `no_manifest` with exit `0`; unmatched points produce `not_attached`; verification failures receive exit `5` and the highest severity in `_worse()`. Retries apply only to transient failures and are bounded by the loaded contract and `BACKOFF_SECONDS`.
- `omp-plugin/scripts/phase_snapshot.py` restricts snapshot names and manifest relative paths, refuses symlinks in source trees, enforces `MAX_FILES` and `MAX_BYTES`, and verifies copied bytes. `restore()` pre-verifies stored files before modifying the target, removes files absent from the manifest, recreates missing files, and finally verifies byte equality.
- `omp-plugin/scripts/plan_import_check.py` upper-cases IDs, compares normalized text, treats differing text for the same ID as a conflict, and never also accepts a conflicted ID. Earlier decision sources take precedence. CLI exit codes are `0`, `1`, and `2` for clean, conflicting, and malformed or usage cases.
- `omp-plugin/scripts/planning_health.py` reports only codes in `CODES`, sorts issues deterministically, and requires every issue path to identify existing evidence. A missing or malformed consolidation map suppresses no `roadmap_phase_without_dir` issue. Escaping, nonexistent, or looping STATE references are reported as dangling.

## Connections

- Most files use only the Python standard library. `omp-plugin/scripts/otel_trace.py` inserts its parent directory into `sys.path` and imports `runner`; its self-test also imports `lifecycle_fsm`.
- `omp-plugin/scripts/phase_graph.py` imports `fsio` and uses `fsio.locked` around fold-check-append in `send()`. Its store is `<​root>/.gsd/_graph/<​graph>.jsonl` with a sibling lock file.
- `omp-plugin/scripts/phase_loop.py` lazily loads `core_contract.py` and `skill_chains.py` from its own directory by file path. A caller may inject a substitute runner module or an optional `PhaseGraph` and node.
- `omp-plugin/scripts/otel_trace.py` reads runner records below `.gsd`; `omp-plugin/scripts/plan_import_check.py` reads `STATE.md` and `CONTEXT.md`; `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, phase directories, and an optional consolidation map.

## Review notes

- Check exit-code changes against each `main()`, especially severity ordering in `omp-plugin/scripts/phase_loop.py` and alert-to-exit mapping in `omp-plugin/scripts/otel_trace.py`.
- Check malformed JSON, unreadable files, empty inputs, duplicate IDs, duplicate exit codes, and boundary values `0` and `255` for fail-closed handling.
- Check sorting and de-duplication where output claims deterministic ordering.
- For filesystem changes, check symlink handling, path containment, interrupted JSON-lines writes, locking in `omp-plugin/scripts/phase_graph.py`, and destructive deletion during `omp-plugin/scripts/phase_snapshot.py` restore.
- For phase-loop changes, check that graph-backed retries count persisted attempts, hold failed attempts, refuse spent budgets without calling the worker, and never retry non-transient classes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/otel_trace.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
