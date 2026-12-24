<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"5325782428b9bac09fdda804d791e354f9bc9f4e0d15063d15bf5e71154c75c4","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides dispatch verification, tracing, documentation inventory, and Duet bridge tooling for `/gsd-poteto` fan-outs and runs.

Interface

- `omp-plugin/scripts/dispatch_score.py` exports `score_table`, `check_fixtures`, `dry_run_diff`, `self_test`, and `main`; its CLI accepts `--self-test`, `--fixtures`, `--registry`, `--live`, and `--dry-run-diff`. Internal callers use it to rank tools for fixture briefs and compare dry-run against real dispatch.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `main`; its CLI takes `--repo`, `--manifest`, `--limit`, `--out`, `--no-color`, `--self-test`, and a `json`/`html`/`tui` format. It reads persisted fan-out artefacts and renders the trace.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, `inventory`, and `main`; its CLI requires repeatable `--root` or `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands for a project directory, delegating flow and HITL state to sibling Python scripts.
- `omp-plugin/scripts/duet_steer.py` exports `Steer` with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `repo_slug` and `main`; its CLI dispatches the same subcommand names.
- `omp-plugin/scripts/duet_ultrathink.py` exports `plan`, `show`, `summarise`, `spec_of`, `run_hook`, and `main`; its CLI accepts `plan|show <​project>`.
- `omp-plugin/scripts/fanout_dispatch.py` exports `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `self_test`, and `main`; its CLI provides `plan`, `dispatch [--dry-run]`, and `join` subcommands.
- `omp-plugin/scripts/fsio.py` exports `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy` for shared use by sibling state-writing code.

Contracts

- `omp-plugin/scripts/dispatch_score.py` skips `runner.FALLBACK_TOOL`, includes only tools with score above zero, and sorts by descending score then registry index. `dry_run_diff` strips `run_id` and `record_path` before comparison and hashes the `.gsd/` tree before and after the dry run.
- `omp-plugin/scripts/dispatch_trace.py` confines file reads under the resolved repo root via `_confined`, gates run-record paths behind `TOOL_RE` and `RUN_ID_RE`, and evaluates the six invariants in `INVARIANTS` plus `unique_unit_ids` over bound units only; parked units are counted but excluded from invariant checks. Unreadable or non-object manifests become problem entries. Control characters are replaced in `_cell`, and HTML output passes values through `html.escape`.
- `omp-plugin/scripts/docs_ingest_inventory.py` walks only `.md`, `.markdown`, `.mdx`, `.txt`, and `.rst` files, prunes dot-directories, does not follow symlinked directories, and deduplicates files by resolved path across roots. A link is broken only when relative, without scheme, and its decoded target does not exist. Unreadable and non-UTF-8 files keep their byte digest where readable and count toward exit 1.
- `omp-plugin/scripts/duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$` and requires the directory to exist under the root; `log` validates a numeric line count.
- `omp-plugin/scripts/duet_steer.py` validates project, task, session, surface, and directive identifiers against compiled patterns, enforces body limits of 4096 characters for `send` and 1024 for `message`, and requires the token file to be a non-empty regular file with no group/other permission bits. Session state directories are created with mode `0o700` and the session record with `0o600`.
- `omp-plugin/scripts/duet_ultrathink.py` writes plan files via a temporary file opened `O_EXCL` with mode `0o600` under a `0o700` parent, kills the planner process group on timeout, and returns exit 4 when the hook reply carries no context but a status message.
- `omp-plugin/scripts/fanout_dispatch.py` validates unit ids, uniqueness, non-empty tasks, and `verify` shape in `validate_assignment`; parks units on ambiguous or fallback selection, missing or non-`playbooks/` workbook legs, unresolvable workbook paths, multi-workbook `verify` length mismatch, and same-tool collisions. Real `dispatch` creates the fan-out directory with `mkdir(exist_ok=False)` and returns 3 on conflict. `join` validates the verdict with `runner.validate_verdict` before re-executing manifest `verify` predicates via `subprocess.run(..., shell=True)` with a 120-second timeout, and skips predicate execution for terminal run records.
- `omp-plugin/scripts/fsio.py` writes through a uniquely named temporary file opened `O_WRONLY|O_CREAT|O_EXCL`, fsyncs before `os.replace`, derives default mode from `lstat` without following symlinks, and optionally fsyncs the parent directory, suppressing only `EINVAL`/`EOPNOTSUPP` from directory fsync.

Connections

- `omp-plugin/scripts/dispatch_score.py` imports `runner` and `tool_registry` from its own directory, calling `runner._fixture_registry`, `runner.score_tool`, `runner.dispatch`, and `tool_registry.load_registry`.
- `omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` and lazily `dispatch_events` as siblings via `_load_sibling`, reading `.gsd/fanout-dispatch/*/manifest.json`, `.gsd/<​tool>/runs/<​run_id>.json`, `.gsd/_dispatch/selections.jsonl`, and workbook, kickoff, and assignment files under the repo.
- `omp-plugin/scripts/fanout_dispatch.py` loads `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains` as siblings, and lazily `dispatch_events` for event emission; run records are written only through `runner.dispatch`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `poteto_flow.py` and `hitl_queue.py` from its own directory and launches `omp` with `/skill:gsd-poteto`.
- `omp-plugin/scripts/duet_steer.py` shells out to `bun packages/cli/src/index.ts steer` under `SUBSTRATE_HOME`, deriving the repository slug from `git remote get-url origin`.
- `omp-plugin/scripts/duet_ultrathink.py` runs `bin/run-bun hooks/uplift.ts` from the Ultrathink checkout, feeding the request from `<​runs>/<​project>/args.txt` on stdin.

Review notes

- Check that any change to scoring order in `omp-plugin/scripts/dispatch_score.py` preserves the registry-index tie-break, and that new work-order fields which a dry run cannot mint are added to the strip list in `dry_run_diff`.
- Check that new manifest fields read by `omp-plugin/scripts/dispatch_trace.py` pass through `_confined` and `_cell`/escaping, and that invariant changes still exclude parked units.
- Check that `omp-plugin/scripts/fanout_dispatch.py` never takes a shell command from verdict data; only manifest `verify` reaches `subprocess.run`. Verify exit-code mapping (0/1/2/3) stays consistent across `plan`, `dispatch`, and `join`.
- Check that token and state-file permission checks in `omp-plugin/scripts/duet_steer.py` and private-write behaviour in `omp-plugin/scripts/duet_ultrathink.py` are not weakened, and that identifier regexes still reject path separators.
- Check that `omp-plugin/scripts/fsio.py` mode derivation and directory-fsync error handling remain intact for any new caller.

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
