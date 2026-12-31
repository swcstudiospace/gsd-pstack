<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/21)","sourcesHash":"6f22d984819fcc06f2207b15baf195a12c15e2cee2ff43612f007ac2cfe7fff0","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (12/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python utilities for phase-loop dispatch, phase snapshots, plan-import checking, and read-only `.planning/` and plugin-manifest inspection.

### Interface (exported names and what calls them)

- `omp-plugin/scripts/phase_loop.py`: `dispatch_point`, `dispatch_phase`, `step_report`, `classify_worker_failure`, `route_worker_failure`, and `run_with_retry`; its CLI provides `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`. `PhaseLoopError` reports invalid points, phases, failure classes, and module-loading failures.
- `omp-plugin/scripts/phase_snapshot.py`: `snapshot`, `verify`, and `restore`, exposed through same-named CLI subcommands and `--self-test`; `SnapshotError` reports refused operations.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, and `check_plan`; `main` invokes them for `--plan`/`--root`.
- `omp-plugin/scripts/planning_health.py`: `parse_roadmap_phases`, `parse_state_refs`, `check_planning_dir`, `check_repo`, `build_consolidation_map`, and `write_consolidation_map`; `main` selects repo, explicit-planning, or consolidation-map mode.
- `omp-plugin/scripts/planning_stats.py`: `parse_roadmap`, `count_requirements`, `parse_commits`, and `compute_stats`; `main` supplies the root and optional parsed commits payload.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate`, `discover`, `infer_kind`, `check_manifests`, `find_schema_dir`, `load_schemas`, and `expand_paths`; `main` discovers or receives manifest paths and validates them.

### Contracts (invariants and failure behaviour the code enforces)

- In `omp-plugin/scripts/phase_loop.py`, points are exactly `pre-discuss`, `post-plan`, `post-execute`, and `phase-audit`; phases must be positive integers. Missing manifests return `no_manifest` with exit 0, unattached points return `not_attached` with exit 0, validation findings return exit 1, and multi-entry results keep the worst code under `_SEVERITY_RANK`, where exit 5 outranks exit 6. `dispatch_phase` stops after the first nonzero point. `run_with_retry` retries only when routing returns `retry` and the attempt budget remains; with a graph, it records attempts and holds, and returns exit 1 without calling the function when the recorded budget is spent.
- In `omp-plugin/scripts/phase_snapshot.py`, snapshot names and manifest relative paths are restricted, source symlinks are refused, and trees are capped at 10,000 files and 512 MiB. Existing snapshots are not overwritten. Snapshots are hash-verified after copying; restore pre-verifies stored files against the manifest before modifying the target, rejects target/store containment, removes files absent from the manifest, recreates missing files, and verifies the result.
- In `omp-plugin/scripts/plan_import_check.py`, IDs are uppercased and statement comparison removes ID tokens, backticks, asterisks, case, repeated whitespace, and surrounding punctuation. Earlier decision sources win duplicate IDs. Matching IDs with different normalized text, including duplicate plan entries, become conflicts and are excluded from `accepted`; output ordering is sorted as implemented.
- In `omp-plugin/scripts/planning_health.py`, issue codes are limited to `CODES`; consolidation suppression applies only when the map entry resolves to an existing owning directory. Missing or malformed consolidation maps suppress nothing. STATE references are resolved under the applicable containment root, and escaped or nonexistent references become `missing_state_ref`.
- In `omp-plugin/scripts/planning_stats.py`, findings are limited to missing ROADMAP/STATE and roadmap/directory mismatches; git is `null` without a commits file. Plans are `.md` files under numbered phase directories whose stem tokens include `PLAN`; completion requires the corresponding `SUMMARY` file.
- In `omp-plugin/scripts/plugin_schema_check.py`, `validate` implements only the coded schema subset, resolves only `#/$defs/` references, requires exactly one matching `oneOf` branch, and does not implement a general `format` check. Discovery prunes `third_party` and `.git`, and duplicate manifest paths are collapsed.

### Connections (what it depends on)

- `omp-plugin/scripts/phase_loop.py` dynamically loads sibling `core_contract.py` and `skill_chains.py` by file path; callers may inject `runner`, and `run_with_retry` accepts a duck-typed graph object with `node`, `begin_attempt`, and `hold`.
- `omp-plugin/scripts/phase_snapshot.py` depends only on the filesystem and Python standard library.
- `omp-plugin/scripts/plan_import_check.py` reads plan files plus `STATE.md` and `CONTEXT.md` from the root, `.planning/`, and sorted phase directories.
- `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, `phases/`, and optionally `run-ledger/consolidation-map.json`; its generator depends on the coded consolidation table and owner anchors.
- `omp-plugin/scripts/planning_stats.py` reads `.planning/` files and an optional commits JSON payload; it does not invoke git.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json`, discovered under candidate schema directories or supplied by CLI overrides.

### Review notes (what to check when it changes)

- Check changes to exit-code mappings, severity ranking, retry classification, and graph attempt accounting in `omp-plugin/scripts/phase_loop.py`, especially early termination and partial/degraded handling.
- Check path normalization, symlink handling, containment resolution, and restore pre-verification in `omp-plugin/scripts/phase_snapshot.py` and `omp-plugin/scripts/planning_health.py` before changing traversal or deletion logic.
- Check ID extraction boundaries and text normalization in `omp-plugin/scripts/plan_import_check.py`; changes can turn conflicts into accepted entries or the reverse.
- Check roadmap, phase-directory, artifact-number, and STATE-reference parsing together in `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py`, because both define phase recognition independently.
- Check schema-keyword coverage and object/list handling in `omp-plugin/scripts/plugin_schema_check.py`; unsupported schema constructs are not generally rejected unless a coded check catches them.
- Check every CLI exit-code branch and sorted JSON shape after changes; several callers distinguish findings from usage and validation failures solely by exit code.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
