<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/17)","sourcesHash":"9c0133094d1fe27677f33cb41cc7752a639f1864f04539bcb29d641f63492b37","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (14/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides a subagent spawn adapter and opt-in consumers that query or record to the Substrate at Core phase seams via a shared MCP-over-HTTP client.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, `Executor`, `KINDS`, `STATUSES`, `DEFAULT_TIMEOUT_S`, `self_test`, and `main`. Its CLI is `run --kind --prompt [--timeout] [--skill]... [--run-id] [--model]` and `--self-test`. Within the given sources, only `main` and `self_test` call `run_subagent`.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `call(tool, arguments)` and `degrade(tool, arguments)`, plus `resolve_bearer`, `SubstrateError`, `Answer`, `DEFAULT_URL`, `DEFAULT_SURFACE`, `DEFAULT_TIMEOUT_S`, and `MAX_BODY_BYTES`. Its CLI is `call TOOL [--args JSON]` and `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py` exports `enabled`, `graph_id`, `node_id`, `parse_targets`, `declare_all`, `declare_seam`, `check_seam`, `hold_reasons`, and `dep_question`.
- `omp-plugin/scripts/substrate_diff_risk.py` exports `enabled`, `changed_files`, `advise`, `record`, `advice_seam`, and `record_seam`, with `GATE = "phase-audit"` and `FILES_MAX = 500`.
- `omp-plugin/scripts/substrate_failures.py` exports `enabled`, `graph_id`, `node_id`, `failure_class`, `preflight`, `check_seam`, and `record_failure`, with `MESSAGE_MAX = 240`.
- `omp-plugin/scripts/substrate_health.py` exports `enabled`, `graph_id`, `seam_check`, `check_seam`, and `halt_question`.
- `omp-plugin/scripts/substrate_phase_entry.py` exports `enabled`, `graph_id`, `node_id`, `fetch_brief`, and `check_seam`.
- `omp-plugin/scripts/substrate_precedent.py` exports `mode`, `graph_id`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`.
- `omp-plugin/scripts/substrate_programme.py` exports `enabled`, `programme_id`, `fetch_summary`, and `check_seam`.
- `omp-plugin/scripts/substrate_replay.py` exports `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam`, with `STORE_RELATIVE` under `.gsd/substrate-replay.json`.
- `omp-plugin/scripts/substrate_subgraph.py` exports `enabled`, `subgraph_name`, `graph_id`, `compose`, and `check_seam`.
- `omp-plugin/scripts/substrate_verdicts.py` exports `enabled`, `shortfall`, `finding_args`, and `record_run`. Except for `substrate_client.py` and `subagent_runner.py`, the given `main` functions in these files accept only `--self-test` and otherwise return exit code `2`.

## Contracts

- `run_subagent` validates kind, non-empty prompt, skills as a sequence of non-empty strings, finite `timeout_s > 0`, optional `run_id`/`model`, callable executor, and `cancel_event.is_set()`; violations raise `SubagentRunnerError`. Results contain exactly the frozen keys `kind`, `status`, `output`, `evidence`, `error`, `duration_s`, `skills`, and `run_id`. Executor exceptions map to `error`, `timeout`, or `cancelled`; malformed executor returns map to `error`.
- `omp_print_executor` builds `omp -p --no-session [--model M] -- <​prompt>`; non-zero exit yields `status="error"`, subprocess timeout yields `status="timeout"`, and a missing binary raises `SubagentRunnerError`.
- `SubstrateClient.call` raises `SubstrateError` when unconfigured, on HTTP or transport failure, on oversized or unparseable replies, on a mismatched JSON-RPC id, on JSON-RPC errors, and on `isError` tool results. `degrade` returns `Answer(ok, reply, degraded, reason)` instead of raising `SubstrateError`.
- The substrate consumers return `None` when their enable flag is not `on` (`advise`/`apply` for `substrate_precedent.py`), return `unbound` when required graph, node, programme, or subgraph identifiers are missing, and return `unavailable` when `degrade` reports `ok` as false. `substrate_health.py` derives `halt` from halt advice, stalled/churning/exhausted convergence, or exceeded budgets, and `halt` takes precedence over `unknown`. `substrate_replay.py` keeps the stored baseline on `drift` and moves it on `baseline` or `advanced`. `substrate_verdicts.py` derives finding references from repo, PR number, and a hash of the sorted shortfall identifiers.

## Connections

- All `substrate_*.py` consumers except `substrate_client.py` insert their own directory into `sys.path` and import `substrate_client`; they call `SubstrateClient.from_env` only when no client is injected.
- `substrate_client.py` uses `urllib`, `http.client`, `ipaddress`, `json`, and `os`. Configuration comes from `SUBSTRATE_MCP_URL`, `SUBSTRATE_SURFACE`, `SUBSTRATE_TOKEN_<​SURFACE>`, `SUBSTRATE_TOKEN`, `SUBSTRATE_TOKEN_FILE`, and `SUBSTRATE_TOKENS_DIR`.
- Each consumer reads its own `GSD_SUBSTRATE_*` enable and binding variables, detailed in each file. Tool names passed to `degrade` include `loop_health`, `loop_budget`, `loop_dependencies`, `diff_risk`, `failure_preflight`, `phase_entry`, `gate_precedent`, `programme_frontier`, `loop_replay`, `subgraph_instantiate`, and `verdict_record`.
- `substrate_diff_risk.py` runs `git diff --numstat -z HEAD` and `git status --porcelain -z` via `subprocess`. `subagent_runner.py` runs executors on a daemon `threading.Thread` and, for `kind="task"` without an injected executor, runs the `omp` subprocess.

## Review notes

- Check changes to validation in `subagent_runner.py` against the frozen result shape, the timeout polling loop, the pre-dispatch and in-wait cancellation checks, and the handling of executor return values.
- Check changes to `substrate_client.py` against `configured` (bearer present plus `https`, or `http` only for loopback hosts), the redirect-refusing opener, proxy bypass for loopback, bearer resolution order, `MAX_BODY_BYTES`, SSE and plain JSON parsing, and matching on the JSON-RPC `id`.
- Check each consumer's enable-flag parsing, missing-binding `unbound` path, and `answer.ok` false path before any change to tool names or argument shapes. For `substrate_verdicts.py`, also check `_lacks_of` truncation handling at `SUMMARY_MAX` and the fix/rereview sequencing in `record_run`. For `substrate_diff_risk.py`, check rename and binary handling in `_numstat_rows` and rename/copy skipping in `_untracked_paths`.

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
