# Cross-project optimisation

Per-surface disposition for the Core layer: what is retained, what is
chained into a tool, and what is deliberately not built. Paths are
repo-relative references only. `verified` = present on disk when this
file was written; `unverified` = agreed to land in the same change.
Architecture and layering live in `docs/core/ARCHITECTURE.md`.

## Optimisation table (per surface)

| Surface | Optimisation | Chained into | Evidence paths | Status |
|---|---|---|---|---|
| Plugins | Retained collection as-is (read-only submodules); no local merge, no vendoring. One true mirror (thermo, below) kept and noted, canonicalisation deferred upstream. | Referenced by every suite entry; validated by bash validator | `.gitmodules`; `docs/suite/AUDIT.md` § Plugins | verified |
| Skills | No new skills and no new user syntax; existing skills chained by task shape into the three Core tools instead of being re-prompted per run | `suite_route.py` (selection), `memory_bridge.py` (recall/reflect), `ralph_milestone.py` (ralph + milestone) | `omp-plugin/skills/gsd-poteto/SKILL.md` selection table; `omp-plugin/docs/command-suite.md` | skills verified; tools verified |
| Subagents | Zero new agents. Deploy existing GSD-Core agents and the Swarm A01–A30 roster by task shape (capability), through Omp workpool items / child workers | Suite entries and workbooks dispatch; orchestrator assigns effort | `gsd-core/agents/`; sibling `agent-swarm` roster | verified-external / verified |
| Tools | Three new Python-stdlib tools; bash keeps only the two roles it already owns (path validation, skill install) — no new shell logic | `omp-plugin/scripts/suite_route.py`, `memory_bridge.py`, `ralph_milestone.py` + existing bash pair | `omp-plugin/scripts/` | Python trio verified; bash pair verified |
| Memory | One merge design over three homes (recall/reflect workbooks, mempalace, `.planning/`) with dedupe by stable key + content identity, single owner per fact | `memory_bridge.py`; `learn-close` and `resume-pickup` entries | `plugins/pstack/skills/recall/SKILL.md`; `plugins/pstack/skills/reflect/SKILL.md`; GSD mempalace commands; `.planning/` | workbooks/commands verified; bridge verified |
| Workflow stacks | New cross GSD-Core/Cursor data resources: ordered stacks of existing suite entries that name the upstream GSD-Core workflows and Cursor plugin skills they chain, with circuit-breaker settings; validated against the registry and repo | `omp-plugin/stacks/*.json` → `workflow_stack.py` (validate/list/plan) and the `workflow-stack` tool | `docs/core/WORKFLOW-STACKS.md`; `omp-plugin/stacks/` | verified |
| Ralph-milestone | Ralph loop substrate coupled to milestone lifecycle by one tool, reusing verified pieces; no new loop engine, no new milestone commands | `ralph_milestone.py` over ralph-exec/ralph-debug substrate + autonomous/audit/complete milestone commands | `plugins/ralph-loop/skills/ralph-loop/SKILL.md`; `gsd-core/commands/gsd/autonomous.md` | substrate verified; tool verified |

## 1. Plugins — retained collection, thermo mirror dedupe note

Disposition (from `docs/suite/AUDIT.md` § Per-family dispositions, all
rows KEEP): GSD-Core command families stay canonical; pstack (60
skills: workbooks, ~25 `principle-*`, modes) stays the adversarial /
principle layer; cursor-team-kit (18) stays the verification lanes;
ralph-loop (3) stays the loop substrate; orchestrate (1), teaching (2),
thermos (3), and the 11 rest plugins stay untouched. Counts are the
audit's; the plugin tree itself is read-only upstream, so retention
costs no local maintenance and merges happen upstream or not at all.

Thermo mirror (the one true duplicate, `docs/suite/AUDIT.md` § Mirror
call-out, verified paths):

- `plugins/cursor-team-kit/skills/thermo-nuclear-code-quality-review/SKILL.md`
- `plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md`

Byte-identical (192 lines each, same frontmatter name). Decision:
**KEEP both, dedupe deferred upstream.** `plugins/` is a read-only
submodule, so no local merge is actionable; the would-be canonical
mapping (thermos -> cursor-team-kit, the verification-lanes home) is
recorded in the audit for the upstream owner. `plugins/thermos/skills/thermo-nuclear-review/SKILL.md`
(verified, different skill: security/correctness audit) is not part of
the mirror. Until upstream dedupes, suite entries reference the
cursor-team-kit copy for code-quality review and the thermos copy only
via `secure-gate`'s `thermo-nuclear-review` coupling — never both for
the same job in one run.

## 2. Skills — chained into tools, zero new syntax

Skills are the retained unit of behaviour; the optimisation is routing,
not authoring. Existing skills are chained by task shape into the three
Core tools, so selection/merge/coupling logic is computed once instead
of re-derived in prose per run:

| Tool (verified, same change) | Skills it chains (all verified) | Role |
|---|---|---|
| `omp-plugin/scripts/suite_route.py` | Selection table in `omp-plugin/skills/gsd-poteto/SKILL.md`; entry contracts in `omp-plugin/docs/command-suite.md` | Mechanises agent-autonomous suite selection; `/gsd-poteto` syntax unchanged |
| `omp-plugin/scripts/memory_bridge.py` | `plugins/pstack/skills/recall/SKILL.md`; `plugins/pstack/skills/reflect/SKILL.md` | Merges recall/reflect output with mempalace + `.planning/` (§5) |
| `omp-plugin/scripts/ralph_milestone.py` | `plugins/ralph-loop/skills/ralph-loop/SKILL.md`; `plugins/pstack/skills/poteto-mode/playbooks/autonomous-run.md` | Couples the ralph loop to milestone lifecycle (§6) |

TS twin: `omp-plugin/scripts/suite_route.ts` — **verified at join**
(2026-12-10): present on disk, `node omp-plugin/scripts/suite_route.ts
--self-test` exit 0 with case parity to `suite_route.py`. Python remains
canonical; the TS twin is a zero-dependency parity proof, not a replacement.

Workbook routing stays the second precedence level
(`omp-plugin/docs/workbook-routing.md`, verified): suite entry first,
workbook playbook second, `figure-it-out` last. No skill is copied into
this repo; tools reference upstream paths and fail closed (via the bash
validator, §4) when a path does not resolve.

## 3. Subagents — GSD agents + Swarm roster, zero new agents

No new subagent definitions are added by Core. Execution capacity comes
from two existing rosters, selected by task shape / capability:

- GSD-Core agents: `gsd-core/agents/` (verified directory), e.g.
  `gsd-core/agents/gsd-executor.md`, `gsd-core/agents/gsd-planner.md`,
  `gsd-core/agents/gsd-verifier.md`, `gsd-core/agents/gsd-mempalace-curator.md`
  (all verified), run as Omp workpool items / child workers — Cursor
  agent types do not exist in Omp (`command-suite.md` conventions).
- Swarm roster A01–A30 in the sibling `agent-swarm` checkout
  (`omp/agents/a01-orchestrator.md` … `a30-custody-compliance.md`,
  verified-external): A01 orchestrates and owns task state; specialists
  deploy by capability for the shape at hand (requirements, design,
  backend, QA, security, …). Degraded capacity lowers concurrency,
  never invents a substitute agent (`docs/degraded-modes.md`, verified).

Worker contract for both rosters is the Omp worker brief
(`omp-plugin/skills/gsd-poteto/worker-omp.md`, verified): brief first,
kickoff bar is the whole bar, evidence at join, HITL only on the
enumerated stops.

## 4. Tools — 3 Python stdlib + bash validator/installer

| Tool | Role | Status |
|---|---|---|
| `omp-plugin/scripts/suite_route.py` | Deterministic task-shape -> suite-entry / lifecycle / workbook selection (the SKILL.md table, mechanised) | verified |
| `omp-plugin/scripts/memory_bridge.py` | Memory merge with dedupe across recall / reflect / mempalace / `.planning/` (§5) | verified |
| `omp-plugin/scripts/ralph_milestone.py` | Ralph-loop + milestone-lifecycle coupling (§6) | verified |
| `omp-plugin/scripts/suite_route.ts` | Thin zero-dependency TS twin of `suite_route.py` (node type-stripping, no `package.json`) | verified (node --self-test parity PASS at join, 2026-12-10) |
| `omp-plugin/scripts/validate-plugins.sh` | Fail-closed path validator: every path in `omp-plugin/required-plugins.txt` resolves; submodules initialised | verified |
| `omp-plugin/scripts/install.sh` | Idempotent skill installer: links `omp-plugin/skills/gsd-poteto/` into the agents skills dir; refuses to clobber a non-link | verified |
| `omp-plugin/scripts/workflow_stack.py` | Workflow stack resources: validate, list and plan cross GSD-Core/Cursor stacks (`omp-plugin/stacks/*.json`) and drive the per-stack circuit breaker (`docs/core/WORKFLOW-STACKS.md`) | verified |

Split rationale: Python (stdlib only) owns structured selection, merge,
and coupling logic where deterministic output is rerunnable
(`verification-protocol.md`: script what can be scripted). Bash keeps
only the two filesystem roles it already performs correctly —
validation and install — and gains no new logic. No tool writes inside
`gsd-core/` or `plugins/`; tools emit pointers/decisions for the
orchestrator and workers to act on in the working tree / `.gsd/` /
`.planning/` homes.

## 5. Memory — recall/reflect + mempalace + planning, merged with dedupe

Homes (all verified paths) and their single owner per fact class:

| Home | Holds | Owner entry / command |
|---|---|---|
| `plugins/pstack/skills/recall/SKILL.md` | Tight current-state brief rebuilt on resume | `resume-pickup` over `gsd-core/commands/gsd/resume-work.md` |
| `plugins/pstack/skills/reflect/SKILL.md` | Durable learnings routed into skill edits at closeout | `learn-close` over `gsd-core/commands/gsd/extract-learnings.md` |
| `gsd-core/commands/gsd/mempalace-capture.md`; `gsd-core/commands/gsd/mempalace-recall.md`; agent `gsd-core/agents/gsd-mempalace-curator.md` | MemPalace capture/recall and curation | GSD mempalace commands (knowledge family, KEEP in audit) |
| `.planning/` (`STATE.md`, `ROADMAP.md`, phase artifacts) | Canonical per-phase verdicts and progress | Underlying GSD commands; updated per phase by `/gsd-poteto` |

Merge design (implemented by `memory_bridge.py`, verified path): `memory_bridge` is the only writer of the merged view, and it
never creates a second home. Dedupe rules: (1) a fact already present
in `.planning/` STATE/phase artifacts wins and is referenced, not
copied; (2) recall output is a derived brief — regenerated, never
appended to durable state; (3) reflect output lands only as routed
skill edits / learnings, matched against mempalace entries by stable
key + content identity so the same learning is captured once;
(4) conflicts surface as unresolved items in the yield, not silent
last-writer-wins. Partial completion persists and resumes from
ROADMAP; completed `pass` work is never re-run or dropped (degraded
modes, verified).

## 6. Ralph-milestone coupling summary

`ralph_milestone.py` (verified path, same change) is the
`ralph-milestone` coupled entry (one of the 21 coupled + 5 lifecycle
= 26 routable ops; `catalog_lint.py` guards the counts): it joins the
existing ralph substrate to the existing milestone lifecycle instead
of building either again.

| Side | Verified paths | What it contributes |
|---|---|---|
| Ralph loop substrate | `plugins/ralph-loop/skills/ralph-loop/SKILL.md`; `plugins/ralph-loop/skills/cancel-ralph/SKILL.md`; `plugins/pstack/skills/poteto-mode/playbooks/autonomous-run.md` | Bounded iteration, completion promise, cancel/stop condition, scratchpad schema under `.gsd/ralph-exec/` / `.gsd/ralph-debug/` |
| Milestone lifecycle | `gsd-core/commands/gsd/autonomous.md`; `gsd-core/commands/gsd/new-milestone.md`; `gsd-core/commands/gsd/audit-milestone.md`; `gsd-core/commands/gsd/milestone-summary.md`; `gsd-core/commands/gsd/complete-milestone.md` | Phase discovery, per-phase discuss-plan-execute, milestone audit/complete/cleanup spine |
| Existing suite entries reused | `ralph-exec`, `ralph-debug` in `omp-plugin/docs/command-suite.md` (hardening: cap 5, frozen plan hash, stall detection, plan-hash + iteration resume key) | Loop invariants the milestone coupling must not weaken |

Coupling rules: one ralph loop per phase-step inside the milestone
run; iteration state stays in `.gsd/` entry scratch, milestone state
stays in `.planning/`; stop at promise-true or cap, then HITL; a red
phase halts its line (dependents `blocked`) while independent lines
continue, per `docs/degraded-modes.md`. No new milestone commands, no
new loop syntax, no writes upstream.

## 7. Path verification ledger

| Path | Status |
|---|---|
| `.gitmodules`, `docs/suite/AUDIT.md`, `docs/core/ARCHITECTURE.md` | verified (ARCHITECTURE.md is the sibling Core doc) |
| `omp-plugin/docs/command-suite.md`, `omp-plugin/docs/workbook-routing.md`, `omp-plugin/docs/verification-protocol.md`, `docs/degraded-modes.md` | verified |
| `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/skills/gsd-poteto/worker-omp.md`, `omp-plugin/required-plugins.txt` | verified |
| `omp-plugin/scripts/validate-plugins.sh`, `omp-plugin/scripts/install.sh` | verified |
| `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/memory_bridge.py`, `omp-plugin/scripts/ralph_milestone.py` | verified (landed in same change) |
| Every `gsd-core/…` and `plugins/…` path cited above | verified (checked on disk) |
| `.planning/` tree | verified |
| `.gsd/` entry trees | unverified — created at runtime |
| Swarm A01–A30, sibling `agent-swarm/omp/agents/` | verified-external |
| `docs/core/WORKFLOW-STACKS.md`, `omp-plugin/stacks/*.json`, `omp-plugin/scripts/workflow_stack.py`, `tests/test_workflow_stack.py` | verified |
