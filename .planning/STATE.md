# STATE — gsd-poteto

- Milestone: v1 gsd-poteto **COMPLETE**; v2 Core Quality **COMPLETE** (phases 6–9; PR #8); v3 **COMPLETE**; v4 **COMPLETE** (phases 12–15); v5 "Core" **COMPLETE** (phases 16–20; PRs #51–#53 merged + v5 closeout PR merged — see decision 25); v6 "Subcommands" **COMPLETE** (phases 21–24; PRs #56–#58 merged + closeout PR #59 merged `46e176b` — see decision 26); v7 "Autonomous routing solidification" **COMPLETE** (phases 29–33; PRs #64–#68 merged — see decision 28); v8 "Dispatch chain" **COMPLETE** (phases 34–37; PRs #70–#72 merged + phase 37 closeout PR merged — see decision 31); v9 "Dispatch visibility" **COMPLETE** (phases 38–41; PRs #76, #78, #79, #80 merged + phase 41 PR #81 merged `45bc4e0` — see decisions 32, 33)
- v10 "Core bridge, live UI and multi-workbook units" **COMPLETE** (phases 42–46; PRs #82–#85 merged + phase 46 closeout PR #86 merged — see decision 34)
- v11 "Workflow stacks and circuit breaker" **COMPLETE** (phases 47–49; PRs #87–#88 merged + phase 49 closeout PR #89 merged — see decision 35)
- v12 "Close the audited Core gaps" **COMPLETE** (phases 50–53; PR #90 merged + phase 53 closeout PR #91 merged — see decision 36)
- v13 "Governed cues, live push and stack surface" **COMPLETE** (phases 54–57; PR #92 merged + phase 57 closeout PR #93 merged — see decision 37)
- v14 "Production hardening and quality gate" **COMPLETE** (phases 58–61; PRs #94, #95 merged + phase 61 closeout PR #96 merged — see decision 38)
- v15 "Workpool, memory fabric, steering and Tornado edge" **COMPLETE** (phases 62–67; PRs #97–#99 merged + phase 67 closeout PR #100 merged — see decision 39)
- v16 "Superpowers layer" **COMPLETE** (phases 68–70; PR #107 merged `ca21c76` + phase 70 closeout PR #108 merged — see decision 40)
- v17 "Skill cross-reference chains" **COMPLETE** (phases 71–73; PR #109 merged `2f617d2` + phase 73 closeout PR #110 merged — see decision 41)
- v18 "Not-done v17 components" **COMPLETE** (phases 74–78; PR #111 merged `35f2a79` — see decision 42)
- v19 "Remaining planner components and code polish" **COMPLETE** (phases 79–82; PR #113 merged `02df25e` + audit evidence PR #114 merged — see decision 43)
- v20 "Remaining v17 planner components and flow polish" **COMPLETE** (phases 83–87; PR #115 merged `4ed4149` — see decision 44)
- v22 "Code quality programme" **COMPLETE** (unphased; PRs #146 onwards — see decision 45)
- Session anchor: `main` @ `0e23868` (PR #126, 2026-12-21); v20 merged on `main` @ `4ed4149` (PR #115). Earlier anchors: gsd-poteto-w1b (v1); v2 on `feat/core-quality-v2` off `main` @ `f9287d5` (v2 merged PR #8; planning-closure backfill 2026-12-10); v6 closeout merged on `main` @ `46e176b` (PR #59); v7 closed on `main` @ `79c80c3` (PR #68), Muse parked @ `b0a760d` (PR #69, decision 29); v8 phase 34 canary merged on `main` @ `0992bff` (PR #70); phase 35 merged @ `609871d` (PR #71); phase 36 merged @ `4559af1` (PR #72); phase 37 closeout on `feat/dispatch-v8-p37`
- v23 "Subcommands in Rattle" **COMPLETE** (programme scope phases 94-103) (phases 94-101, owner request 2026-12-28; phase 94 landed the shared pieces and `harness-drift`; on 2026-12-29 the owner chose Rust for phases 95-101, built under the Core programme's W3; see `.planning/ROADMAP.md`) — 2027-01-03: phases 95-100 ports verified landed (W3 closure PRs #342-#350) and the programme's W4 identity gate passed (phase 102: full parity corpus clean on Python 3.11/3.12, REG-18 disposition pinned); phase 101 switch-over landed 2027-01-03 (PR #352, owner's recorded-basis ruling; review 2/5 as achieved) — the registry's 37 ported entry points carry a `gsd` binding and switch where the binary is built and measured faster; phase 103 close-out (programme W6/W7) verified the deployed-path divergence matrix (11/11) and classified the re-inventory empty. **v23 programme scope (phases 94-103) COMPLETE.**
- Status: **v1–v20 v22 and v23 COMPLETE; v21 is open.** Unchecked ROADMAP lines: the Muse provider programme's phase 26, phase 27 (live) and phase 28, PARKED by owner decision (decision 29); v21 phases 90-93. Work that landed on `main` outside the roadmap: Core 40 F-items PRs #101–#105 (F1+F2, F12, F24+F25, F33, F38) and the Substrate client and its consumers C1–C3 and their follow-ups (PRs #116–#126, recorded in CHANGELOG and `docs/core/SUBSTRATE-*.md`). v21 "Duet toolkit wiring" **OPEN** (phases 88-93, owner request 2026-12-23): phases 88-89 land with this PR; phases 90-93 wait on operator steps (a Substrate `duet` token, Notion sign-in, server config).
- Status history (v1–v8, as recorded at the time): **v1–v6 COMPLETE — PRs #1–#67 merged (v4 landed as pin PR #27 + slice PRs #28, #30–#47, decision 24; v5 landed PR #51 phases 16+17, PR #52 phase 18, PR #53 phase 19, decision 25; v6 landed PR #56 phase 21, PR #57 phase 22 wave 1, PR #58 phase 23 wave 2, PR #59 phase 24 closeout `46e176b`, decision 26). Muse provider programme PARKED (decision 29, 2026-12-15): phase 25 spec PR #60 merged `5848bf5`, pre-freeze skeleton PR #61 merged `b7ece4a`; capture showed a Noise/attested WebSocket channel with no freezable wire protocol — phases 26–28 parked by owner decision, no live Muse chat is claimed. v7 COMPLETE — phases 29–33 merged (PR #64 phase 29, PR #65 phase 30, PR #66 phase 31, PR #67 phase 32, PR #68 phase 33 closeout `79c80c3`, decision 28). v8 COMPLETE — phases 34–37 (PR #70 phase 34 `0992bff`, PR #71 phase 35 `609871d`, PR #72 phase 36 `4559af1`, phase 37 closeout this PR; decision 31).**
- Branch: `main` protected (PR-only, see below); no milestone branch open.

## Phase completion (v1 phases 1–5 + suite waves + v2 phases 6–9; PRs #1–#8)

| Phase | Commit | PR | Status |
|---|---|---|---|
| Phase 1: Repo foundation (submodule layout, installer entry points) | `7a9ddc0` Initial Commit: gsd-pstack with submodules + /gsd-poteto Omp plugin | — (initial commit) | DONE |
| Phases 2–4: Poteto command + Omp adaptation + Trackers (waves 2–4 glue, validator, schemas, robustness docs) | `ccdb9a1` feat(poteto): waves 2-4 glue, validator, schemas, robustness docs | #1 (feat/graph-waves-2) | MERGED 2026-12-10 |
| Phase 5a: Gates + landing, open-source hygiene pack | `b08a9f9` feat(repo): open-source hygiene pack | #2 (feat/open-source-hygiene) | MERGED 2026-12-10 |
| Suite wave-2: cross-compatible command suite (ralph-exec, ralph-debug, ci-ship, review-fix) + agent-autonomous routing | `e8079ef` feat(suite): cross-compatible command suite with agent-autonomous routing | #3 (feat/command-suite) | MERGED 2026-12-10 |
| Audit / quality bar / ralph hardening / verify drills | `2adad98` feat(suite): audit, quality bar, ralph hardening, verify drills (#4) | #4 (feat/suite-wave2) | MERGED 2026-12-10 |
| Suite expansion: 16 autonomous couplings + workbook selection | `2245600` feat(suite): expand to 16 autonomous couplings + workbook selection (#5) | #5 (feat/suite-expansion) | MERGED 2026-12-10 |
| Core expansion: executable Core tools + ralph-milestone coupling | `dc64cce` feat(core): executable Core tools + ralph-milestone coupling (#6) | #6 (feat/core-expansion) | MERGED 2026-12-10 |
| Suite wave-3: wave-3 entries + catalog_lint drift guard + CI tools guard (v2 base) | `f9287d5` feat(suite): wave-3 entries + catalog_lint drift guard + CI tools guard (#7) | #7 (feat/suite-wave3) | MERGED 2026-12-10 |
| v2 Core Quality (phases 6–9) | `709e9ed` feat(core-quality) (merge `e61e4a5`) | #8 (feat/core-quality-v2) | MERGED 2026-12-10 |

Phase 5 gate evidence: required checks green before each merge
(`foundation`, `Ultrathink Muse Review`); Muse review rounds addressed
in-branch (round-1: installer fail-closed guard, submodule fail-closed
validation, review-workflow hardening; round-2: present-but-empty submodule
dirs fail).

## Core upgrade programme status (P4–P6)

- P4 registry (SPE-47134) — PR #11 MERGED: `omp-plugin/registry/tools.json`
  (21 entries) + `registry_lint`. SUPERSEDED by the Phase 4
  reconciliation (decision 18): 28-tool registry + `tool_registry.py`
  + `runner.py` dispatch/enforcement, run state under `.gsd/`.
- P5 primitives (SPE-47139) — PR #12 MERGED: `subagent_runner`,
  `workbook_verifier`, `loop_wrapper`.
- P6 flagship (SPE-47143) — PR #13 MERGED: flagship tool landed.
- P7 catalogue (SPE-47147) — 28 tools on main via decision 18; remediation
  (workbooks for verify-forge + plugin-review, coverage end-state per
  decision 19) in progress on the P7 remediation branch.


## Suite wave-2 additions (this branch)

- `omp-plugin/docs/command-suite.md` (new, ~194 lines): four entries —
  ralph-exec, ralph-debug, ci-ship, review-fix — with trigger task-shapes,
  exact upstream couplings, Omp-adapted steps, done-checks, isolation notes.
- `omp-plugin/skills/gsd-poteto/SKILL.md` (+15 lines): `Suite selection
  (agent-autonomous)` table; no new user syntax.
- `docs/suite/AUDIT.md` (new): keep/merge/rename/deprecate source of truth;
  all GSD-Core families and plugin families KEEP; no renames, no deprecations;
  9 coupled-command paths verified (brief said 8; all 9 listed, none omitted);
  thermo-nuclear mirror call-out recorded as upstream decision.
- `docs/suite/SYNTHESIS.md` (new): per-wave build record, REFUTE resolutions,
  Wave-3 drill results, deviations, q1–q4 resolutions.

## Branch protection (enforced on `main`, via API)

- PR-only landing: direct pushes blocked.
- Required status checks: `foundation` + `Ultrathink Muse Review`.
- Reviews: PR review requirement active.
- `enforce_admins`: **enabled** — admins cannot bypass.
- Verified live via `gh api .../branches/main/protection`.

## Decisions log

1. Submodules + bump-bot: gsd-core and plugins stay as git submodules; updates
   flow via automated bump-bot (gh-native `submodule-bump.yml` workflow)
   rather than vendored copies.
2. Repo + installer: gsd-pstack owns the repo skeleton and installer entry
   points; core install logic is not duplicated here.
3. Adapter, no fork: omp-plugin adapts behavior through a thin adapter layer;
   no fork of gsd-core or plugins. Upstream is read-only; the merge-or-keep
   on the thermo-nuclear mirror pair resolved as KEEP with canonicalization
   recorded as an upstream decision.
4. New Linear project: milestone tracked in a new Linear project (P-SPE-17,
   graph rows SPE-46719..25, in-place stable-key updates, zero duplicates)
   with Notion milestone/task/step rows mirroring status.
5. Direct initial push: the initial milestone work landed with a direct push;
   all subsequent work lands via PRs (protection now forbids anything else).
6. Agent-autonomous routing (explicit user decision): suite entries take no
   new user syntax — workers match task shape to entry inside the run
   (`ralph-exec` / `ralph-debug` / `ci-ship` / `review-fix` / fallback).
   Rejected alternative: plan subcommands.
7. Strict 5/5, no override (q4): merge gate is PR + Muse 5/5 + green CI,
   never overridable.
8. Linear-wins (q3): live Linear/Notion writes are the tracking source of
   truth; the local-only outbox alternative was rejected (would manufacture
   sync debt). Idempotency via stable keys.
9. Keep-with-aliases: a renamed command keeps its old name as a working alias
   for two milestones; no-unmapped-renames (every rename records old→new).
10. Execute-fix via ralph (user ralph-exec choice): failing phase work units
    route to ralph-exec coupling `execute-phase`; the audit-fix-command
    alternative was rejected per the user's explicit ralph-exec decision.
11. TS-deviation rationale: no TypeScript in this repo (no `package.json`, no
    TS toolchain, no test runner) — Omp skills are markdown + bash, so the
    planned `src/*.ts` became `omp-plugin/skills/*/`, `omp-plugin/docs/*`
    (markdown) + `scripts/*.sh` (bash). Inventing a TS package would add an
    unmaintained toolchain for zero runtime benefit.
12. v2 scope (HITL default 1): new phases 6–9 only; STATE reconciled for
    PRs #4–#7 (`f9287d5` is the v2 base); landed v1 phases 1–5 are not
    re-executed.
13. Skip Greptile+Muse (v2 deviation from decision 7; user directive and
    PRs #4–#7 precedent): the extended `foundation` CI is the v2 merge gate.
    The deviation is recorded here; Muse 5/5 is never claimed for v2 PRs.
14. Python canonical + TS twin if viable (HITL default 2): Python
    (stdlib-only, deterministic) stays canonical; ONE thin zero-dependency
    TS twin via node type-stripping (no `package.json`) with parity
    self-tests, or a recorded non-viability decision in the phase 8 SUMMARY.
15. No new subagents / repo-only (HITL default 4): one `/gsd-poteto`
    command, no new user syntax; this repo only — `gsd-core/` and `plugins/`
    are read-only submodules, never edited or copied.
16. Phase 2 stabilisation (gsd-poteto Core upgrade programme, P-SPE-19 /
    SPE-47125; owner-directed, programme-scoped like decision 13): the
    Phase 1 forensic's stabilisation defects are fixed at root -- CI now
    runs the `tests/` unit suites (`python3 -m unittest discover`, the
    suites' own stdlib runner, so no new dependency) and the TS twin's
    self-test, and `catalog_lint.py` guards the full router table:
    `suite_route.ts` must be in exact parity with `suite_route.py`
    (entries, fields, patterns, PRIORITY, threshold), not just pass the
    13 shared fixtures. Green CI now means tested.
17. P7 catalogue de-scope (owner HITL decision C, 2026-12-10; SPE-47147):
    scope is the existing 21 suite entries only — P4 registry entries,
    the conformance suite (`tests/test_catalogue_conformance.py`), and
    workbook verification per entry. Reason: the full 28-candidate
    catalogue in `~/workspace/gsd-poteto-core-inventory.md` §6-7
    (SPE-47132) is not retrievable on this host, so candidates beyond
    the 21 are DE-SCOPED pending inventory retrieval — recorded here,
    not silently dropped. Restore path: retrieve that inventory
    (§6-7, SPE-47132), then re-scope SPE-47147 to the full catalogue.
    Blocked-on items per SPE-47132 comment evidence only:
    statechart-verify (TLC/Lean toolchain absent), ui-contract +
    ui-review-loop (browser/CDP host surface), verify-forge (no named
    first workbook — truncated in source, as recorded). Path
    resolution is not a live browser surface.
18. Phase 4 reconciliation — Muse design owns Phase 4 (owner ruling,
    2026-12-11; gsd-poteto Core upgrade programme, P-SPE-19 /
    SPE-47134): named subcommands are adopted —
    `/gsd-poteto <SUBCOMMAND> <PROMPT>` resolves against the tool
    registry, reversing decision 6's rejection of subcommands
    (decision 6's agent-autonomous routing still governs free-text
    use with no subcommand named). The registry is the full Phase 3
    catalogue: 28 tools (SPE-47132) in
    `omp-plugin/registry/tools.json`, superseding decision 17's
    de-scope to 21 — the inventory was retrievable after all (it
    lives in the programme workspace), so lifecycle, workbook-select,
    compat-pass, statechart-verify, verify-forge, plugin-forge and
    plugin-review are restored as registry contract records with
    their Phase 3 coverage postures. One registry guard only:
    `catalog_lint.py` with the `tool_registry.py` schema validator —
    the parallel `registry_lint.py` from PR #11 is retired. Core run
    state lives under `.gsd/` only (Phase 3 boundary map): dispatch
    run records `.gsd/<tool>/runs/`, the run-record store
    `.gsd/runs/`, the selection ledger `.gsd/_dispatch/`; `.planning/`
    remains GSD lifecycle truth written by GSD-Core's own writers.
    Dispatch + enforcement is `runner.py` (explicit name wins,
    material ambiguity parks for HITL, verdict-gated completion,
    record-before-work, honest resume). The PR #11–#15 lane's
    primitives (run_record store, verdict_gate, workbook_verifier,
    subagent_runner, loop_wrapper, ralph_milestone_tool,
    adversarial_drills) are kept and adapted to this contract — a
    registry entry's citable verification legs are derived in exactly
    one place (`verdict_gate.entry_workbooks`: playbooks + artefacts
    + the covering WW task). Branch protection: the required check
    on `main` is currently `foundation` alone (Phase 2 owner-directed
    change, SPE-47125); restoring the review context is Phase 8
    scope.

19. Estate-tool coverage end-state (P7 remediation, SPE-47147 /
    SPE-47149; closing the gap the Phases 5–8 re-audit recorded):
    the five estate-derived tools restored by decision 18 —
    compat-pass, statechart-verify, verify-forge, plugin-forge,
    plugin-review — have their coverage end-state settled as follows.
    (a) verify-forge and plugin-review graduate from WW-task coverage
    to authored workbooks, filed as first-party workbook legs:
    `omp-plugin/docs/forge-acceptance-workbook.md` (the generated
    verification skill must pass on a known-good build, per the
    create-verification-skill protocol) and
    `omp-plugin/docs/readiness-workbook.md` (per-item evidence fields
    per the review-plugin-submission protocol). Both registry entries
    now declare coverage `covered` with those playbooks as their
    citable legs. (b) WW-task coverage is accepted as the standing
    end-state for compat-pass (leg: the `agent-compatibility-check`
    WW task — its check is the compatibility scanner's
    machine-produced score plus the skill's own protocol, so no
    workbook would add a check) and plugin-forge (leg: the
    `plugin-scaffolding` WW task — its check is the scaffold's
    validation against the plugin manifest schema, the skill's own
    machine check). (c) statechart-verify keeps its
    refuse-when-absent posture as its end-state (Phase 3 gate G2):
    the checker's own verdict is machine-produced and meaningless
    without the real TLC/Lean toolchain. No further workbook
    authoring is owed for the estate tools; a future workbook for a
    tool in (b) would supersede this decision for that tool only.


20. Closing audit supersession + programme close (P8 remediation,
    SPE-47151 / SPE-47155; owner-commissioned 2026-12-11): the
    closing audit of record for SPE-47118 is
    `.planning/audit/CLOSEOUT-AUDIT.md`, which expressly supersedes
    `.planning/audit/PROGRAMME-AUDIT.md` (the parallel lane's audit,
    filed off `f9b60b5` via PR #15). The superseded audit predates
    decision 18 and asserts decision 17's de-scope; it is retained as
    a historical record only. The closeout audit reconciles plan vs
    Linear vs merged code against the 28-tool design at `47bac66`:
    P1-P5 stand as built; P6 stands remediated (PR #19 milestone v3
    phases 10-11; PR #20 flagship run filed under `.gsd/` — state
    machine COMPLETE exit 4, loop 11/11 criteria, both run records
    done through the verdict gate); P7 stands remediated (PR #18
    workbooks + decision 19); P8 stands remediated (drills re-executed
    green; this supersession). Branch protection on `main` is
    restored at programme close to the original Phase 2 configuration
    (required contexts `foundation` + `Ultrathink Muse Review`,
    as recorded in the Phase 2 report) — the final step after every
    remediation merge, verified by read-back on SPE-47151.

## Tracking (v2)

- Linear project: P-SPE-17 (workspace `swcstudio`) —
  https://linear.app/swcstudio/project/gsd-pstack-61f33b83b851
- Linear v2 parent: SPE-47096 `[Core Quality v2] Enterprise-ready gates,
  tests, cross-project wiring` (created at join by orchestrator after
  dedupe; worker session was `BLOCKED needs: human-approval`).
- Linear v2 subs: SPE-47097 `[v2-p6]`, SPE-47098 `[v2-p7]`,
  SPE-47099 `[v2-p8]`, SPE-47100 `[v2-p9]`.
- Notion: existing milestone page `gsd-pstack — /gsd-poteto milestone`
  updated at join with v2 section —
  https://app.notion.com/p/432bc1a0c7ae81f6a434fd0e46667870

## Unresolved items

- [x] Linear: exactly 1 v2 parent (SPE-47096) + 4 sub-issues
      (SPE-47097..47100) created at join; IDs recorded in Tracking.
- [x] Notion: existing milestone page updated with v2 section at join;
      URL recorded in Tracking above.
- [x] Phase 8: TS-twin parity self-test green at join
      (`node omp-plugin/scripts/suite_route.ts --self-test` exit 0);
      see `.planning/phases/08-tests-ts/08-01-SUMMARY.md`.

## Programme closeout (SPE-47118)

- Programme SPE-47118 P1–P8 complete: P2 PR #10, P4 PR #11, P5 PR #12,
  P6 PR #13, P7 PR #14 (de-scoped per decision 17).
- P8 audit filed: `.planning/audit/PROGRAMME-AUDIT.md` (SPE-47151);
  adversarial drill records under `.planning/audit/drills/` at join.
- Phase 4 contract superseded after this closeout by decision 18
  (owner ruling, 2026-12-11): the P4 row above describes the PR #11
  shape; the live Phase 4 contract is the 28-tool registry +
  `runner.py` enforcement core with run state under `.gsd/`.
- Remediation closeout (2026-12-11, decision 20): P6/P7/P8
  remediations landed via PRs #18-#20; the closing audit of record is
  `.planning/audit/CLOSEOUT-AUDIT.md`, superseding
  `PROGRAMME-AUDIT.md`. All eight phases stand Done in Linear
  (SPE-47118 closed with the closeout summary). Branch protection
  restored to the original Phase 2 configuration as the final step.

## Milestone v4 commissioning (2026-12-13)

21. v4 HITL (owner, via ask tool 2026-12-13): 20 enhancements;
    merge gate = Muse 5/5 + green `foundation` (decision 7
    restored over the v2 decision-13 deviation; no waiver);
    one PR per phase; autonomous merge on green+5/5, HITL only
    on red/at cap. Tracking = Ultrathink graph rows (Linear
    SPE-47941..SPE-47947 + 49 sub-issues; Notion task
    https://app.notion.com/p/435bc1a0c7ae8135ab3ce811cbd86bf1?pvs=204);
    no new Linear projects/issues are created for v4 —
    ultrathink-sync owns row updates. Clarifications q1/q2 of the
    uplift settled by repository evidence (confirmed `.planning`
    wins over mirrors; existing rows reused); q3 answered strict
    5/5 and persisted to the session spec.
22. v4 selection (evidence lanes `.planning/audit/v4-candidates-*.md`:
    73 gsd-core skills 22 COVERED/11 PARTIAL/40 ABSENT; 18 plugins;
    host probes — Chrome 153 + Playwright 1.62 present, TLC/Lean
    absent): pool of 24 justified enhancements selected to 20 —
    P13: E-G1..E-G7; P14: E-P1..E-P6+E-P11; P15: E-L1,E-L2,E-Q1,
    E-P7,E-P8,E-P9. Deferred with reasons: E-G8 next-ship-pick
    (router-prose only — renaming/documentation does not count as
    an enhancement), E-G9 mempalace-bridge (host-conditional,
    last by its own lane's landing order), E-G10 milestone-close
    (read-only completeness; cap reached), E-P10
    orchestrate-adapters (conformance only; execution leg
    host-conditional). `statechart-verify` stays
    refuse-when-absent and swarm/gsd-core runner kinds stay
    host-conditional (lane verdicts E-L3/E-L4, unchanged).

## Tracking (v4)

- Linear: Ultrathink graph SPE-47941 (n1) .. SPE-47947 (n7), team
  SPE — https://linear.app/swcstudio/issue/SPE-47941/n1-ground-truth-discovery
- Notion: graph task —
  https://app.notion.com/p/435bc1a0c7ae8135ab3ce811cbd86bf1?pvs=204
  (milestone page mirror:
  https://app.notion.com/p/432bc1a0c7ae81f6a434fd0e46667870)
- Evidence: `.planning/audit/v4-candidates-gsdcore.md`,
  `.planning/audit/v4-candidates-plugins.md`,
  `.planning/audit/v4-candidates-livelegs.md`
- Phases: `.planning/phases/12-v4-commissioning/`,
  `13-gsdcore-crossovers/`, `14-plugin-crossovers/`,
  `15-livelegs-closeout/`

## Core catalogue expansion programme (P-SPE-25, 2026-12-13)

23. Expansion programme decisions (owner-confirmed defaults,
    2026-12-13; Linear P-SPE-25 / SPE-48081, Ultrathink plan
    session de792867): (a) Merge gate for THIS programme is
    Muse Code Review 5/5 + all-green CI — the brief states
    Code Review, so this supersedes the previous Core programme's
    reviews-skipped direction (decisions 13/16 pattern) for this
    programme only; no score is claimed for a review that did not
    run, and no exception has been granted. The Muse review leg
    is quota-capped until 2026-12-14: a PR whose review cannot
    run stays open at its gate. (b) Build subset (q1): all
    admissible candidates, tiered, named tools for all — the
    Wave 1 forensic candidate pool is 33 admissible (21 skills +
    12 subagents) + 14 completion candidates (3 skills + 11
    subagents) + the 10 undecided ww-task registry rows; no
    quiet de-scope. (c) Milestone attachment (q3): attach to
    milestone v4 where the forensic shows overlap — re-evidence,
    never duplicate (the P7 remediation workbooks are the
    standing example); a fresh milestone only for what does not
    fit. (d) Selection hardening (q4): the frozen selection
    corpus (`tests/test_selection_corpus.py`, Wave 2) is
    designed in Phase 2 and the scorer/cue hardening lands
    early in Phase 3 (SPE-48090); a corpus re-run is a standing
    done-when at every phase boundary. Corpus cases the current
    scorer fails are marked expected-failure with the Wave 3
    fix as the reason — the programme brief verbatim is one
    such case (it autonomously selected ci-ship at score 3 on
    merge vocabulary; designed route is a HITL park). A case
    goes strict only in the PR that fixes it. (e) Standing
    defaults carried in: loop escalation after 3 no-progress
    iterations; verify-forge stays end-of-order until a target
    project is named; toolchain-absent candidates keep
    refuse-when-absent and host-conditional candidates keep
    inconclusive-off-host behaviour.

24. Reviewer pin (HITL 2026-12-13, owner chose cherry-pick pin;
    renumbered from 23 on landing — Wave 2 programme took 23):
    `REVIEWER_REF=1f7eafd4` (ultrathink branch
    `pin/gsd-pstack-e2big-only` = `bb56c78` + cherry-picked E2BIG
    payload fix `441f537b`). Deliberately excludes upstream #502
    driver-score gate (`290ceaff`): PR #23 rounds 1-4 proved the
    cumulative findings ledger never clears manual fixes on
    workflow-touching PRs (driver fixer cannot push; self-scores
    4/5→2/5→3/5→4/5 while driver stayed 0-3/5). Incumbent reviewer
    score decides, as PRs #16-#22. Adopting driver-gate enforcement
    later requires the ledger to support manual-fix acknowledgement
    — separate deliberate pin bump, not a silent side effect of the
    E2BIG fix.

## Milestone v4 landing record (2026-12-14)

- All 20 enhancements merged: commissioning PR #22; pin PR #27;
  slices PR #28 (planning-health), #30 (roadmap-crud), #31
  (discuss-forge), #32 (uat-test-plan), #33 (ai-spec-check),
  #34 (capture-queue), #35 (graphify-lite), #36 (cursor-sdk-scan),
  #37 (harness-drift), #38 (cli-agent-lint), #39 (teamkit-gates),
  #40 (pstack-recall-packet), #41 (advisor-consult), #42
  (plugin-schema-check), #43 (ui-capture E-L1+L2), #44
  (secret-scope E-Q1), #45 (thermo-review), #46
  (continual-learning), #47 (canvas-packet). Each merged at
  Muse 5/5 (incumbent) + green `foundation`; fix rounds where
  findings arose (S1: F-1..F-16 across 7 rounds incl. fallback
  plateau; S5/S8/S14: 1-2 rounds each). Per-phase PRs #23-#25
  closed superseded by the split (HITL 2026-12-13).
- Final tree: registry 42 tools; 746 unittests OK (1 skipped
  live-UI by design, 4 expected failures = Wave 2 corpus);
  `catalog_lint` exit 0; trio 22 synced, TS parity 24.
- Deferred (decision 22 stands): E-G8, E-G9, E-G10, E-P10.
  Honest non-closures stand: statechart-verify refuse-when-absent,
  swarm/gsd-core runner kinds host-conditional, UI grading
  agent-conditional. Audit mapping: 15-01-SUMMARY.md.

## Milestone v5 "Core" landing record (2026-12-14)

25. v5 HITL decisions + per-phase PR evidence + simulated-legs
    honesty + shadow-artifact removal (owner HITL at commissioning;
    `.planning/phases/16-core-v5/CONTEXT.md` decisions 1–5):
    (a) AGPL-3.0-only, holder `Copyright (C) 2026 Spectrum Web Co
    (@swcstudiospace)`; Tornado pinned via `pyproject.toml` +
    `requirements.txt` (CI installs the pinned set); rebrand to
    display name "Core" user-facing only (README/icon/banner/
    installer/CHANGELOG/docs) — repo paths, `/gsd-poteto` command,
    `omp-plugin` paths and registry IDs unchanged; `gsd-core/` and
    `plugins/` read-only, pins unchanged since `ad143d7`.
    (b) Checkpoint scope: PR creation captures all projects in the
    checkpoint config under ONE global checkpoint with per-project
    manifests; rollback all-or-none; substrate legs (Solana devnet,
    Databend/BendSQL, TimescaleDB, GreptimeDB, DragonflyDB,
    Hindsight, LightRAG, Anda/KIP) are real interfaces with
    simulated legs now, live only when env credentials present.
    (c) Per-phase PR evidence: PR #51 (phases 16+17) merged
    `ce6e4d6` — Muse 5/5 round 1 armed @`d4e50eb`, foundation
    pass, parent local 746 tests OK. PR #52 (phase 18) merged
    `de58cc6` — Muse 5/5 round 1 armed @`9e9506e`, foundation
    pass, parent local 766 OK (20 new core_app tests). PR #53
    (phase 19) merged `eee782f` 2026-12-14T09:36:01Z via Muse
    armed auto-merge @`77c6bb3` — Muse 5/5 completed (run
    49254880952) + foundation pass (34s) at that head;
    parent-verified pre-loop base `b535b72` was 796 tests OK
    local. PR #53 Muse fix-loop heads between base and final:
    `cd979c0`, `a7c83cc`, `cb58a73` (4/5 capped
    incumbent-missing), `2a8fadf` (2.5), `8cc359d` (1.5,
    foundation red on Muse auth test), `2d0e685` (3/5),
    `77c6bb3` (5/5). Final tree carries the Muse-loop
    hardening: 401 unauthenticated capture/rollback, roots
    confinement, project existence/overlap validation,
    symlink/mode/empty-dir snapshot fidelity.
    (d) Simulated-legs honesty: no Solana/Databend/Timescale/
    Greptime/Dragonfly/Hindsight/LightRAG/Anda credentials
    existed on the dev host or CI runner — every substrate leg
    is simulated/unavailable as designed and NO live leg is
    claimed anywhere (AC-CKPT-5/6/7). Live paths exist behind
    env gates (`CORE_DATABEND_LIVE=1` + DSN + bendsql observed
    round-trip; `SOLANA_PRIVATE_KEY_PATH` solana CLI memo +
    confirm observed) and remain UNPROVEN until credentials
    are present.
    (e) Shadow-artifact removal: this closeout PR deletes
    `.muse-review-artifacts/shadow-1.json` (stale 3/5 shadow
    @`2d0e685`, landed on `main` via the PR #53 squash); the
    final 5/5 verdict lives in the Muse run log, not the
    repo tree.
    (f) Phase 20 / this PR: this closeout PR records v5
    complete through PR #53 merged; the closeout PR itself is
    pending merge at time of writing (stated honestly — it is
    not yet merged, and no gate result for it is claimed in
    this record).
    Errata (P33, superseding note only): closeout PR merged; see live header lines. Frozen text above unchanged.
    Tracking: Linear SPE-48437 (parent), SPE-48438..SPE-48442
    (subs); Notion
    https://app.notion.com/p/436bc1a0c7ae81e9a4cfc7d424018bb9?pvs=204.
    Criteria source: `.planning/phases/16-core-v5/REQUIREMENTS.md`
    (AC-REBRAND/LICENSE/CHANGELOG/INSTALL/APP/CKPT/GATE).

## Milestone v6 "Subcommands" landing record (2026-12-14)

26. v6 HITL decisions + per-wave PR evidence + 62-tool registry +
    honest live-leg records (owner HITL at commissioning;
    `.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`):
    (a) Locked HITL decisions: `depth=all_code` (every new tool =
    executable Python script + unittests), `selection=evidence_audit`,
    `livelegs=allow_host` (honest simulated/unavailable when a
    host leg is absent, never a faked pass), `landing=per_phase_prs`
    (21 spec, 22 wave-1, 23 wave-2, 24 closeout; Muse 5/5 +
    green `foundation` per PR). `gsd-core/` and `plugins/` are
    read-only submodules; pins unchanged since `ad143d7`.
    (b) Per-wave PR evidence: PR #56 (phase 21) merged `a0e54be` —
    Muse 5/5 round 1 @`cae9dff`, foundation pass. PR #57
    (phase 22, wave 1) merged `d6397ba` — Muse 5/5 armed
    @`0ec3f66` after fix loops `aa920c0`/`d8de795`/`0ec3f66`,
    incl. F-1 nyquist substring REQ-1-vs-REQ-10 and F-2
    progress_report blocker-depth fixes on wave-1 base `9bbe394`,
    plus the parent ELOOP fix `65a3cc2` merged via the `d3509f8`
    merge commit (the ELOOP / foundation-red fix). PR #58
    (phase 23, wave 2) merged `ad0d00b` — Muse 5/5 round 1
    @`381e6bc`, foundation pass (1m2s), no loop. Parent local
    evidence: wave-1 190 OK, wave-2 158 OK, full suite 1147 OK
    (1 skipped, 4 expected failures) at the `b9ca6c1` tree;
    `catalog_lint` reported "62 tools in sync"; quality_gate
    links OK.
    (c) Registry: 20 new subcommands in two waves of 10 —
    wave 1 (PR #57): planning-stats, progress-report,
    nyquist-gap-audit, workflow-forensics, thread-store,
    handoff-packet, plan-import-check, docs-ingest-inventory,
    codebase-inventory, milestone-close-check; wave 2 (PR #58):
    pstack-docs-check, new-plugin-pr-check, marketplace-inventory,
    orchestrate-plan-check, merge-conflict-scan, pr-tidy-check,
    bench-claim-check, verification-map-check, work-digest,
    blast-radius-scan. Tool registry grows 42 → 52 → 62 tools.
    (d) Honest live-leg records: the live git legs in
    merge-conflict-scan and work-digest are host-side
    honest-unavailable when absent; fixture legs are proven;
    no live claim is made beyond that.
    (e) Phase 24 / this PR: this closeout PR records v6 complete
    through PR #58 merged; the closeout PR itself is pending
    merge at time of writing (stated honestly — it is not yet
    merged, and no gate result for it is claimed in this record).
    Errata (P33, superseding note only): closeout PR merged; see live header lines. Frozen text above unchanged.
    Tracking: Linear SPE-48751 (parent), SPE-48752..SPE-48755
    (subs); Notion v6 page; ultrathink graph
    `ut-babdc3b0e7-fc90c42f` rows synced per PR. Criteria source:
    `.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`
    (16 ACs + 20-row contract table).
27. Muse provider programme (2026-12-14, IN PROGRESS — BLOCKED):
    target is the Muse APP (`muse.ai`) itself — HITL-corrected:
    NOT the Meta Model API and NOT the Muse plan. Locked:
    stored login only (Omp AuthStorage, never committed), exactly
    one model row (display `Muse Wonder Full`; wire id UNKNOWN),
    chat-only scope (never invoke Muse app actions), mocked CI
    tests + opt-in live smoke, per-phase PRs at Muse 5/5 + green
    `foundation`. Landed: phase-25 spec PR #60 merged `5848bf5`
    (Muse 5/5 r1 @`0aea063`) freezing the protocol ledger with
    zero invented endpoints; pre-freeze skeleton PR #61 merged
    `b7ece4a` (Muse 5/5 r1 @`d2711cc`) at
    `omp-plugin/providers/muse-app/` (`PROTOCOL_FROZEN=false`,
    stream reports unavailable, zero network code; parent
    evidence node --test 12/12, conformance 10/10, full suite
    1157 OK). Phase 26 (capture + protocol freeze) is BLOCKED:
    no browser relay, no `$DISPLAY`, no HAR on the build host
    (re-probed 2026-12-14; owned headless Chrome is an empty
    profile and cannot carry the owner's login). Unblock =
    owner relay install + login, HAR drop, or X session (see
    `.planning/phases/25-muse-provider/CONTEXT.md`). Phases
    27–28 must not guess around the freeze. Tracking: Linear
    SPE-48909 (parent), SPE-48910..SPE-48913 (48910 Done);
    Notion Muse page; ultrathink graph `ut-4afa82509d-1e639a75`.
29. Muse provider PARKED (2026-12-15): owner-assisted CDP capture
    over a reverse tunnel succeeded (two test-chat windows,
    secrets redacted, raw files stay in gitignored
    `.swarm/muse-captures/`). Findings: HTTP carries telemetry
    (`/api/falco`), `/api/auth/check` and `/api/hatch/vm/wake`
    only; chat runs on `wss://hatch.metaaivm.com/v1/noise` —
    binary protobuf `NoiseTransportFrame` frames over a Noise
    (X25519) handshake with a per-session VM, with client-side
    attestation (Ed25519, transparency bundles, confidential-
    downgrade checks) and delegation-endorsed tokens; keys are
    non-extractable WebCrypto. No frozen wire contract is
    possible without reimplementing that attested channel, so
    `PROTOCOL_FROZEN` stays false and the provider stays honest-
    unavailable (decision 27 skeleton unchanged). Phases 26
    (live freeze), 27 (live) and 28 are parked. Only open route,
    unapproved: a browser-driven transport (drive the owner's
    logged-in Muse tab through the relay) — needs a new spec.
    Owner decision 2026-12-15: park.
28. v7 autonomous-routing solidification COMPLETE (2026-12-15;
    phases 29-33; PRs #64 `60d1718`, #65 `1c222da`, #66 `ea48c0a`,
    #67 `29680ea`, this P33 closeout PR). Landed: every
    `/gsd-poteto` call now evaluates subcommand selection
    autonomously — first-token explicit parser (unknown token ->
    autonomous, never error), single-+5 name scoring (threshold 2
    frozen), cue rebalance (12 cue-less + 20 weak tools reachable
    by natural phrasing), canonical 15-key D-LOG selection record
    (sole writer + tolerant reader), `dispatch --dry-run`
    zero-mutation; workbook wiring (ONE workbook/step, ties park
    HITL): `watch-pr` splits babysit from shipping, 8 new entries
    (perf-issue/refactor/investigate/visual-parity/
    trace-forensics/runtime-forensics/design-eval/author-skill),
    F-1 lifecycle has no playbook leg (artefact leg
    tests/test_suite_route.py; feature.md sole leg of
    execute-wave), F-3 resume-pickup leg session-pickup.md;
    registry 62 -> 63 -> 71 tools, 33 entry rows, TS twin parity.
    Corpus: positives for every tool (margin>=2), 71 negatives,
    4 parked ties, 10 first-token cases; xfails promoted
    (ship/security/plan), programme-brief stays xfail by design;
    frozen-22 outcomes unchanged. Guards: roadmap_crud refuses
    writes when Progress phases exceed its heading model
    (set-difference; real ROADMAP never tool-written this run,
    H-1 hybrid); runner same-tool refusal + O_EXCL;
    integration_gate.py pure SHA-bound merge evaluator + HITL
    digest validation (Muse PR67 F-1/F-2/F-3 fixed in cfa99e0);
    sync projection-only (sync-map null-live; live writes await
    parent H-4 record). Muse provider (decision 27) untouched
    and still BLOCKED on capture. Parent final evidence: full
    suite 1452 OK (6 skipped, 1 expected failure), catalog_lint
    71/33 parity, consolidation-map regeneration byte-identical,
    dry-run twice identical zero-mutation. Audit:
    `.planning/phases/29-routing/SUMMARY.md`. Tracking: Linear
    SPE-49088 programme + graph SPE-49093..49100 (design nodes
    Done, PR-linked #64-#67).
    Errata (v8 commissioning): v7 closeout PR #68 merged `79c80c3`;
    Muse park PR #69 merged `b0a760d`. Frozen text above unchanged.

## Milestone v8 commissioning (2026-12-15)

30. v8 "Dispatch chain" commissioning (owner `/gsd-poteto` brief
    2026-12-15; `.planning/phases/34-dispatch-chain/CONTEXT.md`
    decisions D1–D7): phases 34–37 close the execution-chain gap
    v7 left prose-only — subcommand dispatch → per-worker workbook
    binding → join-time evidence. (a) The six prior-session tools
    (workbook_sync, cursor_brief, lifecycle_next, poteto_explain,
    review_gate, sync_ledger; built 2026-12-15, tests green in the
    1579-test baseline) land as registered Core tools in phase 35
    (registry 71→77), as-is after verification — no rewrite.
    (b) Phase 36 adds ONE new swarm-kind tool `fanout-dispatch`:
    N-unit assignment → N recorded subcommand runs (runner
    record-before-work) → N workbook-bound assignment briefs
    (ONE workbook per unit, steps copied verbatim from the registry
    playbook leg) → kickoffs with the exact SKILL.md line-1
    contract → join gated on per-unit evidenced verdicts. Ambiguity,
    same-tool collision and missing-leg park for HITL; never guess.
    Registry 77→78. (c) Live Linear/Notion writes are AUTHORIZED
    this run by the owner's explicit instruction (supersedes the
    v7 projection-only posture for this run; H-4 confirmation
    recorded at phase 37): one v8 parent + 4 sub-issues, stable
    keys `[v8-p34]`…`[v8-p37]`, team SPE; Notion milestone-page v8
    section mirrors status. (d) Merge gate unchanged: Muse 5/5
    (incumbent, pin `1f7eafd4`, decision 24) + green `foundation`;
    one PR per phase, ready for review; driver arms auto-merge;
    HITL only on red/at cap. (e) ROADMAP/STATE hand-edited hybrid
    (v7 H-1 precedent); `roadmap_crud` writes stay forbidden on
    ROADMAP.md. (f) Muse provider stays PARKED (decision 29) —
    out of scope. Criteria:
    `.planning/phases/34-dispatch-chain/REQUIREMENTS.md`
    (AC-COMMISSION/WIRE/FANOUT/TRACK/SHIP/CLOSE).
    Tracking: Linear parent + subs and Notion v8 section recorded
    in Tracking (v8) below at creation.
31. v8 COMPLETE (2026-12-15). Phases 34–37 landed: PR #70 merged
    `0992bff` (phase 34 canary), PR #71 merged `609871d` (phase 35
    orphaned-tool wiring, registry 71→77), PR #72 merged `4559af1`
    (phase 36 fan-out dispatch chain, registry 77→78), phase 37
    closeout (this PR). Every PR merged at Muse 5/5 (incumbent, pin
    `1f7eafd4`) + green `foundation`, driver auto-merge. Muse found 6
    real bugs across the prior-session tools and the new fan-out tool
    (phase 35: poteto_explain --phase str→int ×2, sync_ledger
    symlinked apply.lock, sync_ledger non-string remote_id; phase 36:
    fanout dispatch atomic tool pre-validation, fanout join trivial
    leg-only evidence) — all fixed + regression-tested in the Session
    Lane (workflow-touching PRs; the cumulative findings ledger
    persists but the incumbent 5/5 decides, decision 24 precedent).
    The execution chain is mechanically enforced: N-unit fan-out → N
    recorded subcommand runs → N workbook-bound briefs (ONE workbook
    per unit, steps verbatim) → join gated on per-unit evidenced
    verdicts; proven by a 5-worker drill on the live registry (5
    distinct subcommands → 5 distinct workbooks → join 5 done).
    Final head: 1702 tests OK (8 skipped, 1 xfail), catalog_lint 78
    tools (trio 31, TS parity 33), frozen-22 corpus + sole xfail
    intact, fan-out plan/dry-run re-run byte-identical. Audit:
    `.planning/phases/37-closeout/AUDIT.md` (zero unmapped ACs).
    Live tracker sync authorized by the owner this run; sync-map H-4
    live-read confirmation recorded (live_gate True); Linear
    SPE-49926 + SPE-49927..49930 Done; Notion v8 section done. Muse
    provider stays PARKED (decision 29).

32. v9 "Dispatch visibility" COMPLETE (2026-12-16). Phases 38–40 landed:
    PR #76 merged `4983c5a` + PR #78 merged `d394529` (phase 38: dispatch
    trace, verdict-gated idempotent join; Muse F-1..F-3 closed), PR #79
    merged `f537bd4` (phase 39: versioned event envelope, failure-isolated
    emission to `.gsd/_events/<run_id>.jsonl`, pure commutative reducer,
    run-tree TUI/HTML views, fan-out wiring), phase 40 closeout (this PR).
    Every PR merged at Muse 5/5 + green `foundation` by driver auto-merge.
    Owner decisions (HITL 2026-12-16): collect-all fan-out failure,
    local JSONL transport, Muse 5/5 + `foundation` gate, Linear
    authoritative. Muse/CI caught real issues: phase 38 F-1..F-3; phase
    39 the secrets gate flagged test-canary literals (fixed by building
    them at runtime; lesson: run `quality_gate.py secrets` AFTER commit,
    it scans tracked files). Pre-Muse adversarial probes closed scrub
    gaps (Authorization schemes, JWT, quoted/JSON values, compound keys,
    URL userinfo), bidi/zero-width characters, hard-linked logs and
    header clipping. Real drill: a 5-unit `fanout_dispatch dispatch` +
    `join` (3 bound, 2 parked by design, 1 refused) read back through
    the tree. Audit: `.planning/phases/40-closeout/AUDIT.md` (zero
    unmapped criteria). GAP carried to the owner: the warn-then-error
    decision for silent fallback/prefix matching has no implementing
    phase and no code path (runner `_first_token_hit` is exact-name only;
    unknown first tokens route autonomously by design) — not
    implemented. Muse provider stays PARKED (decision 29).

33. v9 phase 41 (2026-12-16): near-miss first-token warning. The owner chose
    Option A for the gap recorded by decision 32 / the phase 40 audit.
    `runner.near_miss()` flags a name-shaped first token that is a separator
    variant, a proper prefix (>= 4 chars) or a close typo (difflib >= 0.8) of a
    registered subcommand; routing is unchanged and the selection gains
    `warnings`/`near_miss` (`WARNING:` on stderr). `--strict-first-token` is the
    error step (exit 2, nothing recorded). The selection log keeps its fixed
    15-key shape, so warnings are not persisted. False-positive guard: the
    frozen selection corpus. Audit row closed (PASS, closed in phase 41).

## Tracking (v8)

- Linear parent: SPE-49926 `[Dispatch chain v8] Subcommand ->
  workbook -> Swarm worker binding for /gsd-poteto` (team SPE,
  Done at closeout) —
  https://linear.app/swcstudio/issue/SPE-49926/dispatch-chain-v8-subcommand-workbook-swarm-worker-binding-for-gsd
- Linear subs: SPE-49927 `[v8-p34]`, SPE-49928 `[v8-p35]`, SPE-49929
  `[v8-p36]`, SPE-49930 `[v8-p37]` — all Done at closeout, parented to
  SPE-49926, dedupe-checked at creation (zero pre-existing v8 issues).
- Notion: v8 section appended to the existing milestone page
  `gsd-pstack — /gsd-poteto milestone` —
  https://app.notion.com/p/432bc1a0c7ae81f6a434fd0e46667870
- Access path: Linear via the ultrathink-mcp OAuth relay (team SPE;
  the hermes connector key only sees team SWC and is NOT the GSD
  tracking path); Notion via the ultrathink-mcp notion relay.
- Phases: `.planning/phases/34-dispatch-chain/` (canary);
  35/36/37 dirs created at their phase starts.

## Milestone v8 landing record (2026-12-15)

- Phase 34 (canary): PR #70 merged `0992bff` — Muse 5/5 verdict +
  foundation green, driver auto-merge. Carried ROADMAP v8, STATE
  decision 30, phase 34 CONTEXT/REQUIREMENTS, Linear SPE-49926 +
  SPE-49927..49930, Notion v8 section. Linear SPE-49927 Done with
  the PR evidence comment; Notion phase 34 row marked Done.
- Phase 35 (orphaned-tool wiring): PR #71 merged `609871d` — Muse 5/5
  (incumbent) + foundation green, driver auto-merge. Registry 71 → 77:
  six entries (workbook-sync, cursor-brief, lifecycle-next,
  poteto-explain, review-gate, sync-ledger), suite_entry null, code
  entry points, artefact legs. Corpus: six canonical positives
  (margin ≥ 2), count pins 71 → 77 in four suites, negatives
  regenerated. CI Core tools guard + Core tools doc rows. New
  tests/test_lifecycle_next.py (77 tests). Muse found 4 real bugs in
  the prior-session tools (F-1/F-2 poteto_explain --phase str→int;
  F-3 sync_ledger symlinked apply.lock escaping OSError; F-4
  sync_ledger confirm non-string remote_id validating via str(None));
  all fixed + regression-tested in PR (the fix loop cannot push on
  workflow-touching PRs — Session Lane manual fixes, decision 24
  precedent; the cumulative ledger persists the findings but the
  incumbent 5/5 decides). Full suite 1674 green at merge. Linear
  SPE-49928 Done; Notion phase 35 row Done.
- Phase 36 (fan-out dispatch chain): PR #72 merged `4559af1` — Muse
  5/5 (incumbent) + foundation green, driver auto-merge. New swarm-kind tool
  `fanout-dispatch` (fanout_dispatch.py): N-unit assignment → N
  recorded subcommand runs (runner record-before-work) → N
  workbook-bound assignment briefs (ONE workbook per unit, steps
  verbatim + source attribution) → kickoffs with the exact SKILL.md
  line-1 contract → join gated on per-unit evidenced verdicts
  (validate before transition; refusal leaves the record untouched).
  Ambiguity / fallback / no-leg / same-tool park for HITL (no run
  record); dry-run zero-mutation byte-identical. Registry 77 → 78;
  corpus positive margin 5; count pins 77 → 78. SKILL.md +
  workbook-routing.md + Core tools row + CI guard wired. Real-artifact
  drill: 5 units → 5 distinct subcommands (ralph-exec, ci-ship,
  watch-pr, investigate, refactor) → 5 distinct workbooks, 5 run
  records, join 5 done; evidence in
  `.planning/phases/36-fanout-chain/drill/`. Muse found 2 bugs (F-1
  dispatch recorded earlier units before validating later explicit tool
  names → pre-validate all before any side effect; F-2 join accepted a
  verdict citing only the pre-existing playbook leg → refuse trivial
  leg-only evidence, require work-product artefact or command exit 0);
  both fixed + regression-tested (Session Lane, decision 24 precedent).
  Full suite 1702 green. Linear SPE-49929 Done; Notion phase 36 row Done.
- Phase 37 (closeout): this PR (pending merge at time of writing — no
  gate result claimed). AUDIT.md maps every v8 AC to evidence (zero
  unmapped). Final head: 1702 tests OK, catalog_lint 78 (trio 31, TS
  parity 33), frozen-22 corpus + sole xfail intact, fan-out plan/dry-run
  re-run byte-identical. sync-map H-4 live-read confirmation recorded
  (live_gate True; v8 entities added). CHANGELOG v8 entry; STATE
  decision 31; ROADMAP v8 progress all checked. Linear SPE-49930 Done +
  parent SPE-49926 summary; Notion v8 rows done.

## Tracking (v9)

- No Linear parent exists for v9 itself. Tracking is the ultrathink graph
  `ut-eb89e1203e-1ead209f`: Linear nodes SPE-50626..SPE-50655 (63
  sub-issues) and Notion Task
  https://app.notion.com/p/438bc1a0c7ae81e8a399f7b483055d45 . No rows or
  issues were created by this run.
- PR #79 is attached to SPE-50634 (n4 event schema/transport — Done at
  merge), SPE-50654 (n7 risk/gates) and SPE-50655 (n8 plan); n7/n8 move
  Done when the phase 40 PR merges. n1/n2/n3/n5/n6 are planning nodes with
  no PR and are left as is. Notion Task row: PR URL, PR State, Branch,
  Checks, Linear State updated.

## Milestone v9 landing record (2026-12-16)

- Phase 38: PR #76 `4983c5a` (`dispatch_trace.py`, idempotent forward-only
  `fanout_dispatch join`) + PR #78 `d394529` (Muse F-1..F-3).
- Phase 39: PR #79 `f537bd4` (`dispatch_events.py`, `dispatch_runtree.py`,
  `fanout_dispatch` emission, CI self-tests, docs). Merged head: 216
  targeted tests OK, four dispatch self-tests exit 0, `catalog_lint` 0,
  `run_record scan` OK, `quality_gate` secrets/links/yaml 0.
- Phase 40: this PR (pending merge at time of writing — no gate result
  claimed). AUDIT.md maps every v9 criterion and decision to evidence;
  real drill artifacts under `.planning/phases/40-closeout/drill/`.

## Milestone v10 landing record (2026-12-16)

34. v10 "Core bridge, live UI and multi-workbook units" COMPLETE (2026-12-16).
    Owner HITL answer for multi-workbook units: "build it". Phases 42–45 landed
    through PRs with green `foundation` and Muse review; phase 46 is the
    closeout. One unit binds one subcommand with K >= 1 workbooks: one run
    record, one verdict, K briefs (one workbook verbatim each); join re-executes
    every orchestrator predicate with no short-circuit. K == 1 is unchanged.
    Tornado stays the pinned framework (decision 2); the choice is recorded in
    `docs/core/TORNADO-DECISION.md`. No real `tools.json` entry declares more than
    one workbook (data change left to the owner). Trackers: Linear nodes
    SPE-50873..SPE-50880 closed after merge; the 61 step sub-issues are
    plan-reasoning records and were deliberately not bulk-closed.

- Phase 42: PR #82 `59e2af8` (`core_app/bridge.py`, seven read-only subcommands).
- Phase 43: PR #83 `5637955` (`core_app/ui.py`, `core_app/static/`).
- Phase 44: PR #84 `d4d969d` (multi-workbook binding, briefs, join). 2005 tests OK.
- Phase 45: PR #85 `c402df7` (workbooks through events, run-tree, trace). 2015 tests OK.
- Phase 46: this PR (audit, Tornado decision, ROADMAP/STATE/CHANGELOG).

## Milestone v11 landing record (2026-12-16)

35. v11 "Workflow stacks and circuit breaker" COMPLETE (2026-12-16). Brief item:
    additional cross GSD-Core/Cursor plugin resources + stacking workflows like a
    circuit breaker. Five stack resources (`omp-plugin/stacks/*.json`) compose
    registered suite entries and name upstream GSD-Core workflows and Cursor plugin
    skills; `workflow_stack.py` validates/lists/plans them and drives a per-stack
    circuit breaker (closed/open/half_open, atomic confined state file,
    deterministic `--now`); a new `workflow-stack` registry tool
    (`suite_entry: null`) dispatches by first token; Core's Tornado bridge exposes
    read-only `stacks`, `stack-plan`, `stack-breaker`. Gaps: stacks are declarative
    (orchestrator runs steps); breaker per stack; no suite_router entry; bridge
    read-only; `--now` caller-supplied. Registry count 78 -> 79 (test pins
    updated).

- Phase 47: PR #87 `ebdd2e9` (stacks + `workflow_stack.py` validate/list/plan + registry). Muse 4/5 -> fixes -> 5/5. 2045 tests OK.
- Phase 48: PR #88 `27e4cd6` (circuit breaker + bridge subcommands; Muse round-1 fixes in `9dc0236`). 2084 tests OK.
- Phase 49: this PR (audit, ROADMAP/STATE/CHANGELOG).

## Milestone v12 landing record (2026-12-16)

36. v12 "Close the audited Core gaps" COMPLETE (2026-12-16). Continues the v10/v11
    audits: (a) `workflow-stack` is a first-class suite-router entry (py/ts twin
    tables, PRIORITY after author-skill, `suite_entry: "workflow-stack"`, command-suite
    `## workflow-stack`, SKILL row; no bare `\bstack\b`; router count 33 -> 34 entries,
    registry stays 79); (b) `core_app/bridge.py` loads scripts per subcommand with a
    per-(repo, script) success cache, so a missing/broken script returns 503 naming it
    only for dependents (failure not cached); (c) join events for K>1 carry `workbooks`
    and post-verification `steps` [{workbook, ok}] (optional envelope key omitted when
    absent, so K==1/old logs stay byte-identical), the reducer exposes unit `steps`,
    run-tree workbook nodes show per-workbook succeeded/failed from aligned steps, and
    `dispatch_trace` gains `steps_consistent`. Verification: 2114 tests OK (+30);
    gates/self-tests exit 0; 13 mutants killed (sha-identical sources); live Tornado
    run-tree + real headless browser UI check showing per-workbook statuses. Gaps:
    realm sandbox off mid-run (workers prepared edits; orchestrator applied and
    verified); absent steps pass (pre-verification refusals/old logs); open legacy
    PRs #29/#63/#77 untouched; carried limits from v10/v11 unchanged.

- Phase 50: PR #90 `08f821f` commit `4cf226c` (router entry, registry claim, docs, tests).
- Phase 51: PR #90 commit `afa8129` (bridge per-subcommand loading, isolation tests, docs).
- Phase 52: PR #90 commit `5198646` (join workbooks/steps, events/reducer, run-tree, trace invariant).
- Phase 53: this PR (audit, ROADMAP/STATE/CHANGELOG).


## Milestone v13 landing record (2026-12-17)

37. v13 "Governed cues, live push and stack surface" COMPLETE (2026-12-17). Pushes
    the Core surface further: (a) SPE-48092 governed cue namespace recorded in
    `omp-plugin/registry/tools.json` (`cue_namespace` version 1, governed_by
    SPE-48092, six families with weights 2..5); all 126 cues are
    `[pattern, weight, family]` triples, validated for namespace presence/shape,
    family membership, allowed weight, global pattern uniqueness and family
    allocation; runner labels `cue:<family>:<pattern>` and every selection
    outcome (explicit, first token, autonomous, fallback, ambiguity park,
    programme-shape park) writes a selection-log line with mode/tool/score/
    cues_matched/rivals/rationale; (b) Tornado SSE live push: `core_app/stream.py`
    `StreamHub` (one-time SHA-256-hashed tickets, 30 s TTL, cap 64, bounded
    `.gsd` signature scan, drop-oldest queues), `POST /stream/ticket` (bearer)
    and `GET /stream?ticket=...` (ready/change/keepalive), app.js EventSource
    with poll fallback, graceful shutdown closes streams; (c) UI workflow stacks
    panel (stacks + stack-breaker rows, stack-plan detail with steps/workbooks/
    resources/breaker), `workflow_stack.py` `--now` defaults to current UTC
    (helpers stay explicit), and three new cross GSD-Core/Cursor stacks
    (`security-hardening`, `release-closeout`, `migration-wave`; 8 stacks total).
    Verification: CI foundation full suite pass; targeted suites (98 + 74 + 29
    + 24 + 11 + 36), 8 gates exit 0, 8 self-tests exit 0, 15 mutants (14 killed +
    1 redundant check simplified), live Tornado/curl SSE check, real headless
    Chrome CDP check of stacks + SSE-pushed run list. Gaps: local full-suite run
    starved by host load (CI gate used); ticket is a query param (single-use,
    hashed at rest, short TTL; access log can record spent ticket); `.gsd` scan
    signature is structural; carried limits unchanged.

- Phase 54: PR #92 `effdeaa` commits `daff5aa`, `d8c7fbe` (cue namespace, validator, runner, tests).
- Phase 55: PR #92 `effdeaa` (`core_app/stream.py`, ticket/stream routes, app.js EventSource, tests).
- Phase 56: PR #92 `effdeaa` (stacks UI panel, `--now` default, 3 new stacks, tests).
- Phase 57: this PR (audit, ROADMAP/STATE/CHANGELOG).

## Milestone v14 landing record (2026-12-17)

38. v14 "Production hardening and quality gate" COMPLETE (2026-12-17). Closes
    the v13 audit gaps and adds the production pattern gate. (a) Phase 58:
    `POST /stream/ticket` sets an `HttpOnly; SameSite=Strict; Path=/stream` cookie
    (optional `Secure` via `CORE_COOKIE_SECURE`) and returns only `{"ttl_s"}`;
    `GET /stream` consumes the cookie once and rejects query tickets (401);
    `StreamHub` uses a recursive Linux inotify watcher (debounce, new-dir watch,
    root delete/rename fallback to polling and re-arm) with lazy bounded polling
    fallback whose signature includes a path/size/mtime digest; `make_app` passes
    `config.resolved_repo_root()`. (b) Phase 59: read-only `stack-breakers`
    bridge subcommand; UI `loadStacks` fetches `stacks` + `stack-breakers` in
    parallel with a generation guard and error status; `CoreHandler` security
    headers on all handlers; JSON `Cache-Control: no-store`; `CORE_MAX_BODY_BYTES`
    (default 1 MiB) handler-level JSON 413 on dispatch/checkpoints/ticket; config
    rejects nan/inf and blank numeric env values default. (c) Phase 60:
    `omp-plugin/scripts/code_quality.py` AST/web pattern gate (inline
    `noqa: code-quality(<rule>)` comments tokenized/comment-only, rule-specific,
    exit 0/1/2), 10-check self-test, repo clean, CI wired, docs §9; production
    violations fixed. (d) Phase 61: this closeout PR. Evidence: PR #94 `6a15145`
    (phases 58–60) + PR #95 `34b165a` (read-only review fixes), Muse 5/5 both,
    `foundation` green; targeted 455 tests OK, full suite 2168 OK on #94 base,
    code_quality self-test 10 checks / 77 files clean, mutation checks killed
    (root-loss has two event paths). Trackers: Linear SPE-51273/51276/51277/51278
    with 11 sub-issues SPE-51280–SPE-51290 linked; Notion Task row updated and
    n1–n8 Linear State synced Done. Gaps recorded in
    `.planning/phases/61-closeout/AUDIT.md` (handler-level cap vs Tornado outer
    bound; inotify Linux-only; Secure cookie opt-in; no browser E2E; two blank
    untitled Notion pages from an ignored create_pages shape need confirmed trash;
    no Notion phase rows created; 61 planner step sub-issues still open; phases
    26–28 parked).

39. v15 "Workpool, memory fabric, steering and Tornado edge" COMPLETE (2026-12-17).
    (a) Phases 62-64 (PR #97): `workpool_plan.py` plans up to 32 workers
    (default 10), one unit per subcommand per wave, deferred repeats return to
    the worker holding their workbook; `memory_fabric.py` is a flock-sequenced,
    deduped, secret-scrubbed scoped log with an outbox/ingest transport for
    Substrate; `session_steer.py` is a pure steer function (accept, retry on a
    fresh worker, escalate, proceed, hold, skip, repin, refused) with
    failure-ratio and breaker halts and human overrides. Substrate memory is
    untrusted data: quoted in briefs, no forged decisions, no self-declared
    targeting (F-9..F-11). (b) Phase 65 (PR #98): `core_app` request ids, JSON
    errors, access log, `/ready`, bearer-gated `/metrics`, read-only
    pool/fabric/steer bridge subcommands, Workpools UI panel. (c) Phase 66
    (PR #99): optional `steps[].lanes` in workflow stacks and the 9th stack
    `parallel-diagnosis`; steering expands lanes to one-wave units. Evidence:
    Muse 5/5 and `foundation` green on #97, #98, #99; full suite 2322 OK
    (8 skipped, pre-existing); mutants killed for every new rule. Gaps in
    `.planning/phases/67-closeout/AUDIT.md`.

40. v16 "Superpowers layer" COMPLETE (2026-12-19). The pinned `obra/superpowers`
    pack (v7.1.0 submodule, outside auto-bump, never edited) is layered over
    every subcommand: `omp-plugin/registry/superpowers.json` +
    `superpowers_overlay.py` put worker skills (iron laws validated verbatim,
    directives, source path) into each fan-out brief beside the pstack workbook;
    orchestrator skills are the `/gsd-poteto` step flow. Precedence (owner:
    "layer them together"): both apply, stricter rule wins, poteto contract and
    HITL-only pauses win over any skill step. One switch
    (`GSD_POTETO_SUPERPOWERS=off` / `enabled:false`); missing pack degrades
    with a warning; `check` fails CI on pack drift. `superpowers-skill` stack
    resource kind + `superpowers-delivery` stack; read-only `superpowers`
    bridge subcommand. Evidence: PR #107 `ca21c76`, `foundation` green, full
    suite 2411 OK. **Exception:** merged without a Muse score: the reviewer's
    quota was exhausted (429, resets 2026-12-21) and the owner authorised a
    one-time override by temporarily removing the Muse required check; protection
    was restored byte-identical. Re-run Muse on the layer after the reset. Gaps
    in `.planning/phases/70-closeout/AUDIT.md`.

41. v17 "Skill cross-reference chains" COMPLETE (2026-12-19). A declarative
    manifest (`omp-plugin/registry/skill-chains.json`) cross-references each
    subcommand to Superpowers (`superpowers:<id>`) and Cursor-plugin / GSD-Core
    (`cursor:<name|path>`) skills and the pstack workbook it calls after them;
    `omp-plugin/scripts/skill_chains.py` (stdlib) validates strictly (unknown
    keys, dangling refs, ambiguous/escaping paths, duplicate ids, precedence
    ties, verification_participating+degrade, static cycle/depth, unknown
    tools), resolves (highest precedence per invocation point, skipped
    recorded), and runs (invokes skills, asserts `expected_output`, then
    invokes the workbook with skill results as params; exit codes 0 ok/partial,
    1 findings, 2 usage, 3 skill, 4 workbook, 5 verification gate, 6
    cycle/depth). Fan-out briefs carry `## Cross-referenced skills` for the
    tool's Cursor-plugin skills; the runner work order carries `superpowers`.
    Evidence: PR #109 `2f617d2`, foundation green (Muse quota 429; bypass =
    temporary required-check removal per HITL q1, protection restored
    byte-identical), tests 36 + 257 affected OK, gates fail=0, mutants 19/19.
    Gaps in `.planning/phases/73-closeout/AUDIT.md`.

## Milestone v18 landing record (2026-12-19)

42. v18 "Not-done v17 components" COMPLETE (2026-12-19). Closes the four v17
    audit gaps with stdlib-only modules under `omp-plugin/scripts/`:
    (a) `agentic_verify.py` - agentic verification gate state machine: claims
    (checks_pass | artifacts_exist_and_match | acceptance_criteria_hold),
    append-only evidence `VE-<phase>-<claim>-a<n>` bound to a phase_digest over
    CONTEXT/PLAN*/changed files, self-assertion refused (verifier_identity !=
    executor_identity), state machine not_started -> in_progress -> verifying
    -> complete with blocked_hitl / verification_failed side states, transient
    retry budget with one batched HITL question on escalation, resume, exit
    codes 0/1/2/3/5; (b) `issue_sync.py` - Linear -> Notion sync engine:
    milestone parent issue + phase sub-issues keyed by `gsd-poteto:<ms>:<phase>`
    correlation tokens, adopt-before-create, deny-by-default managed-field
    allowlists, status mapping with blocked_reason, Linear-wins divergence log,
    bounded retry + pending queue (exit 3) for RateLimited/Unavailable,
    injected clients; (c) `hitl_queue.py` - persisted append-only HITL
    question/answer/pause queue (`.gsd/_hitl/queue.jsonl`, flock): key from
    scope + normalized statement + sorted option keys, dedupe, atomic batch,
    human-only immutable answers, pause/resume exact blocking point, exit
    0/1/2/3; (d) `pr_merge.py` - PR/merge module: deterministic
    `feat/<milestone>-<phase>` branch, pure head-SHA-bound evaluate (required
    checks, Muse 5/5 record, HITL open, conflicts, scoped Muse bypass record),
    idempotent ensure_pr, merge_pr with guard relax/restore finally and
    restore_ok, deterministic PR body with evidence/HITL/bypass and token
    redaction, audit trail; (e) skill-chains manifest `chain` entries
    (`execute-wave -> plan-forge`, `review-fix -> code-review-deep`,
    `ci-ship -> review-fix`) + real-manifest expansion test. Evidence:
    `docs/core/V18-COMPONENTS.md`, `tests/test_agentic_verify.py` (18),
    `tests/test_issue_sync.py` (24), `tests/test_hitl_queue.py` (12),
    `tests/test_pr_merge.py` (20), CI py_compile + self-tests; audit in
    `.planning/phases/78-closeout/AUDIT.md`.

## Milestone v19 landing record (2026-12-19)

43. v19 "Remaining planner components and code polish" COMPLETE (2026-12-19).
    (a) `preflight.py` - fail-closed read-only preflight gate (U9): roadmap
    parseable, STATE heading, registry valid (`tools.json` + `skill_chains.check`
    covering skill/workbook resolution), required environment variable NAMES
    present (values never printed), GitHub CLI path, optional `--require-clean`
    worktree via read-only git status; exit 0/1/2; `docs/core/PREFLIGHT.md`.
    (b) `core_app/bridge_pool.py` read-only v18 views: `verify-state`,
    `hitl-queue`, `issue-sync`, `pr-state` (bearer auth, no writes; 404s
    `verify_state_not_found` / `pr_state_not_found`; scope/phase validation).
    (c) Code polish: `agentic_verify.py` now records ONE batched HITL question
    per phase (claims, evidence ids, logical refs) matching its docstring; the
    eight missing phase directories (v7 phases 30-33, v15 phases 63-66) created
    with CONTEXT/PLAN artifacts so `planning_health.py` reports zero issues;
    `tests/test_v18_composition.py` walks preflight -> verify escalation ->
    HITL queue pause/answer/resume -> issue_sync (second sync zero creates) ->
    pr_merge (ensure_pr idempotent, evaluate, Muse-quota bypass merge with
    guard restore and audit). Evidence: tests 16 preflight + 34 bridge pool +
    19 agentic_verify + 2 composition OK, gates fail=0, audit in
    `.planning/phases/82-closeout/AUDIT.md`.

## Milestone v20 landing record (2026-12-19)

44. v20 "Remaining v17 planner components and flow polish" COMPLETE (2026-12-19).
    (a) `core_contract.py` - shared Core contract spine: frozen `MODULE_EXITS`
    golden table (preflight, skill_chains, agentic_verify, issue_sync,
    hitl_queue, pr_merge, phase_loop, poteto_flow), OUTCOMES/ROUTES,
    FAILURE_CLASSES (transient retry bounded 3, deterministic escalate,
    blocked_on_human hitl, config preflight_stop), validated structured result
    envelope, secret-scan harness (`find_secrets` kind/offset/digest only,
    `scan_paths`, `redact`, canary) + CLI `table|envelope|scan`.
    (b) `phase_loop.py` - attachment dispatch at the four invocation points in
    phase order (pre-discuss, post-plan, post-execute, phase-audit), one worker
    per step, no_manifest/not_attached/degrade/verification-participating gate
    failure handling, `classify_worker_failure`/`route_worker_failure`,
    `run_with_retry` (transient only, bounded backoff).
    (c) `poteto_flow.py` - `/gsd-poteto` single entrypoint: preflight ->
    outstanding phases (unchecked ROADMAP lines) -> attachments -> worker hook
    -> verification gate -> Linear/Notion sync -> PR ensure + merge, resumable
    state `.gsd/_flow/run.json`, blocked_hitl pause/answer/resume, merge retry,
    degraded sync, `GSD_CANARY` scrubbing, clean no-op when no phase is
    outstanding. Review pool hardened the contract ties, secret patterns,
    degrade reasons, re-block freshness and merged-state resume. Evidence:
    `tests/test_core_contract.py` (36), `tests/test_phase_loop.py` (30),
    `tests/test_poteto_flow.py` (38), `tests/test_v20_matrix.py` (7) -> 111 OK;
    mutants 22/22 killed; docs `docs/core/CORE-CONTRACT.md`,
    `PHASE-LOOP.md`, `POTETO-FLOW.md`; CI py_compile + three self-tests;
    audit in `.planning/phases/87-closeout/AUDIT.md`.

## Milestone v22 record (2026-12-27)

45. v22 "Code quality programme" (owner request; scope gsd-pstack only, no
    GitHub/Linear/Notion issues). Merged from PR #146 onwards: shared `fsio` helpers
    and secret patterns, CI pins and kernel gate (#156, #158), audited defect
    fixes (routing, gates, flow, fan-out, run kernels, HTTP bridge, live UI,
    checkpoint restore, #243-#246) and `mypy --strict` for the tree, checkpoint
    last (#248).
    CI quality gates (#249) and one `ruff format` PR with its gate (#250, #251)
    completed the programme.
    v21: `duet_steer.py` send and
    receipts landed (#140); of phases 90-93 only work needing no operator step
    is in scope, and what remains there needs operator steps.
