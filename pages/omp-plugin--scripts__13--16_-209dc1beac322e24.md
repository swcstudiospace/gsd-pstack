<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/16)","sourcesHash":"2531e85eb75803139291b1057ebd8541551d0454333fc05c41f6059ccea8e247","sourceSha":"1f9cf3e3648c6ef92a1a0fddca122c51a8cba4b5","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (13/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts spawn subagents and provide opt-in consumers that query a Substrate service at Core flow seams without letting its failure alter most outcomes.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, the `Executor` protocol, and constants `KINDS`, `HOST_ROUTED_KINDS`, `STATUSES`, and `DEFAULT_TIMEOUT_S`; its CLI provides `run` and `--self-test`.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `call` and `degrade`, `SubstrateError`, the frozen `Answer` dataclass, and `resolve_bearer`; its CLI provides `call` and `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py` exports `enabled`, `graph_id`, `node_id`, `parse_targets`, `declare_all`, `declare_seam`, `check_seam`, `hold_reasons`, and `dep_question`.
- `omp-plugin/scripts/substrate_diff_risk.py` exports `enabled`, `changed_files`, `advise`, `record`, `advice_seam`, and `record_seam`.
- `omp-plugin/scripts/substrate_failures.py` exports `enabled`, `graph_id`, `node_id`, `failure_class`, `preflight`, `check_seam`, and `record_failure`.
- `omp-plugin/scripts/substrate_health.py` exports `enabled`, `graph_id`, `seam_check`, `check_seam`, and `halt_question`.
- `omp-plugin/scripts/substrate_phase_entry.py` exports `enabled`, `graph_id`, `node_id`, `fetch_brief`, and `check_seam`.
- `omp-plugin/scripts/substrate_precedent.py` exports `mode`, `graph_id`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`.
- `omp-plugin/scripts/substrate_programme.py` exports `enabled`, `programme_id`, `fetch_summary`, and `check_seam`.
- `omp-plugin/scripts/substrate_replay.py` exports `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam`.
- `omp-plugin/scripts/substrate_subgraph.py` exports `enabled`, `subgraph_name`, `graph_id`, `compose`, and `check_seam`.
- `omp-plugin/scripts/substrate_verdicts.py` exports `enabled`, `shortfall`, `finding_args`, and `record_run`.
- Within the shown source, the substrate consumers are called through their seam functions, `main`, and their self-tests; each constructs `SubstrateClient.from_env` when no client is injected.

## Contracts

- `run_subagent` raises `SubagentRunnerError` for an invalid kind, empty prompt, malformed skills, missing or non-finite or non-positive timeout, invalid optional labels, invalid `cancel_event`, a non-callable executor, or kinds `swarm` and `gsd-core` without an injected executor. It runs the executor on a daemon thread, polls `cancel_event`, and returns a result with exactly the keys built by `_result`; executor exceptions, invalid return shapes, timeout, and cancellation are mapped to `error`, `timeout`, or `cancelled` statuses.
- `omp_print_executor` validates its inputs, invokes `omp -p --no-session` with optional `--model`, places `--` before the prompt, maps subprocess timeout to `timeout`, a non-zero exit to `error`, and a missing executable to `SubagentRunnerError`; validated `skills` are not added to the argv list.
- `SubstrateClient.configured` requires a bearer and either an `https` URL or an `http` URL whose host `_is_loopback` accepts. `call` raises `SubstrateError` when unconfigured, on HTTP or transport failure, on an oversize or unparseable body, on a missing matching JSON-RPC id, on a JSON-RPC error, or on an `isError` result; `degrade` catches `SubstrateError` and returns `Answer(ok=False, degraded=True)`.
- Most substrate consumers return `None`, `off`, or make no client call unless their enabling environment value, after stripping and lowercasing, equals `on` (`substrate_precedent.py` accepts `advise` or `apply`). Missing graph, node, programme, or subgraph identifiers produce `unbound` verdicts without a call; degraded answers produce `unavailable` or `unknown` rather than exceptions in the shown seam functions.
- `substrate_health.py` returns `halt` only from the shown `loop_health` or `loop_budget` reply conditions, with halt taking precedence over `unknown`. `substrate_dependencies.py` returns `held` only when the reply's `held` is exactly `True`, and filters out dependencies whose status is `met`. `substrate_replay.py` keeps the stored baseline on `drift` and replaces it on `baseline` or `advanced`. `substrate_verdicts.py` derives finding refs from repository, PR number, and a hash of sorted shortfall identifiers.

## Connections

- All shown modules use the Python standard library. `subagent_runner.py` depends on an `omp` executable for its default `task` executor; host-routed kinds depend on an injected callable.
- The substrate consumers insert their own directory into `sys.path` and import `substrate_client.py`, which performs one JSON-RPC `tools/call` POST per call using `urllib`, refuses redirects through `_RefuseRedirects`, and bypasses proxies for accepted loopback hosts.
- Tool names used through `degrade` include `loop_health`, `loop_budget`, `loop_dependency_declare`, `loop_dependencies`, `diff_risk`, `diff_risk_record`, `failure_preflight`, `failure_record`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, `loop_replay`, `subgraph_instantiate`, `verdict_record`, and `verdict_trace`.
- `substrate_diff_risk.py` runs `git diff` and `git status` subprocesses. `substrate_replay.py` reads and writes `.gsd/substrate-replay.json` under a supplied root; `save_store` suppresses `OSError`.

## Review notes

- Check that changes to `run_subagent` preserve the exact result key set, validation order, timeout and cancellation mapping, and the requirement that host-routed kinds have an injected executor.
- Check that changes to `substrate_client.py` preserve bearer resolution order, the `configured` scheme and loopback rules, redirect refusal, response size handling, JSON and SSE parsing, and the distinction between `call` raising and `degrade` returning an `Answer`.
- For each consumer, verify the enabling value, required identifiers, tool name, argument keys, and degraded-answer status remain consistent between the seam function and its self-test.
- Check `substrate_verdicts.py` against its code path for finding, fix, and re-review records, including ref derivation, summary truncation handling in `_lacks_of`, and the requirement for both repository and PR number.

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
