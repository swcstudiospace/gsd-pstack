<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/21)","sourcesHash":"d25e61675ca8d0401f00602017b5236770617ee9378473691b5dcb66b5809ffd","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py"]} -->
# omp-plugin/scripts (10/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These standalone Python scripts under `omp-plugin/scripts/` select lifecycle steps, run bounded evidence loops, describe tools, inventory marketplaces, and merge and share project memory.

## Interface

- `omp-plugin/scripts/lifecycle_next.py`: `observe(root)`, `select(observation, args, registry_names)`, `integrity_findings(obs)`, `apply_decision(root, decision)`, `load_registry_names(path)`, `exit_code(decision)`, and `main()` with `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`, `--self-test`.
- `omp-plugin/scripts/loop_wrapper.py`: `run_loop(body, criteria, ctx, max_iterations, stall_limit, on_iteration)`, `format_hitl_evidence(result)`, `LoopError`, `JudgementCriteriaError`, `DEFAULT_STALL_LIMIT`, and `main()` requiring `--self-test`.
- `omp-plugin/scripts/manifest.py`: `validate_manifest(data)`, `tool_manifest(record)`, `workbook_manifest(name, description, path)`, `registry_manifests(registry)`, `manifests_to_json(manifests)`, `manifests_from_json(text)`, and `main()` with `--tool`, `--all`, `--validate`, `--registry`, `--self-test`.
- `omp-plugin/scripts/marketplace_inventory.py`: `validate_instance(instance, schema, root_schema, path)`, `inventory_marketplace(root)`, and `main()` with `--root`, `--self-test`.
- `omp-plugin/scripts/memory_bridge.py`: `Source`, `collect_sources(repo)`, `dedupe(sources)`, `build_brief(repo)`, `run_check(repo)`, `build_capsule(repo)`, and `main()` with `--repo`, `--out`, `--capsule`, `--check`, `--self-test`.
- `omp-plugin/scripts/memory_fabric.py`: `FabricError`, `clean_text(text)`, `log_path(repo, scope)`, `read_entries(repo, scope)`, `publish()`, `query()`, `brief()`, `sync_events()`, `export_capsule()`, `pending()`, `ack()`, `ingest()`, and subcommands of the same names.

## Contracts

- `lifecycle_next.py` validates subcommand and phase first, then reports `integrity_findings` in `INTEGRITY_ORDER`, then blockers, then an explicit subcommand, then its lifecycle table; names in `DIAGNOSTIC` bypass the integrity and blocked branches as `run`. `apply_decision` refuses symlinked `.gsd`, `_dispatch`, or log paths, holds a lock, deduplicates on the last record's `input_hash` plus `subcommand`, and otherwise appends one record with increasing `seq`. Exit codes are `0` for `run`/`noop`, `1` for `diagnose`/`await_hitl`, and `2` for usage, registry, root, and apply errors.
- `loop_wrapper.py` rejects non-list or empty criteria, duplicate ids, non-callable `evaluate`, and any `kind == "judgement"` before calling `body`; `max_iterations` and `stall_limit` must be non-bool integers at least `1`. Each iteration records index, met ids, progress count, and evidence strings; body, evaluation, or `on_iteration` exceptions return `status: error` with prior iterations kept, all-met returns `complete` with `verdicts_ready: True`, and reaching `stall_limit` returns `escalated_hitl` in preference to `bound_exhausted`.
- `manifest.py` checks data against `MANIFEST_SCHEMA`, including required fields, types excluding bool-as-integer, enums, `minLength`, and pattern matching with `$` rewritten to `\Z`. `manifests_from_json` accepts an object or array and raises `ValueError` listing every defect path; `tool_manifest` always emits inputs `repo` and `prompt` and `source` set to `REGISTRY_SOURCE`.
- `marketplace_inventory.py` validates against on-disk schemas when readable and the embedded fallback schemas otherwise, counts duplicates, missing manifests, orphans, and remote entries, skips filesystem checks for `REMOTE_PREFIXES`, and rejects sources whose resolved path is outside the root. Exit `1` means at least one result is invalid.
- `memory_bridge.py` collects `.planning/STATE.md` and `.planning/ROADMAP.md` first, then sorted matches for `.gsd/memory/*.md` and `.planning/mempalace*`; `build_brief` raises `FileNotFoundError` if a required source is absent and `dedupe` keeps the first source per SHA-256 digest. `build_capsule` records `capsule/dangling-ref` findings for cited refs that do not resolve to a file under the repo, omits them from `evidence_refs`, and marks transcript- or `*reflect*`-sourced learnings without a resolved citation as `unverified`; capsule exit is `1` when findings exist.
- `memory_fabric.py` validates scope, names, relative paths, kind, status, origin, and bounded `data` before appending under `flock`; `publish` truncates an unterminated final line, deduplicates by a digest excluding `seq`, `ts`, and `worker`, and refuses beyond `MAX_ENTRIES` or `MAX_BYTES`. `ingest` accepts only `learning` and `evidence` with `external_id`, `pending` returns only `origin: core` entries past the ack cursor, and `ack` rejects values behind the cursor or past the last `seq`. In `brief`, non-core entries score only `1` for `learning` else `0` and at most `UNTRUSTED_MAX` are included.

## Connections

- `lifecycle_next.py` inserts its own directory into `sys.path`, imports `fsio`, and loads sibling `progress_report.py` as `PR` for `parse_roadmap`, `parse_state_blocker_bullets`, `_planning_dir`, `_read_text`, and `PHASE_DIR_RE`; it reads `.planning/` and `.gsd/_dispatch/` and defaults the registry to `../registry/tools.json`.
- `manifest.py` loads sibling `tool_registry.py` at runtime and reuses its `NAME_RE`, `load_registry`, `tools_by_name`, and `default_registry_path`.
- `memory_fabric.py` imports `fsio` for locking and atomic writes and lazily loads sibling `dispatch_events.py` for `_clean_text`, `_scrub`, and `read_log`; `export_capsule` writes under `.gsd/memory/` in the format `memory_bridge.py` later reads.
- The other modules use only the standard library; `marketplace_inventory.py` and `memory_bridge.py` additionally invoke themselves via `subprocess` inside their self-tests.

## Review notes

- Check precedence and exit codes in `select` and `exit_code`, the `DIAGNOSTIC` bypass, and that state names still match `STATES` and `INTEGRITY_ORDER`.
- Check changes to filename, role-token, blocker, and marker handling in `observe`, and to symlink, hard-link, tail-truncation, and dedupe handling in `apply_decision` and `publish`.
- Check criterion validation order, stall counting against best progress, and preservation of iterations on errors in `run_loop`.
- Check schema or validator changes against both the on-disk and fallback schemas in `marketplace_inventory.py` and against `MANIFEST_SCHEMA` round-trips in `manifest.py`.
- Check merge order, sorting, digest deduplication, ref resolution, and `unverified` marking in `memory_bridge.py`, and scoring, outbox cursor monotonicity, and ingest kind restrictions in `memory_fabric.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
