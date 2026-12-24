<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"d66ea2517004d5f22ed62f4ba68743680407e3ded8a89017fa8001d6be0f70a2","sourceSha":"8932b56c47c36fa0f63fed041ec7418d544af812","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone dispatch verification, read-only tracing and inventory, fan-out binding, Duet bridging, and shared filesystem primitives under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table()`, `check_fixtures()`, `dry_run_diff()`, `self_test()`, and `main()`; its CLI supports `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--json`.
- `omp-plugin/scripts/dispatch_trace.py` exports `TraceError`, `collect()`, `render_json()`, `render_html()`, `render_tui()`, `self_test()`, and `main()` with `json|html|tui` output and `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings()`, `extract_links()`, `is_broken_link()`, `inventory()`, and `main()` with repeatable `--root`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands; `omp-plugin/scripts/duet_steer.py` provides the `Steer` class, `repo_slug()`, and `open|read|close|status|sessions|send|message|receipts|mark-read`; `omp-plugin/scripts/duet_ultrathink.py` provides `plan` and `show`.
- `omp-plugin/scripts/fanout_dispatch.py` exports `KICKOFF_LINE1`, `FanoutError`, `validate_assignment()`, `unit_workbooks()`, `resolve_binding()`, `plan()`, `dispatch()`, `join()`, `self_test()`, and `main()` with `plan|dispatch|join` subcommands.
- `omp-plugin/scripts/fsio.py` exports `LockBusy`, `atomic_write()`, `atomic_write_json()`, and `locked()`; callers in this set import it for state writes, while other scripts load siblings dynamically by file path.

## Contracts

- `score_table()` in `omp-plugin/scripts/dispatch_score.py` skips `runner.FALLBACK_TOOL`, keeps only scores above zero, and orders by descending score then registry index; `dry_run_diff()` compares dry and real work orders after removing `run_id` and `record_path`, and separately reports whether the `.gsd/` snapshot changed.
- `collect()` in `omp-plugin/scripts/dispatch_trace.py` computes invariants only over `bound` units, confines manifest-derived reads under the resolved repo via `_confined()`, gates run-record paths behind `TOOL_RE` and `RUN_ID_RE`, and turns a non-object manifest into a problem entry; renderers pass values through `_cell()` control-character substitution and HTML escaping.
- `inventory()` in `omp-plugin/scripts/docs_ingest_inventory.py` deduplicates files by resolved path across roots, keeps unreadable or non-UTF-8 files with empty headings and links, and marks a link broken only for relative targets whose stripped, decoded path does not exist.
- `validate_assignment()` in `omp-plugin/scripts/fanout_dispatch.py` rejects non-object assignments, empty goals or tasks, duplicate or malformed unit ids, and malformed `verify`; `dispatch()` pre-validates all explicit tool names before recording runs, returns exit 3 when the fan-out directory already exists, and `join()` validates a verdict before re-executing manifest `verify` predicates and transitioning the run.
- `Steer._env()` in `omp-plugin/scripts/duet_steer.py` refuses a missing, empty, non-regular, or group/other-accessible token file and removes `SUBSTRATE_TOKEN` from the subprocess environment; `duet_steer.py` and `omp-plugin/scripts/duet_ultrathink.py` enforce name, session, directive, and body-length patterns before invoking external commands.
- `atomic_write()` in `omp-plugin/scripts/fsio.py` writes to an `O_EXCL` temporary file, applies the requested mode with `fchmod`, fsyncs, then replaces the target; `locked()` opens its sidecar with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking acquisition.

## Connections

- `omp-plugin/scripts/dispatch_score.py` and `omp-plugin/scripts/fanout_dispatch.py` depend on sibling `runner` and `tool_registry`; `fanout_dispatch.py` also loads `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`.
- `omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` for `KICKOFF_LINE1` and `unit_workbooks()`, and lazily loads `dispatch_events`; it reads fan-out manifests, run records, kickoffs, assignments, workbooks, and `.gsd/_dispatch/selections.jsonl`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `omp-plugin/scripts/duet_steer.py` invokes `git` and the Substrate CLI via `bun`; `omp-plugin/scripts/duet_ultrathink.py` invokes `bin/run-bun` with `hooks/uplift.ts` from the Ultrathink checkout.

## Review notes

- Check any change to scoring order, fallback exclusion, dry-run field stripping, or snapshot hashing in `omp-plugin/scripts/dispatch_score.py` against both ranking and persistence results.
- Check path confinement, allowlist patterns, bound-only invariant scope, and renderer escaping when touching `omp-plugin/scripts/dispatch_trace.py`, since manifest and selection values flow into JSON, HTML, and terminal output.
- Check root-relative link resolution, deduplication, and unreadable-file counting in `omp-plugin/scripts/docs_ingest_inventory.py` when heading, link, or walk logic changes.
- Check the join trust boundary in `omp-plugin/scripts/fanout_dispatch.py`: verdict data is validated, while only manifest-stored `verify` predicates are executed; also check pre-validation ordering so usage errors precede run records and manifest writes.
- Check token-file mode checks, environment scrubbing, process-group timeout handling, and atomic-write modes in `omp-plugin/scripts/duet_steer.py`, `omp-plugin/scripts/duet_ultrathink.py`, and `omp-plugin/scripts/fsio.py` when changing state or subprocess handling.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
