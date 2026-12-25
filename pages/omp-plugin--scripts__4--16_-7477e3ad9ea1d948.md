<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"b4455a3aa7719795ccd925f23cbbb50a7a19957230385b6ecb2bf7510cc34827","sourceSha":"bb6d33e8ed700d010fa011b3ac651a7d6bd28164","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides dispatch verification, tracing, documentation inventory, Duet bridging, fan-out binding, and shared atomic filesystem primitives.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/dispatch_score.py`: `FIXTURES`, `DIFF_FIXTURES`, `score_table(registry, brief)`, `check_fixtures(registry, fixtures)`, `dry_run_diff(registry, fixtures, repo)`, `self_test()`, `main(argv)` with `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, `--json`. CLI prints JSON; `--json` is parsed but not branched on.
- `omp-plugin/scripts/dispatch_trace.py`: `TraceError`, `SCHEMA_VERSION`, `INVARIANTS`, `collect(repo, manifests, limit)`, `render_json(trace)`, `render_html(trace)`, `render_tui(trace, color)`, `self_test()`, `main(argv)` with `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`, `--self-test` and positional `json|html|tui`.
- `omp-plugin/scripts/docs_ingest_inventory.py`: `DOC_SUFFIXES`, `extract_headings(text)`, `extract_links(text)`, `is_broken_link(target, doc_dir, doc_root)`, `inventory(roots)`, `main(argv)` with repeatable `--root` and `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh`: subcommands `run`, `status`, `answer`, `log <​project> [lines]`; functions `usage()`, `die()`, `project_dir()`, `run()`, `status()`.
- `omp-plugin/scripts/duet_steer.py`: `BridgeError`, `Steer` with `bound()`, `call()`, `handle()`, `open()`, `read()`, `close()`, `status()`, `sessions()`, `send()`, `message()`, `receipts()`, `mark_read()`, plus `repo_slug(path)` and `main(argv)` dispatching `open|read|close|status|sessions|send|message|receipts|mark-read`.
- `omp-plugin/scripts/duet_ultrathink.py`: `BridgeError`, `repos_root()`, `project_dir()`, `output_dir()`, `run_hook()`, `spec_of()`, `summarise()`, `plan(project)`, `show(project)`, `main(argv)` for `plan|show <​project>`.
- `omp-plugin/scripts/fanout_dispatch.py`: `KICKOFF_LINE1`, `FanoutError`, `validate_assignment()`, `unit_workbooks()`, `resolve_binding()`, `plan()`, `dispatch()`, `join()`, `self_test()`, `main(argv)` with `plan|dispatch|join` subcommands, `--repo`, `--registry`, `--self-test`.
- `omp-plugin/scripts/fsio.py`: `LockBusy`, `atomic_write()`, `atomic_write_json()`, `locked()`.

## Contracts (invariants and failure behaviour the code enforces)

- `omp-plugin/scripts/dispatch_score.py`: `score_table` skips `runner.FALLBACK_TOOL`, keeps only `score > 0`, sorts by descending score then registry index. Exit `0` ok, `1` fixture/diff failure, `2` argparse usage. `dry_run_diff` strips `run_id` and `record_path` before `_order_diff` and flags `dry_run_persisted` by comparing SHA-256 snapshots of the `.gsd/` tree before/after; missing preview/order yields diff `["<​no-order>"]`.
- `omp-plugin/scripts/dispatch_trace.py`: `TOOL_RE` and `RUN_ID_RE` gate run-record paths; `_confined` rejects non-string, empty, NUL-containing, or repo-escaping paths. Per bound unit it computes `distinct_subcommands`, `distinct_workbooks`, `runs_recorded`, `kickoff_contract`, `workbook_verbatim`, `steps_consistent`, `unique_unit_ids`; parked units are counted, not judged. Exit `0` no problems, `1` any problem, `2` usage via `TraceError`/argparse or `--out` write failure.
- `omp-plugin/scripts/docs_ingest_inventory.py`: only `.md/.markdown/.mdx/.txt/.rst` files, hidden directories pruned, symlinked directories not followed, resolved-path deduplication across roots. Broken means relative, non-anchor, non-protocol-relative, no scheme, and nonexistent after fragment/query stripping and URL-decoding. `inventory` raises `ValueError` for a missing root. Exit `0` clean, `1` unreadable or broken links, `2` no `--root`, missing root, or no documents.
- `omp-plugin/scripts/duet-poteto.sh`: `set -euo pipefail`; project names must match `^[A-Za-z0-9][A-Za-z0-9._-]*$` and exist under `POTETO_ROOT`. Usage errors exit `2`; `run` returns the `omp` pipeline exit code via `PIPESTATUS[0]`.
- `omp-plugin/scripts/duet_steer.py`: `NAME_RE`, `SESSION_RE` (`ls_[0-9a-f]{64}`), `SURFACE_RE`, `DIRECTIVE_RE` validate inputs; token file must be a non-empty regular file with no group/other permission bits. `BridgeError` carries exit `0/1/2/3`. State directories are created/chmodded `0o700`.
- `omp-plugin/scripts/duet_ultrathink.py`: project names validated by `PROJECT_RE`; `ULTRATHINK_MAX_TIME` must be digits and non-zero. Exits `0` planned, `1` failure/degraded, `2` usage, `4` skipped. `run_hook` kills the process group in a `finally` block if still running after `communicate` timeout handling.
- `omp-plugin/scripts/fanout_dispatch.py`: unit ids and tools must match `UNIT_ID_RE`, ids unique, tasks non-empty; `verify` must be a non-empty string, list of non-empty strings, or null. Parked bindings carry `status: "parked"` with no run; bound requires playbooks under a `playbooks/` path resolving under the repo, and for K>1 a `verify` list of exactly K. Same-tool collisions park later units. Fan-out directory creation uses `exist_ok=False` and returns `3` if it exists. `join` re-executes only manifest `verify` predicates via `subprocess.run(..., shell=True, timeout=COMMAND_TIMEOUT_S)`, validates verdict via `runner.validate_verdict` first, and leaves terminal runs without re-transition.
- `omp-plugin/scripts/fsio.py`: `atomic_write` creates an unpredictable `O_EXCL` temp file, `fchmod`s to the requested/existing/`0o600` mode, fsyncs, then `os.replace`; `atomic_write_json` serialises sorted indented JSON with `fsync_dir=True` by default. `locked` opens with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking contention.

## Connections (what it depends on)

- `omp-plugin/scripts/dispatch_score.py` imports sibling `runner` and `tool_registry`; uses `runner._fixture_registry`, `runner.score_tool`, `runner.dispatch`, `runner.STATE_ROOT`, `tool_registry.load_registry`, `tool_registry.REGISTRY_REL`.
- `omp-plugin/scripts/dispatch_trace.py` imports `fsio`, loads siblings `fanout_dispatch` (for `KICKOFF_LINE1`, `unit_workbooks`) and lazily `dispatch_events`; reads `.gsd/fanout-dispatch/*/manifest.json`, `.gsd/<​tool>/runs/*.json`, `.gsd/_dispatch/selections.jsonl`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, `hitl_queue.py`, `pgrep`.
- `omp-plugin/scripts/duet_steer.py` invokes `bun packages/cli/src/index.ts steer` under `SUBSTRATE_HOME`, and `git remote get-url origin`.
- `omp-plugin/scripts/duet_ultrathink.py` invokes `<​ultrathink>/bin/run-bun <​ultrathink>/hooks/uplift.ts` with a JSON payload on stdin.
- `omp-plugin/scripts/fanout_dispatch.py` loads siblings `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, lazily `dispatch_events`; default registry is `../registry/tools.json` relative to the script.

## Review notes (what to check when it changes)

- Check tie-breaking and fallback exclusion in `score_table`, and that `dry_run_diff` still hashes the whole state tree and strips only `run_id`/`record_path`.
- Check `_confined`, `TOOL_RE`/`RUN_ID_RE`, control-character substitution in `_cell`, and `html.escape` coverage in `render_html` when manifest fields change.
- Check heading/link regexes, root-relative `/` resolution, and dedup/sorting determinism in `docs_ingest_inventory.py`.
- Check project-name regexes, token-file mode test, session/directive regexes, body limits (`4096` vs `1024`), and timeout paths in the Duet bridges; check that `args.txt`-only text flow is preserved in `duet-poteto.sh`.
- Check pre-validation atomicity, `O_EXCL` fan-out creation, workbook/`workbooks` singular-plural handling, and that `join` never executes verdict-supplied commands in `fanout_dispatch.py`.
- Check temp-file `O_EXCL`, symlink non-following, exact mode handling, and directory-fsync error filtering (`EINVAL`/`EOPNOTSUPP` only) in `fsio.py`.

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
