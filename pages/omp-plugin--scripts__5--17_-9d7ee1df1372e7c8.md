<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/17)","sourcesHash":"141986cfa4eb61923c17134b76a23f62459f271d03669d66fdf6ba24a607db30","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh"]} -->
# omp-plugin/scripts (5/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides command-line tools and shared helpers for fan-out dispatch, filesystem state, import-graph and drift reporting, handoff extraction, human-in-the-loop queueing, and skill installation.

## Interface

- `omp-plugin/scripts/fanout_dispatch.py`: CLI `plan`, `dispatch [--dry-run]`, `join [--accept-unverified]`, and `--self-test`; library functions `validate_assignment`, `resolve_binding`, `unit_workbooks`, `plan`, `dispatch`, `join`, `load_registry`, and exception `FanoutError`. `main` parses arguments, loads the registry, and dispatches to `plan`/`dispatch`/`join`.
- `omp-plugin/scripts/fsio.py`: `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy`; imported by `omp-plugin/scripts/fanout_dispatch.py` and `omp-plugin/scripts/hitl_queue.py`.
- `omp-plugin/scripts/graphify_lite.py`: CLI `build`, `query` (alias `status`), `diff`, `--self-test`; functions `module_id_for`, `build_graph`, `load_graph`, `query_graph`, `diff_graphs`.
- `omp-plugin/scripts/handoff_packet.py`: CLI with `--root`/`--repo`/positional path, `--phase N`, `--json`, `--dry-run`, `--self-test`; functions `extract_sections` and `build_packet`.
- `omp-plugin/scripts/harness_drift.py`: CLI `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, `--self-test`; functions `inventory` and `build_diff`.
- `omp-plugin/scripts/hitl_queue.py`: CLI `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, `--self-test`; functions `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `list_questions`, `pause`, `resume`, `open_questions`, and exception `HitlError`.
- `omp-plugin/scripts/install.sh`: Bash script run directly; links the skill and optionally installs Python dependencies.

## Contracts

- `omp-plugin/scripts/fanout_dispatch.py` validates unit ids against `^[a-z0-9][a-z0-9_-]{0,40}$`, requires non-empty unique ids/tasks, and raises `FanoutError` (exit 2) for usage errors. `plan` and `dispatch --dry-run` perform no writes. Real `dispatch` creates the fan-out directory with exclusive creation, returns 3 if it exists, rewrites the manifest after each recorded unit, and on exception transitions recorded runs to `failed` and marks the manifest `aborted`. `join` requires the manifest fan-out id to match results, validates verdicts before transitions, re-executes manifest `verify` predicates in workbook order without short-circuiting, and refuses units with missing/failing predicates, mismatched digests, or terminal non-`done` runs; already-`done` runs require a valid recorded verdict and matching fan-out/unit binding unless `--accept-unverified` applies to a record with neither binding field.
- `omp-plugin/scripts/fsio.py` `atomic_write` writes to an unpredictable `O_EXCL` temporary file, fsyncs, then replaces the target; a symlink at the target is replaced. `locked` uses `flock` on a sidecar opened with `O_NOFOLLOW`; non-blocking contention raises `LockBusy`.
- `omp-plugin/scripts/graphify_lite.py` emits sorted nodes/edges, collapses duplicate edges, emits external nodes for unresolved imports, omits external edges whose id collides with an internal module, and keeps unparsable files as nodes with no edges. `diff` exits 0 when node/edge sets are identical, 1 when different, 2 on error.
- `omp-plugin/scripts/handoff_packet.py` copies extracted lines verbatim after stripping markers, de-duplicates list sections preserving order, skips table rows, and returns exit 1 when required sections or phase directories are missing while still emitting the packet; exit 2 for missing root or `--phase <​ 1`.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` under `skills/` and regular files under `agents/`, compares SHA-256 hashes, and always exits 0 for a completed diff.
- `omp-plugin/scripts/hitl_queue.py` validates question shape and scope/option patterns, dedupes by the 16-hex `question_key`, validates the whole batch before appending, treats a same-option re-answer as idempotent and a different option as `already_answered_conflict`, refuses answer sources other than `human`/`substrate-precedent`, and returns exit 3 from `resume` while pending keys remain open. Malformed queue JSON raises `HitlError` (exit 2).
- `omp-plugin/scripts/install.sh` runs with `set -euo pipefail`, exits 1 if the destination exists and is not a symlink, otherwise replaces the link with `ln -sfn`; submodule and pip steps warn and continue on failure.

## Connections

- `omp-plugin/scripts/fanout_dispatch.py` loads siblings `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains` via `_load_sibling`, lazily loads `dispatch_events` in `_emit`, imports `fsio`, and calls `runner.select_tool`, `runner.dispatch`, `runner.find_run`, `runner.validate_verdict`, `runner.transition`, `runner._lock_holders`.
- `omp-plugin/scripts/hitl_queue.py` imports `fsio`, loads `phase_graph` for JSONL read/append, and optionally imports `substrate_precedent` for precedent decisions and mirroring; failures there return `None`/mode `off`.
- `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, and `omp-plugin/scripts/harness_drift.py` use only the standard library shown and read filesystem inputs.
- `omp-plugin/scripts/install.sh` depends on Bash, `git`, `readlink`, and optionally `python3`/pip with `${REPO_ROOT}/requirements.txt`.

## Review notes

- Check changes to digest/binding keys, `_PATH_TO_VERIFYING`, and predicate re-execution in `omp-plugin/scripts/fanout_dispatch.py` against terminal-state and re-join cases.
- Check `verify` list length handling for multi-workbook units and that verdict-author commands are never passed to `subprocess.Popen`.
- Check `atomic_write` mode handling and `locked` symlink behaviour in `omp-plugin/scripts/fsio.py` for any caller storing state.
- Check relative-import and longest-prefix resolution in `omp-plugin/scripts/graphify_lite.py`, heading classification order in `omp-plugin/scripts/handoff_packet.py`, subtree normalisation in `omp-plugin/scripts/harness_drift.py`, and lock scope around check-then-append in `omp-plugin/scripts/hitl_queue.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
