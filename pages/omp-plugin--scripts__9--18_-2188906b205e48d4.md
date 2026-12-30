<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/18)","sourcesHash":"ca29270be70b577f7f34ca12f85ec9da56583795231e92ef91837da772a97d68","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (9/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts are standalone command-line checks and file-based memory utilities for marketplace, planning, and worker state under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/marketplace_inventory.py`: `validate_instance(instance, schema, root_schema, path)`, `inventory_marketplace(root)`, and `main()` via `--root`/`--self-test`; prints sorted JSON with `counts`, `marketplace.plugins`, and per-path `results`.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources(repo)`, `dedupe(sources)`, `build_brief(repo)`, `run_check(repo)`, `build_capsule(repo)`, and `main()` via `--repo`, `--out`, `--capsule`, `--check`, `--self-test`.
- `omp-plugin/scripts/memory_fabric.py`: `publish()`, `query()`, `brief()`, `sync_events()`, `export_capsule()`, `pending()`, `ack()`, `ingest()`, `read_entries()`, `log_path()`, `clean_text()`, `FabricError`, and subcommand `main()` for `publish|query|brief|sync-events|export|pending|ack|ingest`.
- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain(text)`, `scan_markers(root)`, `live_porcelain(root)`, `build_result(root, unmerged, live_leg)`, and `main()` via `--root`, `--porcelain-file`, `--self-test`.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases(text)`, `check_milestone(root)`, and `main()` via `--root`/`--self-test`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture(raw)`, `check_pr(fixture, root=None)`, and `main()` via positional/`--fixture-file`/`--fixture-json`, `--root`, `--self-test`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids(text)`, `audit_phase(phase_dir)`, and `main()` via `--phase-dir`/`--self-test`.
- No caller outside these files is shown; internal callers are each file's `main()`, `_dispatch()` where present, and `_self_test()`/`self_test()` fixtures invoking the public functions and the script through `subprocess`.

## Contracts

- Exit codes differ by script: `omp-plugin/scripts/marketplace_inventory.py`, `omp-plugin/scripts/merge_conflict_scan.py`, `omp-plugin/scripts/milestone_close_check.py`, `omp-plugin/scripts/new_plugin_pr_check.py`, and `omp-plugin/scripts/nyquist_gap_audit.py` use 0 for pass, 1 for findings, 2 for usage or malformed input; `omp-plugin/scripts/memory_fabric.py` returns 0 or 2; `omp-plugin/scripts/memory_bridge.py` returns 1 for missing required sources, failed `--check`, or capsule `findings`.
- `omp-plugin/scripts/marketplace_inventory.py` validates against on-disk schemas when present, otherwise embedded fallback schemas; its validator handles only the coded subset of keywords and ignores other schema keys, remote sources skip filesystem checks, and duplicate names, duplicate normalized local sources, missing manifests, name mismatches, escaping sources, and orphans become result errors.
- `omp-plugin/scripts/memory_bridge.py` merges in fixed order, drops later sources with an already-seen SHA-256 digest, and `build_brief()` raises `FileNotFoundError` when required sources are absent; capsule mode keeps first scalar values, de-duplicates lists in source order, and records unresolved cited refs as `capsule/dangling-ref`.
- `omp-plugin/scripts/memory_fabric.py` enforces coded limits and patterns for scope, names, relative paths, kinds, origins, statuses, worker range, text, `data`, refs, entries, and bytes; `publish()` assigns `seq` under `flock`, truncates an unterminated tail, refuses hard-linked or oversized logs, and returns `duplicate` when the content digest already exists; `ack()` rejects backwards or past-end cursors; `ingest()` accepts only `learning`/`evidence` with `external_id`.
- `omp-plugin/scripts/merge_conflict_scan.py` treats only lines matching exactly seven leading `<​` as markers, skips `.git`, symlinks, and NUL-containing files, and raises `ValueError` for malformed porcelain lines.
- `omp-plugin/scripts/milestone_close_check.py` raises `ValueError` for unreadable or phase-less `ROADMAP.md`; a phase is `complete` only when a direct child file is `SUMMARY.md` or ends in `-SUMMARY.md`, case-insensitively.
- `omp-plugin/scripts/new_plugin_pr_check.py` rejects fixtures missing `files`, `manifest`, `name`, or `source` with `ValueError`; qualification accumulates reasons for name/source shape, blocked folders/keys, allowed file patterns, outside paths, and inline MCP `command` or non-`https:​//` URLs.
- `omp-plugin/scripts/nyquist_gap_audit.py` classifies ids as `covered` only when mentioned in `VALIDATION`/`VERIFICATION` files, `unproven` when only in `SUMMARY`/`UAT`, otherwise `gap`; empty checks return exit 1 from `main()`.

## Connections

- All shown files use Python standard library imports; `omp-plugin/scripts/memory_fabric.py` additionally inserts its own directory into `sys.path`, imports sibling `fsio`, lazily loads sibling `dispatch_events` as `fabric_dispatch_events`, and uses `fcntl.flock`, `os.O_NOFOLLOW`, and `fsio.atomic_write`/`fsio.locked`.
- Filesystem contracts are `.cursor-plugin/marketplace.json`, `.cursor-plugin/plugin.json`, `schemas/*.schema.json` in `omp-plugin/scripts/marketplace_inventory.py`; `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, `.planning/mempalace*` in `omp-plugin/scripts/memory_bridge.py`; `.gsd/_fabric/<​scope>.jsonl` and `.gsd/memory/fabric-<​scope>.md` in `omp-plugin/scripts/memory_fabric.py`; `.planning/ROADMAP.md`, `.planning/STATE.md`, `phases/` in `omp-plugin/scripts/milestone_close_check.py`.
- `omp-plugin/scripts/merge_conflict_scan.py` runs `git -C <​root> status --porcelain -z` when no fixture is supplied; several scripts run themselves with `sys.executable` inside self-tests.

## Review notes

- Check any change to sorting, JSON shape, counts, or exit-code mapping against each script's `_self_test()`/`self_test()` expectations, especially exact-count and exact-path assertions.
- Check path handling at boundaries: `_inside()` and `_norm_source()` in `omp-plugin/scripts/marketplace_inventory.py`, `_rel()`/`_rels()` and symlink/hard-link checks in `omp-plugin/scripts/memory_fabric.py`, `_is_outside()` in `omp-plugin/scripts/new_plugin_pr_check.py`, and `_resolve_ref()` containment in `omp-plugin/scripts/memory_bridge.py`.
- Check schema or pattern edits for silent widening: the subset validator in `omp-plugin/scripts/marketplace_inventory.py` ignores unimplemented keywords, `REQ_ID_RE` in `omp-plugin/scripts/nyquist_gap_audit.py` is case-sensitive, and suffix tuples there must stay uppercase because `_kind()` uppercases filenames.
- Check concurrency and truncation changes in `omp-plugin/scripts/memory_fabric.py` together: `seq`, digest de-duplication, torn-tail handling, `MAX_BYTES`, and ack monotonicity interact.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
