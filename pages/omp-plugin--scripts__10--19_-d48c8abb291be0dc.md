<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/19)","sourcesHash":"bb078b40235fc8f5865d08034905c56c2cee297b72e5c5b83717825045cd0724","sourceSha":"a4d8c049d2c74c72896efb87c40aa615754b2cb0","sources":["omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/otel_trace.py","omp-plugin/scripts/phase_graph.py"]} -->
# omp-plugin/scripts (10/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python scripts in `omp-plugin/scripts` for shared worker memory, persisted phase state, and deterministic read-only readiness, conflict, contract, and trace checks.

## Interface

- `omp-plugin/scripts/memory_fabric.py`: library functions `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, `read_entries`, `log_path`, and `clean_text`; CLI subcommands of the same names plus `--self-test`, called by Swarm workers, Core, and Substrate sync code.
- `omp-plugin/scripts/phase_graph.py`: `PhaseGraph` with `fold`, `node`, `send`, `activate`, `hold`, `repropose`, `land`, and `begin_attempt`; shared append-only helpers `read_jsonl` and `append_jsonl`; CLI `show` and `--self-test`.
- `omp-plugin/scripts/merge_conflict_scan.py`: `parse_porcelain`, `scan_markers`, `live_porcelain`, and `build_result` behind `--root`, `--porcelain-file`, and `--self-test`.
- `omp-plugin/scripts/milestone_close_check.py`: `parse_roadmap_phases` and `check_milestone` behind `--root` and `--self-test`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `validate_fixture` and `check_pr` behind a positional fixture, `--fixture-file`, `--fixture-json`, `--root`, and `--self-test`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `extract_requirement_ids` and `audit_phase` behind `--phase-dir` and `--self-test`.
- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree` behind `--root` and `--self-test`.
- `omp-plugin/scripts/otel_trace.py`: `trace_id_for`, `build_trace`, and `slo_report` behind `trace`, `slo`, `--repo`, and `--self-test`.

## Contracts

- `memory_fabric.py` validates scope, kind, origin, status, names, repo-relative paths, worker range, and payload sizes; `publish` holds an exclusive `flock`, truncates an unterminated tail, rejects hard-linked or oversized logs, deduplicates by `digest` over content fields, and assigns `seq` as max existing plus one. `ack` only advances to an existing `seq`; `ingest` accepts only `learning`/`evidence` with `external_id` and forces `origin: substrate`, which `pending` excludes. `brief` scores core entries by workbook, tool, unit, kind, and failure overlap, gives non-core entries at most a flat learning score, caps them at `UNTRUSTED_MAX`, and quotes their text.
- `phase_graph.py` allows only the transitions in `TRANSITIONS`; `LAND` requires a non-empty evidence ref, `RESUME` returns to the recorded hold origin, and `fold` raises `GraphError` when `seq`, `from`, or computed `to` does not follow the folded node. `send` with `expect_seq` raises `Refused` if the node moved.
- The check scripts emit sorted JSON and use exit `0` for pass, `1` for findings, and `2` for usage or malformed input, except `otel_trace.py`, where `slo` returns `1` when its report alerts. `merge_conflict_scan.py` raises `LiveLegUnavailable` for missing, failing, or timed-out git instead of returning partial live data. `nyquist_gap_audit.py` classifies ids as `covered`, `unproven`, or `gap` from validation versus execution artifact mentions. `otel_trace.py` requires `success_target` strictly between 0 and 1 and reports skipped run files in its SLO output.

## Connections

- `memory_fabric.py` imports sibling `fsio`, lazily loads sibling `dispatch_events` for text cleaning, scrubbing, and event-log reads, and uses `fcntl` file locking.
- `phase_graph.py` imports sibling `fsio` for `fsio.locked`.
- `otel_trace.py` inserts its script directory into `sys.path`, imports sibling `runner` for state paths, record validation, terminal states, and errors, and imports `lifecycle_fsm` only inside its self-test.
- `merge_conflict_scan.py` runs `git status --porcelain -z` via `subprocess` for its live leg; the other check scripts read only files under their given root, phase directory, or fixture and use the standard library.

## Review notes

- Check any change to regexes, suffix tables, `KINDS`, `INGEST_KINDS`, `TRANSITIONS`, or exit-code mapping against the self-tests in the same file, since several use exact JSON and exact blocker or reason strings.
- For `memory_fabric.py` and `phase_graph.py`, re-check torn-tail handling, lock scope, deduplication fields, cursor monotonicity, and symlink or hard-link handling when touching write paths.
- For ranked or exported output, re-check ordering inputs: `brief` sorts by score then descending `seq`, while the read-only checks sort paths, ids, adapters, and findings before printing.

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
