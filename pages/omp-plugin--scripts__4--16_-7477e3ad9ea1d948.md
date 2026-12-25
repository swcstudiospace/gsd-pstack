<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"017a4266e3a14e14cc4b3fc9f2240dd90c56fbe76ddbaaadf284ee1f5cd5c304","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides scoring checks, read-only traces and inventories, Duet bridges, fan-out dispatch, and shared filesystem primitives for the `omp-plugin` tooling.

## Interface

- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table()`, `check_fixtures()`, `dry_run_diff()`, `self_test()`, and `main()` with `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--json` flags.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect()`, `render_json()`, `render_html()`, `render_tui()`, `self_test()`, and `main()` with `json`/`html`/`tui` formats, `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`, and `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings()`, `extract_links()`, `is_broken_link()`, `inventory()`, and `main()` with repeatable `--root` and `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands; `omp-plugin/scripts/duet_steer.py` provides `Steer` with `open`/`read`/`close`/`status`/`sessions`/`send`/`message`/`receipts`/`mark_read`, `repo_slug()`, and `main()`; `omp-plugin/scripts/duet_ultrathink.py` provides `plan()` and `show()` via `main()`.
- `omp-plugin/scripts/fanout_dispatch.py` exports `KICKOFF_LINE1`, `validate_assignment()`, `unit_workbooks()`, `resolve_binding()`, `plan()`, `dispatch()`, `join()`, `self_test()`, and `main()` with `plan`/`dispatch`/`join` subcommands.
- `omp-plugin/scripts/fsio.py` exports `LockBusy`, `atomic_write()`, `atomic_write_json()`, and `locked()`.

## Contracts

- `omp-plugin/scripts/dispatch_score.py`: `score_table()` excludes `runner.FALLBACK_TOOL`, keeps only scores above zero, sorts by descending score then registry order; `dry_run_diff()` strips `run_id` and `record_path` before comparing previews and snapshots the `.gsd/` tree around the dry run.
- `omp-plugin/scripts/dispatch_trace.py`: paths from manifests are confined under the repo by `_confined()`; tool and run IDs must match `TOOL_RE`/`RUN_ID_RE` before a run-record path is built; invariants are computed over bound units only; control characters are replaced in `_cell()` and HTML values are escaped; exit is 1 when `problems` is non-empty.
- `omp-plugin/scripts/docs_ingest_inventory.py`: documents are deduplicated by resolved path, sorted by path, hidden directories are pruned, and symlinked directories are not followed; unreadable or non-UTF-8 files keep byte counts and digests where readable; exit is 1 for unreadable files or broken relative links and 2 for missing roots or no documents.
- `omp-plugin/scripts/duet-poteto.sh`: project names must match its regex and exist under the root; `POTETO_READONLY=1` restricts the `omp` invocation; exit 2 is used for usage errors.
- `omp-plugin/scripts/duet_steer.py`: project, task, session, surface, and directive values are regex-validated; the token file must be a non-empty regular file without group/other permissions; `SUBSTRATE_TOKEN` is removed from the child environment; `send` is limited to 4096 characters and `message` to 1024.
- `omp-plugin/scripts/duet_ultrathink.py`: project names are regex-validated; `ULTRATHINK_MAX_TIME` must be a positive integer; degraded plans containing `## Planning degraded` fail; exit 4 signals a skipped plan.
- `omp-plugin/scripts/fanout_dispatch.py`: unit IDs are unique and regex-validated; unknown explicit tools raise `FanoutError` before dispatch writes; bound units require playbook legs under a `playbooks/` directory that resolve in the repo; multi-workbook units require a `verify` list of matching length; `plan()` and dry-run dispatch perform no writes; `join()` re-executes every orchestrator-supplied `verify` predicate without short-circuit and never executes a command taken from the verdict.
- `omp-plugin/scripts/fsio.py`: `atomic_write()` creates its temporary file with `O_EXCL`, applies the requested mode, fsyncs, and replaces the target; `locked()` opens its sidecar with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking acquisition.

## Connections

- `omp-plugin/scripts/dispatch_score.py` imports `runner` and `tool_registry` after inserting its own directory into `sys.path`.
- `omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` and lazily `dispatch_events` as siblings, imports `KICKOFF_LINE1` from the former, and uses `fsio.atomic_write()` for `--out`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `omp-plugin/scripts/duet_steer.py` invokes `git` for the origin slug and `bun` for the Substrate CLI, and uses `fsio` for session records; `omp-plugin/scripts/duet_ultrathink.py` runs the Ultrathink `run-bun`/`uplift.ts` hook as a subprocess and uses `fsio` for plan files.
- `omp-plugin/scripts/fanout_dispatch.py` loads `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains` as siblings, lazily loads `dispatch_events` for event emission, and uses `fsio` for manifest and brief writes.

## Review notes

- Check tie-breaking and fallback exclusion when `score_table()` or fixture briefs change in `omp-plugin/scripts/dispatch_score.py`.
- Check allowlists, confinement, steps alignment, and escaping when manifest handling or renderers change in `omp-plugin/scripts/dispatch_trace.py`.
- Check heading, link, deduplication, and exit-code behaviour when suffixes or root handling change in `omp-plugin/scripts/docs_ingest_inventory.py`.
- Check project-name validation, token-file checks, timeout and process-group cleanup, and body limits when the Duet bridges in `omp-plugin/scripts/duet-poteto.sh`, `omp-plugin/scripts/duet_steer.py`, or `omp-plugin/scripts/duet_ultrathink.py` change.
- Check pre-validation atomicity, same-tool collision handling, workbook ordering, and that `join()` executes only manifest `verify` predicates when `omp-plugin/scripts/fanout_dispatch.py` changes.
- Check symlink handling, mode preservation, fsync behaviour, and lock refusal when `omp-plugin/scripts/fsio.py` changes.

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
