<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/17)","sourcesHash":"639d80cbf2d5ceaccaeb5e732100446849234b0a78a0530f8a35513251cb39aa","sourceSha":"547e7eb8a3973946f034c8dc6d1b695626dd8ed0","sources":["omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (5/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides command-line bridges, dispatch and verification tooling, and shared filesystem primitives for `/gsd-poteto` fan-outs and Claude Duet operation.

## Interface

- `omp-plugin/scripts/fsio.py` exports `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy`; sibling scripts import it as `fsio` after inserting their own directory into `sys.path`.
- `omp-plugin/scripts/fanout_dispatch.py` exports `plan`, `dispatch`, `join`, `validate_assignment`, `unit_workbooks`, `load_registry`, `KICKOFF_LINE1`, and `FanoutError`. Its CLI provides `plan`, `dispatch`, and `join` subcommands plus `--self-test`; `dispatch_trace.py` loads it by file path to reuse `KICKOFF_LINE1` and `unit_workbooks`.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `main`. Its CLI renders `json`, `html`, or `tui` for persisted fan-out artefacts.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `inventory`, `extract_headings`, `extract_links`, and `is_broken_link`. Its CLI requires at least one repeatable `--root`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands for driving `omp` and inspecting run state.
- `omp-plugin/scripts/duet_steer.py` provides the `Steer` class with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `private_dirs`, `repo_slug`, and `main`.
- `omp-plugin/scripts/duet_ultrathink.py` provides `plan` and `show` CLI commands, the `Runner` class for the durable planner, and `plan_with_runner`, `plan_with_hook`, `summarise`, and `deliver`.

## Contracts

- `fanout_dispatch.py` validates unit ids against `^[a-z0-9][a-z0-9_-]{0,40}$`, requires non-empty tasks and unique ids, and parks units on ambiguous or fallback selection, missing playbook legs, workbook collisions, same-tool collisions, or live holders. `plan` and `dispatch --dry-run` perform no writes; real `dispatch` creates the fan-out directory exclusively, records runs before writing briefs, and marks the manifest `aborted` on failure. `join` validates verdicts before transitions, re-executes only orchestrator-supplied `verify` predicates matched against the dispatch-time digest, runs all predicates for multi-workbook units without short-circuit, enforces a 120-second timeout per predicate, and refuses units with no predicate, a mismatched digest, or a non-zero predicate exit.
- `dispatch_trace.py` judges only `bound` units for `distinct_subcommands`, `distinct_workbooks`, `runs_recorded`, `kickoff_contract`, `workbook_verbatim`, and `steps_consistent`. Tool names and run ids must match allowlist regexes before any path is built; manifest-controlled paths are resolved and confined under the repo root. Malformed manifests become problem entries rather than tracebacks. Exit codes are 0 for no problems, 1 for any problem, and 2 for usage errors.
- `docs_ingest_inventory.py` inventories `.md`, `.markdown`, `.mdx`, `.txt`, and `.rst` files, prunes hidden directories, does not follow symlinked directories, and dedupes files reached through multiple roots. A relative link is broken only when its stripped, URL-decoded target does not exist; external, anchor-only, and fragment-only links are never broken. Exit 1 signals unreadable files or broken links; exit 2 signals missing roots or no documents found.
- `duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, removes any inherited `SUBSTRATE_TOKEN` from the child environment, validates session ids against `ls_[0-9a-f]{64}`, limits operator directive bodies to 4096 characters and agent message bodies to 1024, and creates state directories at mode `0700`.
- `duet_ultrathink.py` exits 0 when planned, 1 on failure or degradation, 2 on usage errors, and 4 when the planner skips. A degraded plan containing the `## Planning degraded` marker is treated as a failure. Plans are written owner-only via `fsio.atomic_write` at mode `0600`.
- `duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$`, requires the project folder to exist under the repos root, and with `POTETO_READONLY=1` restricts `omp` to `read,grep,glob` tools with no session saved.
- `fsio.py` writes via an unpredictably named `O_EXCL` temporary file in the target directory, fsyncs before rename, replaces symlinks rather than following them, and defaults new files to mode `0600`. `locked` refuses symlinked lock paths and raises `LockBusy` only for non-blocking callers.

## Connections

- `fanout_dispatch.py` loads `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events` from the same directory by file path. It reads the tool registry (default `registry/tools.json` beside the scripts directory), workbook files under `playbooks/` paths, and run records under `.gsd/<​tool>/runs/`.
- `dispatch_trace.py` loads `fanout_dispatch` and lazily `dispatch_events` the same way, and reads manifests from `.gsd/fanout-dispatch/`, run records from `.gsd/<​tool>/runs/`, and selections from `.gsd/_dispatch/selections.jsonl`.
- `duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`, and reads run arguments from `<​runs>/<​project>/args.txt`. `POTETO_ROOT`, `POTETO_RUNS_DIR`, `POTETO_MAX_TIME`, and `POTETO_READONLY` configure it.
- `duet_steer.py` shells out to the Substrate CLI via `bun packages/cli/src/index.ts` under `SUBSTRATE_HOME`, derives the repo slug from `git remote get-url origin`, and stores per-task session handles under `SUBSTRATE_STEER_STATE`.
- `duet_ultrathink.py` invokes either `bin/ultrathink-duet` from the `claude-ultrathink` checkout or falls back to its `hooks/uplift.ts` prompt hook via `bin/run-bun`. It reads the request from `args.txt` beside the project's ultrathink output directory.

## Review notes

- Check that exit codes remain distinct per script and that errors continue to go to stderr as JSON where the existing CLI does so.
- When changing path handling, verify allowlist validation still precedes path construction and that resolved paths remain confined under the repo root.
- When changing `fanout_dispatch.py` join logic, confirm verdict-author commands are still never executed and that digest or unit-binding mismatches refuse without touching the run record.
- When changing brief rendering, verify each brief still contains exactly one workbook verbatim, the kickoff first line still equals `KICKOFF_LINE1`, and multi-workbook ordering is preserved across manifest, briefs, and event steps.
- When changing `fsio.py`, verify symlink replacement, `O_EXCL` temp creation, exact mode setting, and directory fsync behaviour are preserved, since dispatch and steering state rely on them.
- When changing the Duet bridges, confirm free-text input still travels only through `args.txt` or stdin, credentials stay out of argv and output, and state files remain owner-only.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
