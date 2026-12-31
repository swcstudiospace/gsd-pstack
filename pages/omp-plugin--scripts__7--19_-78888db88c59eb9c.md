<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/19)","sourcesHash":"479ee05c4b07b7659248083ed5a652767cbc889459666785cea1fab202f77d7c","sourceSha":"fe6245fe5a0a425567e2923e2f656b67e5c231dc","sources":["omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fair_queue.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py"]} -->
# omp-plugin/scripts (7/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python command-line tools and shared helpers for planning, dispatch, queueing, and filesystem-based reporting in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/duet_ultrathink.py`: CLI `plan|show <​project>` via `main`; internal `plan`, `show`, `Runner`, `plan_with_runner`, `plan_with_hook`, `summarise`, `deliver`. Reads `<​runs>/<​project>/args.txt`, prints run id and plan summary, writes `plan-<​run id>.md` and `plan.md`.
- `omp-plugin/scripts/fair_queue.py`: exports `BackpressureError`, `FairQueue` (`register`, `submit`, `pending`, `drain`), `fairness_report`, `load_test`, `self_test`, `main`; CLI `--self-test|--load-test [--bound]`.
- `omp-plugin/scripts/fanout_dispatch.py`: exports `FanoutError`, `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `load_registry`, `self_test`, `main`; CLI `plan|dispatch|join` and `--self-test`.
- `omp-plugin/scripts/fsio.py`: exports `LockBusy`, `atomic_write`, `atomic_write_json`, `locked`.
- `omp-plugin/scripts/graphify_lite.py`: exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, `diff_graphs`, `main`; CLI `build|query|status|diff` and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py`: exports `extract_sections`, `build_packet`, `main`; CLI accepts positional/`--root`/`--repo`, `--phase`, `--json`, `--dry-run`, `--self-test`.
- `omp-plugin/scripts/harness_drift.py`: exports `inventory`, `build_diff`, `main`; CLI `--repo|--source-root|--mirror-root|--json|--self-test`.

## Contracts

- `omp-plugin/scripts/duet_ultrathink.py`: project names must match `PROJECT_RE` and exist under the repos root, otherwise `BridgeError` with exit 2; `ULTRATHINK_MAX_TIME` must be a positive integer. Exit codes are 0 planned, 1 failed/degraded/unfinished, 2 usage, 4 skipped. A context containing `## Planning degraded` is written then raised as failure. Runner `runId` values must match `PROJECT_RE`.
- `omp-plugin/scripts/fair_queue.py`: capacity and weights must be integers at least 1, with `bool` rejected; re-registering with a different weight raises `ValueError`; submitting to an unregistered programme raises `KeyError`; a full per-programme queue increments `refused` and raises `BackpressureError`. `drain(max_tasks=0)` returns `[]`; negative or non-integer limits raise `ValueError`. `fairness_report` raises `ValueError` if a served programme lacks a weight.
- `omp-plugin/scripts/fanout_dispatch.py`: assignment goals and tasks must be non-empty strings, unit ids must match `UNIT_ID_RE` and be unique, and unknown explicit tools raise `FanoutError` before dispatch side effects. Units park rather than bind when selection is ambiguous or fallback, workbooks are missing or not under `playbooks/`, multi-workbook `verify` length mismatches, or the same tool is already claimed or live-held. `join` requires a matching `fanout_id`, rejects aborted manifests, validates verdicts before transitions, and refuses units whose manifest `verify` predicates do not all re-execute to exit 0. Exit codes: plan/dispatch 0/1/2 plus dispatch 3 for an existing fanout directory; join 0/1/2.
- `omp-plugin/scripts/fsio.py`: `atomic_write` creates parent directories, writes to an unpredictable `O_EXCL` temporary file, applies the requested or inherited regular-file mode otherwise `0o600`, fsyncs, then replaces the target; `fsync_dir` fsyncs the parent and only suppresses `EINVAL`/`EOPNOTSUPP`. `locked` opens the sidecar with `O_NOFOLLOW` and raises `LockBusy` only for a non-blocking lock held elsewhere.
- `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, and `omp-plugin/scripts/harness_drift.py`: outputs are sorted JSON. Unparseable Python files contribute a module node but no edges in `graphify_lite.py`; unreadable or missing sources become structural blockers in `handoff_packet.py`; `harness_drift.py` inventories missing trees as empty and its diff exits 0.

## Connections

- All files use the standard library only in the shown imports. `omp-plugin/scripts/duet_ultrathink.py` and `omp-plugin/scripts/fanout_dispatch.py` insert their own directory into `sys.path` and import `fsio`.
- `omp-plugin/scripts/duet_ultrathink.py` invokes either `bin/ultrathink-duet` or `bin/run-bun` with `hooks/uplift.ts`, passing the prompt through stdin or a JSON payload, and polls runner `start`/`status`/`resume`/`result` commands.
- `omp-plugin/scripts/fanout_dispatch.py` loads sibling modules `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains`, lazily loads `dispatch_events`, and executes manifest `verify` strings with `shell=True` in separate process groups.
- `omp-plugin/scripts/graphify_lite.py` reads Python source with `ast`; `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` and phase `*.md` files; `omp-plugin/scripts/harness_drift.py` hashes `SKILL.md` and `agents/` files with SHA-256.

## Review notes

- Check changes to `omp-plugin/scripts/fsio.py` for mode handling, temporary-file cleanup, symlink behaviour, and `fsync_dir` error propagation, since other writers rely on replacement semantics.
- Check `omp-plugin/scripts/duet_ultrathink.py` marker reuse, `COLLECT_SECONDS` ageing, polling deadlines, held-run single resume, and degraded-plan handling.
- Check `omp-plugin/scripts/fanout_dispatch.py` digest and fanout-unit binding, `--accept-unverified` paths, terminal-run rejoin handling, timeout and process-group reaping, and abort cleanup that transitions recorded runs to `failed`.
- Check `omp-plugin/scripts/fair_queue.py` deficit and cursor persistence across chunked drains, since service order and lag bounds depend on both.
- Check deterministic ordering, duplicate-id handling, and external-import resolution in `omp-plugin/scripts/graphify_lite.py`; heading classification and de-duplication in `omp-plugin/scripts/handoff_packet.py`; and subtree normalisation in `omp-plugin/scripts/harness_drift.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fair_queue.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
