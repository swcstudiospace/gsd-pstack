<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"2bb91efa24348a4138bbe79201dc14318c21985c6039f938849db655c39d5a75","sourceSha":"f0e1fea16a4ea621b41ea238d3be4af741a3b628","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone checks, traces, inventories, and Duet bridging tools for recorded dispatch state and worker assignment under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/dispatch_score.py`: CLI `main()` plus `score_table(registry, brief)`, `check_fixtures()`, `dry_run_diff()`, `self_test()`; invoked via `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, `--json`.
- `omp-plugin/scripts/dispatch_trace.py`: CLI `main()` plus `collect(repo, manifests, limit)`, `render_json()`, `render_html()`, `render_tui()`, `self_test()`, and exception `TraceError`; formats are positional `json|html|tui`.
- `omp-plugin/scripts/docs_ingest_inventory.py`: CLI `main()` plus `extract_headings()`, `extract_links()`, `is_broken_link()`, `inventory(roots)`, `_self_test()`; roots come from repeatable `--root`.
- `omp-plugin/scripts/duet-poteto.sh`: shell subcommands `run`, `status`, `answer`, `log` taking a project name and, for `answer`, a key and option.
- `omp-plugin/scripts/duet_steer.py`: CLI `main(argv)` dispatching to `Steer.open/read/close/status/sessions/send/message/receipts/mark_read`, plus `repo_slug()` and `BridgeError`.
- `omp-plugin/scripts/duet_ultrathink.py`: CLI `main()` dispatching to `plan(project)` and `show(project)`, with helpers `repos_root()`, `project_dir()`, `run_hook()`, `spec_of()`, `summarise()`.
- `omp-plugin/scripts/fanout_dispatch.py`: CLI subcommands `plan`, `dispatch`, `join`, plus library functions `validate_assignment()`, `unit_workbooks()`, `resolve_binding()`, `plan()`, `dispatch()`, `join()`, `self_test()`, constant `KICKOFF_LINE1`, exception `FanoutError`.
- `omp-plugin/scripts/fsio.py`: `atomic_write()`, `atomic_write_json()`, context manager `locked()`, exception `LockBusy`.

## Contracts

- `omp-plugin/scripts/dispatch_score.py` excludes `runner.FALLBACK_TOOL`, keeps only `score > 0`, sorts by descending score then registry index; `dry_run_diff()` compares dry and real orders after removing `run_id` and `record_path`, and reports whether the `runner.STATE_ROOT` tree hash changed during the dry run. Exit `0`/`1`/`2` for pass, fixture/diff failure, usage.
- `omp-plugin/scripts/dispatch_trace.py` builds paths only after `TOOL_RE` and `RUN_ID_RE` full-match checks, resolves brief/workbook paths through `_confined()` under the repo, and judges invariants only over units with `status == "bound"`; unreadable or non-object manifests become problem entries. Exit `0` no problems, `1` any problem, `2` usage.
- `omp-plugin/scripts/docs_ingest_inventory.py` deduplicates files by resolved path across roots, prunes hidden directories, does not follow symlinked directories, counts non-UTF-8 or unreadable files as `unreadable` while retaining byte length and raw-bytes `sha256` when read succeeds; output is `{documents, counts}` sorted by path. Exit `0` clean, `1` unreadable or broken relative link, `2` missing root or no documents.
- `omp-plugin/scripts/duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$` and requires the directory under `POTETO_ROOT`; `run` returns the `omp` exit code captured from `PIPESTATUS[0]`, usage errors exit `2`.
- `omp-plugin/scripts/duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, validates task, session, surface, action, and directive identifiers against module regexes, creates state directories with mode `0700`, writes the session record with mode `0600`, and bounds substrate calls and `git remote get-url` with timeouts. Exits `0`/`1`/`2`/`3` for success, failure, usage, refusal/setup.
- `omp-plugin/scripts/duet_ultrathink.py` sends the request only via `args.txt` content and hook stdin, writes plans through `write_private()` at mode `0600`, kills the hook process group in `run_hook()`'s `finally` when still running after timeout; exits `0`/`1`/`2`/`4` for planned, failed, usage, skipped.
- `omp-plugin/scripts/fanout_dispatch.py` validates assignment shape, unit id pattern, duplicate ids, non-empty tasks, and `verify` shape in `validate_assignment()`; pre-validates all explicit tool names before recording runs, parks ambiguous/fallback/colliding/no-playbook units without a run, creates the fanout directory with `exist_ok=False` returning `3` if present, and in `join()` validates the verdict before re-executing only the manifest-stored `verify` predicates, leaving the record unchanged on refusal. Predicates run via `subprocess.Popen(..., shell=True, start_new_session=True)` with `COMMAND_TIMEOUT_S` and group kill/reap in `_verify_unit_predicate()`, `_await_exit()`, `_kill_group_and_reap()`.
- `omp-plugin/scripts/fsio.py` writes via an unpredictable `O_EXCL` temp file in the target directory, applies the requested mode with `fchmod`, fsyncs, then `os.replace()`; `locked()` opens the sidecar with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking acquisition when `flock` raises `BlockingIOError`.

## Connections

- `omp-plugin/scripts/dispatch_score.py` inserts its own directory into `sys.path` and imports `runner` and `tool_registry`.
- `omp-plugin/scripts/dispatch_trace.py` imports `fsio`, dynamically loads sibling `fanout_dispatch` for `KICKOFF_LINE1` and lazily `dispatch_events`, and reads `.gsd/fanout-dispatch/*/manifest.json`, per-tool run records, and `.gsd/_dispatch/selections.jsonl`.
- `omp-plugin/scripts/docs_ingest_inventory.py` uses only the standard library and, in `_self_test()`, invokes itself via `subprocess` with `sys.executable`.
- `omp-plugin/scripts/duet-poteto.sh` calls the `omp` binary and `python3` on sibling `poteto_flow.py` and `hitl_queue.py`, and uses `pgrep` in `status`.
- `omp-plugin/scripts/duet_steer.py` imports `fsio`, invokes `bun packages/cli/src/index.ts steer` under `SUBSTRATE_HOME`, and calls `git -C <​path> remote get-url origin` in `repo_slug()`.
- `omp-plugin/scripts/duet_ultrathink.py` imports `fsio` and invokes `<​ultrathink-repo>/bin/run-bun` with `hooks/uplift.ts`.
- `omp-plugin/scripts/fanout_dispatch.py` dynamically loads siblings `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events` inside `_emit()`, which swallows all exceptions and returns `False`.

## Review notes

- Check score tie-breaking, dry-run field stripping, and tree-hash comparison in `omp-plugin/scripts/dispatch_score.py` together; a new work-order field changes the diff contract.
- Check `_confined()`, `TOOL_RE`/`RUN_ID_RE`, and `_single_workbook()` identity keying in `omp-plugin/scripts/dispatch_trace.py` when manifest fields change; parked units must stay unjudged.
- Check heading/link regexes, root-relative `/` link resolution, and resolved-path deduplication in `omp-plugin/scripts/docs_ingest_inventory.py` against the exit-code split.
- Check project-name validation and argument counts in `omp-plugin/scripts/duet-poteto.sh` and `omp-plugin/scripts/duet_steer.py` before changing any subprocess or shell invocation.
- Check token-file permission checks, state-file modes, and timeout handling in `omp-plugin/scripts/duet_steer.py` and process-group cleanup in `omp-plugin/scripts/duet_ultrathink.py`.
- Check the join path in `omp-plugin/scripts/fanout_dispatch.py` so verdict data is never used as an execution source, all `verify` predicates run without short-circuit, and terminal `done` records are re-validated before idempotent success.
- Check mode preservation, directory fsync behaviour, and lock refusal in `omp-plugin/scripts/fsio.py` for any caller storing state files.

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
