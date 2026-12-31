<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/21)","sourcesHash":"19665887cae17a95b91f8915d9d8109914eb26b635d18c432731b47761944548","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fair_queue.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (7/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts that inventory documents, bridge Duet to local runners and planners, queue concurrent work fairly, dispatch fan-out work, and write shared on-disk state.

## Interface

- `omp-plugin/scripts/docs_ingest_inventory.py`: CLI with repeatable `--root` and `--self-test`; exports `extract_headings`, `extract_links`, `is_broken_link`, and `inventory`, emitting sorted JSON `{documents, counts}` on stdout.
- `omp-plugin/scripts/duet-poteto.sh`: `run`, `status`, `answer`, and `log <​project>` subcommands; `run` invokes `omp`, while `status` and `answer` invoke `poteto_flow.py` and `hitl_queue.py` from the same directory.
- `omp-plugin/scripts/duet_steer.py`: CLI commands `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark-read`; exports `BridgeError`, `Steer` (including `Steer.bound`), `private_dirs`, and `repo_slug`.
- `omp-plugin/scripts/duet_ultrathink.py`: CLI commands `plan` and `show <​project>`; internal entry points include `plan_with_runner`, `plan_with_hook`, `summarise`, `spec_of`, and `Runner`.
- `omp-plugin/scripts/fair_queue.py`: exports `BackpressureError`, `FairQueue` (`register`, `submit`, `pending`, `drain`), `fairness_report`, `load_test`, `self_test`, and `main` per `__all__`.
- `omp-plugin/scripts/fanout_dispatch.py`: CLI subcommands `plan`, `dispatch [--dry-run]`, and `join [--accept-unverified]`, plus `--self-test`; exports include `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, and `join`.
- `omp-plugin/scripts/fsio.py`: exports `LockBusy`, `atomic_write`, `atomic_write_json`, and `locked`; called by `duet_steer.py`, `duet_ultrathink.py`, and `fanout_dispatch.py`.

## Contracts

- `docs_ingest_inventory.py` accepts only `.md`, `.markdown`, `.mdx`, `.txt`, `.rst` (case-insensitive), prunes dot-directories, does not follow symlinked directories, and deduplicates files by resolved path across roots. Unreadable or non-UTF-8 files remain in `documents` with empty headings/links; exit codes are 0 clean, 1 unreadable/broken-link findings, 2 usage errors including no documents.
- `duet-poteto.sh` and `duet_steer.py` reject project/task names not matching their anchored patterns. `duet_steer.py` also requires session ids matching `ls_[0-9a-f]{64}`, validates directive ids, and enforces body limits of 4096 characters for `send` and 1024 for `message`; its token file must be a non-empty regular file with no group/other permission bits, otherwise it raises `BridgeError` with exit 3.
- `duet_ultrathink.py` validates `ULTRATHINK_MAX_TIME` as a positive integer, treats content containing `## Planning degraded` as failure, and returns 4 when the planner reports a skip. In runner mode it reuses an uncollected `planned` run only when the marker is younger than 24 hours.
- `fair_queue.py` requires integer `capacity_per_programme >= 1` and integer weights `>= 1`, refuses re-registration with a different weight, raises `KeyError` for unregistered submitters, and raises counted `BackpressureError` when a programme queue is full. `drain` rejects negative or non-integer `max_tasks` and returns `[]` for `max_tasks=0`.
- `fanout_dispatch.py` requires unit ids matching `^[a-z0-9][a-z0-9_-]{0,40}$`, non-empty tasks, and unique ids; unknown explicit tools raise `FanoutError` before dispatch side effects. Join re-executes every manifest `verify` predicate in workbook order without short-circuiting, refuses digest or unit-binding mismatches, and leaves refused run records untransitioned. Real dispatch creates the fanout directory with `mkdir(exist_ok=False)` and returns 3 if it already exists.
- `fsio.py` writes via an `O_EXCL` temporary file in the target directory, applies the requested mode with `fchmod`, fsyncs, then `os.replace`; `locked` opens its sidecar with `O_NOFOLLOW` and raises `LockBusy` only for a non-blocking lock already held.

## Connections

- All Python scripts use the standard library; `fanout_dispatch.py` additionally loads sibling modules `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`, and imports `fsio`.
- `duet-poteto.sh` depends on `omp`, `python3`, `pgrep`, and files under `POTETO_RUNS_DIR` or `<​root>/duet-loop/runs`.
- `duet_steer.py` runs `bun packages/cli/src/index.ts` from `SUBSTRATE_HOME`, reads a token file under the XDG config directory, and calls `git remote get-url origin` to derive the repository slug.
- `duet_ultrathink.py` depends on either `bin/ultrathink-duet` or `bin/run-bun` with `hooks/uplift.ts` in the Ultrathink checkout, and reads `<​runs>/<​project>/args.txt`.

## Review notes

- Check exit-code mappings and stdout/stderr JSON shapes in every CLI, especially the 0/1/2 split in `docs_ingest_inventory.py` and `fanout_dispatch.py` and exit 3/4 cases in `duet_steer.py` and `duet_ultrathink.py`.
- Check any change to heading/link regexes, leading-`/` link resolution against the document root, and queue cursor/deficit handling across chunked `drain` calls, since determinism and fairness are asserted by the built-in tests.
- Check subprocess timeout, process-group kill, and token/state-file permission handling in the Duet bridges, and `fsio` mode preservation when the target already exists or is a symlink.
- Check that `fanout_dispatch.py` still validates all explicit tools before recording runs, rewrites the manifest after each recorded unit, and marks aborted dispatches without masking the original exception.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fair_queue.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
