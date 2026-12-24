<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/16)","sourcesHash":"d59efbf86f97633d61660bfe00e37dc4506c61b0c7cb300054e17791fc18d617","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py","omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py"]} -->
# omp-plugin/scripts (7/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module is a set of standalone Python CLI scripts in `omp-plugin/scripts/` that inventory, merge, audit, and check plugin, planning, and memory artifacts.

## Interface

- `omp-plugin/scripts/marketplace_inventory.py`: `main(--root, --self-test)`, `inventory_marketplace(root)`, and `validate_instance(instance, schema, root_schema)`; `main` prints the inventory JSON and `_self_test` exercises both the library functions and the CLI via `subprocess`.
- `omp-plugin/scripts/memory_bridge.py`: `main(--repo, --out, --capsule, --check, --self-test)`, `collect_sources(repo)`, `build_brief(repo)`, `build_capsule(repo)`, and `run_check(repo)`; only `main` and `_self_test` call them in the shown code.
- `omp-plugin/scripts/memory_fabric.py`: subcommands `publish`, `query`, `brief`, `sync-events`, `export`, `pending`, `ack`, and `ingest` dispatched by `_dispatch` to same-named functions, plus `read_entries(repo, scope)` and `self_test()` under `--self-test`.
- `omp-plugin/scripts/merge_conflict_scan.py`: `main(--root, --porcelain-file, --self-test)`, `parse_porcelain(text)`, `scan_markers(root)`, `live_porcelain(root)`, and `build_result(root, unmerged, live_leg)`.
- `omp-plugin/scripts/milestone_close_check.py`: `main(--root, --self-test)`, `check_milestone(root)`, and `parse_roadmap_phases(text)`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `main(fixture, --fixture-file, --fixture-json, --root, --self-test)`, `validate_fixture(raw)`, and `check_pr(fixture, root)`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `main(--phase-dir, --self-test)`, `audit_phase(phase_dir)`, and `extract_requirement_ids(text)`.

## Contracts

- Most scripts print sorted JSON to stdout, send errors as JSON to stderr, and exit `0` for pass, `1` for findings, and `2` for usage or malformed input; `omp-plugin/scripts/memory_fabric.py` instead returns `0` or `2`, converting `FabricError`, `OSError`, and `ValueError` to a stderr JSON error.
- `omp-plugin/scripts/marketplace_inventory.py` deduplicates result errors, counts duplicates, missing manifests, orphans, remote sources, and invalid results, and treats `counts.invalid` as the exit-`1` condition.
- `omp-plugin/scripts/memory_bridge.py` requires `.planning/STATE.md` and `.planning/ROADMAP.md` for `build_brief`, deduplicates sources by full SHA-256 with first occurrence winning, and in capsule mode returns exit `1` only when `findings` is non-empty.
- `omp-plugin/scripts/memory_fabric.py` validates scope, kind, origin, status, worker, paths, and payload sizes in `_build_entry`; `publish` holds an exclusive `flock`, assigns `seq` as max-plus-one, and returns a duplicate instead of appending when the content digest already exists.
- `omp-plugin/scripts/memory_fabric.py` restricts `ingest` to `learning` and `evidence` with an `external_id`, never returns substrate-origin entries from `pending`, and rejects `ack` values behind the cursor or past the last `seq`.
- `omp-plugin/scripts/merge_conflict_scan.py` raises `ValueError` for malformed porcelain lines and `LiveLegUnavailable` when the live `git` call fails, is missing, or times out; both map to exit `2` with empty stdout.
- `omp-plugin/scripts/milestone_close_check.py` raises `ValueError` when `ROADMAP.md` is unreadable or names no phases, and reports `complete`, `missing_summary`, or `missing_dir` per phase in ascending number order.
- `omp-plugin/scripts/new_plugin_pr_check.py` accumulates all qualification `reasons` rather than failing on the first, and `validate_fixture` raises `ValueError` for missing or wrongly typed fixture fields.
- `omp-plugin/scripts/nyquist_gap_audit.py` classifies each id as `covered`, `unproven`, or `gap`, and exits `1` when `gaps` is non-empty or `checks` is empty.

## Connections

- `omp-plugin/scripts/marketplace_inventory.py` reads `.cursor-plugin/marketplace.json` under the root, per-plugin `.cursor-plugin/plugin.json` files, and `schemas/marketplace.schema.json` / `schemas/plugin.schema.json` when present, otherwise embedded fallback schemas.
- `omp-plugin/scripts/memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, and `.planning/mempalace*` in that fixed order.
- `omp-plugin/scripts/memory_fabric.py` stores `.gsd/_fabric/<​scope>.jsonl` and `.gsd/_fabric/<​scope>.ack.json`, exports `.gsd/memory/fabric-<​scope>.md`, and dynamically loads the sibling `dispatch_events.py` via `_load_sibling` for `_scrub`, `_clean_text`, and `read_log`.
- `omp-plugin/scripts/merge_conflict_scan.py` either reads a `--porcelain-file` fixture or runs `git -C <​root> status --porcelain -z`, and walks the working tree skipping `.git`, symlinks, and files containing a NUL byte.
- `omp-plugin/scripts/milestone_close_check.py` reads `ROADMAP.md`, `STATE.md`, and numeric subdirectories of `phases/` inside the `.planning` directory.
- `omp-plugin/scripts/new_plugin_pr_check.py` consumes only the JSON fixture, plus an optional `--root` check for an existing `third_party/<​name>` directory.
- `omp-plugin/scripts/nyquist_gap_audit.py` reads only files directly inside the phase directory, classifying them by uppercased filename suffix.

## Review notes

- Check exit-code mapping and stdout/stderr separation in `main` whenever a new finding type or error path is added, since callers distinguish `0`, `1`, and `2`.
- In `omp-plugin/scripts/marketplace_inventory.py`, review `_norm_source`, `_inside`, duplicate counting for non-dict entries, and the orphan scan's top-level-only, dot-directory-skipping walk.
- In `omp-plugin/scripts/memory_bridge.py`, review `_resolve_ref` and `_make_learning` together: dangling-ref findings, `unverified` assignment, and `evidence_refs` construction interact.
- In `omp-plugin/scripts/memory_fabric.py`, review `_score` and the `UNTRUSTED_MAX` cap in `brief`, `_clean_data` size accounting, and any change to `_digest` fields, which changes duplicate detection for existing logs.
- In `omp-plugin/scripts/nyquist_gap_audit.py`, keep `_kind` suffixes fully uppercase to match the `upper()` comparison, and re-check the word-boundary pattern built per requirement id.
- In `omp-plugin/scripts/new_plugin_pr_check.py`, review `_server_maps` handling of string, list, and dict `mcpServers` shapes and the case-insensitive existing-directory comparison under `--root`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
