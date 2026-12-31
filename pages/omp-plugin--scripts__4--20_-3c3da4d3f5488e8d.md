<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/20)","sourcesHash":"8ba8b8aa0d491ca89ac6540cf92ef73481934473f258604d7c86586a9b2c6449","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/continuum_adapter.py","omp-plugin/scripts/continuum_bridge.mjs","omp-plugin/scripts/continuum_publish.py"]} -->
# omp-plugin/scripts (4/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides a differential lifecycle conformance harness, a deterministic `AGENTS.md` edit planner, and adapters that mirror Core run state into the Continuum ledger.

## Interface

- `omp-plugin/scripts/conformance_harness.py`: CLI with `--self-test`, `--only REG-…`, `--report PATH`, `--keep-scratch`; `main()` runs `CASES` (`REG-01`–`REG-30`) via `run_case()`, `Ctx`, and `Tester`. Helpers include `run_cli()`, `tree_snapshot()`, `load_module()`, `canonical_event_json()`, and `forged_source_event()`. `Ctx` wraps `runner.py` (`dispatch`, `transition`, `status`), `agentic_verify.py`, and `fanout_dispatch.py` invocations.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits(agents_md_text, learning_rows)`, `apply_proposed_edits()`, and `run_plan()`; CLI reads JSON from `--input`/stdin, optionally overrides text with `--agents-md`, and supports `--self-test`.
- `omp-plugin/scripts/continuum_adapter.py`: `kernel_event_for()`, `mirror_dispatch()`, `mirror_transition()`, `mirror_park()`, `flush_outbox()`, `node_state()`, `board()`, `drive_event()`, `seed_receipt()`, `continuum_state_for_run()`, `resume_blocked_run()`, plus `STATE_MAP`, `C2_STATE_MAP`, `node_id_for()`, and `graph_id()`.
- `omp-plugin/scripts/continuum_bridge.mjs`: modes `ensure-schema`, `seed-receipt`, `create`, `step`, `state`, `board`; invoked by `continuum_adapter.py` through `node continuum_bridge.mjs …`.
- `omp-plugin/scripts/continuum_publish.py`: `continuum_publish.py <​subject> <​json-file>`, called by the bridge’s `publish()`.

## Contracts

- Harness exit codes are `0` (no `FAIL`; `NOT-RUN` allowed), `1` (any `FAIL`), `2` (usage/setup/report errors). `Tester.check()` accumulates failures without aborting a case; unexpected exceptions and CLI timeouts become `FAIL`, while `REG-19`/`REG-20` raise `NotRun`. Its encoded model has 7 states, 15 legal edges, terminal `done`/`blocked`/`failed`, and transition exits `done=4`, `blocked`/`parked-hitl=3`.
- `plan_edits()` processes rows in order with first-match skips: `empty`, `unsourced`, `duplicate`, `anchor-missing`; non-object rows or non-string `fact`/`source_ref`/`anchor` raise `ValueError`. Well-formed CLI input exits `0` even with skips; malformed input, missing text, or I/O errors exit `2`. `apply_proposed_edits()` raises `ValueError` if an anchor is absent.
- `kernel_event_for()` raises `ValueError` for unmapped states and returns `noop` for `verifying` edges and `verifying -> running`. Mirror functions return `disabled` when `CONTINUUM_MIRROR=0`, `refused` for machine/verdict refusals, `unavailable` for missing plane prerequisites, and otherwise queue failures via the outbox instead of raising; `_replay` mode suppresses re-queueing. `LAND` requires a passing verdict with at least one check carrying exactly one valid evidence form. `flush_outbox()` replays in order, drops malformed lines, stops at the first failure/refusal, and preserves entries appended during replay.
- The bridge validates node ids as `<​graph>/<​node>`, exits `3` with `{"refused":true,…}` on machine refusal or unresolvable `LAND` evidence, rejects receipt re-seeds with different contents, and checks snapshot sequence/raw equality around commits. `continuum_publish.py` raises `RuntimeError` when no NATS token is found.

## Connections

- The harness reads `omp-plugin/registry/tools.json`, plants playbook fixtures in per-case scratch repos, and drives `runner.py`, `agentic_verify.py`, `fanout_dispatch.py`, `lifecycle_fsm.py`, and `dispatch_events.py`.
- `continuum_adapter.py` shells out to `continuum_bridge.mjs`, which imports the kernel package, calls `bendsql`, applies `continuum_schema.sql`, and invokes `continuum_publish.py` for JetStream publishing. Configuration comes from `CONTINUUM_*` environment variables.

## Review notes

- Check that harness `TRANSITIONS`, exit codes, and canonical JSON remain in sync with the live runner and reducer, especially `Ctx.module()` identity/rebinding and `REG-15` restore logic.
- Review scratch isolation, symlink/`O_EXCL` playbook planting, process-group timeout handling, and snapshot hashing caps for bypasses or hangs.
- Verify `continual_learning.py` skip precedence, duplicate detection against both text and earlier proposals, and anchor handling; any change affects idempotency.
- For Continuum changes, test disabled/unavailable/refused/outboxed paths separately, outbox ordering under concurrent appends, slug collision handling, SQL escaping, snapshot concurrency guards, and that credentials/tokens are passed only via environment or files.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/continuum_adapter.py`
- `omp-plugin/scripts/continuum_bridge.mjs`
- `omp-plugin/scripts/continuum_publish.py`
