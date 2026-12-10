# Suite synthesis — milestone v1 close-out

What was built per wave, what review found, what the drills proved, where
the run deviated from the plan and why, and how the open clarifications
were resolved.

## What was built per wave

- **Wave 1 (repo foundation, `7a9ddc0`):** gsd-pstack skeleton — `gsd-core`
  + `plugins/` as submodules, installer entry points, `/gsd-poteto` Omp
  plugin stub. Landed as the initial commit.
- **Waves 2–4 glue (`ccdb9a1`, PR #1 MERGED):** poteto command glue,
  `validate-plugins.sh` startup validator (fail-closed, exit 1), subtask
  verdict schemas (`omp-plugin/docs/subtask-verdict-schemas.md`),
  verification protocol, `required-plugins.txt`, robustness docs
  (`docs/degraded-modes.md`, `docs/spikes/failure-modes.md`,
  `omp-gsd-contract.md`, `pin-audit.md`, `poteto-swarm-contract.md`),
  CI wiring (`ci.yml`, `muse-review.yml`), and `docs/synthesis.md` (n1–n7
  step outcomes). Muse review rounds 1–2 findings fixed in-branch.
- **Hygiene pack (`b08a9f9`, PR #2 MERGED):** AGPL-3.0 LICENSE, CHANGELOG,
  ATTRIBUTION, CONTRIBUTING/SECURITY, editorconfig, PR/issue templates,
  README rewrite.
- **Suite wave-2 (`e8079ef`, PR #3 MERGED):** `omp-plugin/docs/command-suite.md`
  (ralph-exec, ralph-debug, ci-ship, review-fix with task-shape triggers,
  exact couplings, Omp-adapted steps), SKILL.md suite-selection table
  (agent-autonomous, no new user syntax), `docs/suite/AUDIT.md`
  (keep/merge/rename/deprecate dispositions; all KEEP; 9 coupled paths
  verified), and this file.

## REFUTE findings (4) and resolutions

| # | Finding | Resolution |
|---|---|---|
| 1 | Doc precedence ambiguity — plan, synthesis, and suite docs could each claim to be authoritative. | **Precedence rule:** repo evidence over plan; upstream submodules read-only (never edited, never copied); local adapter docs govern Omp behavior. Recorded in `docs/suite/AUDIT.md` header + `docs/synthesis.md` deviations table. |
| 2 | Coupled-command coverage gap — brief named 8 commands, 9 distinct paths verify against the named set. | **Audit rows added:** all 9 paths listed with exact file locations in `docs/suite/AUDIT.md`; none omitted, with the 8-vs-9 discrepancy noted explicitly. |
| 3 | Branch protection not enforced — PR-only landing and required gates were policy text, not mechanism. | **Enforced via API:** `main` protection verified live — PR-only, required checks `foundation` + `Ultrathink Muse Review`, `enforce_admins` enabled. See STATE.md. |
| 4 | Coupling language implied forking/copying upstream files. | **Adapted-coupling language:** suite entries couple by exact path reference only; `command-suite.md` states upstream is read-only and nothing is copied; Omp adaptations live in relocated state paths (`.gsd/<entry>/`) with isolation notes per entry. |

## Wave-3 drill results (3 PASS)

Evidence basis: `docs/spikes/pin-audit.md`, validator live run.

1. **Validator fail-closed drill — PASS.** `validate-plugins.sh`: 11 PASS
   live; uninitialized submodules fail closed by default
   (`ALLOW_UNINITIALIZED_SUBMODULES=1` opt-out); missing dirs always fail;
   present-but-empty dirs count as uninitialized (round-2 fix).
2. **YAML workflow drill — PASS.** `ci.yml` / `muse-review.yml` parse and
   wire checks correctly (submodule checkout, missing-installer fail-closed
   guard, PR-sha checkout with `persist-credentials: false`, pinned
   `MUSE_SHA256` manifest match before download).
3. **Bash + link drill — PASS.** `bash -n` clean on shipped scripts;
   every coupled-command path in `docs/suite/AUDIT.md` resolves to a real
   file (9/9 verified against live globs).

## Deviations from plan (with rationale)

1. **No TypeScript in repo → markdown + bash instead of `src/*.ts`.**
   The plan assumed `plugins/gsd-poteto/*.ts` (adapter, verdict-schema,
   workpool, tracking-outbox, hitl, command, aggregator). gsd-pstack has no
   `package.json`, no TS toolchain, no test runner; Omp skills are markdown
   + scripts. Shipped as `omp-plugin/skills/gsd-poteto/*` +
   `omp-plugin/docs/*` (markdown) + `scripts/*.sh` (bash). Inventing a TS
   package would add an unmaintained toolchain for zero runtime benefit.
2. **Agent-autonomous routing instead of plan subcommands (explicit user
   decision).** Suite entries take no new user syntax; workers match task
   shape to entry inside the run. User syntax unchanged (`/gsd-poteto`
   free text, flags passthrough intact).
3. **Audit-fix alternative rejected per user ralph-exec choice.** Failing
   phase work units route to ralph-exec (coupling `execute-phase`,
   `requires: [phase, verify-work]`); routing them through an audit-fix
   command was considered and rejected per the user's explicit decision.

## Clarification resolutions (q1–q4)

- **q1 — retry policy:** retry-then-decide. Encoded in the thin state
  machine (SKILL.md Poteto-inner); workers run the loop to the iteration
  cap, then yield for HITL instead of retrying unbounded.
- **q2 — kickoff gating:** HITL only for blockers. This run: 1 pre-graph
  decision gate + q1/q2 kickoff gate; everything reversible proceeds
  without asking.
- **q3 — tracking writes:** Linear-wins. Live Linear (P-SPE-17, stable-key
  in-place updates, zero duplicates) + Notion mirror rows are the source
  of truth; the local-only outbox alternative was rejected as sync debt.
- **q4 — merge gate overridability:** never overridable. PR + Muse 5/5 +
  green CI (`foundation`, `Ultrathink Muse Review`); admins enforced, no
  bypass path.

## Suite expansion (2026-12-10)

Twelve new entries were added to omp-plugin/docs/command-suite.md
lines 256-757. Each couples by exact upstream path reference only;
upstreams remain read-only and nothing is copied.

| Entry | Adapted coupling (upstream paths) |
|---|---|
| plan-forge | gsd-core/commands/gsd/plan-phase.md, requires discuss-phase, phase, review, update; plugins/pstack/skills/architect/SKILL.md; plugins/pstack/skills/arena/SKILL.md only when contested |
| spec-sharpen | gsd-core/commands/gsd/spec-phase.md, requires discuss-phase, execute-phase, phase, plan-phase; plugins/pstack/skills/sharpen/SKILL.md |
| execute-wave | gsd-core/commands/gsd/execute-phase.md, requires phase, verify-work; plugins/pstack/skills/swarm/SKILL.md |
| verify-uat | gsd-core/commands/gsd/verify-work.md, requires execute-phase, phase; plugins/cursor-team-kit/skills/verify-this/SKILL.md |
| audit-sweep | gsd-core/commands/gsd/audit-milestone.md, requires execute-phase; gsd-core/commands/gsd/audit-uat.md with no requires chain; plugins/pstack/skills/blast-radius/SKILL.md; plugins/pstack/skills/show-me-your-work/SKILL.md |
| secure-gate | gsd-core/commands/gsd/secure-phase.md, requires phase; plugins/thermos/skills/thermo-nuclear-review/SKILL.md |
| docs-verify | gsd-core/commands/gsd/docs-update.md, requires update; plugins/pstack/skills/technical-writing/SKILL.md |
| ui-contract | gsd-core/commands/gsd/ui-phase.md, requires phase; plugins/cursor-team-kit/skills/control-ui/SKILL.md |
| spike-prototype | gsd-core/commands/gsd/spike.md, requires none; plugins/pstack/skills/poteto-mode/playbooks/prototype.md |
| quick-fanout | gsd-core/commands/gsd/quick-batch.md, requires phase, quick; plugins/pstack/skills/swarm/SKILL.md |
| learn-close | gsd-core/commands/gsd/extract-learnings.md, requires phase; plugins/pstack/skills/reflect/SKILL.md; plugins/continual-learning/skills/continual-learning/SKILL.md |
| resume-pickup | gsd-core/commands/gsd/resume-work.md with no requires chain; plugins/pstack/skills/recall/SKILL.md; plugins/pstack/skills/ketchup/SKILL.md |

- Routing: SKILL.md routing table now 18 rows, agent-autonomous.
- Workbook-routing autonomous selection precedence:
  suite > workbook > figure-it-out.
- Counts: 16 coupled + 5 lifecycle = 21 routable ops.
- Merge policy for this change: reviews skipped per explicit user
  HITL on 2026-12-10, foundation CI green required. This deviates
  from the strict 5/5 standing gate recorded above under q4 and is
  recorded here and on the PR.

## Core expansion (2026-12-10)

Tools built (all stdlib-only Python, landing together in this PR):

- `omp-plugin/scripts/suite_route.py` — confirms agent-autonomous suite
  selection (`scripts/suite_route.py`) for a task shape; workers may
  confirm selection through it with no new user syntax.
- `omp-plugin/scripts/memory_bridge.py` — bridges run memory (capsules /
  recall) into worker context across suite entries.
- `omp-plugin/scripts/ralph_milestone.py` — backing state machine for the
  new `ralph-milestone` entry (milestone-as-goal: `gsd-autonomous` +
  ralph-loop skill): frozen plan hash, finite caps, stall -> HITL, and a
  plan-hash + iteration resume key.

Suite docs updated in the same change: `ralph-milestone` entry plus a
Core tools section in `omp-plugin/docs/command-suite.md`, a
`ralph-milestone` row in the SKILL.md suite table, and Core tools rows
here in `docs/suite/AUDIT.md`.

Counts: 17 coupled + 5 lifecycle = 22 routable ops (16 prior plus
`ralph-milestone`, added by this Core expansion).

Deviations from the original plan:

- **Python-only, TS deferred — no toolchain in repo.** gsd-pstack has no
  TS toolchain (`package.json` / test runner absent), so the core tools
  are stdlib-only Python; TypeScript twins are deferred until a toolchain
  exists.
- **No new subagents per user.** No new agent roles were added; suite
  extension rides existing workpool items / child workers.
- **Reviews skipped per user HITL with foundation CI green as merge
  gate.** Per explicit user HITL on 2026-12-10, review rounds are skipped
  for this change and the foundation CI gate is the merge gate; this
  deviates from the strict 5/5 standing gate recorded above under q4 and
  is recorded here and on the PR.

## Wave-3 (2026-12-10)

Four new coupled entries were added, each coupling by exact upstream
path reference only; upstreams remain read-only and nothing is copied.
Every path below was verified on disk before recording.

| Entry | Adapted coupling (upstream paths) |
|---|---|
| ui-review-loop | `gsd-core/commands/gsd/ui-review.md`; `plugins/cursor-team-kit/skills/control-ui/SKILL.md` |
| code-review-deep | `gsd-core/commands/gsd/code-review.md`; `plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md` |
| phase-undo | `gsd-core/commands/gsd/undo.md`; `plugins/pstack/skills/poteto-mode/playbooks/pause-safely.md` |
| eval-audit | `gsd-core/commands/gsd/eval-review.md`; `plugins/pstack/skills/create-verification-skill/SKILL.md` |

- `omp-plugin/scripts/catalog_lint.py` — drift guard keeping the
  command-suite trio in sync: the coupled-entry headings in
  `omp-plugin/docs/command-suite.md`, the entry column of the
  suite-selection table in `omp-plugin/skills/gsd-poteto/SKILL.md`,
  and the `_ENTRIES` keys in `omp-plugin/scripts/suite_route.py` must
  agree (exit 0 in sync, 1 on drift, 2 on missing files).
- CI guard rationale: suite-entry counts and pairings were restated in
  prose and tables in several places and already went stale twice
  (entry counts diverged from the tables; AUDIT pairings diverged
  between the catalog, the SKILL table, and the router).
  `catalog_lint.py` makes the three sets equal or fails, instead of
  relying on readers noticing drift — so a Wave-3 entry that lands in
  only one of the three sources fails the guard rather than silently
  desyncing the catalog.
- Counts: 21 coupled + 5 lifecycle = 26 routable ops (17 prior plus
  the 4 Wave-3 entries above).
- Merge policy for this change: reviews skipped per explicit user
  HITL on 2026-12-10, foundation CI green required. This deviates
  from the strict 5/5 standing gate recorded above under q4 and is
  recorded here and on the PR.

## Core Quality v2 (2026-12-10)

Milestone v2 "Core Quality" (branch `feat/core-quality-v2`, base `main`
`f9287d5`) adds phases 6–9 on top of landed v1 phases 1–5: enterprise-ready
code quality for the Core tools, with Linear + Notion tracking and a PR to
`main` gated by an extended foundation CI. Landed v1 phases 1–5 are **not**
re-executed; v2 reconciles `.planning/STATE.md` for PRs #4–#7 instead.
Scope stays this repo only: `gsd-core/` and `plugins/` remain read-only
submodules (never edited, never copied), no new subagents are added, and
there is still exactly one user command (`/gsd-poteto`) with no new user
syntax.

- **Review deviation (recorded, scoped):** Greptile + Muse review are
  skipped for the v2 PR per explicit user HITL (2026-12-10), following the
  precedent of PRs #4–#7; the extended foundation CI is the merge gate.
  This deviates from the standing q4 rule in `docs/degraded-modes.md` §3
  (PR + Muse 5/5 + green CI, never overridable), which remains in force —
  and no Muse 5/5 is claimed for v2.
- **TS decision:** Python is canonical, plus ONE thin zero-dependency TS
  twin (node type-stripping, no `package.json`) — or a recorded
  non-viability decision if that twin cannot be made viable. At writing,
  `omp-plugin/scripts/suite_route.ts` is not yet on disk: **UNVERIFIED —
  pending p8 lane, verify at join**; do not claim it verified until it
  lands and passes its self-test.
- **Counts:** 21 coupled + 5 lifecycle = 26 routable ops, drift-guarded by
  `omp-plugin/scripts/catalog_lint.py`; trust its output over prose counts
  (the Wave-3 counts above supersede the earlier 16/17-coupled sections,
  which are kept as dated history).

### Audit table — v2 phases 6–9 criterion → evidence

Nothing below is marked DONE: every row is `pending-join-verification`
until the orchestrator runs the command at join on the merged head.
Paths not yet on disk at writing are named exactly so the join fails
closed (recorded missing) rather than passing on a guessed path.

| Phase | Criterion | Evidence — exact command/path the orchestrator runs at join | Status |
|---|---|---|---|
| 6–9 | v1 phases 1–5 not re-executed; STATE reconciled for PRs #4–#7 | Inspect `.planning/STATE.md` diff; `git log --oneline main..HEAD` shows only v2 work | pending-join-verification |
| 6 | Core tools green under the extended foundation guard | `python3 -m py_compile omp-plugin/scripts/suite_route.py omp-plugin/scripts/memory_bridge.py omp-plugin/scripts/ralph_milestone.py omp-plugin/scripts/catalog_lint.py` plus each `--self-test` (suite_route, memory_bridge, ralph_milestone, catalog_lint) | pending-join-verification |
| 6–7 | Quality gate is executable code, not prose | `python3 omp-plugin/scripts/quality_gate.py --help` and its subcommands (script not yet on disk at writing — pending its lane; absent at join = recorded missing, never a pass) | pending-join-verification |
| 7 | Unit tests pass against the real artifacts | `python3 -m unittest discover -s omp-plugin/tests -v` (test dir not yet on disk at writing — pending its lane; absent at join = recorded missing) | pending-join-verification |
| 8 | TS decision executed: one thin zero-dep twin or recorded non-viability | `test -f omp-plugin/scripts/suite_route.ts` + its self-test under node type-stripping, or the recorded non-viability note in this file/PR; twin not yet on disk at writing — UNVERIFIED, pending p8 lane | pending-join-verification |
| 9 | Entry counts drift-free (21 coupled + 5 lifecycle) | `python3 omp-plugin/scripts/catalog_lint.py --repo .` (exit 0 in sync) | pending-join-verification |
| 9 | Submodule paths resolve; upstream untouched | `bash omp-plugin/scripts/validate-plugins.sh`; `git status` shows no writes under `gsd-core/` or `plugins/` | pending-join-verification |
| 9 | Tool wiring is explicit in the Poteto skill | `grep -n "memory_bridge.py" omp-plugin/skills/gsd-poteto/SKILL.md` and `grep -n "ralph_milestone.py" omp-plugin/skills/gsd-poteto/SKILL.md` (both hits required) | pending-join-verification |
| 6–9 | Merge gate deviation recorded; no false review claim | Foundation CI green on the v2 PR; deviation note in `docs/degraded-modes.md` §3 + this section; no "Muse 5/5" claim anywhere for v2 | pending-join-verification |
| 6–9 | No new subagents, no new user syntax | Diff touches no agent definitions; `/gsd-poteto` syntax unchanged in `omp-plugin/skills/gsd-poteto/SKILL.md` | pending-join-verification |

## Core upgrade programme P7 (2026-12-10)

Owner HITL decision C (2026-12-10) de-scopes the SPE-47147 catalogue
build-out to the existing 21 suite entries.

- Reason: the full 28-candidate catalogue lives in
  `~/workspace/gsd-poteto-core-inventory.md` §6-7 (SPE-47132), which is
  not retrievable on this host. Candidates beyond the 21 are DE-SCOPED
  pending inventory retrieval — recorded here, not silently dropped.
  Restore path: retrieve that inventory (§6-7, SPE-47132), then
  re-scope SPE-47147 to the full catalogue.
- Blocked-on items, per SPE-47132 comment evidence only:
  `statechart-verify` (TLC/Lean toolchain absent), `ui-contract` +
  `ui-review-loop` (browser/CDP host surface), and `verify-forge`
  (no named first workbook — truncated in source, stated as recorded).
- In scope (the existing 21): the P4 registry entries, the P7
  conformance suite (`tests/test_catalogue_conformance.py`), and
  workbook verification per entry.
- Runtime-surface caveat: workbook/path resolution is not a live
  browser surface. Entries needing a browser/CDP host surface are not
  proven live by path resolution alone.
