<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/19)","sourcesHash":"7580cba162131e5f1ee8fd547dec74dde8818958a26643b7e68f717ed052fbac","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/continuum_adapter.py","omp-plugin/scripts/continuum_bridge.mjs","omp-plugin/scripts/continuum_publish.py"]} -->
# omp-plugin/scripts (4/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides differential conformance testing for lifecycle tooling, deterministic planning of `AGENTS.md` learning edits, and mirroring of local run state to the continuum ledger.

## Interface

`omp-plugin/scripts/conformance_harness.py` exports `main()` with `--self-test`, `--only`, `--report`, and `--keep-scratch`, driving cases `REG-01`–`REG-30` through `Ctx`, `Tester`, `run_cli()`, `tree_snapshot()`, and per-case `reg_*` functions. It invokes `runner.py`, `agentic_verify.py`, and `fanout_dispatch.py` as subprocesses and loads `lifecycle_fsm.py` and `dispatch_events.py` in-process via `Ctx.module()`.

`omp-plugin/scripts/continual_learning.py` exports `plan_edits()`, `apply_proposed_edits()`, `run_plan()`, and `main()`, reading JSON from `--input` or stdin, optionally overriding text with `--agents-md`, and supporting `--self-test`.

`omp-plugin/scripts/continuum_adapter.py` exports the mapping function `kernel_event_for()`, ID helpers `sanitise()`, `graph_id()`, and `node_id_for()`, bridge wrappers `seed_receipt()`, `node_state()`, and `board()`, and mirror APIs `mirror_dispatch()`, `mirror_transition()`, `mirror_park()`, `flush_outbox()`, `continuum_state_for_run()`, `resume_blocked_run()`, and `drive_event()`.

`omp-plugin/scripts/continuum_bridge.mjs` is a Node CLI with modes `ensure-schema`, `seed-receipt`, `create`, `step`, `state`, and `board`. `omp-plugin/scripts/continuum_publish.py` is invoked as `<​subject> <​json-file>` and prints only the publish acknowledgement.

## Contracts

`omp-plugin/scripts/conformance_harness.py` exits `0` when no case fails, `1` on any `FAIL`, and `2` on usage or setup errors. `REG-19` and `REG-20` raise `NotRun` and report `NOT-RUN`. `Tester.check()` accumulates failures without aborting the case, while unexpected exceptions in `run_case()` become `FAIL`. Each case uses a fresh scratch directory removed by `Ctx.cleanup()` unless `--keep-scratch` is set. `run_cli()` uses a 30-second default timeout, kills the process group on expiry, and raises `TimeoutError` rather than fabricating a CLI exit code. `tree_snapshot()` hashes at most 16 MiB per regular file and records symlinks, directories, and other file types without following symlinked directories. Model constants encode 7 states, terminal states `done`/`blocked`/`failed`, and transition exit codes `done=4`, `blocked=3`, `parked-hitl=3`.

`omp-plugin/scripts/continual_learning.py` processes rows in order, applying the first matching skip reason among `empty`, `unsourced`, `duplicate`, and `anchor-missing`, and returns `proposed_edits`, `skipped`, and `counts`. Non-object rows, non-string `fact`, and non-string non-null `source_ref`/`anchor` raise `ValueError`; malformed CLI input exits `2`, while a well-formed plan exits `0` even with skips. `apply_proposed_edits()` replaces the first matching anchor line and raises `ValueError` when the anchor is absent.

`omp-plugin/scripts/continuum_adapter.py` returns `{"mirrored": False, "disabled": True}` from mirror APIs when `CONTINUUM_MIRROR=0`. `kernel_event_for()` raises `ValueError` for unmapped states and returns a `noop` mapping for `verifying`-related and otherwise unmapped edges. Mirror functions catch bridge or plane exceptions and either return an outboxed result, an `unavailable` result, a replay error, or a `refused` result; `flush_outbox()` replays entries in order, drops malformed lines, stops at the first non-replayed entry, and preserves entries appended during replay. `_verdict_errors()` requires a verdict object with a leg, `result == "pass"`, at least one named check, and exactly one evidence form per check. `_replay()` returns `malformed` for structurally invalid outbox entries, including a `done` transition without a valid passing verdict.

`omp-plugin/scripts/continuum_bridge.mjs` rejects invalid node IDs not matching `<​graph>/<​node>`, exits `3` with a refusal object when `LAND` evidence does not resolve or the state machine does not grow history in `step`, and throws on sequence or snapshot concurrency conflicts after restore. `seedReceipt()` refuses to overwrite an existing receipt ID with different contents.

## Connections

`omp-plugin/scripts/conformance_harness.py` reads `omp-plugin/registry/tools.json`, selects the first name-sorted tool with exactly one safe playbook leg, and plants `PLAYBOOK_FIXTURE` bytes inside scratch repos for fan-out cases. `Ctx._plant_playbook()` rejects absolute or escaping legs, symlinked path components, non-directory components, and pre-existing targets, opening the file with `O_EXCL` and `O_NOFOLLOW` where available.

`omp-plugin/scripts/continuum_adapter.py` locates `omp-plugin/scripts/continuum_bridge.mjs` beside itself, derives the graph from `CONTINUUM_GRAPH` or the default `core-runs`, and stores queued mirrors under `.gsd/_continuum/outbox.jsonl` with an `flock`-protected lock file. Its `_plane_unavailable()` checks for the bridge file, `node`, the kernel package, `bendsql`, the password file, the publisher script, and the publisher Python, honoring environment overrides.

`omp-plugin/scripts/continuum_bridge.mjs` imports XState and the phase machine from `CONTINUUM_KERNEL_PACKAGE`, reads the Databend password from `CONTINUUM_PASS_FILE`, sends credentials to `bendsql` through environment variables rather than argv, and calls `omp-plugin/scripts/continuum_publish.py` to publish to JetStream. `omp-plugin/scripts/continuum_publish.py` extracts the NATS token from `CONTINUUM_NATS_TOKEN_FILE` or the authorization block of `CONTINUUM_NATS_CONF`, connects using `CONTINUUM_NATS_URL`, and imports `nats` inside `main()`.

## Review notes

When `omp-plugin/scripts/conformance_harness.py` changes, check the encoded `TRANSITIONS` table against the live runner table asserted in `REG-15`, keep `TRANSITION_EXIT` aligned with asserted CLI exit codes, preserve canonical module identity in `Ctx.module()`, and verify timeout handling still records partial output without inventing exit codes. Changes to fixture selection or planting must keep `_safe_leg()`, symlink rejection, and scratch-only writes intact.

When `omp-plugin/scripts/continual_learning.py` changes, preserve skip-reason precedence, input-order output, the exact `anchor_line\n- {fact}` proposed text, and the first-anchor replacement rule in `apply_proposed_edits()`.

When `omp-plugin/scripts/continuum_adapter.py` changes, verify every new state still resolves through `STATE_MAP` and `kernel_event_for()`, that `_slug()` keeps distinct raw IDs from colliding, that LAND paths still run `_verdict_errors()` before seeding a receipt, and that outbox replay still stops at the first failure instead of skipping to later entries.

When `omp-plugin/scripts/continuum_bridge.mjs` changes, check SQL escaping order in `esc()`, the `DELETE`-then-`INSERT` transition and snapshot batching, publish-after-commit ordering, and the snapshot-changed checks that reject stale writers. When `omp-plugin/scripts/continuum_publish.py` changes, confirm the token is still only passed to the NATS connection and never included in printed output.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/continuum_adapter.py`
- `omp-plugin/scripts/continuum_bridge.mjs`
- `omp-plugin/scripts/continuum_publish.py`
