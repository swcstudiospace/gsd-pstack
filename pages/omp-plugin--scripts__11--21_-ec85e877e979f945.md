<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/21)","sourcesHash":"f9d4c027e5f5e70847cad4805ad1be31fe409195876915656868c9e1cf53794b","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/otel_trace.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py"]} -->
# omp-plugin/scripts (11/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone read-only checks, state kernels, and reporting scripts for merge conflicts, milestone and phase readiness, plugin qualification, adapter contracts, tracing, and phase-boundary snapshots.

## Interface

Each script exposes a `main()` CLI, prints sorted deterministic JSON to stdout where applicable, and provides `--self-test` using temporary fixtures.

- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain()`, `scan_markers()`, `live_porcelain()`, and `build_result()`; called via `--root`, `--porcelain-file`, or the live git leg.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases()` and `check_milestone()`; called via required `--root`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture()` and `check_pr()`; called with a positional fixture, `--fixture-file`, `--fixture-json`, stdin `-`, and optional `--root`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids()` and `audit_phase()`; called via `--phase-dir`.
- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree()`; called via required `--root`.
- `omp-plugin/scripts/otel_trace.py`: `build_trace()`, `slo_report()`, and `trace_id_for()`; called via `--repo` with `trace` or `slo` subcommands.
- `omp-plugin/scripts/phase_graph.py`: `PhaseGraph` with `fold()`, `node()`, `send()`, `activate()`, `hold()`, `repropose()`, `land()`, and `begin_attempt()`, plus `Node`, `read_jsonl()`, `append_jsonl()`, `GraphError`, and `Refused`; CLI only exposes `show` and `--self-test`.
- `omp-plugin/scripts/phase_loop.py`: `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`; CLI exposes `points`, `dispatch`, `dispatch-phase`, and `classify`.
- `omp-plugin/scripts/phase_snapshot.py`: `snapshot()`, `restore()`, `verify()`, and `SnapshotError`; CLI exposes `snapshot`, `restore`, and `verify` subcommands.

## Contracts

Exit behaviour is enforced per script: most checks use `0` for pass, `1` for findings or non-qualification, and `2` for usage or malformed input with stdout empty on `2`; `omp-plugin/scripts/phase_loop.py` additionally maps `3` skill, `4` workbook, `5` verification, and `6` chain failures, with `5` ranked most severe by `_worse()`. `omp-plugin/scripts/merge_conflict_scan.py` treats exactly seven leading `<​` characters at column 0 as markers, skips `.git`, symlinks, unreadable files, and files containing NUL, and records an unavailable live git leg as exit `2`. `omp-plugin/scripts/milestone_close_check.py` requires `ROADMAP.md` to name at least one phase and `STATE.md` to be a regular file for readiness. `omp-plugin/scripts/new_plugin_pr_check.py` requires the manifest file, matching `name` and `source`, allowlisted file types, no blocked folders or manifest keys, and inline MCP servers without `command` and with fixed `https:​//` URLs. `omp-plugin/scripts/nyquist_gap_audit.py` classifies each requirement id as only `covered`, `unproven`, or `gap`, and returns exit `1` when no checks exist. `omp-plugin/scripts/orchestrate_plan_check.py` accepts either a valid `contract.json` or source advertisement of stdin, stdout, and literal exit codes. `omp-plugin/scripts/otel_trace.py` derives trace and span ids deterministically with sha256, and `slo_report()` rejects `success_target` outside `(0, 1)`. `omp-plugin/scripts/phase_graph.py` folds only sequential transitions matching recorded `from`, computed target, and current state; `LAND` requires a non-empty evidence ref, `RESUME` returns to `hold_origin`, and illegal events raise `Refused` without appending. `omp-plugin/scripts/phase_snapshot.py` rejects absolute or `..` manifest paths, symlinks in source and store entries, containing source/store/target pairs, duplicate snapshot names, more than 10,000 files, and more than 512 MiB.

## Connections

All shown scripts use the Python standard library, except that `omp-plugin/scripts/merge_conflict_scan.py` invokes `git status --porcelain -z` for its live leg. `omp-plugin/scripts/milestone_close_check.py` reads `.planning/ROADMAP.md`, `STATE.md`, and `phases/` under `--root`, accepting the `.planning` directory itself as root. `omp-plugin/scripts/new_plugin_pr_check.py` optionally inspects `third_party/` under `--root`. `omp-plugin/scripts/orchestrate_plan_check.py` locates adapters as the root, `adapters/`, `scripts/adapters/`, or `skills/orchestrate/scripts/adapters/`. `omp-plugin/scripts/otel_trace.py` inserts its own directory into `sys.path` and imports `runner`, reading run records through `runner.assert_state_path()` and `.gsd/*/runs/*.json`. `omp-plugin/scripts/phase_graph.py` imports `fsio` and stores graphs under `.gsd/_graph/`. `omp-plugin/scripts/phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` by file path and optionally records retries through `phase_graph.PhaseGraph`. `omp-plugin/scripts/phase_snapshot.py` depends only on files under the given source, store, and target directories.

## Review notes

Check changes to porcelain XY handling and rename parsing, marker regex boundaries, and `.git`/symlink/binary skipping in `omp-plugin/scripts/merge_conflict_scan.py`. Verify phase-number regexes, duplicate phase directories, direct-child summary matching, and blocker ordering in `omp-plugin/scripts/milestone_close_check.py`. Keep blocked names, plugin file patterns, and MCP path handling synchronized in `omp-plugin/scripts/new_plugin_pr_check.py`. Preserve uppercase suffix matching and word-boundary id search in `omp-plugin/scripts/nyquist_gap_audit.py`. Review adapter-directory precedence, excluded directories, exit-code extraction, and finding sort order in `omp-plugin/scripts/orchestrate_plan_check.py`. Check timestamp parsing, parent linkage, span-id uniqueness, skipped-file reporting, and burn-rate arithmetic in `omp-plugin/scripts/otel_trace.py`. Test interrupted final lines, lock-held appends, sequence validation, hold origin, and attempt counting in `omp-plugin/scripts/phase_graph.py`. Verify invocation-point order, severity ranking, degraded handling, and transient-only retries in `omp-plugin/scripts/phase_loop.py`. Re-test containment, symlink refusal, digest verification before mutation, and byte-equal restore in `omp-plugin/scripts/phase_snapshot.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/otel_trace.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
