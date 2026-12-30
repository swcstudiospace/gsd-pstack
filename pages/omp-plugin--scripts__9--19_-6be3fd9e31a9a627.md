<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/19)","sourcesHash":"d25e61675ca8d0401f00602017b5236770617ee9378473691b5dcb66b5809ffd","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py"]} -->
# omp-plugin/scripts (9/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide deterministic command-line and library utilities for lifecycle selection, evidence looping, manifest projection, marketplace inventory, and scoped memory merging and storage.

## Interface

- `omp-plugin/scripts/lifecycle_next.py`: exports `observe`, `select`, `integrity_findings`, `apply_decision`, `load_registry_names`, `exit_code`, and `main`; `main` wires `observe` into `select` and optionally `apply_decision`, and `_self_test` exercises `observe`/`select` on temporary fixtures.
- `omp-plugin/scripts/loop_wrapper.py`: exports `LoopError`, `JudgementCriteriaError`, `run_loop`, and `format_hitl_evidence`; `main` only dispatches `self_test`.
- `omp-plugin/scripts/manifest.py`: exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, `manifests_from_json`, and `main`.
- `omp-plugin/scripts/marketplace_inventory.py`: exports `validate_instance` and `inventory_marketplace`; `main` and `_self_test` call `inventory_marketplace`.
- `omp-plugin/scripts/memory_bridge.py`: exports `collect_sources`, `dedupe`, `build_brief`, `run_check`, `build_capsule`, and `main`; `build_capsule` and `build_brief` both consume `collect_sources` and `dedupe`.
- `omp-plugin/scripts/memory_fabric.py`: exports `FabricError`, `clean_text`, `log_path`, `read_entries`, `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, and `self_test`; `_dispatch` maps CLI subcommands to these functions.

## Contracts

- `omp-plugin/scripts/lifecycle_next.py`: `select` validates subcommand and phase first, then returns integrity findings before blocker handling, explicit diagnostic handling, explicit override, and the lifecycle table; `apply_decision` deduplicates against the last parseable record on `input_hash` plus `subcommand`, increments `seq`, and raises `ApplyRefused` for symlinked dispatch paths or log. Decision exit mapping is run/noop to 0, diagnose/await_hitl to 1, other actions to 2.
- `omp-plugin/scripts/loop_wrapper.py`: `run_loop` rejects non-callable bodies/callbacks, bounds below 1, empty or duplicate criteria, non-evidence kinds, and malformed evaluator returns; `JudgementCriteriaError` is raised during validation. It returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`, with stall checked before the iteration bound is reported exhausted.
- `omp-plugin/scripts/manifest.py`: `validate_manifest` returns path-labelled errors rather than raising; `manifests_from_json` raises `ValueError` aggregating all defects and accepts a single object or an array.
- `omp-plugin/scripts/marketplace_inventory.py`: `inventory_marketplace` reports sorted unique errors per path, counts duplicates, missing manifests, orphans, remote sources, and invalid results; remote sources skip directory and manifest filesystem checks.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources` uses fixed required-then-glob order with sorted optional matches; `build_brief` raises `FileNotFoundError` when required sources are absent and drops later duplicate digests. `build_capsule` deduplicates loops, learnings, refs, and findings, emits `findings` only when non-empty, and `main` returns 1 when findings exist.
- `omp-plugin/scripts/memory_fabric.py`: `publish` validates scope, kind, status, identifiers, relative paths, worker range, and structured payload size; identical digests return the existing entry. Reads ignore an unterminated final line as invalid, `ack` rejects backward or past-end cursors, and `ingest` accepts only `learning` and `evidence` items with `external_id`.

## Connections

- `omp-plugin/scripts/lifecycle_next.py` loads sibling `progress_report.py` by file location and imports `fsio`; it reads `.planning/` content, milestone markers under `.gsd/_dispatch/`, and registry names from JSON.
- `omp-plugin/scripts/manifest.py` loads sibling `tool_registry.py` by file location and reuses its `NAME_RE`.
- `omp-plugin/scripts/memory_fabric.py` inserts its own directory into `sys.path`, imports `fsio`, lazily loads sibling `dispatch_events`, and stores logs, ack cursors, and exports under `.gsd/`.
- `omp-plugin/scripts/marketplace_inventory.py`, `omp-plugin/scripts/memory_bridge.py`, and `omp-plugin/scripts/loop_wrapper.py` show only standard-library imports in the given source; `marketplace_inventory.py` and `memory_bridge.py` invoke subprocesses only inside self-tests.

## Review notes

- Check precedence and purity boundaries in `select`, sorted ordering in `observe`, and refusal paths in `apply_decision` when changing `omp-plugin/scripts/lifecycle_next.py`.
- Check stall counting, terminal ordering, and callback invocation count when changing `run_loop` in `omp-plugin/scripts/loop_wrapper.py`.
- Check schema/validator parity, especially pattern handling and type checks, when changing `omp-plugin/scripts/manifest.py`.
- Check fallback-schema use, source normalisation, root-containment, and orphan top-level matching when changing `omp-plugin/scripts/marketplace_inventory.py`.
- Check extraction aliases, first-value retention, contributor tracking, and dangling-ref findings when changing `build_capsule` in `omp-plugin/scripts/memory_bridge.py`.
- Check locking, hard-link and symlink rejection, byte/entry caps, digest fields, untrusted-entry scoring limits, and ack monotonicity when changing `omp-plugin/scripts/memory_fabric.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
