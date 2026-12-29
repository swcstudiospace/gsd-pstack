<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/17)","sourcesHash":"a662089fcaefa10ee61abb76d7a972aeea1ef60a305b2f8e469d7fa3739b4ce1","sourceSha":"f6323a407d27ed3a8ebcf5eb70dadf0b47bd03bc","sources":["omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py"]} -->
# omp-plugin/scripts (14/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides spawn adapters for subagents and opt-in consumers that query or record to the Substrate from Core phase seams.

## Interface

- `omp-plugin/scripts/subagent_runner.py` exports `run_subagent`, `omp_print_executor`, `SubagentRunnerError`, `CancelledError`, `Executor`, `KINDS`, `STATUSES`, and `main`; its CLI provides `run` and `--self-test`.
- `omp-plugin/scripts/substrate_client.py` exports `SubstrateClient` (`call`, `degrade`, `from_env`, `configured`), `Answer`, `SubstrateError`, and `resolve_bearer`; its CLI provides `call` and `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py` exports `enabled`, `parse_targets`, `declare_all`, `declare_seam`, `check_seam`, `hold_reasons`, and `dep_question`.
- `omp-plugin/scripts/substrate_diff_risk.py` exports `enabled`, `changed_files`, `advise`, `record`, `advice_seam`, and `record_seam`.
- `omp-plugin/scripts/substrate_failures.py` exports `enabled`, `failure_class`, `preflight`, `check_seam`, and `record_failure`.
- `omp-plugin/scripts/substrate_health.py` exports `enabled`, `seam_check`, `check_seam`, and `halt_question`.
- `omp-plugin/scripts/substrate_phase_entry.py` exports `enabled`, `fetch_brief`, and `check_seam`.
- `omp-plugin/scripts/substrate_precedent.py` exports `mode`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`.
- `omp-plugin/scripts/substrate_programme.py` exports `enabled`, `fetch_summary`, and `check_seam`; `omp-plugin/scripts/substrate_subgraph.py` exports `enabled`, `compose`, and `check_seam`.
- `omp-plugin/scripts/substrate_receipt.py` exports `enabled`, `capture`, and `report`, with no CLI shown.
- `omp-plugin/scripts/substrate_replay.py` exports `enabled`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam`.
- `omp-plugin/scripts/substrate_verdicts.py` exports `enabled`, `shortfall`, `finding_args`, and `record_run`.
- Except for `omp-plugin/scripts/substrate_receipt.py`, the substrate consumers define `main` handling only `--self-test`, returning `2` otherwise.

## Contracts

- `run_subagent` in `omp-plugin/scripts/subagent_runner.py` raises `SubagentRunnerError` for invalid kind, prompt, skills, timeout, `run_id`, `model`, `cancel_event`, or non-callable executor, and for `swarm`/`gsd-core` without an injected executor; executor exceptions and return values are mapped into the eight-key result built by `_result`, with statuses in `STATUSES`.
- The executor runs on a daemon thread in `omp-plugin/scripts/subagent_runner.py`; elapsed time past `timeout_s` yields `timeout`, a set `cancel_event` before or during the wait yields `cancelled`, `CancelledError` yields `cancelled`, and `TimeoutError`/`subprocess.TimeoutExpired` yields `timeout`.
- `omp_print_executor` in `omp-plugin/scripts/subagent_runner.py` builds `omp -p --no-session [--model M] -- <​prompt>`, maps subprocess timeout to `timeout` and non-zero exit to `error`, and raises `SubagentRunnerError` when the executable is missing.
- `SubstrateClient.configured` in `omp-plugin/scripts/substrate_client.py` requires a bearer and either an `https` URL or an `http` URL whose host `_is_loopback` accepts; `call` raises `SubstrateError` for unconfigured state, HTTP errors, transport errors, oversized or unparseable replies, mismatched JSON-RPC id, JSON-RPC errors, and `isError` results, while `degrade` converts `SubstrateError` and unconfigured state into `Answer(ok=False, degraded=True)`.
- Most consumers return `None` before any client call when their enabling environment value is not trimmed case-insensitive `on`; `omp-plugin/scripts/substrate_precedent.py` instead enables only `advise` or `apply`, and `omp-plugin/scripts/substrate_receipt.py` enables for `1`, `true`, `yes`, or `on`.
- Enabled consumers that require a graph, node, programme, or subgraph name return an `unbound` verdict without calling `degrade` when that value is blank; degraded answers are mapped to `unavailable` or `unknown` statuses in the returned dictionaries, with `halt` taking precedence over `unknown` in `omp-plugin/scripts/substrate_health.py`.
- `compare` in `omp-plugin/scripts/substrate_replay.py` returns `baseline`, `match`, `advanced`, or `drift`, and keeps the stored baseline for `drift`; `apply_option` in `omp-plugin/scripts/substrate_precedent.py` returns a key only for a `binding` decision whose normalized `top_answer` matches an option label.

## Connections

- The substrate consumers insert their own directory into `sys.path` and import `substrate_client` from `omp-plugin/scripts/substrate_client.py`, except `omp-plugin/scripts/substrate_receipt.py`, which imports it inside `_send`.
- `omp-plugin/scripts/substrate_client.py` depends on environment variables for URL, surface, and bearer sources, reads token files through `resolve_bearer`, and sends one JSON-RPC `tools/call` POST per `call` using `urllib`, with redirects refused by `_RefuseRedirects` and proxy bypass only for loopback hosts in `_urlopen`.
- Consumers call Substrate tools by name, including `loop_health`, `loop_budget`, `loop_dependencies`, `loop_dependency_declare`, `diff_risk`, `diff_risk_record`, `failure_preflight`, `failure_record`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, `loop_replay`, `subgraph_instantiate`, `verdict_record`, `verdict_trace`, and `events_emit`.
- `omp-plugin/scripts/substrate_diff_risk.py` runs `git diff --numstat -z HEAD` and `git status --porcelain -z` via `subprocess`; `omp-plugin/scripts/substrate_replay.py` reads and writes `.gsd/substrate-replay.json` under the given root; `omp-plugin/scripts/substrate_receipt.py` hashes canonical JSON with `hashlib.sha256` and sends from a daemon thread joined for `TIMEOUT_S`.

## Review notes

- Check changes to environment variable names, enabling values, tool names, argument keys, status strings, and result keys across all consumers, since callers outside the shown source are not visible here.
- Check validation and coercion in `omp-plugin/scripts/subagent_runner.py` and reply parsing in `omp-plugin/scripts/substrate_client.py`, including SSE handling, body size limit, bearer resolution order, and error construction that excludes exception text for transport failures.
- Check truncation and filtering limits, such as `FILES_MAX` in `omp-plugin/scripts/substrate_diff_risk.py`, `MESSAGE_MAX` in `omp-plugin/scripts/substrate_failures.py`, `REASON_MAX` in `omp-plugin/scripts/substrate_health.py`, and summary, ref, statement, and context caps in `omp-plugin/scripts/substrate_verdicts.py` and the HITL question builders.
- Check the injected-client fakes and `_Recording` classes in each `--self-test`, because they define the expected `degrade` argument shapes without opening sockets or invoking the real Substrate.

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
