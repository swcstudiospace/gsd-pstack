<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"6117e11b1d52fa465b70d5237026766bf4d47474c4a9ac6757854f02420b54b4","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide dispatch scoring and tracing, documentation inventory, fan-out binding, Duet bridging, and shared atomic file primitives for `omp-plugin`.

## Interface

- `omp-plugin/scripts/dispatch_score.py`: `FIXTURES`, `DIFF_FIXTURES`, `score_table()`, `check_fixtures()`, `dry_run_diff()`, `self_test()`, `main()`; CLI flags `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, `--json`.
- `omp-plugin/scripts/dispatch_trace.py`: `collect()`, `render_json()`, `render_html()`, `render_tui()`, `self_test()`, `main()`; positional format `json|html|tui` and `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`, `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py`: `DOC_SUFFIXES`, `extract_headings()`, `extract_links()`, `is_broken_link()`, `inventory()`, `main()`; repeatable `--root`, `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh`: subcommands `run`, `status`, `answer`, `log`; internal `usage()`, `die()`, `project_dir()`, `run()`, `status()`.
- `omp-plugin/scripts/duet_steer.py`: `BridgeError`, `Steer` with `open/read/close/status/sessions/send/message/receipts/mark_read`, `repo_slug()`, `main()`; arity-checked subcommands listed in `main()`.
- `omp-plugin/scripts/duet_ultrathink.py`: `BridgeError`, `repos_root()`, `project_dir()`, `output_dir()`, `run_hook()`, `spec_of()`, `summarise()`, `plan()`, `show()`, `main()`; commands `plan|show <​project>`.
- `omp-plugin/scripts/fanout_dispatch.py`: `KICKOFF_LINE1`, `FanoutError`, `load_registry()`, `validate_assignment()`, `unit_workbooks()`, `resolve_binding()`, `plan()`, `dispatch()`, `join()`, `self_test()`, `main()`; subcommands `plan`, `dispatch [--dry-run]`, `join`.
- `omp-plugin/scripts/fsio.py`: `LockBusy`, `atomic_write()`, `atomic_write_json()`, `locked()`.

## Contracts

`dispatch_score.py` skips `runner.FALLBACK_TOOL`, keeps only `score > 0`, sorts by descending score then registry index, and compares rankings exactly; `dry_run_diff()` strips `run_id`/`record_path` before diffing and flags any `.gsd/` tree change. `dispatch_trace.py` confines reads under the repo via `_confined()`, allowlists tool/run IDs with `TOOL_RE`/`RUN_ID_RE`, turns non-object manifests into problem entries, and computes bound-only invariants including distinct tools/workbooks, recorded runs, kickoff first line, verbatim briefs, aligned `steps`, and unique unit IDs; control characters are replaced in `_cell()`, HTML values are escaped. `docs_ingest_inventory.py` prunes dot-directories, does not follow directory symlinks, de-duplicates resolved paths, marks a link broken only for relative targets missing after fragment/query stripping and URL-decoding, keeps raw-byte digests for undecodable files, and returns sorted JSON. Exit codes are encoded in each `main()`: broadly `0` success, `1` findings/failure, `2` usage, with `fanout_dispatch.py` also returning `3` for an existing fan-out directory, `duet_steer.py` returning `3` for missing/refused setup, and `duet_ultrathink.py` returning `4` for skipped planning.

`duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$`, requires the project directory, and propagates `omp` exit via `PIPESTATUS[0]`; read-only mode passes `--no-tools --tools=read,grep,glob --no-session`. `duet_steer.py` requires a non-empty regular token file with no group/other bits, removes inherited `SUBSTRATE_TOKEN`, validates session/directive/body limits, creates state directories `0o700`, and writes session records `0o600`. `duet_ultrathink.py` kills the hook process group on timeout and treats a context containing `## Planning degraded` as failure. `fanout_dispatch.py` pre-validates explicit tools before side effects, parks ambiguous/fallback/non-playbook/colliding/live-held units, creates the fan-out directory with `exist_ok=False`, validates verdicts before transitions in `join()`, re-executes every manifest `verify` predicate with `shell=True` and `COMMAND_TIMEOUT_S=120`, and leaves refused records untransitioned. `fsio.py` writes via `O_EXCL` temporary files, `fchmod`, `fsync`, and `os.replace`, and raises `LockBusy` only for non-blocking `locked()` contention.

## Connections

`dispatch_score.py` inserts its directory into `sys.path` and imports `runner` and `tool_registry`. `dispatch_trace.py` loads sibling `fanout_dispatch` via `importlib.util`, lazily loads `dispatch_events`, and reads `.gsd/fanout-dispatch/*/manifest.json`, per-tool run records, selections, kickoffs, assignments, and workbooks. `docs_ingest_inventory.py` uses only the standard library, spawning itself in `_self_test()`. `duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`. `duet_steer.py` imports `fsio`, runs `git remote get-url origin`, and calls `bun packages/cli/src/index.ts steer` under `SUBSTRATE_HOME`. `duet_ultrathink.py` imports `fsio` and runs `bin/run-bun hooks/uplift.ts` from `ULTRATHINK_REPO`. `fanout_dispatch.py` loads siblings `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`. `fsio.py` depends on POSIX `fcntl.flock`.

## Review notes

Check score tie-breaking, fallback exclusion, and the dry-run field stripping in `dispatch_score.py`; confinement, allowlists, invariant coverage, and renderer escaping in `dispatch_trace.py`; suffix/root/link-resolution and unreadable accounting in `docs_ingest_inventory.py`; project-name validation, `args.txt` handling, and exit-code propagation in `duet-poteto.sh`; token-file mode checks, state permissions, subprocess timeouts, and body/session limits in `duet_steer.py`; hook timeout/process-group cleanup, degraded-plan detection, and plan parsing in `duet_ultrathink.py`; atomic pre-validation, parking reasons, collision handling, verdict gating, multi-workbook `verify` alignment, and forward-only transitions in `fanout_dispatch.py`; mode preservation, symlink replacement, directory `fsync` errors, and lock release in `fsio.py`.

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
