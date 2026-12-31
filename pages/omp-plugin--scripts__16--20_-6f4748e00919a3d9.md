<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/20)","sourcesHash":"9887ba378b3df817b1fc4eade16e743ad7918d76a9b99c22a9c57e8c26780515","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/skill_chains.py","omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py"]} -->
# omp-plugin/scripts (16/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts implement declarative skill chains, subagent spawning, and the client plus consumer integrations between Core and the Substrate in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/skill_chains.py`: exports `ChainError`, `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`, and `main`. Its CLI provides `check`, `resolve`, `run`, and `--self-test`. `render_tool_refs` formats cursor skill references for a tool.
- `omp-plugin/scripts/subagent_runner.py`: exports `SubagentRunnerError`, `CancelledError`, `Executor`, `omp_print_executor`, `run_subagent`, `self_test`, and `main`. Its CLI `run` requires `--kind` and `--prompt`.
- `omp-plugin/scripts/substrate_client.py`: exports `SubstrateError`, `Answer`, `resolve_bearer`, and `SubstrateClient` with `from_env`, `configured`, `call`, and `degrade`. Its CLI provides `call` and `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py`, `omp-plugin/scripts/substrate_diff_risk.py`, `omp-plugin/scripts/substrate_failures.py`, `omp-plugin/scripts/substrate_health.py`, `omp-plugin/scripts/substrate_phase_entry.py`, `omp-plugin/scripts/substrate_precedent.py`, and `omp-plugin/scripts/substrate_programme.py`: each exposes seam-level functions such as `enabled`, `check_seam`, `declare_seam`, `advice_seam`, `record_seam`, `preflight`, `record_failure`, `fetch_brief`, `decide`, `mirror_ask`, `mirror_answer`, or `halt_question`/`dep_question`, plus a `--self-test` CLI.
- `omp-plugin/scripts/substrate_receipt.py`: exports `enabled`, `capture`, and `report` for terminal run records.

## Contracts

- `omp-plugin/scripts/skill_chains.py`: `validate` returns findings naming the entry for unknown or missing keys, invalid ids, duplicate ids, invalid subcommand/invocation point/precedence, more than 8 or duplicate skills, unresolvable superpowers or cursor references, invalid workbooks, `verification_participating` combined with `degrade`, unknown chain targets, precedence ties, cycles, and depth over `max_depth`. `chosen_entries` selects the highest precedence per invocation point. `run_chain` returns exit codes 0–6 for success, findings, usage, skill failure, workbook failure, verification failure, and chain errors; a `degrade` failure records the entry as degraded and can finish with status `partial`. In the code shown, workbook handling builds a `workbook_call` record and checks emptiness rather than performing an external invocation.
- `omp-plugin/scripts/subagent_runner.py`: `run_subagent` raises `SubagentRunnerError` for invalid kind, prompt, skills, timeout, labels, cancel event, or executor, and for `swarm`/`gsd-core` without an injected executor. Results always use the keys in `COMMON_RESULT_KEYS`. Executor execution runs on a daemon thread; expiry, `TimeoutError`, `CancelledError`, other exceptions, and executor-returned statuses are mapped to `timeout`, `cancelled`, or `error` results.
- `omp-plugin/scripts/substrate_client.py`: `configured` requires a bearer and an `https` URL, or `http` only for `localhost` or a loopback IP. `call` raises `SubstrateError` for unconfigured clients, HTTP/transport failures, oversized or unparseable replies, mismatched JSON-RPC ids, JSON-RPC errors, and `isError` results. `degrade` converts `SubstrateError` into `Answer(ok=False, degraded=True)`.
- The substrate consumers return `None` from seam functions when their enable flag is not `on` (or `advise`/`apply` for precedent), return `unbound` when required graph/node/programme values are missing, and translate degraded client answers to `unavailable`; `substrate_health.py` gives `halt` precedence over `unknown`. `substrate_receipt.py` clamps duration, hashes canonical input JSON, includes only input key names plus the record prompt/tool selection in `capture`, and bounds `report` with a 1.5-second thread join.

## Connections

- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, loads the sibling `superpowers_overlay.py`, reads `superpowers/skills/<​id>/SKILL.md`, searches `plugins/*/skills/<​name>/SKILL.md` and `gsd-core/skills/<​name>/SKILL.md` for cursor skills, and validates workbooks under `plugins/pstack/` containing `/playbooks/`.
- `omp-plugin/scripts/subagent_runner.py` depends only on the standard library and, for the default `task` executor, runs `omp -p --no-session [--model M] -- <​prompt>` through `subprocess.run`.
- `omp-plugin/scripts/substrate_client.py` uses `urllib` over HTTP, reads `SUBSTRATE_MCP_URL`, `SUBSTRATE_SURFACE`, and token environment/file sources, refuses redirects, and bypasses proxies for loopback hosts.
- The other substrate consumers insert their script directory into `sys.path`, import `substrate_client`, and call tools including `loop_health`, `loop_budget`, `loop_dependency_declare`, `loop_dependencies`, `diff_risk`, `diff_risk_record`, `failure_preflight`, `failure_record`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, and `events_emit`. `omp-plugin/scripts/substrate_diff_risk.py` also runs `git diff` and `git status`.

## Review notes

- For `omp-plugin/scripts/skill_chains.py`, check strict-key sets, precedence selection and ties, `expected_output` non-emptiness, path containment, cursor ambiguity, chain expansion order, and every exit-code branch.
- For `omp-plugin/scripts/subagent_runner.py`, check timeout and cancellation races, executor return coercion, evidence/output types, and that host-routed kinds still require injection.
- For `omp-plugin/scripts/substrate_client.py`, check bearer resolution order, loopback and scheme rules, redirect handling, SSE/JSON parsing, reply-size limits, and that error paths do not include the bearer.
- For the consumer modules, check enable-flag parsing, missing-binding behaviour before any client call, degraded-answer handling, truncation limits, target/file parsing, and self-tests that use recording clients rather than a network.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/skill_chains.py`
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
