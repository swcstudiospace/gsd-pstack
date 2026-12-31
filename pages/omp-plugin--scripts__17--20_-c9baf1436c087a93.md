<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/20)","sourcesHash":"a662089fcaefa10ee61abb76d7a972aeea1ef60a305b2f8e469d7fa3739b4ce1","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (17/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the spawn adapter for subagents and the opt-in consumers that exchange loop, gate, and run information with the Substrate service.

## Interface

`omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, `KINDS`, `STATUSES`, and `DEFAULT_TIMEOUT_S`; its CLI offers `run --kind --prompt` and `--self-test`. `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `call` and `degrade`, `Answer`, `SubstrateError`, and `resolve_bearer`. The remaining modules expose seam functions consumed by the Core flow: `check_seam` in `omp-plugin/scripts/substrate_dependencies.py`, `omp-plugin/scripts/substrate_health.py`, `omp-plugin/scripts/substrate_phase_entry.py`, `omp-plugin/scripts/substrate_programme.py`, and `omp-plugin/scripts/substrate_subgraph.py`; `advice_seam` and `record_seam` in `omp-plugin/scripts/substrate_diff_risk.py`; `check_seam` and `record_failure` in `omp-plugin/scripts/substrate_failures.py`; `audit_seam` in `omp-plugin/scripts/substrate_replay.py`; `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer` in `omp-plugin/scripts/substrate_precedent.py`; `record_run` in `omp-plugin/scripts/substrate_verdicts.py`; and `capture` and `report` in `omp-plugin/scripts/substrate_receipt.py`. Each module also provides a `--self-test` entry point except `omp-plugin/scripts/substrate_receipt.py`, which has none in the source shown.

## Contracts

`run_subagent` validates kind, prompt, skills, timeout, `run_id`, `model`, `cancel_event`, and executor before dispatch, raising `SubagentRunnerError` on violations; host-routed kinds `swarm` and `gsd-core` without an injected executor also raise. Executor exceptions and malformed returns become result dicts with status `error`, `timeout`, or `cancelled`, and the executor runs on a daemon thread joined against the timeout with `cancel_event` polled at 0.05s intervals. `SubstrateClient.call` raises `SubstrateError` for unconfigured clients, HTTP errors, transport failures, oversized replies, JSON-RPC errors, and `isError` tool results; `degrade` catches `SubstrateError` and returns `Answer(ok=False, degraded=True)`. Consumer seams return `None` and make no client call when their enabling environment variable is not `on` (trimmed, case-insensitive), and return an `unbound` verdict without calling when a required graph, node, programme, or subgraph identifier is missing. `omp-plugin/scripts/substrate_health.py` returns `halt` only from explicit halt advice, stalled/churning/exhausted convergence, or an exceeded budget; degraded answers produce `unknown`. `omp-plugin/scripts/substrate_replay.py` moves its stored baseline on `baseline` and `advanced` but keeps it on `drift`. `omp-plugin/scripts/substrate_receipt.py` clamps duration to `[0, MAX_DURATION_MS]`, hashes canonical JSON of prompt (plus tool when selection is explicit), and `report` joins a daemon sender thread for at most `TIMEOUT_S` seconds.

## Connections

All `substrate_*` consumers except `omp-plugin/scripts/substrate_receipt.py` insert their own directory into `sys.path` and import `substrate_client` at module load; `omp-plugin/scripts/substrate_receipt.py` imports it lazily inside `_send`. `SubstrateClient` speaks JSON-RPC `tools/call` over one POST per call using `urllib`, refusing redirects and bypassing proxies for loopback hosts. Tool names used include `loop_health`, `loop_budget`, `loop_dependency_declare`, `loop_dependencies`, `diff_risk`, `diff_risk_record`, `failure_preflight`, `failure_record`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, `loop_replay`, `subgraph_instantiate`, `verdict_record`, `verdict_trace`, and `events_emit`. `omp-plugin/scripts/substrate_diff_risk.py` also shells out to `git diff --numstat -z HEAD` and `git status --porcelain -z`, `omp-plugin/scripts/substrate_replay.py` reads and writes `.gsd/substrate-replay.json` under a caller-supplied root, and `omp_print_executor` runs `omp -p --no-session [--model M] -- <​prompt>` via `subprocess.run`.

## Review notes

Check that any new consumer keeps the off/unbound/degraded paths call-free or verdict-only and does not turn a degraded `Answer` into a blocking status. Verify changes to validation in `run_subagent` preserve the frozen result key set built by `_result` and that executor `status`/`error` coercion in `_interpret_executor_value` still rejects non-string output and non-string-list evidence. In `omp-plugin/scripts/substrate_client.py`, check `configured` still requires a bearer plus https or loopback http, that error paths still avoid embedding the bearer, and that SSE and plain-JSON replies still match on RPC id. For `omp-plugin/scripts/substrate_precedent.py`, confirm `apply_option` still requires a binding decision and a normalised label match, and for `omp-plugin/scripts/substrate_verdicts.py`, confirm the ref derivation, `_lacks_of` truncation handling, and fix/rereview ordering are unchanged in effect.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/subagent_runner.py`
- `omp-plugin/scripts/substrate_client.py`
- `omp-plugin/scripts/substrate_dependencies.py`
- `omp-plugin/scripts/substrate_diff_risk.py`
- `omp-plugin/scripts/substrate_failures.py`
- `omp-plugin/scripts/substrate_health.py`
- `omp-plugin/scripts/substrate_phase_entry.py`
- `omp-plugin/scripts/substrate_precedent.py`
- `omp-plugin/scripts/substrate_programme.py`
- `omp-plugin/scripts/substrate_receipt.py`
- `omp-plugin/scripts/substrate_replay.py`
- `omp-plugin/scripts/substrate_subgraph.py`
- `omp-plugin/scripts/substrate_verdicts.py`
