# Command-suite audit

Source of truth for keep / merge / rename / deprecate decisions over the
Omp command suite. Upstream is read-only (`gsd-core/`, `plugins/`); this
file records dispositions, it does not move upstream files.

Basis: `omp-plugin/docs/command-suite.md` (4 entries: ralph-exec,
ralph-debug, ci-ship, review-fix) plus live globs:
`gsd-core/commands/gsd/` (73 commands), `plugins/*/skills/`
(pstack 60, cursor-team-kit 18, ralph-loop 3, orchestrate 1,
teaching 2, thermos 3, rest 11 plugins).

## Policy

- **Keep-with-aliases:** a renamed command keeps its old name as a working
  alias for two milestones before the alias is removed.
- **No-unmapped-renames:** no rename ships without an old->new mapping
  recorded in this file.

## Per-family dispositions

### GSD-Core

| Family | Contents (representative) | Disposition | Rationale |
|---|---|---|---|
| lifecycle | new-project, new-milestone, complete-milestone, milestone-summary, audit-milestone, onboard, ingest-docs, import | KEEP | Milestone/project spine; no overlap with plugin skills. |
| discuss-plan-execute core | discuss-phase, plan-phase, execute-phase, mvp-phase, spec-phase, ai-integration-phase, ui-phase, plan-review-convergence, eval-review, ultraplan-phase, phase | KEEP | Core delivery loop the 4 suite entries couple to; must stay canonical. |
| review/audit | review, code-review, ui-review, audit-fix, audit-uat, secure-phase, validate-phase, forensics, add-tests | KEEP | Quality gates referenced by suite `requires` chains; distinct depths, not duplicates. |
| flow/ship | ship, progress, next, autonomous, fast, quick, quick-batch, pr-branch, review-backlog, pause-work, resume-work, undo, autopause | KEEP | Flow control and ship mechanics; each flag/scope is distinct. |
| knowledge/capture | capture, map-codebase, graphify, explore, extract-learnings, mempalace-capture, mempalace-recall, docs-update, profile-user, sketch, spike, thread, workstreams, manager, inbox | KEEP | Knowledge/context tooling; no command duplicates another. |
| ops/config | config, settings, health, help, stats, cleanup, surface, workspace, ns-context, ns-ideate, ns-manage, ns-project, ns-review, ns-workflow | KEEP | Ops namespaces and config; namespaces are views, not duplicates. |

### Previously omitted GSD commands (now covered)

| Command | Exact path | Disposition | Rationale |
|---|---|---|---|
| verify-work | `gsd-core/commands/gsd/verify-work.md` | KEEP | Conversational-UAT gate in ci-ship / review-fix `requires` chains; distinct from review-depth gates. |
| update | `gsd-core/commands/gsd/update.md` | KEEP | Self-update tooling; no overlap with delivery, review, or flow commands. |
| debug | `gsd-core/commands/gsd/debug.md` | KEEP | Systematic-debug substrate the ralph-debug suite entry couples to; already in coupled-command paths, recorded here for family completeness. |

### Plugins

| Family | Count | Disposition | Rationale |
|---|---|---|---|
| pstack workbooks + principles | 60 skills (workbooks: interrogate, no-comments, tdd, swarm, arena, why, …; ~25 `principle-*`; modes: poteto-mode, bro, …) | KEEP | Adversarial-verification workbooks and principle prompts; no GSD-Core overlap. |
| cursor-team-kit verification lanes | 18 skills (fix-ci, loop-on-ci, verify-this, check-compiler-errors, run-smoke-tests, review-and-ship, thermo-nuclear-code-quality-review, …) | KEEP | CI/PR verification lanes the ci-ship and review-fix entries couple to. |
| ralph-loop | 3 skills (ralph-loop, cancel-ralph, ralph-loop-help) | KEEP | Loop substrate for ralph-exec / ralph-debug entries. |
| orchestrate | 1 skill (orchestrate) | KEEP | Single orchestrator entry; nothing to merge it with. |
| teaching | 2 skills (create-learning-path, run-learning-retrospective) | KEEP | Learning-path scope only; no overlap. |
| thermos | 3 skills (thermos, thermo-nuclear-review, thermo-nuclear-code-quality-review) | KEEP (mirror noted, see below) | Review-depth specialty; merge deferred to upstream (plugins/ read-only). |
| rest (advisor, agent-compatibility, cli-for-agent, continual-learning, create-plugin, cursor-sdk, docs-canvas, dyl-stack, grok-voice, origin-apps, pr-review-canvas) | 11 plugins, 1–5 skills each | KEEP | Out-of-suite domains (voice, docs canvas, app porting, …); untouched. |

### Previously omitted skill path + non-plugin dirs

- `plugins/ralph-loop/skills/ralph-loop-help/SKILL.md` — KEEP: help/explainer for the ralph-loop substrate; already counted in the ralph-loop 3-skill row, recorded here as an explicit path so no skill path is omitted.
- Non-plugin dirs under `plugins/` (not skills, out of taxonomy scope, no disposition): `plugins/harness/` (generated harness trees under `pstack/`, e.g. `claude-code/`), `plugins/schemas/` (JSON schemas: `marketplace.schema.json`, `plugin.schema.json`), `plugins/scripts/` (validation/harness scripts, e.g. `validate-plugins.mjs`), `plugins/third_party/` (279 vendored third-party integrations).

### Mirror call-out: thermo-nuclear-code-quality-review

- `plugins/cursor-team-kit/skills/thermo-nuclear-code-quality-review/SKILL.md`
  and `plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md`
  are byte-identical (verified by diff; 192 lines each, same
  `name: thermo-nuclear-code-quality-review` frontmatter).
- `plugins/thermos/skills/thermo-nuclear-review/SKILL.md` (51 lines,
  `name: thermo-nuclear-review`) is a different skill: security/correctness
  audit, not a mirror.
- Decision: **KEEP** (merge-or-keep resolved as keep). The code-quality-review
  pair is a true duplicate by content, but `plugins/` is a read-only
  upstream submodule, so no local merge is actionable; canonicalization
  (would-be mapping `plugins/thermos/skills/thermo-nuclear-code-quality-review`
  -> `plugins/cursor-team-kit/skills/thermo-nuclear-code-quality-review`,
  the verification-lanes home) is an upstream decision, recorded here for
  when it happens.

### Renames / deprecations

- **RENAME: none proposed** (no evidence of a confusing or colliding name).
- **DEPRECATE: none proposed** (no dead or superseded command found).

## Coupled-command paths (verified)

Rows only for commands the 4 suite entries couple to. Note: the brief
says 8; 9 distinct paths verify against the named set, so all 9 are
listed and none is omitted.

| Command / skill | Exact path | Verified |
|---|---|---|
| gsd execute-phase | `gsd-core/commands/gsd/execute-phase.md` | yes (in 73-file listing) |
| gsd debug | `gsd-core/commands/gsd/debug.md` | yes (in 73-file listing) |
| gsd ship | `gsd-core/commands/gsd/ship.md` | yes (in 73-file listing) |
| gsd code-review | `gsd-core/commands/gsd/code-review.md` | yes (in 73-file listing) |
| ralph-loop skill | `plugins/ralph-loop/skills/ralph-loop/SKILL.md` | yes (dir listing) |
| loop-on-ci skill | `plugins/cursor-team-kit/skills/loop-on-ci/SKILL.md` | yes (dir listing) |
| fix-ci skill | `plugins/cursor-team-kit/skills/fix-ci/SKILL.md` | yes (dir listing) |
| interrogate skill | `plugins/pstack/skills/interrogate/SKILL.md` | yes (dir listing) |
| no-comments skill | `plugins/pstack/skills/no-comments/SKILL.md` | yes (dir listing) |

Related but not command rows: `cancel-ralph`
(`plugins/ralph-loop/skills/cancel-ralph/SKILL.md`) is referenced by the
ralph-exec / ralph-debug stop conditions.

## Suite expansion (16 coupled entries)

Expansion entries couple an existing GSD command to an existing plugin
skill; upstream files stay read-only and every path below was verified
on disk before recording.

| Entry name | GSD command path | Plugin skill path | Disposition |
|---|---|---|---|
| plan-forge | `gsd-core/commands/gsd/plan-phase.md` | `plugins/pstack/skills/architect/SKILL.md` | KEEP-ADAPTED — plan-phase forges the executable plan; architect sketches verifiable shapes before code. |
| spec-sharpen | `gsd-core/commands/gsd/spec-phase.md` | `plugins/pstack/skills/sharpen/SKILL.md` | KEEP-ADAPTED — spec-phase pins WHAT a phase delivers; sharpen deepens it before planning. |
| execute-wave | `gsd-core/commands/gsd/execute-phase.md` | `plugins/pstack/skills/swarm/SKILL.md` | KEEP-ADAPTED — execute-phase executes one dependency wave of a phase; swarm frames, fans out, aggregates, and reports over disjoint lanes (declare `first pass` / `rank all` / `best-of` before spawning a race). |
| verify-uat | `gsd-core/commands/gsd/verify-work.md` | `plugins/cursor-team-kit/skills/verify-this/SKILL.md` | KEEP-ADAPTED — verify-work is the conversational-UAT gate; verify-this demands fresh local evidence. |
| audit-sweep | `gsd-core/commands/gsd/audit-milestone.md`, `gsd-core/commands/gsd/audit-uat.md` | `plugins/pstack/skills/blast-radius/SKILL.md`, `plugins/pstack/skills/show-me-your-work/SKILL.md` | KEEP-ADAPTED — audit-milestone audits cross-phase milestone intent; audit-uat scans all phases for pending / skipped / blocked / `human_needed` UAT, cross-references the codebase, and emits a prioritized human test plan; blast-radius proves what a change could break beyond the diff by running real code; show-me-your-work keeps one TSV decision log (ts, phase, decision, why, evidence, result — one row per decision). |
| secure-gate | `gsd-core/commands/gsd/secure-phase.md` | `plugins/thermos/skills/thermo-nuclear-review/SKILL.md` | KEEP-ADAPTED — secure-phase retroactively verifies threat mitigations; thermo-nuclear-review adds security/correctness audit depth. |
| docs-verify | `gsd-core/commands/gsd/docs-update.md` | `plugins/pstack/skills/technical-writing/SKILL.md` | KEEP-ADAPTED — docs-update regenerates docs verified against the codebase; technical-writing sets the prose standard. |
| ui-contract | `gsd-core/commands/gsd/ui-phase.md` | `plugins/cursor-team-kit/skills/control-ui/SKILL.md` | KEEP-ADAPTED — ui-phase generates the UI design contract; control-ui verifies it in a real browser harness. |
| spike-prototype | `gsd-core/commands/gsd/spike.md` | `plugins/pstack/skills/poteto-mode/playbooks/prototype.md` | KEEP-ADAPTED — spike runs a throwaway spike to settle one design decision cheaply; the poteto-mode prototype playbook requires a decision (no decision means no prototype), a throwaway scratch build with variants behind one switcher, observation as the test, and the decision as output. |
| quick-fanout | `gsd-core/commands/gsd/quick-batch.md` | `plugins/pstack/skills/swarm/SKILL.md` | KEEP-ADAPTED — quick-batch batches quick tasks under GSD guarantees; swarm supplies the fan-out discipline. |
| learn-close | `gsd-core/commands/gsd/extract-learnings.md` | `plugins/pstack/skills/reflect/SKILL.md` | KEEP-ADAPTED — extract-learnings closes a phase with decisions and surprises; reflect routes durable learnings into skill edits. |
| resume-pickup | `gsd-core/commands/gsd/resume-work.md` | `plugins/pstack/skills/recall/SKILL.md` | KEEP-ADAPTED — resume-work restores full context; recall rebuilds a tight current-state brief before resuming. |

**Counts:** 17 coupled entries (16 prior — 4 existing + 12 expansion — plus `ralph-milestone`, added by Core expansion) + 5 lifecycle = 22 routable ops; agent-autonomous selection, zero new user syntax.

## Core tools (2026-12-10)

Stdlib-only Python helpers backing the suite; upstream files stay
read-only and nothing is copied.

| Script | Disposition | Rationale |
|---|---|---|
| `omp-plugin/scripts/suite_route.py` | KEEP-ADAPTED | Confirms agent-autonomous suite selection for a task shape; stdlib-only, no new user syntax. |
| `omp-plugin/scripts/memory_bridge.py` | KEEP-ADAPTED | Bridges run memory (capsules / recall) into worker context across entries; stdlib-only. |
| `omp-plugin/scripts/ralph_milestone.py` | KEEP-ADAPTED | Backing state machine for ralph-milestone (frozen plan hash, caps, stall -> HITL, resume key); stdlib-only. |

## Wave-3 entries (2026-12-10)

Wave-3 entries couple an existing GSD command to an existing plugin
skill; upstream files stay read-only and every path below was verified
on disk before recording.

| Entry name | GSD command path | Plugin skill path | Disposition |
|---|---|---|---|
| ui-review-loop | `gsd-core/commands/gsd/ui-review.md` | `plugins/cursor-team-kit/skills/control-ui/SKILL.md` | KEEP-ADAPTED — ui-review is the retroactive 6-pillar visual audit of implemented frontend code; control-ui drives a real browser/CDP harness to reproduce UI bugs and capture evidence (screenshots, accessibility snapshots, visual diffs). |
| code-review-deep | `gsd-core/commands/gsd/code-review.md` | `plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md` | KEEP-ADAPTED — code-review reviews phase-changed files for bugs, security issues, and code quality problems (with `--depth=deep`); thermo-nuclear-code-quality-review adds an extremely strict maintainability review (abstraction quality, giant files, spaghetti-condition growth). |
| phase-undo | `gsd-core/commands/gsd/undo.md` | `plugins/pstack/skills/poteto-mode/playbooks/pause-safely.md` | KEEP-ADAPTED — undo is a safe git revert of phase or plan commits via the phase manifest with dependency checks; pause-safely leaves a clean checkpoint a cold-start agent can resume from (safe boundary, durable commit, off-context resume note, no irreversible action to pause). |
| eval-audit | `gsd-core/commands/gsd/eval-review.md` | `plugins/pstack/skills/create-verification-skill/SKILL.md` | KEEP-ADAPTED — eval-review audits an executed AI phase's evaluation coverage and produces an `EVAL-REVIEW.md` remediation plan; create-verification-skill generates a project-local verification skill that drives the app the way a user does, to capture real evidence. |

### Wave-3 core tool

| Script | Disposition | Rationale |
|---|---|---|
| `omp-plugin/scripts/catalog_lint.py` | KEEP-ADAPTED | Drift guard keeping the command-suite trio in sync (`omp-plugin/docs/command-suite.md` coupled-entry headings, the `omp-plugin/skills/gsd-poteto/SKILL.md` suite-selection table, and the `omp-plugin/scripts/suite_route.py` `_ENTRIES` keys must agree; stdlib-only). |

**Counts:** 21 coupled entries (17 prior plus the 4 Wave-3 entries above: ui-review-loop, code-review-deep, phase-undo, eval-audit) + 5 lifecycle = 26 routable ops; agent-autonomous selection, zero new user syntax.
