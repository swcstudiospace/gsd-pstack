<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/21)","sourcesHash":"6240438e08df72cfd3dd0c7273e5c0a86fb0d4dbb3262cff8463bfe3151abaf0","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py","omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py"]} -->
# omp-plugin/scripts (17/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase steers pooled and stacked work, resolves skill chains, spawns subagents, and queries or records to the Substrate service.

## Interface

`omp-plugin/scripts/session_steer.py` exports `steer`, `plan_from_stack`, `make_alternatives`, `record`, `explain`, `normalise_policy`, and `SteerError`; its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`. It returns per-unit decisions with `action`, `reason_codes`, `rationale`, `worker`, `fresh_worker`, `alternatives`, `evidence`, `override`, and `progress`, plus a session `verdict`.

`omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `resolve`, `run_chain`, `chosen_entries`, `render_tool_refs`, and `ChainError`; its CLI provides `check`, `resolve`, `run`, and `--self-test`.

`omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, and `CancelledError`. `run_subagent` returns the fixed keys `kind`, `status`, `output`, `evidence`, `error`, `duration_s`, `skills`, and `run_id`.

`omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `call`, `degrade`, `configured`, and `from_env`, plus `resolve_bearer`, `Answer`, and `SubstrateError` with `payload`.

`omp-plugin/scripts/substrate_dependencies.py`, `omp-plugin/scripts/substrate_diff_risk.py`, and `omp-plugin/scripts/substrate_failures.py` export seam functions such as `declare_seam`, `check_seam`, `advice_seam`, `record_seam`, `preflight`, and `record_failure`; their CLIs only implement `--self-test`.

## Contracts

`omp-plugin/scripts/session_steer.py` raises `SteerError` for invalid policy keys or ranges, plan shape, duplicate or malformed unit ids, unknown result units, invalid attempts, and malformed overrides. Overrides for unknown units and pins to non-registry tools become `refused` decisions. A `resume` override does not clear a session halt when the breaker is `open`.

`omp-plugin/scripts/skill_chains.py` collects validation findings rather than stopping at the first one, covering unknown keys, missing fields, duplicate ids, precedence ties, unresolvable skills or workbooks, chain cycles, and depth over `max_depth`. `run_chain` maps failures to exit codes 1–6 by category.

`omp-plugin/scripts/subagent_runner.py` raises `SubagentRunnerError` for invalid `kind`, `prompt`, `skills`, `timeout_s`, `run_id`, `model`, `cancel_event`, or `executor`, and for `swarm` or `gsd-core` without an injected executor. Executor exceptions and malformed return values are converted to `error`, `timeout`, or `cancelled` results. Timeout and cancellation are enforced by polling a daemon thread joined in 0.05-second increments.

`omp-plugin/scripts/substrate_client.py` raises `SubstrateError` for unconfigured clients, HTTP errors, transport errors, oversized replies, unparseable bodies, missing matching JSON-RPC replies, JSON-RPC errors, and tool results flagged `isError`. `degrade` catches `SubstrateError` and returns `Answer(ok=False, degraded=True)`.

The three Substrate consumers return `None` or an `off` status when their enabling environment variable is not `on`, and convert degraded answers to `unavailable` or equivalent statuses instead of raising through their seam functions.

## Connections

`omp-plugin/scripts/session_steer.py` dynamically loads sibling modules `memory_fabric`, `workflow_stack`, `suite_route`, and `fanout_dispatch`. `omp-plugin/scripts/skill_chains.py` dynamically loads `superpowers_overlay.py` and reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`. `omp-plugin/scripts/subagent_runner.py` invokes `omp -p --no-session` via `subprocess` for the default `task` executor. The Substrate consumers import `substrate_client` after inserting their own directory into `sys.path`; `omp-plugin/scripts/substrate_diff_risk.py` also runs `git diff` and `git status`. `omp-plugin/scripts/substrate_client.py` posts JSON-RPC via `urllib` and reads bearer tokens from environment variables or token files.

## Review notes

Check that changes to `steer` preserve sort order by wave and input order, worker-slot accounting, `_blocker` handling for sequential waves versus same-tool predecessors in pool mode, and the `fresh_worker` allocation that excludes the previous worker except for single-slot pools. Verify that `record` still skips `wait` decisions and that `_compact` and `_clip` bound recorded text.

For `omp-plugin/scripts/skill_chains.py`, check precedence selection, chain expansion order, and that `validate` and `run_chain` apply the same cycle and depth rules. For `omp-plugin/scripts/subagent_runner.py`, verify every return path produces exactly `COMMON_RESULT_KEYS` and that timeout, pre-dispatch cancellation, and executor-raised `CancelledError` remain distinct. For `omp-plugin/scripts/substrate_client.py`, check bearer resolution order, loopback and scheme checks in `configured`, redirect refusal, proxy bypass for loopback hosts, and that error strings are built without interpolating the bearer.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
- `omp-plugin/scripts/subagent_runner.py`
- `omp-plugin/scripts/substrate_client.py`
- `omp-plugin/scripts/substrate_dependencies.py`
- `omp-plugin/scripts/substrate_diff_risk.py`
- `omp-plugin/scripts/substrate_failures.py`
