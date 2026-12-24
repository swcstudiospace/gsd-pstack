<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/16)","sourcesHash":"7462e5affb9bd32f08291be92b98658810411e601a95909aad6c522719b11820","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (13/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides subagent spawning adapters and opt-in consumers that query or record to the Substrate at Core phase seams.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `Executor`, `SubagentRunnerError`, `CancelledError`, `KINDS`, `STATUSES`, `DEFAULT_TIMEOUT_S`, `self_test`, and `main`. Its CLI is `run --kind --prompt [--timeout] [--skill]... [--run-id] [--model]` or `--self-test`.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `call`, `degrade`, `from_env`, and `configured`, plus `resolve_bearer`, `SubstrateError`, `Answer`, and `main`. Its CLI is `call TOOL [--args JSON]` or `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py` exports `enabled`, `graph_id`, `node_id`, `parse_targets`, `declare_all`, `declare_seam`, `check_seam`, `hold_reasons`, and `dep_question`.
- `omp-plugin/scripts/substrate_diff_risk.py` exports `enabled`, `changed_files`, `advise`, `record`, `advice_seam`, and `record_seam`, with `GATE = "phase-audit"` and `FILES_MAX = 500`.
- `omp-plugin/scripts/substrate_failures.py` exports `enabled`, `graph_id`, `node_id`, `failure_class`, `preflight`, `check_seam`, and `record_failure`.
- `omp-plugin/scripts/substrate_health.py` exports `enabled`, `graph_id`, `seam_check`, `check_seam`, and `halt_question`.
- `omp-plugin/scripts/substrate_phase_entry.py` exports `enabled`, `graph_id`, `node_id`, `fetch_brief`, and `check_seam`.
- `omp-plugin/scripts/substrate_precedent.py` exports `mode`, `graph_id`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`.
- `omp-plugin/scripts/substrate_programme.py` exports `enabled`, `programme_id`, `fetch_summary`, and `check_seam`.
- `omp-plugin/scripts/substrate_replay.py` exports `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam`.
- `omp-plugin/scripts/substrate_subgraph.py` exports `enabled`, `subgraph_name`, `graph_id`, `compose`, and `check_seam`.
- `omp-plugin/scripts/substrate_verdicts.py` exports `enabled`, `shortfall`, `finding_args`, and `record_run`.
- All substrate consumer modules expose `main` handling only `--self-test`; without it they print usage and return `2`.

## Contracts

- `run_subagent` validates that `kind` is in `KINDS`, `prompt` is a non-empty string, `skills` is a sequence of non-empty strings, `timeout_s` is a finite number greater than `0`, and optional `run_id`, `model`, `cancel_event`, and `executor` have the shapes checked in code. Violations raise `SubagentRunnerError`.
- `run_subagent` returns a dict built by `_result` with keys `kind`, `status`, `output`, `evidence`, `error`, `duration_s`, `skills`, and `run_id`. Executor exceptions are mapped to `error`, `timeout`, or `cancelled` results; executor return values with invalid status, non-string output, invalid evidence, or non-string error are mapped to an `error` result.
- Kinds `swarm` and `gsd-core` raise `SubagentRunnerError` when no executor is injected. Without an executor, kind `task` uses `omp_print_executor`, which builds `["omp", "-p", "--no-session"]`, appends `--model` when set, and appends the prompt.
- `run_subagent` runs the executor on a daemon thread, joins it in increments up to the deadline, polls `cancel_event.is_set()` while waiting, and returns `timeout` or `cancelled` results on those paths. A pre-set `cancel_event` returns `cancelled` before the thread is started.
- `SubstrateClient.configured` is true only when the URL starts with `http:​//` or `https:​//` and a bearer is present. `call` raises `SubstrateError` when not configured, on HTTP or transport errors, on oversized or unparseable bodies, on a missing matching JSON-RPC reply, on a JSON-RPC `error`, or when the result has `isError` set.
- `SubstrateClient.degrade` returns `Answer(False, None, True, "substrate-not-configured")` when unconfigured and converts `SubstrateError` from `call` into a degraded `Answer`; a successful call returns `Answer(True, reply, False, None)`.
- Each substrate consumer returns `None` from its seam function when its enabling environment variable is not `on` after trimming and lower-casing, except `substrate_precedent.py`, where `mode` returns `advise` or `apply` and otherwise `off`. Missing required graph, node, programme, or subgraph identifiers produce `unbound` results without constructing a default client call in the code paths shown.
- Consumer functions that receive a non-`ok` degraded answer return `unavailable` with the answer's reason, except `substrate_health.py:seam_check`, which records unavailable tools as `unknown` reasons and still evaluates the other tool.

## Connections

- `omp-plugin/scripts/subagent_runner.py` imports only the standard library modules shown and invokes `subprocess.run` by default through `omp_print_executor` unless `run_fn` or an executor is injected.
- `omp-plugin/scripts/substrate_client.py` builds one JSON-RPC `tools/call` POST per `call` using `urllib.request`, increments request ids per client instance, and reads configuration from environment variables including `SUBSTRATE_MCP_URL`, `SUBSTRATE_SURFACE`, token variables, `SUBSTRATE_TOKEN_FILE`, and `SUBSTRATE_TOKENS_DIR`.
- Every other module listed inserts its own directory into `sys.path` and imports `substrate_client`; consumers call `client.degrade` with tool names `loop_dependency_declare`, `loop_dependencies`, `diff_risk`, `diff_risk_record`, `failure_preflight`, `failure_record`, `loop_health`, `loop_budget`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, `loop_replay`, `subgraph_instantiate`, `verdict_record`, and `verdict_trace`, or construct `SubstrateClient.from_env` when no client is passed.
- `omp-plugin/scripts/substrate_diff_risk.py` runs `git diff --numstat HEAD` and `git status --porcelain` through `subprocess.run` in `changed_files`.
- `omp-plugin/scripts/substrate_replay.py` reads and writes `root / Path(".gsd") / "substrate-replay.json"` through `load_store` and `save_store`.

## Review notes

- Check changes to `COMMON_RESULT_KEYS`, `_result`, and `_interpret_executor_value` together, since result shape, executor coercion, and status mapping are coupled.
- Check timeout and cancellation changes against the daemon-thread join loop in `run_subagent`; the code returns a `timeout` result while the worker thread may still be running.
- Check any new consumer against the pattern of returning `None` when disabled, `unbound` when required identifiers are missing, and `unavailable` when `degrade` is not `ok`.
- Check environment variable names and values exactly, including the `on` comparison and the `advise`/`apply` modes in `omp-plugin/scripts/substrate_precedent.py`.
- Check `resolve_bearer` ordering and `SubstrateClient.call` error construction when changing configuration or wire handling, since several error strings are built from tool name, status code, exception type, or truncated payload fields.
- Check parsing boundaries: `parse_targets` regexes and skipped malformed entries, `_numstat_line` rename handling, `failure_class` first-match keyword order, `compare` baseline movement on `advanced` versus `drift`, and `_lacks_of` truncation handling in `omp-plugin/scripts/substrate_verdicts.py`.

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
- `omp-plugin/scripts/substrate_replay.py`
- `omp-plugin/scripts/substrate_subgraph.py`
- `omp-plugin/scripts/substrate_verdicts.py`
