<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/20)","sourcesHash":"ca29270be70b577f7f34ca12f85ec9da56583795231e92ef91837da772a97d68","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (10/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

Standalone Python tools that inventory, validate, and exchange project state across marketplace, planning, and memory files without a shared library.

## Interface

- `omp-plugin/scripts/marketplace_inventory.py`: `validate_instance(instance, schema, root_schema)`, `inventory_marketplace(root)`; CLI `--root`, `--self-test`; prints sorted JSON.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources(repo)`, `dedupe(sources)`, `build_brief(repo)`, `run_check(repo)`, `build_capsule(repo)`; CLI `--repo`, `--out`, `--check`, `--capsule`, `--self-test`.
- `omp-plugin/scripts/memory_fabric.py`: `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, `read_entries`, `clean_text`; CLI subcommands of the same names, plus `--self-test`. Its `main` dispatches through `_dispatch`.
- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain(text)`, `scan_markers(root)`, `live_porcelain(root)`, `build_result(root, unmerged, live_leg)`; CLI `--root`, `--porcelain-file`, `--self-test`.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases(text)`, `check_milestone(root)`; CLI `--root`, `--self-test`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture(raw)`, `check_pr(fixture, root=None)`; CLI positional/`--fixture-file`/`--fixture-json`, `--root`, `--self-test`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids(text)`, `audit_phase(phase_dir)`; CLI `--phase-dir`, `--self-test`.
- Each file's `if __name__ == "__main__"` block calls `main()`/`sys.exit(main())`; `_self_test` functions invoke the CLI via `subprocess` against `tempfile` fixtures.

## Contracts

- Exit codes are enforced per script: generally `0` success, `1` findings or incomplete state, `2` usage, malformed input, or unavailable input, with usage errors as JSON on stderr and empty stdout where implemented.
- `omp-plugin/scripts/marketplace_inventory.py` validates against on-disk schemas or embedded fallbacks, ignoring schema keywords outside its implemented subset; remote sources skip filesystem checks, sources escaping the root, duplicate names/sources, missing manifests, name mismatches, and orphan directories produce error rows.
- `omp-plugin/scripts/memory_bridge.py` merges in the order `REQUIRED_SOURCES` then sorted optional glob matches, drops later sources with a duplicate SHA-256 digest, and `build_brief` raises `FileNotFoundError` if a required source is absent; `build_capsule` keeps first scalar values, de-duplicates lists, and emits `capsule/dangling-ref` findings for cited refs that do not resolve to a file under the repo.
- `omp-plugin/scripts/memory_fabric.py` `publish` holds an exclusive `flock`, truncates an unterminated tail, refuses a hard-linked log (`st_nlink != 1`), enforces `MAX_ENTRIES` and `MAX_BYTES`, and returns a duplicate result when the content digest already exists; `ack` refuses moving backwards or past the last `seq`.
- `omp-plugin/scripts/merge_conflict_scan.py` treats only lines matching exactly seven leading `<​` as markers, skips `.git`, symlinked entries, and files containing NUL, and raises `LiveLegUnavailable` when the live `git` call fails or times out.
- `omp-plugin/scripts/milestone_close_check.py` marks a phase `complete` only when a direct child file is `SUMMARY.md` or ends in `-SUMMARY.md` (case-insensitive); `check_milestone` raises `ValueError` for unreadable `ROADMAP.md` or a roadmap naming no phases.
- `omp-plugin/scripts/new_plugin_pr_check.py` accumulates reasons for invalid name/source, blocked folders or manifest keys, files outside its allowlist patterns, paths escaping the plugin folder, and inline MCP servers with a `command` or non-`https:​//` URL; `validate_fixture` raises `ValueError` on missing or wrongly typed fields.
- `omp-plugin/scripts/nyquist_gap_audit.py` classifies each id as `covered` (mentioned in a validation/verification file), `unproven` (only summary/UAT), or `gap` (no evidence file), matching ids by word boundary.

## Connections

- All scripts use only the standard library except `omp-plugin/scripts/memory_fabric.py`, which inserts its own directory into `sys.path`, imports sibling `fsio`, and lazily loads sibling `dispatch_events` via `importlib` in `_load_sibling`.
- `omp-plugin/scripts/marketplace_inventory.py` reads `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` under the root when present.
- `omp-plugin/scripts/memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, and `.planning/mempalace*`; `omp-plugin/scripts/memory_fabric.py` writes `.gsd/_fabric/<​scope>.jsonl` and `export_capsule` writes `.gsd/memory/fabric-<​scope>.md`.
- `omp-plugin/scripts/merge_conflict_scan.py` runs `git -C <​root> status --porcelain -z` when no fixture file is supplied.

## Review notes

- Check any change to name, scope, path, and id patterns (`NAME_PATTERN`, `SCOPE_RE`, `NAME_RE`, `REQ_ID_RE`) and to `_rel`/`_norm_source`/`_inside` against traversal, absolute-path, and `..` cases.
- Check changes to the schema subset in `validate_instance`, the fallback schemas, and the uppercase suffix tuples in `omp-plugin/scripts/nyquist_gap_audit.py` `_kind`, where a lower-case suffix never matches.
- Check ordering and determinism: sorted results, sorted refs, fixed merge order, and digest-based de-duplication in `memory_bridge.py` and `memory_fabric.py`.
- Check the fabric outbox boundary: `pending` returns only `origin == "core"` entries past the ack cursor, `ingest` accepts only `learning`/`evidence`, and `brief` caps non-core entries via `UNTRUSTED_MAX` and scores them through `_score`.
- Check that new exit-code paths keep errors on stderr as JSON and leave stdout empty where the existing code does so.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
