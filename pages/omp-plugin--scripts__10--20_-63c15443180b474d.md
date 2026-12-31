<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/20)","sourcesHash":"bb078b40235fc8f5865d08034905c56c2cee297b72e5c5b83717825045cd0724","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/otel_trace.py","omp-plugin/scripts/phase_graph.py"]} -->
# omp-plugin/scripts (10/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone, mostly read-only CLI checks plus a shared memory log, a persisted phase-state machine, and trace/SLO reporting for pool and orchestrate work.

## Interface

- `omp-plugin/scripts/memory_fabric.py` exports `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, `read_entries`, `clean_text`, and `log_path`; its `main`/`_dispatch` CLI exposes the same names as subcommands plus `--self-test`.
- `omp-plugin/scripts/merge_conflict_scan.py` exports `parse_porcelain`, `scan_markers`, `live_porcelain`, and `build_result`, called by `main` and `_self_test`.
- `omp-plugin/scripts/milestone_close_check.py` exports `parse_roadmap_phases` and `check_milestone`, called by `main` and `_self_test`.
- `omp-plugin/scripts/new_plugin_pr_check.py` exports `validate_fixture` and `check_pr`, called by `main` (positional fixture, `--fixture-file`, or `--fixture-json`) and `_self_test`.
- `omp-plugin/scripts/nyquist_gap_audit.py` exports `extract_requirement_ids` and `audit_phase`, called by `main --phase-dir` and `_self_test`.
- `omp-plugin/scripts/orchestrate_plan_check.py` exports `check_orchestrate_tree`, called by `main --root` and `_self_test`.
- `omp-plugin/scripts/otel_trace.py` exports `trace_id_for`, `build_trace`, and `slo_report`, called by the `trace` and `slo` subcommands in `main` and by `_self_test`.
- `omp-plugin/scripts/phase_graph.py` exports `read_jsonl`, `append_jsonl`, `Node`, and `PhaseGraph` (`fold`, `node`, `send`, `activate`, `hold`, `repropose`, `land`, `begin_attempt`); its CLI only exposes `show` and `--self-test`.

## Contracts

- `omp-plugin/scripts/memory_fabric.py` validates scope, kind, origin, status, names, repo-relative paths, worker range 1..64, and size/count caps (`MAX_TEXT`, `MAX_DATA`, `MAX_ENTRIES`, `MAX_BYTES`) via `FabricError`; `publish` holds an exclusive `flock`, rejects a hard-linked log (`st_nlink != 1`), truncates an unterminated tail, refuses appends past `MAX_BYTES`, deduplicates on a digest excluding `seq`/`ts`/`worker`, and assigns `seq` as max existing + 1. `ack` refuses moving backwards or past the last `seq`; `pending` returns only `origin == "core"` rows past the cursor; `ingest` requires `external_id` and only `learning`/`evidence` kinds. `brief` caps non-core entries at `UNTRUSTED_MAX` and gives them no tool/workbook/unit relevance except a base score for `learning`.
- `omp-plugin/scripts/merge_conflict_scan.py` raises `ValueError` on porcelain lines shorter than 4 chars or without a space at index 2, raises `LiveLegUnavailable` on missing/failing/timing-out git, skips `.git`, symlinks, and NUL-containing files, and matches only `MARKER_RE` at column 0; exit is 0/1/2 for clean/findings/error.
- `omp-plugin/scripts/milestone_close_check.py` classifies each roadmap phase as `complete`, `missing_summary`, or `missing_dir` (any same-number directory with a direct `SUMMARY.md`/`*-SUMMARY.md` completes it), orders blockers STATE first then per-phase ascending, and raises `ValueError` for unreadable or phase-less `ROADMAP.md`, mapped to exit 2.
- `omp-plugin/scripts/new_plugin_pr_check.py` returns `{"qualifies", "reasons"}` accumulating reasons rather than raising, once `validate_fixture` has checked shape; it blocks the listed folders/manifest keys, disallows file types outside `PLUGIN_FILES`, requires `.cursor-plugin/plugin.json`, checks name/source equality, outside-folder `logo`/`mcpServers` paths, unadded `mcpServers` file refs, local `command` servers, and non-`https:​//` URLs.
- `omp-plugin/scripts/nyquist_gap_audit.py` classifies ids from `PLAN`/`REQUIREMENTS` files as `covered` (in a `VALIDATION`/`VERIFICATION` file), `unproven` (only in `SUMMARY`/`UAT`), or `gap`, using word-boundary matching so `REQ-1` does not match `REQ-10`; exit 0 requires at least one check and no gaps.
- `omp-plugin/scripts/orchestrate_plan_check.py` prefers `contract.json` (non-empty stdin/stdout strings, non-empty unique-able `exit_codes` in 0..255) over source scanning, emits the six codes in `CODES`, sorts adapters and findings, and returns exit 1 whenever findings is non-empty, including `no_adapters` and `missing_adapters_dir`.
- `omp-plugin/scripts/otel_trace.py` derives trace/span ids by truncated `sha256`, raises `runner.RunnerError` for a missing run id, and `slo_report` raises `ValueError` unless `0.0 <​ success_target <​ 1.0`; alert reasons include burn rate above 1.0, wall-time violations, and any skipped unreadable run files.
- `omp-plugin/scripts/phase_graph.py` enforces `TRANSITIONS` plus `LAND` requiring a non-empty evidence ref and `RESUME` returning to `hold_origin`; `fold` raises `GraphError` when `seq`, `from`, or `to` does not follow the folded node, `send` raises `Refused` on illegal events or a stale `expect_seq`, and an unterminated tail line is ignored by `read_jsonl` and dropped by `append_jsonl`.

## Connections

- All files use the Python standard library; `omp-plugin/scripts/merge_conflict_scan.py` additionally runs `git -C <​root> status --porcelain -z` via `subprocess` with a 30-second timeout.
- `omp-plugin/scripts/memory_fabric.py` inserts its own directory into `sys.path`, imports sibling `fsio`, lazily loads sibling `dispatch_events` via `_load_sibling` for `_clean_text`, `_scrub`, and `read_log`, and writes under `.gsd/_fabric/` and `.gsd/memory/` using `fsio.atomic_write` and `fsio.locked`.
- `omp-plugin/scripts/phase_graph.py` imports sibling `fsio` for `fsio.locked` and stores graphs under `.gsd/_graph/`.
- `omp-plugin/scripts/otel_trace.py` inserts its parent directory into `sys.path`, imports sibling `runner` for `assert_state_path`, `_record_problem`, `TERMINAL`, and `RunnerError`, and its self-test imports `lifecycle_fsm`.
- The remaining checkers read only caller-supplied paths: `.planning/` trees, a phase directory, a fixture JSON, adapter directories, or the scanned working tree.

## Review notes

- Check boundary changes against the caps, regexes, and exit-code mapping in the file being changed, and run that file's `--self-test`, which exercises clean, dirty, malformed, and missing-input cases.
- For `omp-plugin/scripts/memory_fabric.py` and `omp-plugin/scripts/phase_graph.py`, verify concurrent-append, torn-tail, duplicate, and cursor/`expect_seq` behaviour together, since deduplication and sequencing depend on the lock and on what `_parse`/`fold` accept.
- For ranking or classification changes in `brief`, `check_pr`, `audit_phase`, and `check_orchestrate_tree`, verify ordering and the exact reason/finding/status strings, which callers and tests compare literally.
- For `omp-plugin/scripts/otel_trace.py`, verify deterministic ids after deduplicating run ids, and that skipped run files still surface in `slo_report` output rather than being dropped.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/otel_trace.py`
- `omp-plugin/scripts/phase_graph.py`
