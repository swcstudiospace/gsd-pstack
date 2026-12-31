<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/21)","sourcesHash":"bb078b40235fc8f5865d08034905c56c2cee297b72e5c5b83717825045cd0724","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/otel_trace.py","omp-plugin/scripts/phase_graph.py"]} -->
# omp-plugin/scripts (11/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone, mostly read-only checkers and shared state stores for pool workers, planning artifacts, plugin pull requests, adapters, traces, and phase execution.

## Interface

- `omp-plugin/scripts/memory_fabric.py`: CLI `publish`, `query`, `brief`, `sync-events`, `export`, `pending`, `ack`, and `ingest`; library functions `publish()`, `query()`, `brief()`, `sync_events()`, `export_capsule()`, `pending()`, `ack()`, `ingest()`, `read_entries()`, `clean_text()`, and `log_path()` called by `main()`/`_dispatch()`.
- `omp-plugin/scripts/merge_conflict_scan.py`: CLI over `parse_porcelain()`, `scan_markers()`, `live_porcelain()`, and `build_result()`; `--porcelain-file` selects fixture input, otherwise it invokes live git.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases()` and `check_milestone()` behind `--root`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture()` and `check_pr()` behind positional, `--fixture-file`, or `--fixture-json` input.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids()` and `audit_phase()` behind `--phase-dir`.
- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree()` behind `--root`.
- `omp-plugin/scripts/otel_trace.py`: `trace_id_for()`, `build_trace()`, and `slo_report()` behind `trace` and `slo` commands.
- `omp-plugin/scripts/phase_graph.py`: `read_jsonl()`, `append_jsonl()`, `Node`, and `PhaseGraph` with `fold()`, `node()`, `send()`, `activate()`, `hold()`, `reprobe()`/`repropose()`, `land()`, and `begin_attempt()`; CLI only exposes `show` and `--self-test`.

## Contracts

- `omp-plugin/scripts/memory_fabric.py` validates scope, kind, origin, status, names, repo-relative paths, worker range, text, and structured-data size; it assigns sequence numbers under `flock`, deduplicates by digest, truncates an unterminated tail before appending, rejects oversized logs/entries, and raises `FabricError` for validation or I/O failures. `ack()` is monotone and bounded by the last sequence; `ingest()` accepts only `learning`/`evidence` with `external_id` and stores them as substrate-origin.
- `omp-plugin/scripts/merge_conflict_scan.py` treats XY codes `DD`, `AU`, `UD`, `UA`, `DU`, `AA`, and `UU` as unmerged, also catches any `U`, handles NUL-delimited and quoted paths, and only matches conflict markers at column 0 with exactly seven `<​` characters; malformed porcelain raises `ValueError`.
- `omp-plugin/scripts/milestone_close_check.py` requires parseable ROADMAP phases, reports `complete`, `missing_summary`, or `missing_dir` per phase, and orders blockers STATE first, then unreadable `phases/`, then ascending phase.
- `omp-plugin/scripts/new_plugin_pr_check.py` accumulates reasons rather than failing fast: invalid name/source, escaping paths, blocked folders/keys, disallowed file types, missing `plugin.json`, outside `logo`/`mcpServers` targets, missing referenced files, local-command MCP servers, and non-`https:​//` MCP URLs.
- `omp-plugin/scripts/nyquist_gap_audit.py` classifies IDs only from `PLAN`/`REQUIREMENTS` sources as `covered`, `unproven`, or `gap` based on word-boundary matches in validation versus execution artifacts.
- `omp-plugin/scripts/orchestrate_plan_check.py` accepts either a valid `contract.json` with non-empty stdin/stdout and unique integer exit codes 0..255, or source advertisement via regexes; undisclosed fields are `null` or `[]` with findings.
- `omp-plugin/scripts/otel_trace.py` derives deterministic trace/span IDs, requires every named run record to exist, raises on missing runs, and refuses `success_target` outside `(0, 1)` in both CLI parsing and `slo_report()`.
- `omp-plugin/scripts/phase_graph.py` folds state solely from appended transitions, checks sequence, `from`, and computed `to` on read, refuses illegal transitions with `Refused`, requires non-empty evidence for `LAND`, and returns `RESUME` to the recorded hold origin.
- Most checkers use exit `0` for pass, `1` for findings/alert/not-ready, and `2` for usage or malformed input; `omp-plugin/scripts/memory_fabric.py` uses `0`/`2`, and `omp-plugin/scripts/otel_trace.py` uses `1` when an SLO alert fires.

## Connections

- All shown scripts use Python standard library only at runtime except sibling imports: `omp-plugin/scripts/memory_fabric.py` imports `fsio` and lazily loads `dispatch_events`; `omp-plugin/scripts/phase_graph.py` imports `fsio.locked`; `omp-plugin/scripts/otel_trace.py` imports `runner` and, only in self-test, `lifecycle_fsm`.
- Filesystem roots are explicit: `.gsd/_fabric/<​scope>.jsonl` and `.ack.json`, `.gsd/memory/fabric-<​scope>.md`, `.planning/ROADMAP.md`/`STATE.md`/`phases/`, `third_party/<​name>`, phase artifact directories, adapter trees under several candidate paths, `.gsd/*/runs/*.json`, and `<​root>/.gsd/_graph/<​graph>.jsonl` with a sidecar lock.
- `omp-plugin/scripts/merge_conflict_scan.py` is the only shown file that shells out during normal operation, running `git -C <​root> status --porcelain -z` with a 30-second timeout; several others shell out only in `--self-test`.

## Review notes

- Check changes to regexes, allowlists, size/count limits, and suffix tables against fixtures, because small pattern changes silently reclassify phases, requirements, files, or adapters.
- For `omp-plugin/scripts/memory_fabric.py` and `omp-plugin/scripts/phase_graph.py`, review locking, truncation of unterminated tails, symlink/hard-link checks, digest fields, and sequence assignment together; concurrency and crash-repair behaviour is coupled.
- For `omp-plugin/scripts/memory_fabric.py`, verify substrate-origin handling in scoring, quoting, export marking, and outbox filtering whenever ranking or ingestion changes.
- For `omp-plugin/scripts/otel_trace.py`, verify skipped run files remain visible in SLO output and that wall-time spans use at least two parseable transition stamps.
- For every checker, confirm sorted deterministic JSON, empty stdout on exit `2`, and that `--self-test` still covers clean, dirty, malformed, and missing-input cases.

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
