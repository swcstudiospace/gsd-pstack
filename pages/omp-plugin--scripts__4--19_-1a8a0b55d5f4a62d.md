<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/19)","sourcesHash":"8ba8b8aa0d491ca89ac6540cf92ef73481934473f258604d7c86586a9b2c6449","sourceSha":"684ed2eacd244924684db936f6ec454eb66cced3","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/continuum_adapter.py","omp-plugin/scripts/continuum_bridge.mjs","omp-plugin/scripts/continuum_publish.py"]} -->
# omp-plugin/scripts (4/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides differential conformance tests, a continual-learning edit planner, and the Continuum mirroring stack for Core run lifecycles.

## Interface

- `omp-plugin/scripts/conformance_harness.py`: CLI `--self-test`, `--only REG-xx`, `--report PATH`, `--keep-scratch`; exports `main`, `run_case`, `run_cli`, `Ctx`, `Tester`, `Proc`, `CaseResult`, and `CASES` mapping `REG-01`–`REG-30` to case functions. `Ctx` wraps `runner.py`, `agentic_verify.py`, and `fanout_dispatch.py` invocations and scratch-repo fixtures.
- `omp-plugin/scripts/continual_learning.py`: CLI `--input`, `--agents-md`, `--self-test`; exports `plan_edits`, `apply_proposed_edits`, `run_plan`, and `REASON_*` skip constants. It emits a JSON plan and writes no files itself.
- `omp-plugin/scripts/continuum_adapter.py`: exports `STATE_MAP`, `C2_STATE_MAP`, `kernel_event_for`, `node_id_for`, `mirror_dispatch`, `mirror_transition`, `mirror_park`, `flush_outbox`, `node_state`, `board`, `drive_event`, `seed_receipt`, `continuum_state_for_run`, and `resume_blocked_run`.
- `omp-plugin/scripts/continuum_bridge.mjs`: Node CLI modes `ensure-schema`, `seed-receipt`, `create`, `step`, `state`, and `board`, called by `continuum_adapter.py` through `node`.
- `omp-plugin/scripts/continuum_publish.py`: CLI `<​subject> <​json-file>` publishing bytes to JetStream and printing stream and sequence.

## Contracts

- Harness exit codes are `0` when no case fails, `1` for at least one `FAIL`, and `2` for usage or setup errors; `REG-19` and `REG-20` raise `NotRun` and report `NOT-RUN`. `Tester.check` accumulates failures without aborting the case, and `run_case` converts exceptions into `FAIL` with a traceback.
- The harness model encodes 7 states and 15 legal transitions, with terminal `done`/`blocked`/`failed`; transition exits are `4` for `done`, `3` for `blocked`/`parked-hitl`, otherwise `0` in asserted drive steps. `run_cli` uses a 30-second default timeout, kills the process group on expiry, merges partial output, and raises `TimeoutError` rather than fabricating an exit code.
- Scratch trees are per-case temporary directories; `tree_snapshot` hashes regular files up to 16 MiB, records symlink targets without following them, and avoids reading FIFOs. Playbook planting rejects absolute or `..` legs, symlinked components, and targets escaping the scratch repo, using `O_EXCL|O_NOFOLLOW`.
- `continual_learning.py` checks rows in order: `empty`, `unsourced`, `duplicate`, then `anchor-missing`; malformed input exits `2`, while skipped rows still exit `0`. Proposed `new_text` embeds the fact after its anchor line, and `apply_proposed_edits` raises `ValueError` when an anchor is absent.
- `continuum_adapter.py` returns `{"mirrored": False, "disabled": True}` when `CONTINUUM_MIRROR=0`; bridge failures are appended to `.gsd/_continuum/outbox.jsonl` except `UnavailableError`. Machine refusals return `refused` and are not outboxed. `flush_outbox` replays in order, drops only malformed lines, stops at the first failure, and preserves entries appended during replay. `LAND` requires a passing verdict validated by `_verdict_errors`.
- `continuum_bridge.mjs` exits `3` with a refusal payload when history does not grow or a `LAND` evidence reference does not resolve to a passing receipt; it checks snapshot sequence before and after commit. `seedReceipt` is a no-op only for identical existing content and otherwise throws. `continuum_publish.py` reads the NATS token from file or config and passes it only to the connection.

## Connections

- Harness depends on `runner.py`, `agentic_verify.py`, `fanout_dispatch.py`, `lifecycle_fsm.py`, `dispatch_events.py`, and `registry/tools.json` under `omp-plugin/registry/`; it imports sibling modules in-process through `Ctx.module` and spawns CLIs with `PYTHONDONTWRITEBYTECODE=1`.
- Adapter depends on `continuum_bridge.mjs`, which imports XState and machine definitions from `CONTINUUM_KERNEL_PACKAGE`, shells to `bendsql` for Databend SQL, and calls `continuum_publish.py` for NATS JetStream publishing.
- `continual_learning.py` is standard-library only; `continuum_publish.py` requires the external `nats` package.

## Review notes

- Check exit-code changes against every harness assertion, especially `3` versus `2` for gate refusals versus malformed input, and `4` for transitions into `done`.
- Check `Ctx.module` identity handling and `REG-15`, since duplicate `runner` module instances break drift detection.
- Check outbox ordering, malformed-line handling, and concurrent appends during `flush_outbox` rewrite.
- Check node/receipt ID slugging for collisions, verdict validation on both direct and replayed `LAND` paths, and bridge SQL escaping and snapshot concurrency checks.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/continuum_adapter.py`
- `omp-plugin/scripts/continuum_bridge.mjs`
- `omp-plugin/scripts/continuum_publish.py`
