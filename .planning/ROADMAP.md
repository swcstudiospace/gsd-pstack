# ROADMAP — gsd-poteto (milestone v1)

## Milestone v1: gsd-poteto

Deliver a working poteto-mode playbook for GSD: repo foundation, poteto command,
omp adaptation, tracker integration (Linear + Notion + HITL), and gates + landing.

Progress:
- [x] Phase 1: Repo foundation
- [x] Phase 2: Poteto command
- [x] Phase 3: Omp adaptation
- [x] Phase 4: Trackers Linear + Notion + HITL
- [x] Phase 5: Gates + landing

### Phase 1: Repo foundation

Goal: Stand up the gsd-pstack repo skeleton (submodule layout, installer entry points)
so later phases have a stable base to build on.

Success criteria:
1. Repo layout with gsd-core + plugins referenced as submodules is in place.
2. Fresh-clone install path resolves both submodules without manual intervention.
3. Bump-bot decision (submodules vs. vendoring) is recorded in STATE.md.

### Phase 2: Poteto command

Goal: Implement the poteto-mode command that picks a playbook per phase type and
dispatches wave units to background workers.

Success criteria:
1. Poteto command selects the correct playbook for each phase type.
2. Wave units dispatch as background tasks with GSD ownership of state.
3. Unattended multi-phase run completes without manual orchestration.

### Phase 3: Omp adaptation

Goal: Adapt the runner to the omp-plugin environment without forking core behavior.

Success criteria:
1. Adapter layer targets omp-plugin paths without modifying gsd-core or plugins.
2. No forked or duplicated core logic remains in the adapter.
3. Omp session runs the poteto flow end to end against the adapter.

### Phase 4: Trackers Linear + Notion + HITL

Goal: Wire Linear and Notion trackers plus human-in-the-loop gates into the
poteto workflow.

Success criteria:
1. New Linear project is created and linked to milestone execution.
2. Notion pages reflect phase status through the run.
3. HITL checkpoints pause execution and resume on approval.

### Phase 5: Gates + landing

Goal: Enforce quality gates and land the milestone (merge, close-out, audit trail).

Success criteria:
1. Required gates run green before landing.
2. Direct initial push strategy lands the milestone branch cleanly.
3. Milestone close-out records evidence for all five phases.

## Milestone v2: Core Quality

Enterprise-ready code quality for gsd-pstack: truthful planning + tracking,
enterprise CI gates, core-tool tests with a thin TS twin, and cross-project
wiring audit. Base: `main` @ `f9287d5` (PR #7); branch `feat/core-quality-v2`.
v1 phases 1–5 are landed (PRs #1–#7) and are not re-executed.

Constraints (all v2 phases): Poteto principles — smallest change, deletion
before addition, name the data shape first, prove against the real artifact.
This repo only; `gsd-core/` and `plugins/` are read-only submodules (never
edit or copy). No new subagents; one `/gsd-poteto` command, no new user
syntax. Python is canonical (stdlib-only, deterministic, no network
installs). Greptile+Muse are skipped per user directive and the PRs #4–#7
precedent; the extended `foundation` CI is the merge gate, the deviation is
recorded in STATE.md, and Muse 5/5 is never claimed for v2.

Progress:
- [x] Phase 6: Planning truth + tracking
- [x] Phase 7: Enterprise CI gates vs BAR
- [x] Phase 8: Core-tool tests + TS twin
- [x] Phase 9: Cross-project wiring + audit

### Phase 6: Planning truth + tracking

Goal: ROADMAP and STATE tell the truth about v1 close-out and v2 scope, and
Linear + Notion mirror it.

Success criteria:
1. ROADMAP.md and STATE.md are truthful: STATE reconciled (v1 COMPLETE,
   PRs #1–#7 incl. #4–#7 @ `f9287d5`; v2 IN PROGRESS, phases 6–9, branch
   `feat/core-quality-v2`); no landed v1 work re-executed.
2. `roadmap.analyze` (or file inspection) reflects phase dirs 06–09 under
   `.planning/phases/` (8 files: CONTEXT.md + SUMMARY.md per phase).
3. Exactly one Linear parent issue exists for v2 plus 4 sub-issues (one per
   phase, stable keys `[v2-p6]`–`[v2-p9]`), reused on rerun, in team SPE /
   project P-SPE-17; IDs and URLs recorded in STATE.md Tracking.
4. The Notion mirror page reflects v2 phase status and links the Linear
   issues; its URL is recorded in STATE.md Tracking.

### Phase 7: Enterprise CI gates vs BAR

Goal: The `foundation` CI gate enforces the enterprise bar, proven by
seeded-failure drills.

Success criteria:
1. `foundation` fails when any workflow YAML fails to parse (seeded invalid
   YAML drill recorded).
2. `foundation` runs a secret scan and fails on a seeded secret (drill
   recorded; no real secret is ever committed).
3. `foundation` checks links in all markdown and fails on a seeded broken
   link (drill recorded).
4. Every gate above has a seeded-failure drill with observed exit codes
   recorded as evidence in the phase SUMMARY.

### Phase 8: Core-tool tests + TS twin

Goal: Core Python tools are covered by unittest (happy/edge/failure), with
one thin zero-dep TS twin at parity or a recorded non-viability decision.

Success criteria:
1. `unittest` happy-path, edge-case, and failure-path suites for the core
   tools run green.
2. ONE thin zero-dependency TS twin (node type-stripping, no `package.json`)
   passes self-tests at parity with the Python canonical — or the phase
   SUMMARY records a non-viability decision with evidence.
3. Python remains canonical, stdlib-only and deterministic; no network
   installs, no secrets in code or tests.

### Phase 9: Cross-project wiring + audit

Goal: Cross-project counts and catalog wiring cannot drift silently, and
every v2 acceptance criterion maps to evidence.

Success criteria:
1. Counts are drift-proof: catalog/doc counts are generated or checked, and
   a seeded drift fails the check.
2. `catalog_lint` exits 0.
3. The wiring audit maps every v2 acceptance criterion to evidence
   (file/command output), with zero unmapped criteria.
4. `gsd-core/` and `plugins/` submodule contents are untouched.

## Milestone v3: Core upgrade closeout (P-SPE-19 remediation)

Remediation of the gsd-poteto Core upgrade programme after the Phases
5–8 re-audit: close the workbook-coverage gap, file per-tool
verification evidence for the restored tools, demonstrate the flagship
on the real planning tree, and supersede the rival lane's closing
audit. Base: `main` @ `582c115` (PR #18).

Progress:
- [x] Phase 10: Workbook coverage completion
- [x] Phase 11: Restored-tools verification

### Phase 10: Workbook coverage completion

Goal: The two workbooks the Phase 3 inventory named — verify-forge's
forge-acceptance workbook and plugin-review's readiness workbook —
exist as real verification contracts and are the tools' citable legs.

Success criteria:
1. Both workbooks authored from their source skills' protocols, with
   steps/evidence fields and pass/fail verdict rules.
2. Registry: both entries `covered`, workbooks as their only legs;
   `catalog_lint` and discovery prove the coupling.
3. STATE.md decision 19 records the five estate tools' coverage
   end-state.

### Phase 11: Restored-tools verification

Goal: Per-tool verification evidence for the 7 tools restored by
decision 18, gathered against current main.

Success criteria:
1. Legs derived per tool via the single derivation; every path leg
   resolves to a real file.
2. Verdict gate driven both ways per tool: passing probe completes,
   failing probe blocks with the record untouched.
3. Evidence filed in the phase VERIFICATION.md.

## Milestone v4: GSD-Core/Cursor crossover expansion

20 core-workflow enhancements crossing over GSD-Core skills and
Cursor plugins, selected from three evidence lanes
(`.planning/audit/v4-candidates-gsdcore.md`,
`.planning/audit/v4-candidates-plugins.md`,
`.planning/audit/v4-candidates-livelegs.md`; pool 24 justified,
20 selected per HITL 2026-12-13). Base: `main` @ `8f98e5b` (PR #21).

Constraints (all v4 phases, as v2/v3 plus): gate = Muse 5/5 + green
`foundation` (STATE decision 7 restored, no waiver); one PR per
phase; autonomous merge on green+5/5; tracking = Ultrathink graph
rows SPE-47941..SPE-47947 (no new Linear creates, ultrathink-sync
owns updates); `gsd-core/` and `plugins/` read-only; Python
stdlib-only canonical (host drivers labelled as such).

Progress (2026-12-14):
- [x] Phase 12: Milestone v4 commissioning (PR #22)
- [x] Phase 13: GSD-Core crossovers (slices PR #28, #30–#35)
- [x] Phase 14: Plugin crossovers (slices PR #36–#42)
- [x] Phase 15: Live-leg closure + quality hardening (slices PR #43–#47)
Landed as pin PR #27 + 19 per-enhancement slice PRs (per-phase
PRs #23–#25 closed superseded, HITL split 2026-12-13); each at
Muse 5/5 + green `foundation`. Registry 42 tools; see STATE
decision 24 + landing record.

### Phase 12: Milestone v4 commissioning

Goal: HITL decisions, evidence-based selection of 20, and this
ROADMAP/STATE/CONTEXT record land on `main`.

Success criteria:
1. STATE decisions 21-22 record HITL (20 enhancements; strict
   Muse 5/5 + `foundation`; per-phase PRs; autonomous merge) and
   the 24→20 selection with deferral reasons.
2. Candidate evidence files for all three lanes are filed under
   `.planning/audit/`; every selected enhancement names its
   upstream paths, script/test artifacts, and verification leg.
3. Phases 12-15 CONTEXT+PLAN artifacts exist; local gates green.

### Phase 13: GSD-Core crossovers (7 enhancements)

Goal: executable Omp legs for uncovered GSD-Core skills E-G1..E-G7.

Success criteria:
1. `planning-health`, `roadmap-crud`, `discuss-forge`,
   `uat-test-plan`, `ai-spec-check`, `capture-queue`,
   `graphify-lite` land with scripts/workbook legs and unittests.
2. Registry rows added; every verification leg resolves;
   `catalog_lint` exits 0 (router/TS parity if discuss-forge
   touches the router).
3. `python3 -m unittest discover -s tests` green incl. new suites.

### Phase 14: Plugin crossovers (7 enhancements)

Goal: consumer-side crossovers for absent/partial Cursor plugins
E-P1..E-P6 + E-P11.

Success criteria:
1. `cursor-sdk-scan`, `harness-drift`, `cli-agent-lint`,
   `teamkit-gate-check`, `pstack-recall-packet` (memory_bridge
   `--capsule`), `advisor-consult`, `plugin-schema-check` leg land
   with scripts and unittests.
2. Read-only scanners run against the live `plugins/` tree with
   filed output; `plugins/` contents untouched.
3. Registry rows/legs resolve; `catalog_lint` exits 0.

### Phase 15: Live-leg closure + quality hardening (6 enhancements)

Goal: close host-provable legs E-L1/E-L2/E-Q1 and land E-P7..E-P9.

Success criteria:
1. `ui_capture.py` + fixture: live capture filed on this host;
   absent-browser path records `INCONCLUSIVE` (exit 2), never a pass.
2. ui-review-loop artefacts leg points at the workbook record;
   grading leg stays honestly host-conditional.
3. BAR B6 secret scope covers `tests/` in `quality_gate.py`,
   `docs/quality/BAR.md`, and CI self-test; seeded-secret drill fails.
4. `thermo-review`, `continual-learning-bridge`, `canvas-packet`
   land with unittests; milestone audit recorded in STATE.

## Milestone v5: Core (phases 16–20)

Display-name rebrand to "Core", AGPL-3.0-only licensing, pinned
Tornado app, and PR-triggered checkpointing with substrate adapters.
Full criteria: `.planning/phases/16-core-v5/REQUIREMENTS.md`
(AC-REBRAND/LICENSE/CHANGELOG/INSTALL/APP/CKPT/GATE); HITL decisions
and landing evidence: STATE decision 25. `gsd-core/` + `plugins/`
read-only, pins unchanged since `ad143d7`.

Progress:
- [x] Phase 16: Milestone v5 "Core" commissioning (PR #51)
- [x] Phase 17: Rebrand / assets / license / docs / installer / CI-deps (PR #51, merged `ce6e4d6`)
- [x] Phase 18: Tornado app, fully configured (PR #52, merged `de58cc6`)
- [x] Phase 19: Checkpointing: model + adapters + ledger, incl. Muse-loop hardening (PR #53, merged `eee782f`)
- [x] Phase 20: Gates / PR / merge / audit closeout — merged (v5 closeout PR; v5 recorded complete through PR #53 merged, see STATE decision 25)

v5 closeout note: phases 16+17 landed via PR #51, phase 18 via
PR #52, phase 19 via PR #53 (Muse 5/5 @`77c6bb3`, armed
auto-merge `eee782f`; loop scores 4-capped/2.5/1.5/3 → 5/5). No
substrate leg is claimed live — no Solana/Databend/Timescale/
Greptime/Dragonfly/Hindsight/LightRAG/Anda credentials existed on
the dev host or CI, so every leg is simulated/unavailable as
designed and live paths behind env gates remain unproven until
credentials are present (STATE decision 25d). This closeout PR
(phase 20 record) also deletes the stale
`.muse-review-artifacts/shadow-1.json` (3/5 shadow @`2d0e685`)
landed via the PR #53 squash; the final 5/5 verdict lives in the
Muse run log, not the repo tree. The closeout PR merged (v5 closeout PR).

## Milestone v6: Subcommands (phases 21–24)

20 new executable subcommands in two waves of 10 (wave 1
GSD-derived, wave 2 plugin-derived), selected by evidence audit.
Full criteria: `.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`
(16 ACs + 20-row contract table); HITL decisions and landing
evidence: STATE decision 26. `gsd-core/` + `plugins/` read-only,
pins unchanged since `ad143d7`.

Progress:
- [x] Phase 21: Milestone v6 "Subcommands" specification — frozen 20-row selection (PR #56, merged `a0e54be`)
- [x] Phase 22: Wave 1 — GSD-derived 10 subcommands (PR #57, merged `d6397ba`)
- [x] Phase 23: Wave 2 — plugin-derived 10 subcommands (PR #58, merged `ad0d00b`)
- [x] Phase 24: Gates / PR / merge / audit closeout — merged (PR #59 `46e176b`; v6 recorded complete through PR #58 merged, see STATE decision 26)

v6 closeout note: registry grows 42 → 52 (wave 1) → 62 tools
(wave 2). No live claim: the live git legs in merge-conflict-scan
and work-digest are host-side honest-unavailable when absent —
fixture legs are proven, and no live leg is claimed beyond that
(STATE decision 26d). Phase-24 closeout PR #59 merged `46e176b`
(Muse 5/5 round 1, foundation green).

## Programme: Muse provider (phases 25–28) — IN PROGRESS, BLOCKED

Omp provider for the Muse APP (`muse.ai`, one model
`Muse Wonder Full`, stored login, chat-only). Full spec:
`.planning/phases/25-muse-provider/`; STATE decision 27.

Progress:
- [x] Phase 25: Spec + protocol ledger (PR #60, merged `5848bf5`)
- [x] Phase 27 (interim): pre-freeze extension skeleton +
  mocked tests (PR #61, merged `b7ece4a`; live stream reports
  honest unavailable)
- [ ] Phase 26: Logged-in capture + protocol freeze — PARKED
  (2026-12-15 capture done: chat is a Noise/attested WebSocket,
  not freezable as a wire protocol; see STATE decision 29)
- [ ] Phase 27 (live): real transport over the phase-26 freeze
- [ ] Phase 28: Install / docs / opt-in live smoke / closeout

## Milestone v7: Autonomous routing solidification (phases 29–33)

Solidify subcommand + workbook autonomous selection for every
`/gsd-poteto` call: cue/scoring rebalance (every tool reachable by
natural phrasing), first-token explicit parser, canonical
selection log, pstack workbook wiring (legs + new entries incl.
`watch-pr` babysit split), full selection corpus, roadmap_crud
guardrail, dry-run, sync/merge gate evaluator. Evidence:
`.planning/run-ledger/` (discovery + designs n1–n8); spec:
`.planning/phases/29-routing/`. HITL locked: canary-then-remaining
(this spec PR is the canary), planning-via-Notion sync, absolute
5/5 merge gate, one workbook per step. STATE decision 28 on
closeout. Hand-edited entry — `roadmap_crud` writes are forbidden
on this file this run (H-1 hybrid).

Progress:
- [x] Phase 29: Routing solidification spec + discovery ledger (PR #64, merged `60d1718`)
- [x] Phase 30: Routing core — `watch-pr`, first-token parser, single-+5, canonical log, `--dry-run` (PR #65, merged `1c222da`; registry 62→63)
- [x] Phase 31: Workbook wiring — 8 further entries, leg fixes (PR #66, merged `ea48c0a`; registry →71)
- [x] Phase 32: Corpus completion + xfail promotions + roadmap guardrail + integration gate + resilience fixtures (PR #67, merged `29680ea`)
- [x] Phase 33: Closeout — errata cleanup, consolidation map, STATE/CHANGELOG record, audit (PR #68, merged `79c80c3`; see STATE decision 28)

## Milestone v8: Dispatch chain (phases 34–37)

Solidify the EXECUTION chain from subcommand to worker: land the six
built-but-unregistered prior-session tools, then bind Swarm fan-out
mechanically — N work units dispatch as N recorded subcommand runs,
each worker brief carries exactly ONE workbook's steps, and join
verifies per-unit evidence before any run reaches done. Selection
(v7) is unchanged; this milestone closes the dispatch→workbook→worker
gap. Criteria: `.planning/phases/34-dispatch-chain/REQUIREMENTS.md`;
commissioning decisions: STATE decision 30. HITL locked: live
Linear/Notion writes authorized by the owner's instruction this run;
merge gate unchanged (Muse 5/5 + green `foundation`, decision 24
pin). Hand-edited entry — `roadmap_crud` writes stay forbidden on
this file (H-1 hybrid, v7 precedent).

Progress:
- [x] Phase 34: Commissioning canary — spec + planning records + Linear/Notion tracking (PR #70, merged `0992bff`)
- [x] Phase 35: Orphaned-tool wiring — registry 71→77, Core tools rows, CI guards, corpus positives (PR #71, merged `609871d`)
- [x] Phase 36: Fan-out dispatch chain — `fanout-dispatch` binding tool + tests + 5-worker real-artifact drill (registry 77→78) (PR #72, merged `4559af1`)
- [x] Phase 37: Closeout — audit, live tracker sync, STATE/CHANGELOG record (this PR; pending merge at time of writing)

### Phase 34: Commissioning canary

Goal: v8 spec, planning records, and tracker setup land on main as
the canary PR (docs + tracking only, no code changes).

Success criteria:
1. ROADMAP v8 section + STATE commissioning record (decision 30) are truthful and complete.
2. Phase 34 CONTEXT.md + REQUIREMENTS.md freeze the v8 acceptance criteria.
3. Exactly one Linear v8 parent + 4 sub-issues (stable keys `[v8-p34]`…`[v8-p37]`), IDs recorded in STATE.
4. Notion milestone page carries the v8 section linking the Linear issues.

### Phase 35: Orphaned-tool wiring

Goal: The six prior-session tools become registered, documented,
CI-guarded Core tools with corpus positives (registry 71→77).

Success criteria:
1. Six registry entries validate; entry points + artefact legs resolve; `catalog_lint` exits 0.
2. One corpus positive per tool (margin ≥ 2); frozen-22 + sole xfail unchanged.
3. CI Core tools guard compiles + self-tests all six; full suite green.
4. `command-suite.md` Core tools rows added; no trio/TS change.

### Phase 36: Fan-out dispatch chain

Goal: `fanout-dispatch` binds N work units to N recorded subcommand
runs with one workbook per worker brief, and join gates completion
on per-unit evidence — proven by a 5-worker drill on the real
registry + playbook tree.

Success criteria:
1. Tool + unittest suite land (stdlib, deterministic, dry-run zero-mutation).
2. 5-unit drill: 5 distinct subcommands, 5 distinct workbooks, 5 run records, kickoffs carry the exact line-1 contract, assignment briefs carry verbatim workbook steps.
3. Refusals park (ambiguity, same-tool collision, missing leg); join refuses unevidenced completion.
4. SKILL.md + workbook-routing.md + Core tools row + CI guard wired; registry 77→78.

### Phase 37: Closeout

Goal: Audit every v8 AC to evidence, sync trackers live, record the
milestone complete.

Success criteria:
1. Audit maps all ACs to evidence; zero unmapped.
2. Final head green (full suite, catalog_lint 78 tools, corpus, byte-identical drill re-run).
3. Linear/Notion reflect done; STATE decision + CHANGELOG + ROADMAP closeout landed.

## Milestone v9: Dispatch visibility (phases 38–41)

Make the subcommand → workbook → Swarm-worker chain observable and its
failure semantics explicit. Decisions (owner HITL, 2026-12-16): fan-out
failure is collect-all across subagents (workbook chains inside one
subcommand stay fail-fast); silent fallback / prefix matching follows
warn-then-error; the merge gate is the existing Muse/ultrathink-ship
5/5 review score plus green `foundation` CI. Facts ledger: dispatch
chain = `runner.py` + `fanout_dispatch.py` + `tools.json` (78 tools);
fan-out is 1 unit → 1 subcommand → 1 workbook leg and join is
per-unit independent (= collect-all today); `runner._first_token_hit`
is exact-name only, so no prefix matching exists; no event/telemetry
module and no Omp UI framework were found under `omp-plugin/` (NOT
FOUND at commissioning; superseded: the event module landed in phase 39,
and the phase 38 CONTEXT.md now exists). Hand-edited
entry (`roadmap_crud` writes stay forbidden on this file).

Progress:
- [x] Phase 38: Dispatch trace + join hardening — `dispatch_trace.py` (json/html/tui), idempotent forward-only `fanout_dispatch join` (PR #76 merged `4983c5a`; verified: 47 tests, self-tests, catalog_lint; Muse findings F-1..F-3 closed in the follow-up PR)
- [x] Phase 39: Event envelope + Omp UI components — `dispatch_events.py` (versioned envelope, failure-isolated emit, reducer) + `dispatch_runtree.py` (TUI/HTML run-tree, six states + large layout) + `fanout_dispatch` emission (PR #79 merged `f537bd4`; Muse 5/5, green `foundation`)
- [x] Phase 40: Closeout — audit (`.planning/phases/40-closeout/AUDIT.md`, one recorded gap), tracker sync, STATE decision 32 / CHANGELOG (this PR)
- [x] Phase 41: Near-miss first-token warning — `runner.near_miss()` + `selection.warnings` + `--strict-first-token`; closes the phase 40 audit gap (owner chose Option A; this PR)

### Phase 38: Dispatch trace + join hardening

Goal: Show which subcommand and workbook each fan-out worker was bound
to, and make join idempotent.

Success criteria:
1. N bound units trace to N distinct subcommands and N distinct workbooks; breaches exit 1.
2. Kickoff line-1 contract and one-workbook-per-brief are asserted.
3. Re-join of a done run does not re-execute its predicate; terminal non-done runs are refused; run states only move forward.
4. `python3 -m unittest tests.test_dispatch_trace tests.test_fanout_dispatch` green, `catalog_lint` exit 0, CI green, Muse 5/5.

### Phase 39: Event envelope + Omp UI components

Goal: Versioned event envelope with failure-isolated emission and Omp
run-tree UI states (loading, empty, live, error, partial, large) with
keyboard and no-color support.

Delivered: local JSONL transport (owner decision), envelope v1,
reducer, TUI/HTML run-tree, fan-out wiring. Contract and criteria:
`.planning/phases/39-event-envelope/PLAN.md`.

### Phase 40: Closeout

Goal: Audit every v9 criterion to evidence, sync Linear/Notion, record
the milestone complete.

Success criteria:
1. AUDIT.md maps every v9 criterion and owner decision to evidence; unmapped = 0.
2. Merged head re-verified (targeted tests, self-tests, catalog_lint, scan, quality gates).
3. Existing tracker rows updated; none created. Gaps recorded, not hidden.

### Phase 41: Near-miss first-token warning

Goal: Close the v9 owner decision "silent fallback / prefix matching follows
warn-then-error". A first token that looks like a mistyped subcommand still
routes as before but is warned about with suggestions; `--strict-first-token`
turns the warning into a usage error with nothing recorded.

Success criteria:
1. `ci_ship`, `ci-sh`, `ci-ships`, `/refactr` warn with the right suggestion; plain words, hyphenated English and every frozen-corpus prompt never warn (except the two designed near-miss cases).
2. Routing, scores, exit codes, run records and the selection log are unchanged.
3. `--strict-first-token` exits 2 and records nothing (real and dry-run).
4. Targeted tests, runner self-test, catalog_lint and quality gates green; Muse 5/5 + green `foundation`.

## Milestone v10: Core bridge, live UI and multi-workbook units (phases 42–46)

Goal: Core's Tornado app serves the real dispatch chain, an operator can watch
which subcommand and workbooks each fan-out unit was bound to, and one unit may
bind K workbooks (owner HITL answer "build it"). Tornado stays the pinned
framework (v5 decision 2).

Progress:
- [x] Phase 42: HTTP bridge — seven read-only bearer-gated `/dispatch` subcommands (PR #82 merged `59e2af8`)
- [x] Phase 43: Omp live UI — `/ui`, strict CSP, polling run-tree (PR #83 merged `5637955`; verified in a real headless browser)
- [x] Phase 44: Multi-workbook units — K briefs, one run, one verdict, `verify` list, join checks every predicate (PR #84 merged `d4d969d`; Muse 5/5)
- [x] Phase 45: Multi-workbook observability — `workbooks` through events, run-tree and trace (PR #85 merged `c402df7`; Muse 5/5; real-browser check)
- [x] Phase 46: Closeout — audit (`.planning/phases/46-closeout/AUDIT.md`), Tornado decision record (`docs/core/TORNADO-DECISION.md`), tracker sync (this PR)

### Phase 44: Multi-workbook units

Goal: A subcommand that declares K >= 1 steps workbooks binds as one unit with
one run and one verdict, K briefs (one workbook verbatim each) and a kickoff
listing them in order.

Success criteria:
1. K == 1 output is byte-identical to v9; historical manifests join as K == 1.
2. K > 1 with a `verify` that is not a list of K predicates parks (no run record); a non-steps or missing leg parks with a named reason.
3. Join re-executes every predicate in workbook order with no short-circuit and refuses with `workbook i/K <path>: <reason>`; the record is untouched on refusal and re-join runs no predicate.
4. A 5 x 5 proof (five tools, five workbooks each) binds, joins and completes.

### Phase 45: Multi-workbook observability

Goal: What phase 44 binds is visible in events, reducer, run-tree, trace and the live UI.

Success criteria:
1. Events carry an ordered validated `workbooks` list; an unsafe entry drops the event; old logs reduce to a one-item list.
2. Run-tree has K workbook nodes per unit; K == 1 node ids unchanged.
3. Trace requires one verbatim brief per workbook with no other workbook text, counts distinctness across all claimed paths, and flags `workbook`/`workbooks` disagreement.
4. Verified against the Tornado `/ui` in a real browser.

### Phase 46: Closeout

Goal: Audit every v10 criterion to evidence, record the Tornado decision, sync trackers honestly.

Known limits carried forward (see the audit): no real tool declares more than one workbook yet; workbook nodes show the unit's status (no per-workbook progress); the bridge loads its scripts together; the UI polls.

## Milestone v11: Workflow stacks and circuit breaker (phases 47–49)

Goal: the brief's remaining ask — cross GSD-Core/Cursor resources and stacking existing
workflows like a circuit breaker. A stack is a data resource (`omp-plugin/stacks/<id>.json`)
chaining registered suite entries in order, naming the GSD-Core workflows and Cursor plugin
skills it composes, with a circuit breaker; `workflow_stack.py` validates, plans and
tracks the breaker; the Tornado bridge exposes stacks read-only.

Progress:
- [x] Phase 47: stack resources + `workflow_stack.py` validate/list/plan + `workflow-stack` registry entry (PR #87 merged `ebdd2e9`; Muse 5/5)
- [x] Phase 48: circuit breaker (`check`/`record`/`state`) + Tornado bridge subcommands (PR #88 merged `27e4cd6`; Muse 5/5)
- [x] Phase 49: closeout (`.planning/phases/49-closeout/AUDIT.md`, this PR)

### Phase 47: workflow stacks and validator

Success criteria:
1. All 5 real stacks validate against the real registry and repo; every referenced resource resolves.
2. Negative cases fail with a named reason and exit 1 (unknown/duplicate/legless tool, missing playbook, kind/path mismatch, traversal, symlink escape, bad breaker, id/filename mismatch, missing dir).
3. `plan` is deterministic on re-run and lists each step's verification legs; it fails closed when any stack in the set is invalid.
4. `workflow-stack` is dispatchable by first token (`/gsd-poteto workflow-stack <id> ...`); registry/catalog lint, full suite, self-tests and gates green.

### Phase 48: circuit breaker and bridge

Success criteria:
1. Transitions pinned: closed -> open at threshold, fail-fast while open with no write, half_open probe at cooldown, probe pass closes (`closes`+1), probe failure reopens (`trips`+1), pass resets consecutive failures.
2. Bad stack id, malformed state/results, symlink or escape of the state file refused with no mutation; state file atomic.
3. Bridge subcommands `stacks`, `stack-plan`, `stack-breaker` bearer-gated read-only, 400/404/503 as documented; live server check.
4. Full suite, gates and self-tests green.

### Phase 49: closeout

Success criteria: every v11 criterion mapped to evidence in `.planning/phases/49-closeout/AUDIT.md`;
ROADMAP/STATE/CHANGELOG updated; trackers synced on existing rows; PR merged on green CI + Muse 5/5.

Known limits: stacks are declarative (the orchestrator runs each step through its suite entry);
the breaker is per stack, not per tool; `workflow-stack` has `suite_entry: null` (first token + cues);
breaker state is written only by the CLI (bridge reads/checks); `--now` is caller-supplied.

## Milestone v12: Close the audited Core gaps (phases 50–53)

Goal: close the actionable gaps recorded by the v10 and v11 audits (and the join-event
defect found while scoping): make `workflow-stack` a first-class suite-router entry,
isolate bridge script loading per subcommand, and carry multi-workbook identity and
per-workbook verification results through events, run-tree and trace.

Progress:
- [x] Phase 50: `workflow-stack` suite-router entry (py/ts twin, catalog, SKILL, registry, tests) — PR #90 `08f821f` (commit `4cf226c`)
- [x] Phase 51: bridge per-subcommand script isolation (core_app/bridge.py, tests, docs) — PR #90 (commit `afa8129`)
- [x] Phase 52: join workbooks + per-workbook `steps` through events, run-tree, trace — PR #90 (commit `5198646`)
- [x] Phase 53: closeout (`.planning/phases/53-closeout/AUDIT.md`, ROADMAP/STATE/CHANGELOG) — this PR

### Phase 50: workflow-stack suite-router entry

Success criteria:
1. `catalog_lint.py` passes: `suite_route.py` and `suite_route.ts` tables identical, `command-suite.md`
   `## workflow-stack` heading and SKILL.md Suite selection row agree, registry `workflow-stack`
   claims the `workflow-stack` suite entry.
2. Canonical workflow-stack prompts route to `workflow-stack` by margin >= 2; existing fixture
   `PR checks are red inside the ship flow, land the stack` stays `ci-ship`; full suite green.

### Phase 51: bridge per-subcommand script isolation

Success criteria:
1. A broken or missing script returns 503 (naming the script) only for subcommands that need it;
   other subcommands keep working; failures are not cached (fixing the file recovers without restart).
2. Existing bridge tests pass; new `tests/test_core_bridge_isolation.py` covers broken, missing and recovery.

### Phase 52: join workbooks + per-workbook steps

Success criteria:
1. Join-emitted `unit.*` events for K>1 carry `workbooks`; post-verification events carry `steps`
   `[{workbook, ok}]`; K==1 output/events unchanged; invalid steps drop the event (emit) or degrade to None (read).
2. Reducer unit exposes `steps`; run-tree workbook nodes show per-workbook succeeded/failed status when
   steps align, else unit status; trace `steps_consistent` invariant flags misalignment/contradiction.
3. Real join log test (multi-workbook fixture) shows failing workbook in the built tree; full suite green.

### Phase 53: closeout

Success criteria: audit maps every v12 criterion to evidence; ROADMAP/STATE/CHANGELOG updated;
trackers synced on existing rows; PR merged on green CI + Muse 5/5.


## Milestone v13: Governed cues, live push and stack surface (phases 54–57)

Goal: push the Core surface further by closing the SPE-48092 governed cue
namespace gap, replacing the UI 2 s poll with Tornado-driven Server-Sent Events
(with poll fallback), surfacing workflow stacks + breaker + resolved plan in
the live UI, defaulting breaker `--now` to UTC, and adding more cross
GSD-Core/Cursor stacks.

Progress:
- [x] Phase 54: governed cue namespace (registry + validator + runner labels + selection-log outcomes) — PR #92 `effdeaa` (commits `daff5aa`, `d8c7fbe`)
- [x] Phase 55: Tornado SSE live push + ticket auth + UI EventSource with poll fallback — PR #92 `effdeaa`
- [x] Phase 56: stacks/breaker/plan panel in UI, `--now` wall-clock default, new cross-plugin stacks — PR #92 `effdeaa`
- [x] Phase 57: closeout (`.planning/phases/57-closeout/AUDIT.md`, ROADMAP/STATE/CHANGELOG) — this PR

### Phase 54: governed cue namespace

Success criteria:
1. `tools.json` records `cue_namespace` (version, governed_by, families); every
   cue is `[pattern, weight, family]` allocated from it; validator rejects a
   missing namespace with cues, unknown family, disallowed weight, duplicate
   pattern across tools and unallocated family.
2. Runner `cues_matched` labels carry the family; every dispatch outcome
   (explicit, explicit first token, autonomous, fallback, ambiguity park,
   programme-shape park) writes a selection-log line with mode, score,
   cues_matched and rationale.

### Phase 55: live push

Success criteria:
1. `POST /stream/ticket` (bearer auth, one-time short-lived ticket) and
   `GET /stream?ticket=...` (SSE) exist; missing/unknown/expired/reused ticket
   returns 401; a `.gsd` change broadcasts `event: change`.
2. UI opens the stream without putting the bearer token in a URL, refreshes on
   change, and falls back to polling when EventSource is unavailable.

### Phase 56: stacks surface

Success criteria:
1. The live UI lists workflow stacks with step tools and breaker state and
   shows a selected stack's resolved plan (steps, workbooks, resources).
2. `workflow_stack.py check|record` default `--now` to current UTC while
   explicit `--now` stays deterministic; new stacks validate with real
   GSD-Core/Cursor resources.

### Phase 57: closeout

Success criteria: audit maps every v13 criterion to evidence; ROADMAP/STATE/
CHANGELOG updated; trackers synced on existing rows; PRs merged on green CI +
Muse 5/5.

## Milestone v14: Production hardening and quality gate (phases 58–61)

Raised from the v13 audit gaps (SSE ticket in a query string; 1 s capped full
`.gsd` scan; UI N+1 breaker reads) and the standing brief for
production-grade code quality and phase tracking. Tornado remains the pinned
framework (decision 2); no new dependencies.

Progress:
- [x] Phase 58: SSE cookie auth + inotify watcher with polling fallback — PR #94 `6a15145` + review fixes PR #95 `34b165a`
- [x] Phase 59: bulk `stack-breakers` bridge + UI parallel fetch + security
      headers + request body limit — PR #94 + PR #95
- [x] Phase 60: deterministic code-quality gate (`code_quality.py`) + fixes — PR #94 + PR #95
- [x] Phase 61: closeout (audit, tracker programming, ROADMAP/STATE/CHANGELOG) — this PR

### Phase 58: SSE hardening

Success criteria:
1. Single-use ticket travels only in an `HttpOnly; SameSite=Strict;
   Path=/stream` cookie; `GET /stream` rejects query tickets, reused and
   expired tickets (401); response body carries no raw ticket.
2. `StreamHub` uses inotify on Linux (recursive watches, debounce, overflow
   rescan) and falls back to polling; `signature()` handles `OSError` per entry
   without a blanket swallow.

### Phase 59: HTTP hardening

Success criteria:
1. `stack-breakers` bridge subcommand returns all stack breaker states in one
   read-only call; UI uses `stacks` + `stack-breakers` in parallel.
2. Shared security headers on every handler; JSON responses `Cache-Control:
   no-store`; bodies larger than `CORE_MAX_BODY_BYTES` get 413
   `request_too_large`.

### Phase 60: code quality gate

Success criteria:
1. `code_quality.py` scans `core_app` and `omp-plugin/scripts` with AST/text
   rules, inline allowlist markers and `--self-test`; repo passes clean.
2. CI runs compile, self-test and gate; docs document the rules; current
   violations fixed.

### Phase 61: closeout

Success criteria: audit maps every v14 criterion to evidence; ROADMAP/STATE/
CHANGELOG updated; existing Linear/Notion rows programmed for v14 phases; PRs
merged with green CI and Muse 5/5.

## Milestone v15: Workpool, memory fabric, steering and Tornado edge (phases 62-67)

Raised from the v15 brief: cross-compatibility between Swarm, Core and
Substrate; session steering over stacked Core subcommands; a workpool of about
ten subagents deploying pstack workbooks; Substrate via a memory fabric; Core
file round-out. Stdlib only; Tornado stays the HTTP edge.

Progress:
- [x] Phase 62: workpool planner (`workpool_plan.py`) - PR #97
- [x] Phase 63: scoped memory fabric (`memory_fabric.py`) - PR #97
- [x] Phase 64: session steering (`session_steer.py`) - PR #97
- [x] Phase 65: Tornado edge (request ids, JSON errors, access log, `/ready`, `/metrics`), pool/fabric/steering bridge, Workpools UI - PR #98
- [x] Phase 66: workflow-stack lanes and `parallel-diagnosis` stack - PR #99
- [x] Phase 67: closeout (audit, ROADMAP/STATE/CHANGELOG, trackers) - this PR

### Phase 67: closeout

Success criteria: audit maps every v15 criterion to evidence; ROADMAP/STATE/
CHANGELOG updated; existing Linear/Notion rows programmed; PRs merged with green
CI and Muse 5/5.

## Milestone v16: Superpowers layer (phases 68-70)

Raised from the v16 brief: inject the pinned `superpowers` skill pack into
GSD-Core subcommands and `/gsd-poteto` so Core runs with Superpowers logic
triggering as well. Layered, switchable, stdlib only.

Progress:
- [x] Phase 68: pinned submodule, overlay registry, `superpowers_overlay.py`, fan-out brief injection - PR #107 `ca21c76`
- [x] Phase 69: `superpowers-skill` stack kind, `superpowers-delivery` stack, read-only bridge view, UI line - PR #107
- [x] Phase 70: closeout (audit, ROADMAP/STATE/CHANGELOG, trackers) - this PR

### Phase 70: closeout

Success criteria: audit maps every v16 criterion to evidence and records the
Muse exception; ROADMAP/STATE/CHANGELOG updated; existing Linear/Notion rows
closed where evidence supports it.

## Milestone v17: Skill cross-reference chains (phases 71-73)

Raised from the v17 brief: program additional cross-references for the
Superpowers pack (and Cursor-plugin skills) so a subcommand can invoke a
declared skill and then call its pstack workbook autonomously. Stdlib only.

Progress:
- [x] Phase 71: `skill-chains.json` + `skill_chains.py` (validate, resolve, run) - PR #109 `2f617d2`
- [x] Phase 72: fan-out brief + runner work-order cross-reference wiring - PR #109
- [x] Phase 73: closeout (audit, ROADMAP/STATE/CHANGELOG, trackers) - this PR

### Phase 73: closeout

Success criteria: audit maps criteria to evidence and records gaps; ROADMAP/
STATE/CHANGELOG updated; existing Linear/Notion rows closed where evidence
supports it.

## Milestone v18: Not-done v17 components (phases 74-78)

Raised from the v17 closeout gaps: build the Agentic Verification gate state
machine, the Linear -> Notion sync engine, HITL queue persistence and the
PR/merge module, and populate the manifest `chain` entries. Stdlib only.

Progress:
- [x] Phase 74: Agentic Verification gate state machine (`agentic_verify.py`) - this PR
- [x] Phase 75: Linear -> Notion sync engine (`issue_sync.py`) - this PR
- [x] Phase 76: HITL queue persistence (`hitl_queue.py`) - this PR
- [x] Phase 77: PR/merge module (`pr_merge.py`) + manifest chains - this PR
- [x] Phase 78: closeout (audit, ROADMAP/STATE/CHANGELOG) - this PR

### Phase 78: closeout

Success criteria: audit maps every v17 gap to evidence; ROADMAP/STATE/CHANGELOG
updated; gates and tests green; PR merged on green CI.

## Milestone v19: Remaining planner components and code polish (phases 79-82)

Raised from the v17 planner leftovers and the repo's own health tools: the
fail-closed preflight gate (U9), read-only bridge views for the v18 state,
batched HITL questions, missing phase artifacts and an end-to-end composition
test. Stdlib only.

Progress:
- [x] Phase 79: preflight gate (`preflight.py`) - this PR
- [x] Phase 80: bridge read-only v18 views (`verify-state`, `hitl-queue`, `issue-sync`, `pr-state`) - this PR
- [x] Phase 81: code polish (one batched HITL question per phase, 8 missing phase dirs, composition test) - this PR
- [x] Phase 82: closeout (audit, ROADMAP/STATE/CHANGELOG) - this PR

### Phase 82: closeout

Success criteria: audit maps every v19 item to evidence; ROADMAP/STATE/CHANGELOG
updated; gates and tests green; PR merged on green CI.

## Milestone v20: Remaining v17 planner components and flow polish (phases 83-87)

Raised from the v17 planner wave plan: the shared Core contract spine (U0),
the secret-scan harness (U2), phase-loop attachment dispatch with worker
failure routing (Wave 5), the single-entrypoint `poteto_flow.py` (Wave 7) and
the cross-cutting matrix tests (Wave 7/8). Stdlib only.

Progress:
- [x] Phase 83: Core contract spine (`core_contract.py`) - this PR
- [x] Phase 84: phase-loop attachment dispatch and worker failure routing (`phase_loop.py`) - this PR
- [x] Phase 85: `/gsd-poteto` single-entrypoint phase flow (`poteto_flow.py`) - this PR
- [x] Phase 86: cross-cutting matrix tests (empty registry, add-a-skill, canary sweep) - this PR
- [x] Phase 87: closeout (audit, ROADMAP/STATE/CHANGELOG, docs) - this PR

### Phase 87: closeout

Success criteria: audit maps every v20 item to evidence; ROADMAP/STATE/CHANGELOG
updated; gates and tests green; PR merged on green CI.

## Milestone v21: Duet toolkit wiring (phases 88-93)

Claude Duet joins the USSR toolkit (Core, Ultrathink, Substrate, Swarm, Realm) from
the dedicated server. Each phase is one issue and each bullet a sub-issue, ready to
sync to Notion once its sign-in is restored.

Progress:
- [x] Phase 88: Ultrathink plans a Duet `/gsd-poteto` (`duet_ultrathink.py`) - this PR
- [x] Phase 89: Live steering client for Duet tasks (`duet_steer.py`) - this PR, not live until phase 90
- [ ] Phase 90: A `duet` identity in Substrate
- [ ] Phase 91: Muse and Duet messaging across the memory fabric
- [ ] Phase 92: Swarm and Realm from the dedicated server
- [ ] Phase 93: Native connectors

### Phase 88: Ultrathink on /gsd-poteto

- Bridge that runs the Ultrathink prompt hook for a Duet request
- Skill step: plan before phase discovery, never twice, never pass off a degraded plan
- Repos root derived from the checkout, so bridges work on the dedicated server

### Phase 89: Live steering client

- One live session per task: open, renew, read, close
- Credential kept out of argv and output; no fallback to another surface
- Skill step: read at each phase boundary; directives are advice

### Phase 90: Duet identity in Substrate

- Add the `duet` surface to agent-substrate
- Operator: issue its token, turn live steering on, restart the server
- Prove open, queue, read and close against the live server

### Phase 91: Muse and Duet messaging

- Deploy a Substrate release with agent-to-agent steering messages
- Operator: allow `duet` and `muse` as agent principals
- `duet_steer.py` send and receipts - landed (#140)
- Muse session hooks on the Muse machine

### Phase 92: Swarm and Realm

- Rebuild Swarm's native module for the server's Python
- Install Realm and remove its hardcoded `/root` state path
- Point the Duet `/steer`, `/swarm`, `/realm` and Ultrathink skills at the dedicated server

### Phase 93: Native connectors

- Serve the Ultrathink MCP site over its mTLS upstream on the dedicated server
- Add it to Claude as a custom connector
- Move the connectors to the long-term machine

## Milestone v22: Code quality programme (unphased, PRs #146 onwards)

Audited defect fixes, stricter gates and a tree that passes `mypy --strict`.
No issue tracking.

Status: **COMPLETE** (2026-12-27).

Progress:
- [x] Shared atomic-write and lock helpers, one secret-pattern table (#146)
- [x] CI pins and hashes, Python 3.11 and 3.12, kernel gate, failing fork reviews (#156, #158)
- [x] Defect fixes across routing, gates, flow, fan-out, run kernels, HTTP bridge, live UI and checkpoint restore (PR numbers in `CHANGELOG.md` [Unreleased])
- [x] `mypy --strict` for the tree except checkpoint (#148, #215-#235)
- [x] Remaining checkpoint restore fixes (#243-#246)
- [x] `mypy --strict` for checkpoint (#248)
- [x] CI quality gates (#249)
- [x] One `ruff format` PR with `.git-blame-ignore-revs` and a format gate (#250, #251)
- [x] PGP private key redaction (#252)

## Milestone v23: Subcommands in Rattle (phases 94-101)

Owner request 2026-12-28: write the `/gsd-poteto` subcommands in Rattle for speed. 37 of the 79 registered
subcommands are Python programs; the other 42 are written contracts an agent follows, with no code to port.
Each phase is one Plane work item and its `PRD.md` holds the requirements and sub-issues. v21 phases 90-93
have the same files.

Measured on the dedicated server (no AVX2, so Rattle programs run under QEMU), under load, 2026-12-28:
a Python subcommand took 103-162 ms to start; `gsd` took 12 ms. Work done inside a program is emulated:
`harness-drift` took 87 ms in Rattle against 139 ms in Python. Each port records its own numbers.

Waves (phases in a wave can run side by side): 1: 94. 2: 95. 3: 96, 97. 4: 98, 99. 5: 100, 101.

Owner decision 2026-12-29: the remaining ports are built in Rust, not Rattle. Phases 95-101 are delivered by
W3 (Rust migration) of the Core Continuum / Rust / Rattle programme (Plane GSDPSTACK-45). Their `PRD.md` files
keep the requirements; where they name Rattle, read Rust. Phase 94's Rattle port of `harness-drift` stays.

Progress:
- [x] Phase 94: Rattle foundation and the first port (`harness-drift`) - this PR
- [x] Phase 95: Shared pieces the other ports need (Rust, programme W3)
- [x] Phase 96: Port the repository scanners (Rust, programme W3)
- [x] Phase 97: Port the planning readers (Rust, programme W3)
- [x] Phase 98: Port the subcommands that write state (Rust, programme W3)
- [x] Phase 99: Port routing and briefs (Rust, programme W3)
- [x] Phase 100: The four that start other programs (Rust, programme W3)
- [x] Phase 101: Switch callers to gsd (Rust, programme W5, 2027-01-03) — all 37 ports bound and switched on measured timings; see `.planning/phases/101-rattle-switch-over/`
- [x] Phase 102: W4 behavioural-identity gate (programme W4, 2027-01-03) — full-corpus identity clean on Python 3.11/3.12; see `.planning/phases/102-w4-identity-gate/`
- [x] Phase 103: W6 divergence verification + W7 close-out (programme W6/W7, 2027-01-03) — deployed-path divergence matrix verified (run_replay self-test 11/11 at 72bd5bb0); re-inventory empty-or-classified; v23 programme waves W1-W7 all landed; see `.planning/phases/103-w7-closeout/`

### Phase 94: Rattle foundation and the first port

- `.planning/phases/94-rattle-foundation/PRD.md`

### Phase 95: Shared pieces the other ports need

- `.planning/phases/95-rattle-shared/PRD.md`

### Phase 96: Port the repository scanners

- `.planning/phases/96-rattle-scanners/PRD.md`

### Phase 97: Port the planning readers

- `.planning/phases/97-rattle-planning-readers/PRD.md`

### Phase 98: Port the subcommands that write state

- `.planning/phases/98-rattle-state/PRD.md`

### Phase 99: Port routing and briefs

- `.planning/phases/99-rattle-routing/PRD.md`

### Phase 100: The four that start other programs

- `.planning/phases/100-rattle-external/PRD.md`

### Phase 101: Switch callers to gsd

- `.planning/phases/101-rattle-switch-over/PRD.md`
- `.planning/phases/101-rattle-switch-over/101-01-SUMMARY.md`

