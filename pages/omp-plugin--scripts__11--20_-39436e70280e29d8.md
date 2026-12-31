<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/20)","sourcesHash":"6f22d984819fcc06f2207b15baf195a12c15e2cee2ff43612f007ac2cfe7fff0","sourceSha":"e72af1b35d42c46f1bef724ca95ce71f3fdab841","sources":["omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (11/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python CLI tools in `omp-plugin/scripts` for phase-loop dispatch, phase-boundary snapshots, imported-plan conflict checks, planning-tree health and statistics, and plugin manifest validation.

## Interface

- `omp-plugin/scripts/phase_loop.py`: `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`; CLI subcommands `points`, `dispatch`, `dispatch-phase`, `classify`, plus `--self-test`. Constants include `PHASE_POINTS`, `POINT_STEP`, `BACKOFF_SECONDS`, and exit codes `EXIT_OK` through `EXIT_CHAIN`.
- `omp-plugin/scripts/phase_snapshot.py`: `snapshot()`, `verify()`, and `restore()`; CLI subcommands with the same names, plus `--self-test`. Raises `SnapshotError`.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, and `check_plan()`; CLI options `--plan`, `--root`, `--self-test`.
- `omp-plugin/scripts/planning_health.py`: `parse_roadmap_phases()`, `parse_state_refs()`, `build_consolidation_map()`, `write_consolidation_map()`, `check_planning_dir()`, and `check_repo()`; CLI accepts a positional path, `--root`, `--repo`, `--planning`, `--write-consolidation-map`, and `--self-test`.
- `omp-plugin/scripts/planning_stats.py`: `parse_roadmap()`, `parse_roadmap_phases()`, `count_requirements()`, `parse_commits()`, and `compute_stats()`; CLI options `--root`, `--commits-file`, `--self-test`.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate()`, `discover()`, `infer_kind()`, `check_manifests()`, `find_schema_dir()`, `load_schemas()`, and `expand_paths()`; CLI takes manifest paths or directories, `--root`, schema overrides, and `--self-test`.

Within the shown source, callers are the `main()` functions and built-in self-tests; no other in-repository callers are shown.

## Contracts

- `phase_loop.py` rejects unknown invocation points and non-positive or non-integer phases with `PhaseLoopError`. `dispatch_point()` returns exit `1` for manifest findings, exit `0` with `no_manifest` or `not_attached`, and otherwise propagates the worst code using `_SEVERITY_RANK`, where verification failure (`5`) ranks above chain error (`6`). `dispatch_phase()` stops at the first non-zero point. `run_with_retry()` retries only when routing returns `retry` and attempts remain below `max_attempts`; graph-backed attempts are counted through `PhaseGraph` history and a spent budget returns `EXIT_FINDINGS` without calling the function.
- `phase_snapshot.py` validates snapshot names as a single segment, rejects manifest relative paths that are absolute or contain `..`, refuses symlinks in source trees, enforces `MAX_FILES = 10_000` and `MAX_BYTES = 512 * 1024 * 1024`, and refuses duplicate snapshot names. `restore()` pre-verifies stored files against the manifest, deletes target files absent from the manifest, recreates missing files, and runs `verify()` before returning.
- `plan_import_check.py` normalises ids to upper case and compares normalised statement text. A plan entry conflicts when its id matches a locked decision with different text or repeats within the plan with different text; conflicted ids are excluded from `accepted`. Output is sorted JSON with exactly `accepted` and `conflicts`.
- `planning_health.py` emits only codes in `CODES`, sorts issues by `(code, path, detail)`, skips roadmap/phase-directory cross-checks when the roadmap is unparseable or `phases/` is unusable, and only suppresses `roadmap_phase_without_dir` for consolidation-map entries whose owning directory exists.
- `planning_stats.py` emits findings only from `CODES`; a missing `REQUIREMENTS.md` contributes zero counts rather than a finding. Git data is `null` unless `--commits-file` is supplied.
- `plugin_schema_check.py` deduplicates manifest paths, prunes `third_party` and `.git` during discovery, and returns exit `1` for missing or invalid manifests. Its validator implements `$ref` only for `#/$defs/`, plus `const`, `oneOf`, `type`, `required`, `properties`, `additionalProperties`, `items`, `minLength`, `pattern`, `minProperties`, and `uniqueItems`; `validate()` contains no `format` check.

Exit-code conventions differ per file: `phase_loop.py` uses `0`–`6`, while the other tools use `0` for success or clean output, `1` for findings/invalid/refused/not-byte-equal, and `2` for usage or input errors where applicable.

## Connections

- `phase_loop.py` dynamically loads sibling `core_contract.py` and `skill_chains.py` from its own directory via `importlib.util`; `PhaseGraph` is imported only under `TYPE_CHECKING`.
- `phase_snapshot.py` depends only on the standard library and on filesystem trees passed as `source`, `store`, and `target`.
- `plan_import_check.py` reads a plan file and `STATE.md`/`CONTEXT.md` sources under the supplied root, including `.planning/phases/*/`.
- `planning_health.py` reads `ROADMAP.md`, `STATE.md`, numbered directories under `phases/`, and optionally `run-ledger/consolidation-map.json`.
- `planning_stats.py` reads the `.planning/` tree and an optional JSON commits fixture; it does not invoke git in the shown code.
- `plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` found through `find_schema_dir()` or explicit overrides, then validates discovered or supplied `plugin.json`/`marketplace.json` files.

## Review notes

- For `phase_loop.py`, check changes to `_SEVERITY_RANK`, exit-code mapping in `dispatch_point()`, `partial` handling, and retry bounds against `core_contract.route_for_failure()`.
- For `phase_snapshot.py`, check `_check_name()`, `_check_rel()`, symlink handling, and `restore()` pre-verification before any change to copy or delete order.
- For `plan_import_check.py`, check decision-source order in `_decision_sources()`, synthesised `D-<​n>` ids, and the rule that a conflicted id is removed from `accepted`.
- For `planning_health.py`, check containment-root resolution in `_repo_target()` and `_resolve_target()`, bare or doubled-slash `.planning` references, and fail-closed consolidation-map handling.
- For `planning_stats.py`, check `PLAN`/`SUMMARY` partner matching, checked-phase counting, and commits-file shape handling in `parse_commits()`.
- For `plugin_schema_check.py`, check any schema keyword added to `validate()` against every manifest kind, `$ref` resolution, and duplicate-path handling in `check_manifests()`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
