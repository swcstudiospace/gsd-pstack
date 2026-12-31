<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/19)","sourcesHash":"18b986c07b96a9b2a8a4c0239615cbeccd2a49dc8afcd06b30bddd688af84956","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/fair_queue.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py"]} -->
# omp-plugin/scripts (7/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python CLI utilities for fair queueing, fan-out dispatch, atomic filesystem writes, import-graph building, handoff extraction, and harness drift reporting.

## Interface

- `omp-plugin/scripts/fair_queue.py` exports `BackpressureError`, `FairQueue`, `load_test`, `self_test`, and `main` via `__all__`; it also defines `fairness_report`. Its CLI handles `--self-test`, `--load-test`, and `--bound`.
- `omp-plugin/scripts/fanout_dispatch.py` defines `FanoutError`, `load_registry`, `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `self_test`, and `main`. Its CLI handles `plan`, `dispatch`, and `join` subcommands, plus `--repo`, `--registry`, and `--self-test`.
- `omp-plugin/scripts/fsio.py` exports `LockBusy`, `atomic_write`, `atomic_write_json`, and `locked`.
- `omp-plugin/scripts/graphify_lite.py` defines `module_id_for`, `build_graph`, `load_graph`, `query_graph`, `diff_graphs`, and `main`. Its CLI handles `build`, `query`/`status`, `diff`, and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py` defines `extract_sections`, `build_packet`, and `main`. Its CLI accepts a positional root or `--root`/`--repo`, `--phase`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py` defines `inventory`, `build_diff`, and `main`. Its CLI accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/fair_queue.py`: `FairQueue.__init__` and `register` raise `ValueError` for non-integer or below-1 capacity/weight and for an empty/non-string programme; re-registering with a different weight raises `ValueError`. `submit` raises `KeyError` for unregistered programmes and `BackpressureError` when that programme reaches capacity, incrementing `refused[programme]`. `drain` raises `ValueError` for non-integer or negative `max_tasks`, returns `[]` for `max_tasks=0`, and otherwise returns `(programme, task)` pairs. `fairness_report` raises `ValueError` when a served programme lacks a weight. `main` returns `0`, `1`, or `2` depending on load-test result or missing subcommand usage.
- `omp-plugin/scripts/fanout_dispatch.py`: `validate_assignment` raises `FanoutError` for a non-object assignment, empty goal, empty/non-list units, invalid or duplicate unit ids, empty tasks, malformed tools, and malformed `verify` values. `resolve_binding` returns parked units for parked/fallback selection, missing/non-`playbooks/`/unresolved workbook legs, and mismatched multi-workbook `verify` lists; unknown explicit tools raise `FanoutError`. `dispatch` returns `3` when the fanout directory already exists and raises after marking recorded runs failed and the manifest aborted. `join` raises `FanoutError` for invalid fanout ids, missing manifests, aborted manifests, and mismatched result fanout ids; it returns `1` when any unit is refused or has no result.
- `omp-plugin/scripts/fsio.py`: `atomic_write` creates parent directories, writes via an `O_EXCL` temporary file, then uses `os.replace`; it removes the temporary file on exception. `locked` raises `LockBusy` only for non-blocking acquisition failures.
- `omp-plugin/scripts/graphify_lite.py`: `build_graph` raises `NotADirectoryError` for a non-directory root. `query_graph` raises `KeyError` for an unknown node id. `main` returns `2` for usage errors and filesystem/JSON errors, and `diff` returns `1` when node or edge sets differ.
- `omp-plugin/scripts/handoff_packet.py`: `build_packet` returns `(packet, incomplete)`, where `incomplete` is true when structural blockers or missing sections exist. `main` returns `2` when root is not a directory or `--phase` is below 1 via parser error.
- `omp-plugin/scripts/harness_drift.py`: `build_diff` returns sorted `only_in_source`, `only_in_mirror`, and `changed` lists with counts; `main` returns `0` after printing the diff.

## Connections

- All six files import only Python standard-library modules in the shown source, except `omp-plugin/scripts/fanout_dispatch.py`, which also inserts its own directory into `sys.path` and imports `fsio`.
- `omp-plugin/scripts/fanout_dispatch.py` dynamically loads sibling modules named `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`; it calls `runner.select_tool`, `runner.dispatch`, `runner.find_run`, `runner.transition`, `runner.validate_verdict`, `runner.atomic_write_json`, `runner._lock_holders`, `tool_registry.tools_by_name`, `tool_registry.load_registry`, `superpowers.load`, `superpowers.skills_for`, `superpowers.render`, and `skill_chains.render_tool_refs`. It uses `subprocess.Popen` only inside `_verify_unit_predicate`.
- `omp-plugin/scripts/fanout_dispatch.py` calls `fsio.atomic_write` and `fsio.atomic_write_json` for assignment, kickoff, and manifest writes.
- `omp-plugin/scripts/graphify_lite.py` and `omp-plugin/scripts/handoff_packet.py` invoke themselves through `subprocess.run` inside their self-tests; `omp-plugin/scripts/harness_drift.py` does the same for its CLI self-test check.

## Review notes

- For `omp-plugin/scripts/fair_queue.py`, check changes to `_cursor`, `_deficit`, capacity checks under `_lock`, and the prefix/lag calculations in `load_test`, since service order and the `within_bound` result depend on them.
- For `omp-plugin/scripts/fanout_dispatch.py`, check that `join` still validates verdicts before transitions, compares the stored digest before executing predicates from the manifest unit, runs every predicate without short-circuiting in `_verify_unit_steps`, and leaves records untransitioned on refusal paths.
- For `omp-plugin/scripts/fsio.py`, check `O_EXCL` temporary naming, `lstat`-based mode selection, exact `fchmod`, `fsync` handling, and the `O_NOFOLLOW` opener in `locked`.
- For `omp-plugin/scripts/graphify_lite.py`, check relative-import anchor handling, longest-prefix resolution, the external/internal id collision branch in `build_graph`, and sorting/deduplication in `_canonical`.
- For `omp-plugin/scripts/handoff_packet.py`, check heading classification order in `_classify`, table-row skipping in `_items`, phase ordering in `_phase_dirs`, and blocker ordering in `build_packet`.
- For `omp-plugin/scripts/harness_drift.py`, check subtree resolution in `_subtree`, the `SKILL.md`-only rule for `skills/`, and SHA-256 comparison over raw bytes in `_sha256`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/fair_queue.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
