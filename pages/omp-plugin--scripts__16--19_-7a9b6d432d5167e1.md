<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/19)","sourcesHash":"a662089fcaefa10ee61abb76d7a972aeea1ef60a305b2f8e469d7fa3739b4ce1","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (16/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides spawn adapters for subagents and opt-in consumers that query or record to the Substrate from Core flow seams.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, `KINDS`, `STATUSES`, and `DEFAULT_TIMEOUT_S`. Its CLI is `run --kind --prompt [--timeout] [--skill]... [--run-id] [--model]` or `--self-test`; `main` prints the result as JSON.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` (`call`, `degrade`, `from_env`, `configured`), `SubstrateError`, `Answer`, and `resolve_bearer`. Its CLI is `call TOOL [--args JSON]` or `--self-test`.
- The remaining modules export seam functions called through their own `--self-test` entry points or by an external runner not shown here: `enabled`/`check_seam` in `omp-plugin/scripts/substrate_health.py`, `omp-plugin/scripts/substrate_phase_entry.py`, `omp-plugin/scripts/substrate_programme.py`, `omp-plugin/scripts/substrate_replay.py` (`audit_seam`), and `omp-plugin/scripts/substrate_subgraph.py`; `declare_seam`, `check_seam`, `hold_reasons`, and `dep_question` in `omp-plugin/scripts/substrate_dependencies.py`; `changed_files`, `advise`, `record`, `advice_seam`, and `record_seam` in `omp-plugin/scripts/substrate_diff_risk.py`; `failure_class`, `preflight`, `check_seam`, and `record_failure` in `omp-plugin/scripts/substrate_failures.py`; `mode`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer` in `omp-plugin/scripts/substrate_precedent.py`; `capture` and `report` in `omp-plugin/scripts/substrate_receipt.py`; `shortfall`, `finding_args`, and `record_run` in `omp-plugin/scripts/substrate_verdicts.py`.

## Contracts

- `run_subagent` raises `SubagentRunnerError` for an invalid kind, blank prompt, non-sequence or blank `skills`, missing/non-finite/non-positive `timeout_s`, blank `run_id`/`model`, a non-callable executor or `cancel_event` without callable `is_set()`, and for `swarm`/`gsd-core` without an injected executor. Executor exceptions and malformed returns are mapped into the result rather than raised, except `CancelledError` maps to `cancelled` and `TimeoutError`/`subprocess.TimeoutExpired` maps to `timeout`.
- `run_subagent` returns a dict built by `_result`; executor string returns become `ok`, missing `status` defaults to `ok`, non-string `output`, invalid `status`, or non-string-list `evidence` become `error`. It polls a daemon thread against the deadline and checks `cancel_event` before dispatch and while waiting, returning `timeout` or `cancelled` with empty output and evidence in those paths.
- `omp_print_executor` validates its inputs, builds `omp -p --no-session [--model M] -- <​prompt>`, maps subprocess timeout to `timeout` and non-zero exit to `error`, and raises `SubagentRunnerError` when the `omp` binary is missing. It accepts `skills` but does not forward them in `argv`.
- `SubstrateClient.configured` is false without a bearer, without a host, or unless the scheme is `https` or `http` with a loopback host as determined by `_is_loopback`. `call` raises `SubstrateError` when unconfigured, on HTTP errors, transport errors, oversized replies, unparseable bodies, missing matching JSON-RPC `id`, JSON-RPC errors, or `isError` results. `degrade` catches `SubstrateError` from `call` and returns `Answer(ok=False, degraded=True)`; an unconfigured client returns reason `substrate-not-configured` without calling.
- Consumer modules gate on their environment flag: most require the trimmed lower-case value `on`; `omp-plugin/scripts/substrate_precedent.py` requires `advise` or `apply`; `omp-plugin/scripts/substrate_receipt.py` accepts `1`, `true`, `yes`, or `on`. When off, seam functions return `None` (or `{"status": "off"}` for `record_failure`/`record_run`) and make no `degrade` call. When on but a required graph, node, programme, or subgraph name is blank, they return `unbound` without calling.
- `omp-plugin/scripts/substrate_health.py` returns `halt` only from a non-degraded `loop_health` halt/convergence or an exceeded `loop_budget`; degraded answers contribute `unknown`, and `halt` takes precedence over `unknown`. `omp-plugin/scripts/substrate_dependencies.py` returns `held` only when the reply's `held` is `True`, and filters out dependencies whose status is `met`. `omp-plugin/scripts/substrate_replay.py` keeps the stored baseline on `drift`, moves it on `baseline`/`advanced`, and writes `.gsd/substrate-replay.json` only when the kept entry changes. `omp-plugin/scripts/substrate_receipt.py` runs `_send` on a daemon thread joined for `TIMEOUT_S` and suppresses exceptions in `report`.

## Connections

- All shown modules use the Python standard library. The Substrate consumers insert their own directory into `sys.path` and import `substrate_client`; `omp-plugin/scripts/substrate_receipt.py` imports it lazily inside `_send`.
- `omp-plugin/scripts/substrate_client.py` builds one JSON-RPC `tools/call` POST per `call`, refuses redirects via `_RefuseRedirects`, and bypasses proxies only for loopback hosts in `_urlopen`. `resolve_bearer` checks the per-surface token variable, then `SUBSTRATE_TOKEN`, then `SUBSTRATE_TOKEN_FILE`, then the per-surface file under the tokens directory.
- `omp-plugin/scripts/substrate_diff_risk.py` runs `git diff --numstat -z HEAD` and `git status --porcelain -z` via `subprocess`. `omp-plugin/scripts/subagent_runner.py` runs the executor on a `threading.Thread` and, for the default `task` executor, `omp` via `subprocess.run`.

## Review notes

- Check that any new kind, status, env flag, or tool name updates validation, the result/verdict shape, and the module's `_self_test` coverage together.
- Check that timeout and cancellation changes preserve the distinction between input refusal (raised `SubagentRunnerError`, CLI exit 2 in `omp-plugin/scripts/subagent_runner.py`), executor-reported status, thread-deadline `timeout`, and `cancel_event` cancellation.
- Check that bearer handling in `omp-plugin/scripts/substrate_client.py` still avoids including the token in raised messages, that redirect refusal and loopback proxy bypass remain intact, and that reply size and RPC-id matching are not weakened.
- Check that degraded answers in consumers still resolve to `unavailable`/`unknown` rather than a blocking verdict, except where the code explicitly derives `halt`, `held`, `binding`, or a recorded outcome from a non-degraded reply.
- Check truncation and filtering limits when changing inputs: `MESSAGE_MAX` in `omp-plugin/scripts/substrate_failures.py`, `FILES_MAX` in `omp-plugin/scripts/substrate_diff_risk.py`, string slicing in `omp-plugin/scripts/substrate_precedent.py`, and summary/ref caps in `omp-plugin/scripts/substrate_verdicts.py`.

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
