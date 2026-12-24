<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/16)","sourcesHash":"4d287a4701d4fb8c5d4e8fd6f1e0887b3d45c0869521203612b9361cefc4fcb5","sourceSha":"8932b56c47c36fa0f63fed041ec7418d544af812","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (7/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python scripts for read-only repository checks, deterministic memory merging, and a scoped append-only memory fabric.

## Interface

- `omp-plugin/scripts/marketplace_inventory.py`: `inventory_marketplace(root)`, `validate_instance(instance, schema, root_schema)`, `main()` with `--root`/`--self-test`; invoked as a script.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources(repo)`, `dedupe(sources)`, `build_brief(repo)`, `build_capsule(repo)`, `run_check(repo)`, `main()` with `--repo`/`--out`/`--capsule`/`--check`/`--self-test`.
- `omp-plugin/scripts/memory_fabric.py`: `publish()`, `query()`, `brief()`, `sync_events()`, `export_capsule()`, `pending()`, `ack()`, `ingest()`, `read_entries()`, `clean_text()`, subcommands via `main()`, plus `--self-test`.
- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain(text)`, `scan_markers(root)`, `live_porcelain(root)`, `build_result()`, `main()` with `--root`/`--porcelain-file`/`--self-test`.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases(text)`, `check_milestone(root)`, `main()` with `--root`/`--self-test`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture(raw)`, `check_pr(fixture, root)`, `main()` with positional/`--fixture-file`/`--fixture-json`, `--root`, `--self-test`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids(text)`, `audit_phase(phase_dir)`, `main()` with `--phase-dir`/`--self-test`.

## Contracts

All CLIs print sorted JSON to stdout on success/findings and JSON errors to stderr on usage failures. Exit codes per script: `marketplace_inventory.py` 0 valid, 1 findings, 2 usage; `memory_bridge.py` brief 0 or 1 when required sources missing, capsule 1 when findings non-empty, check 1 when required sources missing; `memory_fabric.py` 0 ok, 2 on `FabricError`/validation/IO; `merge_conflict_scan.py` 0 clean, 1 unmerged/markers, 2 usage/malformed porcelain/unavailable live git; `milestone_close_check.py` 0 ready, 1 blockers, 2 missing/invalid root or ROADMAP; `new_plugin_pr_check.py` 0 qualifies, 1 reasons, 2 malformed/usage; `nyquist_gap_audit.py` 0 all covered with checks, 1 gaps/unproven/no checks, 2 missing phase dir. `validate_instance` implements only the coded JSON-Schema subset and ignores unsupported keywords. `inventory_marketplace` counts remote sources separately and flags escapes, duplicates, missing manifests, name mismatches, and orphan top-level directories. `build_brief` raises `FileNotFoundError` if `.planning/STATE.md` or `.planning/ROADMAP.md` is missing, dedupes by SHA-256 first-wins, and emits sources in fixed order. `build_capsule` extracts only labelled lines, known headings, checkboxes, and citations; unresolvable cited refs become `capsule/dangling-ref` findings and are excluded from `evidence_refs`. In `memory_fabric.py`, `publish` validates scope/kind/status/paths, scrubs text/data, dedupes by digest, assigns `seq` under `flock`, truncates an unterminated tail, enforces `MAX_ENTRIES`/`MAX_BYTES`; `ack` only moves forward within the log; `ingest` accepts only `learning`/`evidence` with `external_id` and forces `origin=substrate`. `check_milestone` treats any same-number directory with a direct `SUMMARY.md`/`-SUMMARY.md` as complete. `check_pr` requires `source == third_party/<​name>`, an added `.cursor-plugin/plugin.json`, allowed file patterns only, no blocked folders/keys, and inline MCP servers without `command` and with `https:​//` URLs. `audit_phase` classifies ids as `covered`, `unproven`, or `gap` by filename kind.

## Connections

All scripts use the standard library; `memory_fabric.py` also imports sibling `fsio` and lazily loads sibling `dispatch_events` for scrubbing and event-log reading. `marketplace_inventory.py` reads `.cursor-plugin/marketplace.json`, per-plugin manifests, and optional `schemas/*.schema.json` with embedded fallbacks. `memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, `.planning/mempalace*`; `memory_fabric.py` writes `.gsd/_fabric/<​scope>.jsonl`, `<​scope>.ack.json`, and `.gsd/memory/fabric-<​scope>.md`. `merge_conflict_scan.py` shells to `git status --porcelain -z` unless given a fixture. `milestone_close_check.py` reads `.planning/ROADMAP.md`, `STATE.md`, and `phases/`. `new_plugin_pr_check.py` consumes a JSON fixture and optionally checks `third_party/` under `--root`. `nyquist_gap_audit.py` reads files directly inside one phase directory.

## Review notes

Verify deterministic ordering and byte-identical re-runs when changing traversal, sorting, or JSON emission. Check boundary handling: source normalization and root-escape checks in `marketplace_inventory.py` and `new_plugin_pr_check.py`, torn-line/flock/hard-link handling and ack monotonicity in `memory_fabric.py`, uppercase suffix matching in `nyquist_gap_audit.py`, and heading/label alias changes in `memory_bridge.py`. Preserve exit-code separation between findings (1) and usage/malformed input (2), and run each script's `--self-test` after changes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
