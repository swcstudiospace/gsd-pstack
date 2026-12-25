<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"4494d032ff04da9d1a6c22a73d5c9f9381f21a22e87fe3df9c1e8c447f630f0b","sourceSha":"9b5d54517638c9c89113af15b22ce2d338cff96f","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone command-line tooling for dispatch verification, documentation inventory, and bridging Duet-operated runs to the fan-out, planning, and live-steering substrates.

## Interface

- `omp-plugin/scripts/dispatch_score.py`: exports `score_table(registry, brief)`, `check_fixtures(registry, fixtures)`, `dry_run_diff(registry, fixtures, repo)`, `self_test()` and `main()`; CLI flags `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, `--json`.
- `omp-plugin/scripts/dispatch_trace.py`: exports `collect(repo, manifests, limit)`, `render_json(trace)`, `render_html(trace)`, `render_tui(trace, color)`, `self_test()` and `main()`; positional format `json|html|tui` plus `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`, `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py`: exports `extract_headings(text)`, `extract_links(text)`, `is_broken_link(target, doc_dir, doc_root)`, `inventory(roots)` and `main()`; CLI requires repeatable `--root`.
- `omp-plugin/scripts/duet-poteto.sh`: subcommands `run`, `status`, `answer`, `log` taking a project name validated by `project_dir()`; configured by `POTETO_ROOT`, `POTETO_RUNS_DIR`, `POTETO_MAX_TIME`, `POTETO_READONLY`.
- `omp-plugin/scripts/duet_steer.py`: class `Steer` with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, `mark_read`; `main()` enforces exact arity per subcommand.
- `omp-plugin/scripts/duet_ultrathink.py`: `plan(project)` and `show(project)` behind `main()`; exports helpers `repos_root()`, `project_dir()`, `run_hook()`, `summarise()`.
- `omp-plugin/scripts/fanout_dispatch.py`: exports `validate_assignment(data)`, `unit_workbooks(unit)`, `resolve_binding(repo, registry, unit, by_name)`, `plan()`, `dispatch()`, `join()`, `self_test()` and `main()` with subcommands `plan|dispatch|join`.
- `omp-plugin/scripts/fsio.py`: exports `LockBusy`, `atomic_write(path, data, mode, fsync_dir)`, `atomic_write_json(path, obj, ...)` and context manager `locked(path, blocking)`.

## Contracts

- `omp-plugin/scripts/dispatch_score.py`: `score_table` skips `runner.FALLBACK_TOOL`, keeps only scores above zero, sorts by descending score then registry index; `dry_run_diff` compares preview and real work orders after removing `run_id` and `record_path`, and flags any change in the `.gsd/` tree snapshot across the dry run.
- `omp-plugin/scripts/dispatch_trace.py`: per bound unit it computes `distinct_subcommands`, `distinct_workbooks`, `runs_recorded`, `kickoff_contract`, `workbook_verbatim`, `steps_consistent`, `unique_unit_ids`; parked units are counted separately. Tool and run-id values must match `TOOL_RE`/`RUN_ID_RE` before a run-record path is built, and `_confined` returns `None` for non-strings, empty, NUL-containing or repo-escaping paths. Malformed manifests become problem entries rather than propagating.
- `omp-plugin/scripts/docs_ingest_inventory.py`: documents are deduplicated by resolved path across repeated roots, sorted by path; `inventory` raises `ValueError` for a missing root. A link is broken only when relative, without scheme, not `//`-prefixed or `#`-only, and its fragment/query-stripped, URL-decoded target does not exist.
- `omp-plugin/scripts/fanout_dispatch.py`: `validate_assignment` requires non-empty goal, non-empty unique units with ids matching `UNIT_ID_RE`, non-empty tasks and well-formed `tool`/`verify`. `dispatch` pre-validates all explicit tool names before creating the fan-out directory with exclusive creation; `join` validates the verdict with `runner.validate_verdict` before running every orchestrator-supplied `verify` predicate in workbook order without short-circuit, each bounded by `COMMAND_TIMEOUT_S`, and leaves the record untouched on refusal.
- `omp-plugin/scripts/fsio.py`: `atomic_write` uses an unpredictable `O_EXCL` temporary name, applies the requested or existing mode exactly, fsyncs, then `os.replace`; `locked` opens its sidecar with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking acquisition.
- `omp-plugin/scripts/duet_steer.py`: `_env` rejects a missing, empty, non-regular or group/other-accessible token file with exit 3, and removes any inherited `SUBSTRATE_TOKEN`.
- Exit codes are encoded per file: broadly 0 success, 1 findings/failure, 2 usage, with `duet_steer.py` adding 3 for refused/not-set-up and `duet_ultrathink.py` adding 4 for skipped planning.

## Connections

- `omp-plugin/scripts/dispatch_score.py` and `omp-plugin/scripts/fanout_dispatch.py` insert their own directory into `sys.path` or load siblings via `importlib`, depending on `runner` and `tool_registry`; `fanout_dispatch.py` also loads `superpowers_overlay`, `skill_chains` and lazily `dispatch_events`.
- `omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` for `KICKOFF_LINE1` and `unit_workbooks`, lazily loads `dispatch_events`, and reads manifests, run records and `.gsd/_dispatch/selections.jsonl` under the repo.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py` and `hitl_queue.py`; `omp-plugin/scripts/duet_steer.py` invokes `bun packages/cli/src/index.ts steer` under `SUBSTRATE_HOME` and `git remote get-url origin`; `omp-plugin/scripts/duet_ultrathink.py` invokes `bin/run-bun hooks/uplift.ts` from the Ultrathink checkout.
- `omp-plugin/scripts/duet_steer.py` and `omp-plugin/scripts/duet_ultrathink.py` import `fsio` for atomic writes.

## Review notes

- Check tie-breaking and fallback handling in `score_table` and `resolve_binding` against any change to `runner.score_tool` or `runner.select_tool` ordering.
- Check path confinement, allowlist regexes and control-character stripping (`_CONTROL`) in `omp-plugin/scripts/dispatch_trace.py` whenever new manifest or log fields are rendered.
- Check that `join` in `omp-plugin/scripts/fanout_dispatch.py` still executes only manifest-stored `verify` values, never verdict-supplied commands, and that state transitions remain forward-only via `_PATH_TO_VERIFYING`.
- Check link, heading and dedup edge cases in `omp-plugin/scripts/docs_ingest_inventory.py` (absolute targets, URL decoding, repeated roots) and mode/symlink handling in `omp-plugin/scripts/fsio.py` and token-file checks in `omp-plugin/scripts/duet_steer.py`.
- Check shell quoting and project-name validation in `omp-plugin/scripts/duet-poteto.sh`, where free text is routed through `args.txt` rather than command-line arguments.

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
