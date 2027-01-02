# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- On a host without a continuum plane (no built kernel package), `runner.py` no longer mirrors or reports the mirror, so its output matches the Rust engine's. A plane that is installed but broken is still reported.
- The code-quality gate no longer lets a later rebinding in an enclosing scope hide a dangerous call inside a function body.
- `duet_ultrathink.py` plans through Ultrathink's durable runner (`bin/ultrathink-duet`) when the checkout has it: it prints the run id, a repeated `plan` picks the interrupted run up instead of starting over, and running out of time no longer stops the planner. Every plan keeps its own `plan-<run id>.md`; `plan.md` is still the latest. A checkout without the runner is planned through the prompt hook as before. See `docs/core/DUET.md`.
- Checkpoint rollback saves a backup checkpoint and a `proposed`/`active`/`landed`/`held` record before changing anything, reports restore and revert failures, and re-attaches the captured branch instead of detaching `HEAD`. Checkpoint files are written atomically, and unreadable files fail the operation.
- The Solana anchor digest now covers the captured manifest (without `anchors`).
- Dispatch, capture and rollback run off the server's event loop.
- Tornado is pinned to 6.6.2.
- Suite routing matches entry names regardless of capitalisation and reads keyword cues only from the first 4096 characters of a prompt; an entry named anywhere in the prompt still routes.
- The `/gsd-poteto` phase flow keeps its lifecycle in a persisted phase graph (`omp-plugin/scripts/phase_graph.py`, `.gsd/_graph/flow.jsonl`). `poteto_flow.py run` without a worker now holds the phase with a work order until `poteto_flow.py report`; an `accept` answer at the verification gate lands the phase `partial`; worker retry budgets survive restarts; flow runs and HITL queue writes are locked; branch protection left relaxed by an interrupted merge is restored or held for a human.

### Added

- Phase 103 close-out (programme W6/W7): the deployed-path divergence matrix is verified — `run_replay.py --self-test` passes 11/11 at the switch-over head, with record tamper, forged transition, artefact/manifest and kernel-output divergence each detected and named in the deployed path; the close-out re-inventory is empty-or-classified (issue_sync.py legacy for the retired Linear-Notion mirror; the phase 100 "fanout-dispatch stays in Python" note superseded by its PR #350 port and its phase 101 switch; the NATS-token and outbox-wedge estate findings classified to their owning lanes).

- Phase 101 switch-over: the registry's 37 ported entry points carry a `gsd` binding and resolve to the Rust binary on Linux x86_64 when it is built and the measured switch record (`omp-plugin/registry/gsd-switch.json`) says the port is faster there — all 37 measured faster (Python 243.7–476.0 ms vs gsd 3.4–7.4 ms per invocation on the estate host) and are switched. Every other host and case keeps resolving to the Python scripts. `install.sh` builds the binary where cargo exists and warns-and-continues elsewhere. `continuum_bridge.mjs` takes its Databend endpoint from `CONTINUUM_DATABEND_HOST`/`CONTINUUM_DATABEND_PORT` (default 127.0.0.1:8000) instead of the retired hard-coded 127.0.0.1:18000.

- W4 behavioural-identity gate (phase 102): the full Rust parity corpus verified against the Python baseline: byte-identical on Python 3.12, and on 3.11 modulo the declared error-wording class (see the phase 102 record for the conditional verdict), and `tests/test_rust_parity.py` now pins the REG-18 disposition — conflicting-content reuse of an event_id resolves to the lexicographically smallest canonical event, order-independent, in both implementations.

- Deterministic code-quality gate rules for safe deserialization (`unsafe-deserialization`, `unsafe-yaml-load`) and temp-file creation (`insecure-tempfile`), with self-test seeds and tests. Star imports use hardcoded `__all__` tables without importing scanned code, `_pickle` spellings are covered, and conditional/container aliases plus nested defaults after outer-scope imports are resolved without quadratic replay on large files.
- A finished Core run can report one `tool.receipt` to Substrate (tool `gsd_<subcommand>`, outcome, duration, and a digest and key names of the dispatch inputs, never their values). Off unless `SUBSTRATE_CAPTURE_TOOLS=on`; it never changes the run. See `docs/core/SUBSTRATE-CLIENT.md`.
- `gsd fanout-dispatch` in Rust: the same binding plan, recorded dispatch, workbook-bound worker briefs and evidence-gated join as `fanout_dispatch.py`, `--self-test` included, compared by `tests/test_rust_parity.py`. It binds the ported runner, skill-chains, dispatch-events, fsio, tool-registry and superpowers modules. The registry still runs the script.
- `gsd runner` in Rust: the same tool resolution, run records, claims, verdict gate and lifecycle as `runner.py`, `--self-test` included, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd dispatch-events` in Rust: the same validated, scrubbed event appends, reducer models and exit codes as `dispatch_events.py`, `--self-test` included, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd skill-chains` in Rust: the same manifest checks, resolutions, chain runs and exit codes as `skill_chains.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `fsio` in Rust: `atomic_write`, `atomic_write_json` and `locked` (blocking and non-blocking, with `LockBusy`) for the ported subcommands, over the same write mechanism in `files`. The Python module remains what the scripts import; the Rust module serves the ported subcommands.
- `gsd graphify-lite` in Rust: the same graphs, query results, diffs and exit codes as `graphify_lite.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd cursor-sdk-scan` in Rust, compared byte for byte with `cursor_sdk_scan.py` by `tests/test_rust_parity.py`. A source that is a pipe or a device is refused, where the script would wait on it. The registry still runs the script.
- `gsd marketplace-inventory` in Rust, compared byte for byte with `marketplace_inventory.py` by `tests/test_rust_parity.py`. It exits 2 on a schema `pattern` it can't match as Python would, or a message that would show an object of several keys. The registry still runs the script.
- `gsd nyquist-gap-audit` in Rust, compared byte for byte with `nyquist_gap_audit.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd verification-map-check` in Rust, compared byte for byte with `verification_map_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd progress-report` in Rust, compared byte for byte with `progress_report.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd milestone-close-check` in Rust, compared byte for byte with `milestone_close_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd planning-stats` in Rust, compared byte for byte with `planning_stats.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd orchestrate-plan-check` in Rust, compared byte for byte with `orchestrate_plan_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd pr-tidy-check` in Rust, compared byte for byte with `pr_tidy_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd ai-spec-check` in Rust, compared byte for byte with `ai_spec_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd plan-import-check` in Rust, compared byte for byte with `plan_import_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd planning-health` in Rust: the read-only check, compared byte for byte with `planning_health.py` by `tests/test_rust_parity.py`. `--write-consolidation-map` stays with the script, which the registry still runs. Where a loop of links is followed by two slashes, `gsd` now resolves the path as Python 3.11 and 3.12 do.
- `gsd workbook-select` in Rust: the routing of `suite_route.py`, compared byte for byte by `tests/test_rust_parity.py`. `--log` stays with the script, which the registry still runs.
- `gsd workflow-forensics` in Rust, compared byte for byte with `workflow_forensics.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd capture-queue` in Rust, compared with `capture_queue.py` by `tests/test_rust_parity.py`: the same output, exit codes and store lines, under the same lock. The registry still runs the script.
- `gsd thread-store` in Rust, compared byte for byte with `thread_store.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd handoff-packet` in Rust, compared byte for byte with `handoff_packet.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd sync-ledger` in Rust: `status`, `plan`, the dry run and the live gate, compared byte for byte with `sync_ledger.py` by `tests/test_rust_parity.py`. A live apply with a client runs only in the script. The registry still runs the script.
- `gsd workbook-sync` in Rust: the same report, exit codes and `CONTEXT.md` bytes as `workbook_sync.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd ralph-milestone` in Rust: the same reports, exit codes and `state.json` bytes as `ralph_milestone.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd merge-conflict-scan` in Rust: the same report and exit codes as `merge_conflict_scan.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd work-digest` in Rust: the same digest and exit codes as `work_digest.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd workflow-stack` in Rust: the same reports, exit codes and breaker state bytes as `workflow_stack.py`, under the same lock, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd lifecycle-next` in Rust: the same decisions, exit codes and `lifecycle.jsonl` bytes as `lifecycle_next.py`, under the same lock, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd cursor-brief` in Rust: the same briefs, result JSON and exit codes as `cursor_brief.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd review-gate` in Rust: the same scores, JSON and exit codes as `review_gate.py`, compared by `tests/test_rust_parity.py`. Its two opt-in Substrate steps are not ported, and a live run with `GSD_SUBSTRATE_DIFF_RISK=on` is refused. The registry still runs the script.
- `gsd blast-radius-scan` in Rust: the same reports and exit codes as `blast_radius_scan.py`, compared by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd pstack-docs-check` in Rust, compared byte for byte with `pstack_docs_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd cli-agent-lint` in Rust, compared byte for byte with `cli_agent_lint.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd` decodes standard input as Python does: under the C locales, bytes that aren't UTF-8 are read rather than refused.
- `gsd new-plugin-pr-check` in Rust, compared byte for byte with `new_plugin_pr_check.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd bench-claim-check` in Rust, compared byte for byte with `bench_claim_check.py` by `tests/test_rust_parity.py`. It brings Python's `json.loads` rules to `gsd::pyjson` for later ports. The registry still runs the script.
- `gsd docs-ingest-inventory` in Rust, compared byte for byte with `docs_ingest_inventory.py` by `tests/test_rust_parity.py`. It follows Python 3.11 and 3.12 where later versions differ, such as on a loop of links. The registry still runs the script.
- `gsd codebase-inventory` in Rust, compared byte for byte with `codebase_inventory.py` by `tests/test_rust_parity.py`. The registry still runs the script.
- `gsd harness-drift` in Rust (`rust/gsd`), with the shared argument, path and JSON pieces for the remaining v23 ports. CI compares it byte for byte with `harness_drift.py`, which the registry still runs.
- `gsd harness-drift` in Rattle (`rattle/gsd`, `rattle/tools`), the first subcommand port (v23 phase 94). `tests/test_rattle_parity.py` compares it byte for byte with `harness_drift.py`, which the registry still runs.
- Phase lifecycle graph (#143): `phase_graph.py` keeps each phase as an append-only machine (proposed, active, gated, held, landed) and landing needs evidence. `poteto_flow.py` derives status from it and adds `report` and the `partial` status; run from the CLI it now holds with a work order (exit 3) until `report`. See `docs/core/POTETO-FLOW.md`.
- `fanout_dispatch join --accept-unverified` (off by default) accepts units whose run records predate unit and predicate binding: it runs their manifest predicate unauthenticated and warns for each. A binding that is present but wrong is still refused (#213).
- Proven run kernel (`rattle/`): the transition table and completion rule in Rattle, proven for every request line. Rust port of the run engine (`rust/`, `gsd-run transition|resume|status`), checked byte for byte against `runner.py` and the kernel by `tests/test_kernel_parity.py`.
- Core 40 run operations: `dispatch_once.py` (idempotent dispatch per brief), `run_reaper.py` (releases runs whose driver is gone), `run_resume.py` (checkpoint-level resume) and `run_graph.py` (a run's phase path and verdict provenance as a graph), on the verified lifecycle table (`lifecycle_fsm.py`, `lifecycle_events.py`).
- Show other agents in Duet: `agent_live.py` gives each Claude Code, Codex and omp session a Substrate live session and hands it queued notes and pauses; `agent_live_install.py` adds and removes the hooks. See `docs/core/DUET.md`.
- Steering queued for an idle omp session starts a turn (`agent_live.py omp listen`; `SUBSTRATE_LIVE_WAKE=off` turns it off), and directives shown to an agent are marked read so later room notices are not held back.
- A Claude Code or Codex session reads a room notice that arrived during its last answer before it stops (`agent_live.py <surface> stop`, installed as the `Stop` hook by `agent_live_install.py --write`).
- `duet_steer.py message`, `receipts` and `mark-read`: a Duet task messages another live session as itself, sees whether the message was delivered and read, and marks messages it read. Needs a Substrate release with `substrate steer message` (agent-substrate#498) and `SUBSTRATE_STEERING_MESSAGING=on`.
- `duet_steer.py sessions` and `send`: Duet lists the live sessions on a project's repository and queues a pause, redirect or note to one, with the operator grant.
- Claude Duet bridges (phases 88-89): `duet_ultrathink.py` plans a Duet `/gsd-poteto`
  with Ultrathink, and `duet_steer.py` holds one Substrate live session per Duet task.
  The skill runs both. See `docs/core/DUET.md`.
- Duet bridge for `/gsd-poteto`: `omp-plugin/scripts/duet-poteto.sh` (`run`, `status`, `answer`, `log`) runs the skill headless in omp for Claude Duet, and `POTETO_READONLY=1` limits a run to omp's read, grep and glob tools with no MCP, extensions or saved session, for status and plan-only asks. `tests/test_duet_poteto.py`; `docs/core/POTETO-FLOW.md`.
- Close the F26/F33/F35 consumer gaps: `substrate_verdicts.py` now records fixes and re-reviews (a satisfying run closes what it answers; partial progress re-reviews unresolved), `review_gate.py` routes diff-risk strictness (a strict shape requires check evidence for a 5), and node-level budgets are proven consulted at the health seam (exceeded node budget halts with its scope named). `docs/core/SUBSTRATE-VERDICTS.md`, `SUBSTRATE-DIFF-RISK.md`, `SUBSTRATE-HEALTH.md`.
- Gate-precedent apply and HTIL mirroring (C2f completion, Substrate 40 F30 consumer): on the owner's decision, `hitl_queue` now mirrors asks and rulings to the substrate HTIL bus (best-effort, local queue canonical) and, in `apply` mode, answers from a binding precedent only after its `gate_precedent_record` succeeds (source `substrate-precedent`; all other autonomous sources still refused). `docs/core/SUBSTRATE-PRECEDENT.md`.
- Gate-precedent consult before HITL questions (C2f, Substrate 40 F30 consumer): `omp-plugin/scripts/substrate_precedent.py` asks Substrate's `gate_precedent` before `hitl_queue.enqueue` stores a question when `GSD_SUBSTRATE_PRECEDENT=advise`, appends the ruling summary to the question context, and records the consult; apply mode is marked blocked pending an owner decision on the queue's human-only answer rule. `docs/core/SUBSTRATE-PRECEDENT.md`.
- Programme consumers in the Core flow (C3, Substrate 40 F27/F28/F38 consumers): `substrate_dependencies.py` declares this run's cross-loop dependencies and holds a held node through HITL at post-plan/post-execute, `substrate_programme.py` records the estate frontier summary at pre-discuss, and `substrate_subgraph.py` composes the named library subgraph into this run's graph once; each behind its own default-off env flag. `docs/core/SUBSTRATE-PROGRAMME.md`.
- Diff-risk advice and recording in the Core flow (C2d, Substrate 40 F33 consumer): `omp-plugin/scripts/substrate_diff_risk.py` asks Substrate's `diff_risk` over the worktree's changed files at post-execute and records the phase-audit outcome with `diff_risk_record` when `GSD_SUBSTRATE_DIFF_RISK=on`; both directions are recorded in the run record and change no course yet. `docs/core/SUBSTRATE-DIFF-RISK.md`.
- Memory-conditioned phase entry in the Core flow (C2b, Substrate 40 F31 consumer): `omp-plugin/scripts/substrate_phase_entry.py` fetches Substrate's `phase_entry` brief at the pre-discuss and post-plan seams when `GSD_SUBSTRATE_PHASE_ENTRY=on` with `GSD_SUBSTRATE_GRAPH_ID` and `GSD_SUBSTRATE_NODE_ID` set, and records it in the run record; it never blocks. `docs/core/SUBSTRATE-PHASE-ENTRY.md`.
- Deterministic replay digest compare at phase audit (C2c, Substrate 40 F29 consumer): `omp-plugin/scripts/substrate_replay.py` replays the run's loop at the phase-audit seam when `GSD_SUBSTRATE_REPLAY=on` and compares the digest with the baseline in `.gsd/substrate-replay.json` (baseline / match / advanced / drift), recorded in the run record and never blocking. `docs/core/SUBSTRATE-REPLAY.md`.
- Failure-mode pre-flight and recording in the Core flow (C2e, Substrate 40 F32 consumer): `omp-plugin/scripts/substrate_failures.py` pre-flights known failure patterns at pre-discuss and records seam failures (health halts, attachment failures) into Substrate's library when `GSD_SUBSTRATE_FAILURES=on`; neither direction changes a phase's course. `docs/core/SUBSTRATE-FAILURES.md`.
- Review-gate verdicts into the Substrate verdict graph (C2a, Substrate 40 F26 consumer): `omp-plugin/scripts/substrate_verdicts.py` records a review-evidence shortfall (a run short of 5/5 on a PR) as one `verdict_record` finding when `GSD_SUBSTRATE_VERDICTS=on`; `review_gate.py` calls it with `--live-pr` and `--repo`; the gate's result and exit code never depend on it. `docs/core/SUBSTRATE-VERDICTS.md`.
- Substrate loop health at the phase seams (C1b, Substrate 40 Phase 6 joint items, F10/F35 consumer): `omp-plugin/scripts/substrate_health.py` asks Substrate's `loop_health` and `loop_budget` at each phase seam when `GSD_SUBSTRATE_HEALTH=on` and `GSD_SUBSTRATE_GRAPH_ID` is set; a halt blocks the phase through the HITL queue, a degraded answer proceeds, and the default makes no call. Wired in `poteto_flow.py`; `docs/core/SUBSTRATE-HEALTH.md`.
- Substrate client (Substrate 40 Phase 6 joint items, C1): `omp-plugin/scripts/substrate_client.py`, a stdlib `urllib` client for the Substrate's MCP-over-HTTP endpoint (one JSON-RPC POST per tool call, plain and SSE replies, bearer resolved from `SUBSTRATE_TOKEN*`, surface `SUBSTRATE_SURFACE` default `omp`). `degrade()` is the consumer contract: a Substrate that is unconfigured, unreachable, off or refusing returns a degraded answer with its reason and never raises into a loop. No consumer calls it yet; `docs/core/SUBSTRATE-CLIENT.md`.
- Core contract spine, phase-loop attachments and the `/gsd-poteto` entrypoint (v20 phases 83-86): `omp-plugin/scripts/core_contract.py` (frozen exit-code table, outcome/failure-class routing, structured result envelope, secret-scan harness with canary and redaction), `omp-plugin/scripts/phase_loop.py` (attachment dispatch at pre-discuss, post-plan, post-execute and phase-audit with verification-participating gate failures and bounded worker-failure routing), `omp-plugin/scripts/poteto_flow.py` (single-entrypoint flow: preflight, attachments, worker hook, verification gate, Linear/Notion sync, PR ensure+merge, resumable state, HITL pause/resume, clean no-op), plus `tests/test_v20_matrix.py` (empty registry, add-a-skill worked example, canary sweep). See `docs/core/CORE-CONTRACT.md`, `docs/core/PHASE-LOOP.md`, `docs/core/POTETO-FLOW.md`.
- Preflight, bridge views and polish (v19 phases 79-81): `omp-plugin/scripts/preflight.py` (fail-closed read-only preflight: roadmap, state, registry/skill resolution, credential names, gh path, optional clean worktree; exit 0/1/2), read-only bridge subcommands `verify-state`, `hitl-queue`, `issue-sync`, `pr-state` in `core_app/bridge_pool.py`, one batched HITL question per phase in `agentic_verify.py`, the eight missing phase directories so `planning_health.py` reports zero issues, `tests/test_v18_composition.py`, plus review-driven hardening of the v18 modules (fail-closed Muse/head checks, merge already-merged and restore guards, regex fullmatch anchoring, phase-key escape guard, per-entity sync state saves). See `docs/core/PREFLIGHT.md` and `docs/core/V18-COMPONENTS.md` §8.
- Not-done v17 components (v18 phases 74-77): `omp-plugin/scripts/agentic_verify.py` (Agentic Verification gate state machine: claims, append-only evidence, phase_digest, self-assertion refusal, retry budget, batched HITL escalation, resume), `omp-plugin/scripts/issue_sync.py` (idempotent Linear -> Notion phase-issue sync engine with correlation-token adopt-before-create, managed-field allowlists, divergence log and degraded pending queue), `omp-plugin/scripts/hitl_queue.py` (persisted flock-guarded HITL question/answer/pause queue with dedupe, atomic batch, human-only immutable answers and pause/resume), `omp-plugin/scripts/pr_merge.py` (head-SHA-bound merge evaluator, scoped Muse bypass record with guard relax/restore and restore_ok, idempotent ensure_pr, deterministic PR body with redaction, audit trail), and shipped `chain` entries in `omp-plugin/registry/skill-chains.json`. See `docs/core/V18-COMPONENTS.md`.
- Skill cross-reference chains (v17 phases 71-72): `omp-plugin/registry/skill-chains.json` + `omp-plugin/scripts/skill_chains.py` validate, resolve and run a subcommand's Superpowers / Cursor-plugin skills -> pstack workbook chain with structured output and per-class exit codes; fan-out briefs show a `## Cross-referenced skills` section and the runner work order carries the overlay `superpowers` list. See `docs/core/SKILL-CHAINS.md`.
- Superpowers layer (v16 phases 68-69): pinned `superpowers` submodule layered over every subcommand by `omp-plugin/registry/superpowers.json` and `superpowers_overlay.py` (worker iron laws and directives in fan-out briefs, orchestrator step flow, one off switch, drift check in CI), the `superpowers-skill` stack resource kind, the `superpowers-delivery` stack and a read-only `superpowers` bridge subcommand. See `docs/core/SUPERPOWERS.md`.
- Workpool, memory fabric and session steering (v15 phases 62-64): `workpool_plan.py` (up to 32 workers, default 10, one unit per subcommand per wave), `memory_fabric.py` (scoped, deduped, secret-scrubbed log; Substrate outbox/ingest as untrusted data) and `session_steer.py` (accept/retry/escalate/proceed/hold/skip/repin with breaker and failure-ratio halts and human overrides). See `docs/core/WORKPOOL.md`.
- Tornado edge and pool bridge (v15 phase 65): `X-Request-Id`, JSON errors and 404, access log, unauthenticated booleans-only `/ready`, bearer-gated Prometheus `/metrics`, read-only `pools`/`pool`/`workpool-plan`/`fabric`/`fabric-brief`/`steer`/`steer-history` bridge subcommands and a Workpools UI panel.
- Parallel stack lanes (v15 phase 66): optional `steps[].lanes` in workflow stacks and the `parallel-diagnosis` stack; steering expands lanes into one-wave units on distinct workers.
- SSE hardening (v14 phase 58): `POST /stream/ticket` sets an `HttpOnly; SameSite=Strict; Path=/stream` cookie (optional `Secure` via `CORE_COOKIE_SECURE`), `GET /stream` rejects query tickets and consumes the cookie once, and `StreamHub` uses a recursive Linux inotify watcher with debounce, root-loss polling fallback/re-arm, rename-detecting signature digest and lazy bounded scanning.
- HTTP and bridge hardening (v14 phase 59): read-only bulk `stack-breakers` bridge subcommand; UI fetches `stacks` + `stack-breakers` in parallel; shared `CoreHandler` security headers on every handler; JSON responses `Cache-Control: no-store`; `CORE_MAX_BODY_BYTES` (default 1 MiB) JSON 413 on `/dispatch`, `/checkpoints/*` and `/stream/ticket`; config rejects nan/inf shutdown timeouts and defaults blank numeric env values.
- Deterministic code-quality gate (v14 phase 60): `omp-plugin/scripts/code_quality.py` (AST rules: bare-except, swallowed-exception, mutable-default, eval-exec, shell-true, open/path-text-without-encoding, assert-in-product; web rules: dom-html-sink, js-eval), comment-only rule-specific inline allowlist, 10-check self-test, exit 0/1/2, wired into CI Core tools guard and documented in `docs/core/ARCHITECTURE.md` §9; existing violations fixed.

- Governed cue namespace (v13 phase 54, SPE-48092): `omp-plugin/registry/tools.json`
  records `cue_namespace` (version, `governed_by`, families with allowed weights) and
  every cue is a `[pattern, weight, family]` triple allocated from it; the validator
  rejects ungoverned cues, unknown families, disallowed weights, duplicate patterns
  and unallocated families. Runner labels are `cue:<family>:<pattern>` and every
  selection outcome logs mode, tool, score, cues and rationale.
- Live UI push via Tornado SSE (v13 phase 55): `POST /stream/ticket` mints a
  single-use hashed ticket and `GET /stream?ticket=...` streams `event: ready` then
  `event: change` when `<CORE_REPO_ROOT>/.gsd` changes; the UI uses EventSource and
  stops the 2 s poll while streamed, falling back to polling on error.
- Workflow stacks panel in `/ui` (v13 phase 56): stacks list with step chains and
  breaker state; selecting a stack shows its resolved plan (steps, workbooks,
  resources, breaker settings). Three new cross GSD-Core/Cursor stacks:
  `security-hardening`, `release-closeout`, `migration-wave` (8 stacks total).
- Workflow-stack suite-router entry (v12 phase 50): `workflow-stack` is a first-class
  coupled suite entry in `suite_route.py` / `suite_route.ts` (`suite_entry:
  "workflow-stack"`), so stack prompts (`plan-build-ship`, `review-ladder`, ...,
  "stack the workflows together with a circuit breaker") route without an explicit
  first token. `command-suite.md` gains `## workflow-stack`, SKILL.md its Suite
  selection row; no bare `stack` pattern (existing `ci-ship` fixtures unchanged).
- Bridge script isolation (v12 phase 51): `core_app/bridge.py` loads only the
  `omp-plugin/scripts` modules each subcommand needs, caching successes per
  (repo root, script). A missing or broken script returns 503 naming it only for
  the subcommands that need it; other subcommands keep working and a fix recovers
  without restart.
- Per-workbook verification evidence (v12 phase 52): join events for multi-workbook
  units carry `workbooks` and post-verification `steps` (`[{workbook, ok}]`, an
  optional envelope key so single-workbook events are unchanged); the reducer
  exposes unit `steps`; run-tree workbook nodes show `succeeded`/`failed` per
  workbook from aligned steps; `dispatch_trace` adds `steps_consistent`.

### Fixed

- Checkpoints: a rollback saves a backup checkpoint first, records its progress, reports failures and re-attaches the captured branch; capture and rollback are serialised per store (#144).
- Checkpoint restore safety: restored files are written through temporary files and never through links; restore never writes into `.git` or the store; hostile snapshot entries are refused before anything changes; blobs are verified when read (#179, #205, #214).
- Checkpoint restore fidelity: file and directory modes and directory symlinks are captured and restored; snapshots without modes take the executable bit from git; tracked files in excluded directories are restored from the index (#231, #233, #236, #240, #241).
- Checkpoint revert: a failed rollback restores the git index, and moved branches and the index are reverted even when HEAD cannot be (#237, #243).
- Checkpoint rollback no longer runs `git checkout -f`: HEAD and the index move without rewriting the worktree, a branch another worktree is using is refused, a revert leaves commits made since in place, and a file or symlink standing where a tracked dependency directory belongs (for example an `npm link`ed package) fails the rollback with `refusing to replace` instead of being deleted (#244).
- Checkpoint rollback deletes unrecorded files only after every write succeeds, keeps recorded empty directories, renames a case-only rename back instead of deleting it, refuses non-canonical record paths and is no longer blocked by a `rebase --update-refs` stack in the same worktree (#245).
- A checkpoint revert collects per-path errors and carries on with the other paths, deletes nothing after a failure, and touches tracked dependency files only for projects whose HEAD the rollback had moved (#246).
- Routing: tool names match regardless of case, `ci`/`pr`/`checks` cues match whole words only (ordinary words no longer route to the merge workflow), and long prompts no longer backtrack for seconds (#147).
- Gates fail closed: duplicate rubric ids and malformed gate input block, `review_gate` records each verdict once, the link gate checks reference links and rejects targets outside the repository, and the secret scan covers every tracked file (#164, #165, #202, #210).
- Secrets: PGP private key blocks are redacted by both engines (#252).
- Secrets: every redactor uses one pattern table, question text is scrubbed before truncation, and both run kernels redact prompts, notes and evidence before writing `.gsd/` (#146, #167, #170, #174, #200).
- `/gsd-poteto` flow: a gate opens only on an explicit approval, an accepted risk applies only to the content asked about, repeated blocks reuse the open question, finished worker results survive holds and crashes, an unsynced landed phase is synced on rerun, the goal defaults to the phase title and bad input is a usage error (#185, #186, #188, #193, #197, #207).
- Fan-out: the manifest records each run as it is dispatched, an aborted dispatch fails its runs and `join` refuses it, `join` refuses a changed predicate or another unit's run, predicate process groups are killed, and ids ending in a newline are rejected (#187, #191, #203, #206, #213).
- Run kernels: run transitions are locked, run ids and records are validated, a raised dispatch fails its run, state files are written atomically with mode 0600, unreadable records are skipped with a warning, and crashes or unreadable files exit 2 instead of the fallback code 1 (#184, #209, #211, #230, #232).
- `gsd-run`: non-ASCII text and artefact paths are handled as in `runner.py`, the default registry comes from the binary's checkout and a closed stdout no longer changes the exit code (#180, #181).
- Concurrent writers no longer lose data: stack breaker, fabric ack and torn fabric tails, phase verification state and the HITL substrate mirror are locked; wrong-typed steer input exits 2 (#149, #172, #173).
- `omp` subagent prompts starting with `-` or `@` are no longer read as flags or files (#169).
- Integrations: the Substrate client refuses redirects and requires https off loopback (a plain-http remote `SUBSTRATE_MCP_URL` now counts as unconfigured), `ui_capture` cannot write outside the repository, agent live state is atomic and non-UTF-8 git paths no longer crash (#155).
- HTTP bridge security: with `CORE_CHECKPOINT_TOKEN` set only that token may use `/checkpoints/*`; checkpoints are refused when the default root is `$HOME` or above; the Solana RPC URL and Databend DSN stay out of argv and the Databend mirror is private; bodies and idle connections are bounded; 500s no longer return exception text (#176, #178, #189, #190, #194, #196).
- HTTP bridge lifecycle: work runs off the event loop, shutdown signals are handled before the port opens, queued jobs get 503 during shutdown, a running capture or rollback may finish, and failed rollbacks and script load errors are logged (#144, #192, #199, #204, #208).
- Live UI and stream: change events are no longer starved or flooded, stale replies are dropped, a rejected token signs out, the detail panel and focus survive redraws and the event stream reconnects (#166, #171, #195, #198).
- `agent_live.py`: the header over queued steering no longer says an operator sent it when another agent did.
- Completion verdicts: `"exit_code": false` no longer counts as exit status 0, and an artefact outside the repository (an absolute path, `""` or `.`) is no longer evidence.
- `duet-poteto.sh` finds the repos root from its own checkout instead of assuming
  `/root/src/repos`.
- v14 review fixes (PR #95): default server stream hub watches `Config.resolved_repo_root()`; `.gsd` delete/rename falls back to polling and re-arms inotify; watcher baseline is taken after watch installation; `/dispatch` 200 responses send `Cache-Control: no-store`; SSE 401 JSON and stack failure states are explicit; UI `loadStacks` has a stale-response generation guard; `code_quality.py` markers ignore string literals and suppress only the named rule, `dom-html-sink` ignores `==`/`===` and catches `+=`, and I/O/UTF-8 errors exit 2.

- `fanout_dispatch join` events for multi-workbook units no longer lose the workbook
  list (`workbooks` was omitted, leaving only `workbook: null`); they now carry
  `workbooks` and the per-workbook `steps`.
- `fanout_dispatch join` no longer trusts a `done` run record's status alone: a
  done record must still carry a verdict that satisfies the tool's evidence
  rules (no predicate re-execution, join stays idempotent) and its tool must be
  in the registry. `dispatch_trace.py` neutralises C0/C1 control sequences in
  every rendered cell and flags manifests that reuse a unit id (Muse F-1..F-3).

### Added

- Multi-workbook units (v10 phases 44–45): a unit may bind a subcommand that declares
  several steps workbooks. It keeps one run record and one verdict, gets one brief per
  workbook (verbatim, with `Workbook: <path> (i of K)`) and one kickoff listing them in
  order; `verify` becomes a list of K predicates and `fanout_dispatch join` re-executes
  every one in workbook order with no short-circuit, reporting per-workbook `steps`.
  Events, the reducer, the run-tree (K workbook nodes `unit:<id>/workbook/<i>`) and the
  trace (one verbatim brief per workbook, no sibling workbook text, distinct paths, a
  `workbook`/`workbooks` disagreement flag) all carry the list. Single-workbook output and
  historical manifests/logs are unchanged. `tool_registry` rejects a duplicate playbook
  path within a tool. No real tool declares more than one workbook yet.
- Workflow stacks and circuit breaker (v11 phases 47–48): `omp-plugin/stacks/*.json`
  holds five cross GSD-Core/Cursor stack resources that compose registered suite entries
  in order and name the upstream GSD-Core workflows and Cursor plugin skills/playbooks
  they chain. `omp-plugin/scripts/workflow_stack.py` validates/list/plans them (fail
  closed on unknown/duplicate tools, bad paths or kinds, breaker bounds), and drives a
  per-stack circuit breaker (closed/open/half_open, atomic state under
  `.gsd/workflow-stacks/<id>/breaker.json`, `check`/`record`/`state`, deterministic
  `--now`). New `workflow-stack` registry tool (`/gsd-poteto workflow-stack <id> ...`)
  and read-only Tornado bridge subcommands `stacks`, `stack-plan`, `stack-breaker`;
  `docs/core/WORKFLOW-STACKS.md`; CI core-tools guard runs its self-test.
- `docs/core/TORNADO-DECISION.md` records why Tornado stays the pinned framework, what it
  serves, its limits and when to revisit.

- Omp live UI (v10 phase 43): `GET /ui` serves a framework-free, keyboard-accessible
  run → unit → subcommand → workbook view (`core_app/ui.py`, `core_app/static/`) that polls the
  phase 42 `run-tree` subcommand every 2 s while a run is live. Strict CSP (no inline script or
  style), token kept only in a JS closure, run strings rendered via `textContent` only; honest
  not-connected / access-denied / unavailable / unreachable / empty / partial / error states.
  Behaviour is covered by `tests/test_core_ui.py` and node-driven `tests/test_core_ui_js.py`.
  See `docs/core/HTTP-BRIDGE.md`.
- Core HTTP bridge (v10 phase 42): `core_app/bridge.py` registers seven read-only,
  bearer-token-gated subcommands on the existing Tornado `/dispatch` registry
  (`tools`, `route`, `runs`, `run-tree`, `events`, `trace`, `fanout-plan`) over the
  real dispatch chain, so clients no longer shell out per call. `/dispatch` gains
  per-subcommand `auth`/`wants_config` metadata and a typed `SubcommandError`;
  `help`/`version` are unchanged. `Config.repo_root` / `CORE_REPO_ROOT` selects the
  checkout; `dispatch_events.list_runs` replaces a duplicated scan. See
  `docs/core/HTTP-BRIDGE.md`. Tornado stays the pinned framework (no new dependency).
- Near-miss first-token warning (v9 phase 41): a `/gsd-poteto` first token that
  looks like a mistyped subcommand (`ci_ship`, `ci-sh`, `ci-ships`, `/refactr`)
  still routes as before but now carries `selection.warnings` with suggestions
  (`WARNING:` on stderr); `runner.py dispatch --strict-first-token` makes it a
  usage error with nothing recorded. Free text never warns (frozen corpus guard).
- v9 "Dispatch visibility" closeout (phase 40): audit with real-drill
  evidence under `.planning/phases/40-closeout/`, STATE decision 32. One gap is
  recorded for the owner: warn-then-error for silent first-token fallback is
  not implemented (no prefix matching exists).
- Dispatch events (v9 phase 39): `dispatch_events.py` defines a versioned,
  additive-only event envelope with failure-isolated emission to
  `.gsd/_events/<run_id>.jsonl` (allowlisted fields, secret scrub, control
  characters neutralised, flock-sequenced single-write appends, tolerant
  reader, pure commutative reducer). `fanout_dispatch.py` `dispatch`/`join`
  emit `run.started`, `unit.*` and `run.finished`; payloads and exit codes
  are unchanged. `dispatch_runtree.py` renders the run → subagent →
  subcommand → workbook tree as TUI / script-free HTML / JSON with
  loading, empty, live, complete, partial, error and large states,
  keyboard navigation and no-colour output.
- Dispatch visibility (v9): `dispatch_trace.py` renders which
  subcommand and workbook each fan-out worker was bound to, as JSON, a
  self-contained HTML dashboard, or an ANSI terminal table, and asserts
  N bound units → N distinct subcommands → N distinct workbooks with
  one workbook verbatim per brief and the kickoff line-1 contract.
  `fanout_dispatch.py join` is now idempotent (a `done` run is not
  re-verified; `blocked`/`failed` runs are refused as terminal) and
  walks run states forward-only.
- Wave 1 — 10 GSD-derived subcommands (PR #57): planning-stats,
  progress-report, nyquist-gap-audit, workflow-forensics,
  thread-store, handoff-packet, plan-import-check,
  docs-ingest-inventory, codebase-inventory, milestone-close-check.
- Wave 2 — 10 plugin-derived subcommands (PR #58): pstack-docs-check,
  new-plugin-pr-check, marketplace-inventory,
  orchestrate-plan-check, merge-conflict-scan, pr-tidy-check,
  bench-claim-check, verification-map-check, work-digest,
  blast-radius-scan.
- Tool registry grows from 42 tools to 52 after wave 1 and 62 after
  wave 2 (phase 21 spec PR #56; wave 1 PR #57; wave 2 PR #58).
- Live-leg honesty: the live git legs in merge-conflict-scan and
  work-digest are host-side honest-unavailable when absent; their
  fixture legs are proven, and no live claim is made beyond that.
- Autonomous routing solidification (v7, PRs #64-#67 + this
  closeout): every `/gsd-poteto` call now autonomously selects its
  subcommand — first-token explicit parsing, single-+5 name
  scoring, cue rebalance (all 71 tools reachable by natural
  phrasing), canonical selection log, `dispatch --dry-run`;
  pstack workbook wiring (22 playbooks: sole-leg routing incl.
  new `watch-pr` babysit split and 8 new entries; registry
  42 -> 63 -> 71 tools); full selection corpus (positives for
  every tool, negatives, parked ties; programme-brief case stays
  xfail); `roadmap_crud` write guardrail (refuses when Progress
  phases exceed its heading model); pure SHA-bound merge-gate
  evaluator + HITL record validation (`integration_gate.py`);
  live tracker sync stays projection-mode until a parent
  live-read record exists (no live claim).
- Dispatch chain solidification (v8, PRs #70-#72 + this closeout):
  the subcommand→workbook→Swarm-worker execution chain is now
  mechanically enforced, not prose. Six prior-session tools
  registered (workbook-sync, cursor-brief, lifecycle-next,
  poteto-explain, review-gate, sync-ledger; registry 71 -> 77,
  PR #71) with corpus positives, CI guards, and Core tools rows;
  four correctness bugs Muse found in them fixed + regression-tested
  (poteto_explain --phase str->int; sync_ledger symlinked apply.lock
  and non-string remote_id fail closed). New swarm-kind
  `fanout-dispatch` tool (PR #72, registry 77 -> 78): an N-unit
  assignment dispatches as N recorded subcommand runs
  (record-before-work), each worker brief carries exactly ONE
  workbook's steps verbatim with source attribution, kickoffs carry
  the exact line-1 contract, and join gates completion on per-unit
  evidenced verdicts (validate before transition; refusal leaves the
  record untouched; trivial leg-only evidence refused). Ambiguity,
  router fallback, missing playbook leg, and same-tool collision park
  for HITL with no run record; plan and --dry-run are zero-mutation
  and byte-identical. Proven by a 5-worker drill on the live registry:
  5 distinct subcommands -> 5 distinct workbooks -> 5 run records ->
  join 5 done. Selection (v7) unchanged; frozen-22 corpus outcomes +
  sole programme-brief xfail intact. Live Linear/Notion tracking
  authorized by the owner this run (parent SPE-49926 + subs
  SPE-49927..49930; Notion milestone-page v8 section); sync-map H-4
  live-read confirmation recorded. Muse provider stays parked
  (decision 29).
- Muse provider (in progress): phase-25 spec + protocol ledger
  (PR #60) and a pre-freeze Omp extension skeleton at
  `omp-plugin/providers/muse-app/` (PR #61) registering one
  `Muse Wonder Full` model whose stream reports honest
  unavailable. Live Muse app chat does not work yet: the
  phase-26 logged-in protocol capture is blocked (no browser
  relay / HAR / X session on the build host); no endpoint is
  guessed and no live claim is made.


### Changed

- `workflow_stack.py check|record` default `--now` to the current UTC time when omitted (explicit `--now` stays deterministic; helper functions still take an explicit timestamp).
- Tornado is pinned to 6.6.2.
- CI enforces `mypy --strict`, wider ruff rules, `ruff format` and coverage floors; `git blame` can skip the one-shot format commit with `.git-blame-ignore-revs` (#249-#251).
- Faster steer calls on the HTTP bridge: the alternative ranker is built once per registry (#177).

## [5.0.0] - 2026-12-14

### Added

- Checkpointing: PR creation captures a snapshot of all projects registered
  in the checkpoint config under one global checkpoint, with per-project
  manifests; rollback is all-or-none (phase 19, PR #53).
- Substrate adapters for the Solana devnet, Databend/BendSQL, TimescaleDB,
  GreptimeDB, DragonflyDB, Hindsight, LightRAG, and Anda/KIP legs — real
  interfaces with local/simulated legs now, and live legs only when the
  environment credentials are present (never a fake pass) (phase 19,
  PR #53). No live leg is claimed: no such credentials existed on the
  dev host or CI, so every leg is simulated/unavailable as designed.
- Pinned Tornado app (Tornado is a pinned dependency via `pyproject.toml`
  and `requirements.txt`; CI installs it).
- Core Tornado app, fully configured (phase 18, PR #52): health/version
  endpoints, config, and graceful shutdown, hosting Core subcommand
  dispatch.
- Checkpoint hardening landed with phase 19 (PR #53): 401
  unauthenticated capture/rollback rejection, roots confinement,
  project existence/overlap validation, and symlink/mode/empty-dir
  snapshot fidelity.

### Changed

- Display name rebranded to "Core" (user-facing only; repository paths, the
  `/gsd-poteto` command, and `omp-plugin` paths are unchanged) (phase 17,
  PR #51).
- License clarified as AGPL-3.0-only; copyright holder is Spectrum Web Co
  (@swcstudiospace) (phase 17, PR #51).
- Installer now also installs the pinned Python dependencies
  (`pyproject.toml` / `requirements.txt`), including Tornado (phase 17,
  PR #51).

## [1.0.0] - 2026-12-10

### Added

- Initial submodule wiring (`7a9ddc0`): `gsd-core` and `plugins`
  submodules plus the `/gsd-poteto` Omp plugin.
- Poteto waves 2-4 glue, SKILL instructions, omp adapter, validator,
  schemas, and robustness docs (`ccdb9a1`, PR #1), reviewed via Muse.
