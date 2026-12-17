# Phase 34 — Dispatch chain (canary) — CONTEXT

Commissioning for milestone v8 "Dispatch chain" (phases 34–37).
Phase 34 is the canary slice: spec + planning records + tracker
setup, no code changes. Ground truth below was measured at
commissioning time on this host; nothing is re-derived or invented.

## 1. Commissioning

- Repo `/root/src/repos/gsd-pstack`, branch `feat/dispatch-v8-p34`
  off `main` @ `b0a760d3d5e89301bcc6fcf2e5660ae3031f92a7` (PR #69).
- Owner brief (2026-12-15, `/gsd-poteto` invocation): solidify the
  subcommand logic so subcommands are called properly when commands
  run, and workflows call the pstack workbooks for Swarm subagents —
  "if we spawned 5 subagents we'd use 5 different subcommands and
  potentially each of them would run 5 different workbooks". Plus the
  standing directives: production-grade quality bar, Linear Issues +
  Sub Issues through Notion for the phases, HITL for blocking
  questions, PRs to main at 5/5 confidence with all-green CI.
- v1–v7 are COMPLETE (PRs #1–#69 merged; STATE decisions 25–28).
  The Muse provider programme (phases 25–28) is PARKED by owner
  decision 29 (2026-12-15) and is out of scope for this run.

## 2. Ground truth at `b0a760d`

| Fact | Value | Evidence |
|---|---|---|
| HEAD | `b0a760d3d5e89301bcc6fcf2e5660ae3031f92a7` on `main` | `git rev-parse HEAD` |
| Registry size | 71 tools (33 suite-linked, 38 null-suite) | `tools.json` count at commissioning |
| Suite trio | 31 coupled entries; TS twin 33 rows (incl. lifecycle/fallback) | `catalog_lint.py --repo .` exit 0 |
| `tools.json` sha256 | `ba077bd03ae59687…` | `sha256sum` at commissioning |
| `runner.py` sha256 | `00b8d1f52adb45f0…` | `sha256sum` at commissioning |
| `suite_route.py` sha256 | `dd4ad1f57552b457…` | `sha256sum` at commissioning |
| Full unittest suite | 1579 tests OK (8 skipped, 1 expected failure) with pinned tornado 6.4.1 installed | `python3 -m unittest discover -s tests` in venv at commissioning |
| Untracked prior-session tools | 6 scripts + 5 test suites, built 2026-12-15 10:39–10:40, tests pass in the baseline, NOT registered | `git status`; baseline run |

The six unregistered tools (the prior session's building blocks):

| Script | Role (from its docstring) |
|---|---|
| `workbook_sync.py` | Record the ONE workbook chosen for a phase in its CONTEXT.md (marked block, atomic, idempotent) |
| `cursor_brief.py` | Deterministic Cursor hand-off brief from one phase PLAN (injection-neutralised, secret-redacted) |
| `lifecycle_next.py` | Deterministic next lifecycle step from the `.planning/` tree (observe/select/apply split) |
| `poteto_explain.py` | Read-only "what would /gsd-poteto do with this prompt, and why" (selection + workbook + lifecycle, zero writes) |
| `review_gate.py` | Offline 5/5 review-evidence checklist verifier (ten items + single-head green checks) |
| `sync_ledger.py` | Idempotent tracker-sync ledger (projection-first, injected client, H-4 live gate) |

## 3. The gap this milestone closes

v7 solidified SELECTION: first-token explicit parser, single-+5
scoring, cue rebalance, canonical 15-key selection log, registry
workbook legs, dry-run. What remains prose-only is the EXECUTION
CHAIN from a resolved subcommand to the workers that run it:

1. `runner.py dispatch` returns a work order (tool, workbook, kind,
   subagent, skills, entry point, verification leg) but nothing
   mechanically turns a fan-out of N work units into N recorded
   subcommand runs with N workbook-bound worker briefs.
2. SKILL.md's "Swarm workpool fan-out" and "Workbook selection"
   sections instruct the orchestrator in prose ("copy its steps into
   the worker brief first"); no tool enforces one workbook per
   worker, distinct run per worker, or the kickoff line-1 contract.
3. The six building-block tools above exist and pass their tests but
   are unregistered drift: no registry entries, no Core-tools doc
   rows, no CI guards, no corpus positives.

## 4. Locked decisions (commissioning; precedent-cited)

Grey areas resolved by precedent or by the owner's explicit
instruction this run — no HITL pause was owed at commissioning
(Poteto HITL-only pauses: none of the pause conditions applied).
Blocking questions that arise mid-run go through HITL (owner
standing directive; memory `ask-blocking-questions-through-hitl`).

- **D1 — new milestone v8, phases 34–37.** The work does not fit
  v7's closed scope (decision 23c: a fresh milestone only for what
  does not fit). Muse stays parked (decision 29).
- **D2 — land the six orphaned tools as-is after verification.**
  They pass their own tests in the baseline (1579 OK). Smallest
  change that meets the goal; no rewrite (Poteto: deletion before
  addition — nothing is deleted here because nothing is redundant;
  the tools are distinct legs).
- **D3 — one new swarm-kind tool `fanout-dispatch`** binds the
  chain: an N-unit assignment dispatches each unit through
  `runner.py` (record-before-work), resolves exactly ONE workbook
  per unit from the tool's registry leg, writes per-unit assignment
  briefs carrying the workbook steps verbatim + source attribution,
  and emits kickoffs whose line 1 is the exact SKILL.md contract
  line. Join verifies per-unit evidence through the declared leg
  before any run reaches `done`. Refusals park for HITL, never
  guess: ambiguous selection, same-tool collision (the runner's
  single-active-slot contract stands), missing playbook leg.
  Data shape named first (Poteto): assignment JSON in, binding
  manifest out (see REQUIREMENTS AC-FANOUT).
- **D4 — live tracker writes are authorized this run.** The owner
  explicitly re-instructed "program our Linear Issues and Sub Issues
  through Notion for GSD-Cores Phases on outstanding Milestones".
  Linear: one v8 parent + 4 sub-issues (stable keys `[v8-p34]`…
  `[v8-p37]`), team SPE, dedupe on rerun (decision 8 Linear-wins,
  idempotency via stable keys). Notion: v8 section on the existing
  milestone page mirrors phase status + Linear links. The v7
  projection-only posture (sync-map null-live) is superseded FOR
  THIS RUN by the explicit instruction; the H-4 confirmation is
  recorded in the sync-map at phase 37.
- **D5 — merge gate unchanged:** Muse 5/5 (incumbent reviewer,
  pin `1f7eafd4` per decision 24) + green `foundation`; one PR per
  phase, ready for review (never draft); driver arms auto-merge on
  green+5/5; HITL only on red/at cap (decisions 7, 21, 23a).
- **D6 — ROADMAP/STATE hand-edited hybrid** (v7 H-1 precedent):
  `roadmap_crud` refuses writes when the Progress phases exceed its
  heading model; the multi-milestone ROADMAP is hand-edited and the
  deviation recorded, never tool-written around the guard.
- **D7 — rollout order:** canary (this phase) → wiring → fan-out
  tool → closeout (v7 canary-then-remaining precedent).

## 5. Constraints (all v8 phases)

This repo only; `gsd-core/` and `plugins/` are read-only submodules
(pins unchanged since `ad143d7`). Python stdlib-only canonical,
deterministic, no network installs. No new user syntax — the
fan-out tool is agent-autonomous inside the run (decision 6 still
governs free-text use; decision 18 governs named subcommands).
New tests only for consumer-visible behavior: deterministic,
isolated, full-suite-safe. Prove against the real artifact, not a
proxy (Poteto prove-it-works).
