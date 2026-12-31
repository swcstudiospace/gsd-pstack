<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/21)","sourcesHash":"9887ba378b3df817b1fc4eade16e743ad7918d76a9b99c22a9c57e8c26780515","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/skill_chains.py","omp-plugin/scripts/subagent_runner.py","omp-plugin/scripts/substrate_client.py","omp-plugin/scripts/substrate_dependencies.py","omp-plugin/scripts/substrate_diff_risk.py","omp-plugin/scripts/substrate_failures.py","omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py"]} -->
# omp-plugin/scripts (17/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase declares and runs skill cross-references and subagent spawns for Core subcommands, and provides the optional, degraded-tolerant client and seam consumers through which Core queries Substrate.

## Interface

- `omp-plugin/scripts/skill_chains.py`: `check(repo)`, `validate(repo, data)`, `load(repo)`, `resolve(repo, subcommand, point)`, `run_chain(repo, subcommand, goal, phase, point)`, `chosen_entries(data, subcommand, point)`, `render_tool_refs(repo, tool)`, and `main()` dispatching CLI `check`/`resolve`/`run` and `--self-test`; `main()` is the shown caller of `check`, `resolve`, and `run_chain`.
- `omp-plugin/scripts/subagent_runner.py`: `run_subagent(kind, prompt, skills, timeout_s, executor, run_id, cancel_event, model)`, `omp_print_executor(prompt, skills, timeout_s, model, run_fn)`, exceptions `SubagentRunnerError` and `CancelledError`, and `main()` dispatching CLI `run` and `--self-test`.
- `omp-plugin/scripts/substrate_client.py`: `SubstrateClient` (`call(tool, arguments)`, `degrade(tool, arguments)`, `from_env()`, `configured`), `resolve_bearer(environ, read)`, frozen dataclass `Answer(ok, reply, degraded, reason)`, `SubstrateError` with `payload`, and `main()` dispatching CLI `call` and `--self-test`.
- `omp-plugin/scripts/substrate_dependencies.py`, `omp-plugin/scripts/substrate_health.py`, `omp-plugin/scripts/substrate_phase_entry.py`, `omp-plugin/scripts/substrate_programme.py`: `enabled(environ)`, id getters such as `graph_id`, `node_id`, or `programme_id`, `check_seam(point, environ, client)`, seam-specific helpers such as `declare_seam`, `seam_check`, `fetch_brief`, `fetch_summary`, and question builders `dep_question` or `halt_question` where present; their `main()` handles only `--self-test`.
- `omp-plugin/scripts/substrate_diff_risk.py`: `enabled`, `changed_files(root)`, `advise(client, files, gate)`, `record(client, files, ref, outcome, environ, gate)`, `advice_seam`, and `record_seam`.
- `omp-plugin/scripts/substrate_failures.py`: `enabled`, `failure_class(text)`, `preflight(client, phase, text)`, `check_seam`, and `record_failure(text, phase, environ, client)`.
- `omp-plugin/scripts/substrate_precedent.py`: `mode`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`.
- `omp-plugin/scripts/substrate_receipt.py`: `enabled(environ)`, `capture(record)`, and `report(record, environ)`.

## Contracts

- `omp-plugin/scripts/skill_chains.py` rejects unknown top-level and entry keys, non-`1` `schema_version`, invalid `max_depth`, duplicate or non-kebab ids, unknown subcommands, points, policies, duplicate skills, empty or unknown `expected_output` fields, invalid workbooks, precedence ties at `(subcommand, invocation_point)`, unknown chain targets, cycles, and depth over `max_depth`; `verification_participating` with `failure_policy: degrade` is a finding. `resolve` and `run_chain` re-validate; `run_chain` maps invalid manifests, usage, skill, workbook, verification, and chain failures to exit codes `1`, `2`, `3`, `4`, `5`, and `6`, while `degrade` entries may finish with status `partial`.
- `omp-plugin/scripts/subagent_runner.py` raises `SubagentRunnerError` for invalid kind, prompt, skills, timeout, labels, cancel event, or executor, and for kinds `swarm` and `gsd-core` without an injected executor; executor exceptions, invalid return shapes, timeouts, and cancellation are mapped into the common result keys `kind`, `status`, `output`, `evidence`, `error`, `duration_s`, `skills`, `run_id`.
- `omp-plugin/scripts/substrate_client.py` raises `SubstrateError` from `call` when unconfigured, on HTTP or transport errors, oversized or unparseable bodies, mismatched JSON-RPC ids, JSON-RPC errors, or tool results flagged as errors; `degrade` instead returns `Answer` with `degraded` set. `configured` requires a bearer and an `https` URL, or `http` only for a loopback host as defined by `_is_loopback`.
- The `substrate_*` seam modules return `None` or an off/unbound/unavailable result without calling `degrade` when their environment flag is not `on` (or not `advise`/`apply` for precedent), when required graph, node, programme, or target values are blank, or when a substrate answer is not `ok`; their shown helpers do not raise for substrate failure. `omp-plugin/scripts/substrate_diff_risk.py` returns empty output for failed git commands and truncates the file list to 500 entries; `omp-plugin/scripts/substrate_receipt.py` returns without reporting when its flag is off, builds `args_keys` from sorted input keys, clamps duration to `0..MAX_DURATION_MS`, and bounds reporting with a daemon thread joined for `TIMEOUT_S`.

## Connections

- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, loads the sibling `superpowers_overlay.py` dynamically, reads `superpowers/skills/<​id>/SKILL.md`, resolves cursor skills under `plugins/*/skills/` and `gsd-core/skills/`, and reads workbook paths under `plugins/pstack/` containing `/playbooks/`.
- `omp-plugin/scripts/subagent_runner.py` depends only on the standard library; its default `task` executor runs the external `omp` command via `subprocess`.
- `omp-plugin/scripts/substrate_client.py` uses `urllib` over HTTP, reads `SUBSTRATE_*` environment values and token files, refuses redirects through `_RefuseRedirects`, and bypasses proxies only for loopback hosts.
- The other `substrate_*` modules insert their own directory into `sys.path` and import `substrate_client`; `omp-plugin/scripts/substrate_diff_risk.py` also runs `git` via `subprocess`, and `omp-plugin/scripts/substrate_receipt.py` imports `substrate_client` inside `_send` and emits an `events_emit` call with kind `tool.call`.

## Review notes

- Check any change to precedence, chain expansion, or `expected_output` handling against duplicate, tie, cycle, and depth cases, and against the `degrade` versus verification-participating split.
- Check cursor and superpowers resolution for repo escape, ambiguity, missing files, and non-worker audiences; check workbook validation for path shape, existence, and emptiness.
- Check `run_subagent` for the injected-executor requirement, the timeout and cancel polling loop, the daemon thread behaviour, and executor return coercion; check `omp_print_executor` argument order and its `--` separator before the prompt.
- Check token resolution order, loopback and scheme rules, redirect refusal, response size limit, RPC id matching, and SSE parsing in `substrate_client.py`; error construction there and in `substrate_receipt.py` uses exception type names or status codes rather than caught exception text.
- Check each seam module's flag parsing, unbound cases, and degraded-answer handling, since those paths determine whether any substrate call is made at all.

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
