<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/17)","sourcesHash":"321c905faf2e965cc75226ede684147a15158e7c3c44b1ca0a65c95cf16ca62f","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (5/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the read-only tracing, inventory, Duet bridging, fan-out dispatch and shared filesystem primitives for `/gsd-poteto` under `omp-plugin/scripts`.

## Interface

`omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test` and `main`; its CLI renders persisted fan-out state as `json`, `html` or `tui`. `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, `inventory` and `main` over repeatable `--root` arguments. `omp-plugin/scripts/duet-poteto.sh` dispatches `run`, `status`, `answer` and `log`. `omp-plugin/scripts/duet_steer.py` exposes class `Steer` (`open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, `mark_read`) plus `private_dirs`, `repo_slug` and `main`. `omp-plugin/scripts/duet_ultrathink.py` exposes `plan` and `show`. `omp-plugin/scripts/fanout_dispatch.py` exports `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `load_registry` and `self_test`. `omp-plugin/scripts/fsio.py` exports `atomic_write`, `atomic_write_json`, `locked` and `LockBusy`.

## Contracts

`omp-plugin/scripts/dispatch_trace.py` checks, over bound units only, `distinct_subcommands`, `distinct_workbooks`, `runs_recorded`, `kickoff_contract`, `workbook_verbatim`, `steps_consistent`, and `unique_unit_ids`; parked units are counted, not failed. Manifest values are confined by `_confined` and allowlisted by `TOOL_RE`/`RUN_ID_RE` before path construction; unreadable manifests become problem entries. Renderers strip C0/C1 controls via `_cell` and escape HTML values. `omp-plugin/scripts/docs_ingest_inventory.py` returns sorted `{documents, counts}`; only relative links without scheme, `//` prefix or bare `#` prefix can be marked broken, after fragment/query stripping and URL-decoding. `omp-plugin/scripts/fanout_dispatch.py` validates unit ids, unique ids, non-empty tasks and verify shapes in `validate_assignment`, parks ambiguous, fallback, collided or playbook-less units in `resolve_binding` without a run record, and in `join` validates the verdict with `runner.validate_verdict` and re-executes only the manifest `verify` predicates after digest comparison via `_verify_digest`, each bounded by `COMMAND_TIMEOUT_S`. `omp-plugin/scripts/fsio.py` writes through an `O_EXCL` temporary file, `fchmod`s the requested mode exactly, `fsync`s, then `os.replace`s; `locked` raises `LockBusy` only for non-blocking contention. `omp-plugin/scripts/duet_steer.py` rejects token files that are not non-empty regular files with no group/other bits, caps `send` bodies at 4096 and `message` bodies at 1024, and enforces `0700` on state directories in `private_dirs`. `omp-plugin/scripts/duet_ultrathink.py` writes plans at mode `0600`, kills the hook process group after `ULTRATHINK_MAX_TIME`, and treats a degraded marker in the plan as failure.

## Connections

`omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` for `KICKOFF_LINE1` and `unit_workbooks`, lazily loads `dispatch_events`, and uses `fsio.atomic_write` for `--out`. `omp-plugin/scripts/fanout_dispatch.py` loads `runner`, `tool_registry`, `superpowers_overlay` and `skill_chains` as siblings, lazily emits via `dispatch_events`, and writes state only through `fsio`. `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py` and `hitl_queue.py`. `omp-plugin/scripts/duet_steer.py` invokes the Substrate CLI via `bun` under `SUBSTRATE_HOME` and derives the repo slug from `git remote get-url origin`. `omp-plugin/scripts/duet_ultrathink.py` invokes `bin/run-bun` on `hooks/uplift.ts` in the Ultrathink checkout.

## Review notes

Check confinement and allowlisting changes in `omp-plugin/scripts/dispatch_trace.py` before any new file read, and that cross-workbook contamination in `_single_workbook` stays keyed by object identity, not manifest id. In `omp-plugin/scripts/fanout_dispatch.py`, check that `join` never executes verdict-supplied commands, that digest or binding mismatch stays refused even with `--accept-unverified`, and that aborted dispatch still transitions recorded runs to `failed`. In `omp-plugin/scripts/fsio.py`, check symlink handling, exact modes and directory fsync behaviour. In `omp-plugin/scripts/duet_steer.py` and `omp-plugin/scripts/duet_ultrathink.py`, check credential handling, timeout and process-group cleanup, and private file modes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
