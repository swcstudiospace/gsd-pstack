<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/17)","sourcesHash":"d25e61675ca8d0401f00602017b5236770617ee9378473691b5dcb66b5809ffd","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py"]} -->
# omp-plugin/scripts (7/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python scripts for lifecycle selection, bounded evidence loops, manifest and marketplace validation, and deterministic memory merging and sharing.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/lifecycle_next.py`: `observe(root)`, `select(observation, args, registry_names)`, `integrity_findings(obs)`, `apply_decision(root, decision)`, `load_registry_names(path)`, and `exit_code(decision)`; its CLI accepts `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`, and `--self-test`, and `main()` calls `observe()` then `select()`, calling `apply_decision()` only when `--apply` is set and the exit code is not 2.
- `omp-plugin/scripts/loop_wrapper.py`: `LoopError`, `JudgementCriteriaError`, `run_loop(body, criteria, ctx, max_iterations, stall_limit, on_iteration)`, and `format_hitl_evidence(result)` are in `__all__`; its CLI only runs `self_test()` via `--self-test`.
- `omp-plugin/scripts/manifest.py`: `validate_manifest(data)`, `tool_manifest(record)`, `workbook_manifest(name, description, path)`, `registry_manifests(registry)`, `manifests_to_json(manifests)`, and `manifests_from_json(text)`; its CLI supports `--tool`, `--all`, `--validate`, and `--self-test`.
- `omp-plugin/scripts/marketplace_inventory.py`: `validate_instance(instance, schema, root_schema, path)` and `inventory_marketplace(root)`; its CLI requires `--root` unless `--self-test` is given.
- `omp-plugin/scripts/memory_bridge.py`: `Source`, `collect_sources(repo)`, `dedupe(sources)`, `build_brief(repo)`, `run_check(repo)`, and `build_capsule(repo)`; its CLI accepts `--repo`, `--out`, `--capsule`, `--check`, and `--self-test`.
- `omp-plugin/scripts/memory_fabric.py`: `FabricError`, `clean_text(text)`, `log_path(repo, scope)`, `read_entries(repo, scope)`, `publish(...)`, `query(...)`, `brief(...)`, `sync_events(...)`, `export_capsule(...)`, `pending(...)`, `ack(...)`, and `ingest(...)`; its CLI dispatches the `publish`, `query`, `brief`, `sync-events`, `export`, `pending`, `ack`, and `ingest` subcommands.

## Contracts (invariants and failure behaviour the code enforces)

- In `omp-plugin/scripts/lifecycle_next.py`, `select()` validates the subcommand against `SUBCOMMAND_RE` and the registry and the phase against the roadmap before computing integrity findings, blockers, explicit overrides, and the lifecycle table, in that order; integrity findings are emitted in `INTEGRITY_ORDER`, `apply_decision()` deduplicates on `(input_hash, subcommand)` of the last parseable record, refuses symlinked dispatch paths, and `exit_code()` maps `run`/`noop` to 0, `diagnose`/`await_hitl` to 1, and anything else to 2.
- In `omp-plugin/scripts/loop_wrapper.py`, `run_loop()` requires a callable body, integer bounds of at least 1, and a non-empty list of uniquely identified `evidence` criteria with callable evaluators; a `judgement` criterion raises `JudgementCriteriaError` before any iteration, exceptions from the body, evaluators, or `on_iteration` return `status: error` with prior iterations retained, and stall escalation is checked before bound exhaustion on the final iteration.
- In `omp-plugin/scripts/manifest.py`, `validate_manifest()` returns path-named violations against `MANIFEST_SCHEMA`, and `manifests_from_json()` raises `ValueError` aggregating every defect rather than returning partially valid manifests.
- In `omp-plugin/scripts/marketplace_inventory.py`, `inventory_marketplace()` reports missing or malformed marketplace and plugin manifests, schema errors, duplicate names and sources, name mismatches, sources outside the root, and orphan plugin directories; remote sources skip filesystem checks and are counted separately.
- In `omp-plugin/scripts/memory_bridge.py`, `collect_sources()` reads required sources before sorted optional matches, `dedupe()` keeps the first source for each content hash, `build_brief()` raises `FileNotFoundError` when a required source is absent, and `build_capsule()` records unresolved cited references as `capsule/dangling-ref` findings, which make the capsule CLI exit 1.
- In `omp-plugin/scripts/memory_fabric.py`, `publish()` validates scope, kind, status, origin, paths, worker, and payload sizes, deduplicates by content digest, assigns sequence numbers under an exclusive file lock, refuses oversize or hard-linked logs, and truncates an unterminated tail before appending; `ack()` refuses backward or past-end cursor movement, `ingest()` accepts only `learning` and `evidence` kinds, and `brief()` caps non-core entries in the rendered selection.

## Connections (what it depends on)

- `omp-plugin/scripts/lifecycle_next.py` imports `fsio` and loads `progress_report.py` from its own directory, reads `.planning/ROADMAP.md`, `.planning/STATE.md`, phase directories, and `.gsd/_dispatch/` markers, and reads registry names from `tools.json`.
- `omp-plugin/scripts/loop_wrapper.py` uses only the standard library and caller-supplied `body`, criterion evaluators, `ctx`, and `on_iteration`.
- `omp-plugin/scripts/manifest.py` loads the sibling `tool_registry` module and derives tool manifests from registry records.
- `omp-plugin/scripts/marketplace_inventory.py` reads `.cursor-plugin/marketplace.json`, per-plugin manifests, and schemas under `schemas/` when present, using embedded fallback schemas otherwise.
- `omp-plugin/scripts/memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, and `.planning/mempalace*` files.
- `omp-plugin/scripts/memory_fabric.py` imports `fsio`, lazily loads the sibling `dispatch_events` module for text cleaning and event-log reads, stores logs under `.gsd/_fabric/`, and writes capsule exports under `.gsd/memory/`.

## Review notes (what to check when it changes)

- Check changes to sorting, hashing, and deduplication keys in `omp-plugin/scripts/lifecycle_next.py`, `omp-plugin/scripts/memory_bridge.py`, and `omp-plugin/scripts/memory_fabric.py`, since outputs and append decisions depend on them.
- Check precedence changes in `omp-plugin/scripts/lifecycle_next.py` against argument validation, integrity, blocked, explicit, diagnostic, and auto-step paths, including registry membership checks.
- Check bound, stall, and precedence changes in `omp-plugin/scripts/loop_wrapper.py` against the complete, error, stall-escalated, bound-exhausted, and judgement-rejection paths exercised by its self-test.
- Check schema or validator changes in `omp-plugin/scripts/manifest.py` and `omp-plugin/scripts/marketplace_inventory.py` for path-named errors, aggregate reporting, fallback behaviour, and duplicate, orphan, remote, and escaping-source accounting.
- Check path, symlink, lock, cursor, size-cap, and origin handling changes in `omp-plugin/scripts/memory_fabric.py`, and extraction or reference-resolution changes in `omp-plugin/scripts/memory_bridge.py`, against dangling references, transcript-derived learnings, and repeated merges.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
