<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/21)","sourcesHash":"8ba8b8aa0d491ca89ac6540cf92ef73481934473f258604d7c86586a9b2c6449","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/continuum_adapter.py","omp-plugin/scripts/continuum_bridge.mjs","omp-plugin/scripts/continuum_publish.py"]} -->
# omp-plugin/scripts (4/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides conformance testing for the Core lifecycle register, a deterministic planner for `AGENTS.md` learning edits, and mirroring of local run state onto the Continuum kernel.

## Interface

- `omp-plugin/scripts/conformance_harness.py` is a CLI (`--self-test`, `--only REG-XX`, `--report PATH`, `--keep-scratch`) and library surface (`run_cli`, `Ctx`, `Tester`, `CaseResult`, `run_case`, `main`, `CASES` for `REG-01`–`REG-30`, `tree_snapshot`, `load_module`, `canonical_event_json`, `forged_source_event`). It drives `runner.py`, `agentic_verify.py`, and `fanout_dispatch.py` as subprocesses and loads `lifecycle_fsm.py` and `dispatch_events.py` in-process via `Ctx.module`.
- `omp-plugin/scripts/continual_learning.py` exports `plan_edits`, `apply_proposed_edits`, and `run_plan`, plus a CLI reading JSON from `--input`/stdin with `--agents-md` override and `--self-test`; `main` prints the plan JSON to stdout.
- `omp-plugin/scripts/continuum_adapter.py` exports the mapping helpers `kernel_event_for`, `sanitise`, `graph_id`, `node_id_for`, and the mirror API `mirror_dispatch`, `mirror_transition`, `mirror_park`, `flush_outbox`, `continuum_state_for_run`, `resume_blocked_run`, `seed_receipt`, `node_state`, `board`, and `drive_event`, raising only `BridgeError`/`UnavailableError` internally.
- `omp-plugin/scripts/continuum_bridge.mjs` is a Node CLI with modes `ensure-schema`, `seed-receipt`, `create`, `step`, `state`, and `board`; `omp-plugin/scripts/continuum_publish.py` is invoked as `continuum_publish.py <​subject> <​json-file>` and prints the JetStream ack.

## Contracts

- The harness encodes its own expectation model (`STATES`, `TRANSITIONS`, `LEGAL_EDGES`, `TRANSITION_EXIT`) and records any divergence as `FAIL`; exceptions inside a case become a harness-error `FAIL`, `NotRun` becomes `NOT-RUN`, and `main` exits `0` (no failures), `1` (any `FAIL`), or `2` (usage/setup error). `run_cli` kills the whole process group on timeout and raises `TimeoutError` rather than fabricating an exit code.
- The harness isolates cases in throwaway directories, plants fixture playbooks with `O_EXCL|O_NOFOLLOW` after rejecting absolute, `..`, or symlinked legs, and caps `tree_snapshot` hashing at 16 MiB per file. `Ctx.module` keeps a single canonical instance per module name and rebinds references to a purged conflicting instance.
- `plan_edits` processes rows in order with first-match skips: `empty`, then `unsourced`, then `duplicate` (against the text or an earlier proposed row), then `anchor-missing`; malformed rows raise `ValueError`, the CLI exits `2` on malformed input, and `0` even when rows are skipped. `apply_proposed_edits` replaces the first line equal to `anchor_line` and raises `ValueError` if it is absent.
- In `omp-plugin/scripts/continuum_adapter.py`, `kernel_event_for` raises `ValueError` outside the C1 vocabulary and returns `noop` for `verifying` edges; `mirror_dispatch`/`mirror_transition`/`mirror_park` return result dicts instead of raising, distinguishing `disabled`, `unavailable`, `refused`, and `outboxed`. `LAND` requires a verdict passing `_verdict_errors` (result `pass`, at least one check, exactly one evidence form per check). `flush_outbox` replays in order, stops at the first failure keeping that entry and all later ones, and drops only malformed lines.
- In `omp-plugin/scripts/continuum_bridge.mjs`, `step` exits `3` with a `refused` payload when the actor history does not grow or a `LAND` evidence ref does not resolve to a passing receipt, checks snapshot identity before and after commit, and publishes only after the transition-plus-snapshot batch succeeds. `seedReceipt` refuses to overwrite an existing receipt id with different contents.

## Connections

- The harness depends on the sibling CLIs, on `registry/tools.json` one directory above the scripts, and only on the Python standard library; fan-out cases plant playbook files inside the scratch repo.
- `omp-plugin/scripts/continual_learning.py` depends only on the standard library and on JSON input of the shape `{agents_md_text, learning_rows: [{fact, source_ref, anchor?}]}`.
- `omp-plugin/scripts/continuum_adapter.py` shells out to `node` running `omp-plugin/scripts/continuum_bridge.mjs`, gated by `_plane_unavailable` checks (bridge file, `node`, kernel package, `bendsql`, password file, publisher, publisher Python) and configured by `CONTINUUM_MIRROR`, `CONTINUUM_GRAPH`, and `CONTINUUM_BRIDGE_TIMEOUT_S`; its outbox lives at `.gsd/_continuum/outbox.jsonl` under the repo.
- `omp-plugin/scripts/continuum_bridge.mjs` imports `xstate` and the kernel machine from `CONTINUUM_KERNEL_PACKAGE`, runs SQL through `bendsql` against Databend, and delegates publishing to `omp-plugin/scripts/continuum_publish.py`, which requires the `nats` package and reads its token from `CONTINUUM_NATS_TOKEN_FILE` or the NATS server config.

## Review notes

- Check that the harness expectation model, exit-code tables, and case count stay independent of the code under test, and that any new case is registered in `CASES` and never silently skipped.
- Check that scratch, symlink, and snapshot-cap logic in the harness still refuses escapes and cannot follow planted links or block on non-regular files.
- Check that `plan_edits` skip precedence, duplicate detection, and anchor handling preserve idempotency: applying a plan and re-running must propose zero edits.
- Check that adapter changes preserve the `disabled`/`unavailable`/`refused`/`outboxed` distinctions, the in-order `flush_outbox` stop-on-failure behaviour, and lossless slugging in `node_id_for` and receipt ids.
- Check that bridge changes keep evidence resolution before the actor step, the optimistic-concurrency snapshot checks, and credentials out of `argv`; check that `continuum_publish.py` never prints the token.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/continuum_adapter.py`
- `omp-plugin/scripts/continuum_bridge.mjs`
- `omp-plugin/scripts/continuum_publish.py`
