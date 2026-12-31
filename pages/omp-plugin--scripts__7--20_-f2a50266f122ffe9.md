<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/20)","sourcesHash":"479ee05c4b07b7659248083ed5a652767cbc889459666785cea1fab202f77d7c","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fair_queue.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py"]} -->
# omp-plugin/scripts (7/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line tools and shared libraries for planning, dispatch, queueing, filesystem state, import graphs, handoffs, and drift reporting under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/duet_ultrathink.py`: CLI `plan|show <​project>` via `main`; exposes `BridgeError`, `Runner`, `plan`, `show`, `plan_with_runner`, `plan_with_hook`, `deliver`, and `summarise`.
- `omp-plugin/scripts/fair_queue.py`: exports `BackpressureError`, `FairQueue`, `load_test`, `self_test`, and `main` via `__all__`; CLI supports `--self-test` and `--load-test`.
- `omp-plugin/scripts/fanout_dispatch.py`: CLI `plan`, `dispatch`, and `join` via `main`; exposes `FanoutError`, `load_registry`, `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, and `self_test`.
- `omp-plugin/scripts/fsio.py`: exposes `LockBusy`, `atomic_write`, `atomic_write_json`, and `locked`. It is imported by `omp-plugin/scripts/duet_ultrathink.py` and `omp-plugin/scripts/fanout_dispatch.py`.
- `omp-plugin/scripts/graphify_lite.py`: exposes `module_id_for`, `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; CLI supports `build`, `query`/`status`, `diff`, and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py`: exposes `extract_sections`, `build_packet`, and `main`; CLI takes a root, optional `--phase`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py`: exposes `inventory`, `build_diff`, and `main`; CLI takes `--repo`, `--source-root`, `--mirror-root`, `--json`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/duet_ultrathink.py` validates project names with `PROJECT_RE`, requires an existing project directory, validates `ULTRATHINK_MAX_TIME`, and exits `0`, `1`, `2`, or `4` for success, failure, usage errors, and skipped planning. It treats missing or malformed planner output, degraded plans, timeouts, and invalid runner responses as `BridgeError`.
- `omp-plugin/scripts/fair_queue.py` rejects non-integer or sub-one capacities and weights, refuses submissions to unregistered or full programmes, counts refusals, and rejects negative or non-integer `max_tasks`. `fairness_report` raises `ValueError` when a served programme lacks a weight.
- `omp-plugin/scripts/fanout_dispatch.py` validates assignment shape, unit identifiers, duplicate identifiers, tasks, tool names, and verification predicates. Unresolvable, ambiguous, fallback, workbook-less, colliding, or live-held units become `parked`; usage violations raise `FanoutError` and exit `2`. Join re-executes manifest verification predicates, refuses missing or mismatched dispatch digests unless `--accept-unverified` applies to records with neither binding field, and leaves refused run records untransitioned.
- `omp-plugin/scripts/fsio.py` writes through an unpredictable `O_EXCL` temporary file, applies the requested mode with `fchmod`, fsyncs the file, and replaces the target with `os.replace`. `locked` raises `LockBusy` only for a non-blocking lock already held and refuses symlink lock paths through `O_NOFOLLOW`.
- `omp-plugin/scripts/graphify_lite.py` skips hidden paths and `__pycache__`, keeps the first file for duplicate module identifiers, collapses duplicate edges, sorts nodes and edges, and omits edges for external resolutions colliding with internal module identifiers. Unparseable files contribute a module node but no edges.
- `omp-plugin/scripts/handoff_packet.py` copies extracted items without synthesising prose, de-duplicates list sections in first-seen order, records only successfully read artifacts, and emits blockers for extracted blockers, structural problems, and missing required sections. It exits `0`, `1`, or `2` for complete, incomplete, and usage cases.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` files under `skills/` and regular files under `agents/`, compares common paths by SHA-256, emits sorted lists, and exits `0` after a completed diff.

## Connections

- `omp-plugin/scripts/duet_ultrathink.py` depends on `fsio`, environment variables including `POTETO_ROOT`, `POTETO_RUNS_DIR`, `ULTRATHINK_REPO`, and `ULTRATHINK_MAX_TIME`, and subprocess targets `bin/ultrathink-duet`, `bin/run-bun`, and `hooks/uplift.ts`.
- `omp-plugin/scripts/fanout_dispatch.py` loads sibling modules `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`; it depends on `fsio`, a tool registry, repository playbooks, `.gsd/fanout-dispatch` manifests, and runner-managed run records.
- `omp-plugin/scripts/fair_queue.py`, `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, and `omp-plugin/scripts/harness_drift.py` use only the standard library in the shown code. The latter two read repository files; `omp-plugin/scripts/graphify_lite.py` writes a graph JSON file for `build`.

## Review notes

- Check that changed CLI flags, JSON fields, and exit codes remain consistent between implementations, embedded self-tests, and callers.
- For `omp-plugin/scripts/fanout_dispatch.py`, verify parked, refused, terminal, re-join, multi-workbook, digest-mismatch, and `--accept-unverified` paths; ensure join executes only manifest predicates and never verdict-supplied commands.
- For `omp-plugin/scripts/fsio.py` and users of it, preserve atomic replacement, explicit modes, lock behaviour, cleanup on exceptions, and durability settings.
- For `omp-plugin/scripts/fair_queue.py`, test chunked drains, deficit carry-over, cursor rotation, weighted windows, and concurrent submissions against the capacity bound.
- For the deterministic tools, compare repeated output bytes and sorted ordering after changes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fair_queue.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
