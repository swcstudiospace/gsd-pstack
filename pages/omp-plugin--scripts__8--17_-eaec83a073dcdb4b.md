<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/17)","sourcesHash":"ca29270be70b577f7f34ca12f85ec9da56583795231e92ef91837da772a97d68","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (8/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a set of standalone Python scripts for validating plugin and planning artifacts, merging memory, and tracking shared worker state.

## Interface

`omp-plugin/scripts/marketplace_inventory.py` exports `validate_instance`, `inventory_marketplace`, and `main`; its CLI uses `--root` and `--self-test`. `omp-plugin/scripts/memory_bridge.py` exports `collect_sources`, `dedupe`, `build_brief`, `build_capsule`, and `run_check`; its CLI uses `--repo`, `--out`, `--capsule`, `--check`, and `--self-test`. `omp-plugin/scripts/memory_fabric.py` exports `clean_text`, `log_path`, `read_entries`, `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, and `self_test`; its CLI dispatches `publish`, `query`, `brief`, `sync-events`, `export`, `pending`, `ack`, and `ingest`. `omp-plugin/scripts/merge_conflict_scan.py` exports `parse_porcelain`, `scan_markers`, `live_porcelain`, and `build_result`. `omp-plugin/scripts/milestone_close_check.py` exports `parse_roadmap_phases` and `check_milestone`. `omp-plugin/scripts/new_plugin_pr_check.py` exports `validate_fixture` and `check_pr`. `omp-plugin/scripts/nyquist_gap_audit.py` exports `extract_requirement_ids` and `audit_phase`. All are also runnable as `__main__` programs.

## Contracts

`omp-plugin/scripts/marketplace_inventory.py` returns `counts`, `marketplace.plugins`, and per-path `results`; exit is `1` when any result is invalid, `2` for missing or non-directory roots. `omp-plugin/scripts/memory_bridge.py` merges sources in the order `STATE`, `ROADMAP`, sorted `.gsd/memory/*.md`, then sorted `.planning/mempalace*`, drops later duplicate SHA-256 content, and raises `FileNotFoundError` from `build_brief` when required sources are absent. `build_capsule` returns `capsule` and `learnings`, adding `findings` only when non-empty; unresolved cited refs produce `capsule/dangling-ref` findings and exit `1`. `omp-plugin/scripts/memory_fabric.py` raises `FabricError` for validation or I/O failures, mapped to exit `2`; `publish` holds an exclusive `flock`, truncates an unterminated tail, rejects duplicate digests as no-ops, and refuses entries past entry, byte, text, data, ref, or workbook limits. `ack` refuses to move backwards or past the last sequence. `omp-plugin/scripts/merge_conflict_scan.py` exits `1` for any unmerged path or marker and `2` for malformed porcelain, unreadable fixtures, or `LiveLegUnavailable`. `omp-plugin/scripts/milestone_close_check.py` raises `ValueError` when `ROADMAP.md` is unreadable or names no phases, mapped to exit `2`; readiness requires no blockers. `omp-plugin/scripts/new_plugin_pr_check.py` returns `qualifies` only with no `reasons`; malformed fixtures and usage errors exit `2`. `omp-plugin/scripts/nyquist_gap_audit.py` classifies each requirement as `covered`, `unproven`, or `gap`, exits `1` when checks are absent or any gap exists, and exits `2` for a missing phase directory.

## Connections

Most scripts use only the Python standard library and local filesystem paths. `omp-plugin/scripts/marketplace_inventory.py` reads `.cursor-plugin/marketplace.json`, per-plugin `.cursor-plugin/plugin.json`, and `schemas/marketplace.schema.json` plus `schemas/plugin.schema.json` when present, otherwise embedded fallback schemas. `omp-plugin/scripts/memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, and `.planning/mempalace*`. `omp-plugin/scripts/memory_fabric.py` imports sibling `fsio`, lazily loads sibling `dispatch_events` for text cleaning and event-log reads, writes `.gsd/_fabric/<​scope>.jsonl` and `.gsd/_fabric/<​scope>.ack.json`, and `export_capsule` writes `.gsd/memory/fabric-<​scope>.md`. `omp-plugin/scripts/merge_conflict_scan.py` either reads a porcelain fixture or runs `git -C <​root> status --porcelain -z`. `omp-plugin/scripts/milestone_close_check.py` reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `.planning/phases/`. `omp-plugin/scripts/new_plugin_pr_check.py` reads a JSON fixture and optionally checks `third_party/` under `--root`. `omp-plugin/scripts/nyquist_gap_audit.py` reads files directly inside one phase directory.

## Review notes

Check pattern and alias changes in `memory_bridge.py`, `milestone_close_check.py`, and `nyquist_gap_audit.py`, especially case handling, heading or label normalization, and the uppercase suffix tuples versus `_kind`. Check blocked keys, blocked folders, allowed file regexes, and MCP checks before changing `new_plugin_pr_check.py`. Check schema-subset handling in `validate_instance`, source normalization, remote-prefix handling, and duplicate or orphan accounting before changing `marketplace_inventory.py`. For `memory_fabric.py`, check `flock` scope, hard-link and symlink rejection, digest fields, sequence assignment, ack monotonicity, and substrate-origin handling in `brief`, `pending`, and `ingest`. For all scripts, check exit-code mapping, sorted deterministic JSON output, and `_self_test` fixture coverage for each changed branch.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
