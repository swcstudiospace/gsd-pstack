<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/16)","sourcesHash":"475a248c16393be38430e8180a37964dfe2b2803ae6bf619aa2ee30bde8bc6f1","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (7/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

Standalone Python utilities in `omp-plugin/scripts` validate plugin, planning, and merge state, and merge or exchange deterministic memory artifacts without a shared library.

## Interface

- `omp-plugin/scripts/marketplace_inventory.py`: `inventory_marketplace(root)` and `validate_instance(instance, schema, root_schema)` are called by `main()` (`--root`, `--self-test`) and its self-test. `main()` prints sorted JSON.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources(repo)`, `build_brief(repo)`, `run_check(repo)`, and `build_capsule(repo)` are called by `main()` (`--repo`, `--out`, `--check`, `--capsule`, `--self-test`).
- `omp-plugin/scripts/memory_fabric.py`: `publish()`, `query()`, `brief()`, `sync_events()`, `export_capsule()`, `pending()`, `ack()`, `ingest()`, and `read_entries()` are dispatched by `_dispatch()` from subcommands of the same names; `log_path()` locates a scope log.
- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain(text)`, `scan_markers(root)`, `live_porcelain(root)`, and `build_result()` are called by `main()` (`--root`, `--porcelain-file`, `--self-test`).
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases(text)` and `check_milestone(root)` are called by `main()` (`--root`, `--self-test`).
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture(raw)` and `check_pr(fixture, root=None)` are called by `main()` (positional fixture, `--fixture-file`, `--fixture-json`, `--root`, `--self-test`).
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids(text)` and `audit_phase(phase_dir)` are called by `main()` (`--phase-dir`, `--self-test`).

## Contracts

- Most checkers return `0` for no findings, `1` for findings, and `2` for usage or malformed input; errors are JSON on stderr. `memory_fabric.py` maps `FabricError`, `OSError`, and `ValueError` to `2` and success to `0`. `memory_bridge.py` returns `1` for missing required sources or capsule findings.
- `marketplace_inventory.py` flags missing or malformed manifests, schema errors, missing source directories or manifests, sources escaping the root, name mismatches, duplicate names or normalized sources, and orphan directories. Remote sources matching `REMOTE_PREFIXES` skip filesystem checks.
- `memory_bridge.py` merges in fixed order, drops later sources with an identical SHA-256 digest, and `build_brief()` raises `FileNotFoundError` when `.planning/STATE.md` or `.planning/ROADMAP.md` is absent. Capsule fields come only from matched headings, labels, bullets, and checkboxes; unresolved cited refs become `capsule/dangling-ref` findings and are excluded from `evidence_refs`.
- `memory_fabric.py` validates scope, names, relative paths, kinds, statuses, worker range, and size limits in `_build_entry()`; `_digest()` excludes `seq`, `ts`, and `worker`. `publish()` holds an exclusive `flock`, returns the existing entry on digest match, and assigns `max(seq)+1`. `ack()` rejects moving backwards or beyond the last sequence. `ingest()` accepts only `learning` and `evidence` with `external_id`. `_score()` gives non-core entries no tool, workbook, or unit relevance, and `brief()` caps them at `UNTRUSTED_MAX`.
- `merge_conflict_scan.py` raises `ValueError` for malformed porcelain lines and `LiveLegUnavailable` for missing, failing, or timed-out git; markers require exactly seven `<​` at column 0, and `.git`, symlinks, and NUL-containing files are skipped.
- `milestone_close_check.py` raises `ValueError` when `ROADMAP.md` is unreadable or names no phases; any directory for a phase number containing `SUMMARY.md` or `*-SUMMARY.md` directly completes that phase.
- `new_plugin_pr_check.py` rejects names not matching `NAME_RE`, sources other than `third_party/<​name>`, disallowed files or blocked folders, missing `.cursor-plugin/plugin.json`, blocked manifest keys, outside paths, and inline MCP servers with `command` or a non-`https:​//` URL.
- `nyquist_gap_audit.py` classifies each id extracted from `*PLAN.MD` or `*REQUIREMENTS.MD` sources as `covered` only when mentioned in a `VALIDATION.MD` or `VERIFICATION.MD` file, else `unproven` or `gap`.

## Connections

All seven files import only the standard library. `marketplace_inventory.py` reads `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` when present, otherwise embedded fallback dicts. `memory_bridge.py` reads `.planning/` and `.gsd/memory/`; `memory_fabric.py` writes `.gsd/_fabric/<​scope>.jsonl` and `.gsd/memory/fabric-<​scope>.md`, and lazily loads sibling `dispatch_events.py` for scrubbing and event-log reads. `merge_conflict_scan.py` invokes `git status --porcelain` via `subprocess` unless given a fixture. Self-tests use `tempfile` and invoke the script itself via `subprocess`.

## Review notes

- Check fallback schemas against file schemas, and any change to `NAME_PATTERN`, `SEMVER_PATTERN`, or the JSON-Schema subset in `validate_instance()`, against both paths.
- Check merge-order, digest deduplication, and dangling-ref handling in `memory_bridge.py` together; capsule output depends on the files `memory_fabric.py` exports.
- Check `memory_fabric.py` limits, symlink and `O_NOFOLLOW` handling, digest inputs, and ack monotonicity before changing storage or ranking.
- Check filename classification case handling: `nyquist_gap_audit.py` uppercases names before suffix matching, while `milestone_close_check.py` matches summary names case-insensitively but phase directories by leading digits.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
