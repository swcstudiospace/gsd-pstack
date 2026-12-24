<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/16)","sourcesHash":"6d1e96a23292cd86e75ebef5b290126ba10aae2941be71a3b09a2db3e2018775","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (13/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides subagent spawning and opt-in Substrate integrations executed at Core phase seams.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, `KINDS`, `STATUSES`, and `DEFAULT_TIMEOUT_S`. Its CLI supports `run --kind --prompt` and `--self-test`.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` with `from_env`, `configured`, `call`, and `degrade`; also `Answer`, `SubstrateError`, and `resolve_bearer`. Its CLI supports `call TOOL --args JSON` and `--self-test`.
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
- Except where noted, the substrate consumers expose only `--self-test` through their CLI; given sources show calls between these modules and within their self-tests, not external callers.

## Contracts

- `run_subagent` validates kind, non-empty prompt, skill sequence, finite positive timeout, optional labels, callable executor, and callable `cancel_event.is_set()`. It raises `SubagentRunnerError` for invalid inputs and for `swarm` or `gsd-core` without an injected executor. Executor exceptions and malformed return values are mapped to result statuses `error`, `timeout`, or `cancelled`; results contain exactly `kind`, `status`, `output`, `evidence`, `error`, `duration_s`, `skills`, and `run_id`.
- `omp_print_executor` validates its inputs, maps subprocess timeout to `timeout`, non-zero exit to `error`, and raises `SubagentRunnerError` when `omp` is not found.
- `SubstrateClient.configured` requires a bearer and either an `https` URL or an `http` loopback URL. `call` raises `SubstrateError` for unconfigured state, HTTP errors, transport errors, oversized or unparseable replies, missing matching JSON-RPC IDs, RPC errors, and tool errors. `degrade` catches `SubstrateError` and returns `Answer(ok=False, degraded=True)`.
- Most substrate consumers return `None` and make no client call when their enabling environment value is not `on`; `substrate_precedent.py` similarly requires `advise` or `apply`. Missing required identifiers produce `unbound` results without a call in the modules that check them.
- Consumer functions using `client.degrade` convert unsuccessful answers to `unavailable` or equivalent status values rather than propagating `SubstrateError`.
- `substrate_health.py` gives `halt` precedence over `unknown`; `substrate_replay.py` keeps the stored baseline for `drift`; `substrate_precedent.py` returns an option key only for a `binding` decision whose normalized top answer matches an option label.

## Connections

- The substrate consumer modules insert their own directory into `sys.path` and import `substrate_client`.
- `SubstrateClient` uses environment configuration, token files read through `resolve_bearer`, `urllib.request`, and JSON-RPC `tools/call` POST requests. It refuses redirects and bypasses proxies for loopback hosts in `_urlopen`.
- `subagent_runner.py` uses `threading`, `time`, and `subprocess` to invoke `omp -p --no-session`.
- `substrate_diff_risk.py` invokes `git diff` and `git status` through `subprocess`.
- `substrate_replay.py` reads and writes `.gsd/substrate-replay.json` below the supplied root.
- The other substrate modules depend on caller-supplied or environment-derived graph, node, programme, subgraph, repository, and project identifiers.

## Review notes

- Check validation changes against every `run_subagent` failure mode: pre-dispatch cancellation, polled cancellation, executor-raised `CancelledError`, executor-raised timeout types, deadline expiry, invalid status, non-string output, and invalid evidence.
- Check changes to `SubstrateClient` for bearer handling in headers, errors, and reasons; redirect and proxy behaviour; scheme and loopback checks; the 4 MiB response limit; plain JSON versus SSE parsing; and JSON-RPC ID matching.
- For each consumer, verify the disabled path makes no call, missing identifiers make no call where specified, degraded answers do not become holds or halts, and success replies tolerate missing or wrongly typed fields.
- Check `substrate_diff_risk.py` parsing for renames, binary files, untracked files, non-UTF-8 paths, and the 500-file limit.
- Check `substrate_replay.py` for baseline movement on `baseline`, `match`, and `advanced`, non-movement on `drift`, and ignored store read or write failures in `load_store` and `save_store`.
- Check `substrate_verdicts.py` shortfall identifiers, summary truncation handling, stable reference generation, and the sequence of finding, fix, and re-review records.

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
