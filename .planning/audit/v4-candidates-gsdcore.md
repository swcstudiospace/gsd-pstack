# v4 candidates — GSD-Core-side skills audit (gsd-pstack)

Milestone v4 ranking lane: GSD-Core-side candidates only. This file ranks
existing `gsd-core/` skills against the pstack Omp surface; it proposes no
Cursor-plugin work and edits nothing upstream.

## Sources (exact paths read)

- `gsd-core/skills/*/SKILL.md` — skill inventory and descriptions.
- `omp-plugin/registry/tools.json` — 28 tools (`ralph-milestone`,
  `ralph-exec`, `verify-uat`, `execute-wave`, `ci-ship`, `quick-fanout`,
  `review-fix`, `ralph-debug`, `lifecycle`, `plan-forge`, `workbook-select`,
  `audit-sweep`, `secure-gate`, `docs-verify`, `resume-pickup`,
  `spec-sharpen`, `learn-close`, `code-review-deep`, `eval-audit`,
  `phase-undo`, `compat-pass`, `spike-prototype`, `ui-contract`,
  `ui-review-loop`, `statechart-verify`, `verify-forge`, `plugin-forge`,
  `plugin-review`), each with `coverage`
  (`covered|ww-task|host-conditional|refuse-when-absent`), `entry_point`,
  `verification` (done_check + artefacts), and `skills[]`.
- `omp-plugin/docs/command-suite.md` — workbook sections, adapted-coupling
  lists (`gsd-core/commands/gsd/*.md` + `requires:` tokens), the
  "Root lifecycle mapping" table, and the "Core tools" script table.
- `omp-plugin/scripts/suite_route.py` — `_ENTRIES` router table
  (`entry` / `workbook` / `done_check` / `patterns`); the deterministic
  routing leg. `omp-plugin/scripts/memory_bridge.py` docstring for the
  MemPalace pointer coupling. `omp-plugin/scripts/runner.py` dispatches
  registry subcommands but does not add skill-level routes beyond
  `suite_route.py`.

## Count discrepancy (brief vs disk)

The brief says 68 skills; disk has **73** `gsd-core/skills/*/SKILL.md`
files (including the six `gsd-ns-*` namespace routers). All 73 on-disk
skills get exactly one verdict below, so every brief-counted skill is
covered exactly once and nothing present is silently dropped.

## Verdict rules (applied uniformly)

- **COVERED** — `suite_route.py` `_ENTRIES` names the skill in its
  `workbook` string (including the `lifecycle` entry), or registry
  `skills[]` names it. Duplicates are called out, never re-proposed:
  skills already routed by `suite_route.py` are COVERED by construction.
- **PARTIAL** — coupled in docs or registry prose only, with no
  `suite_route.py` entry naming the skill: a `command-suite.md`
  adapted-coupling list or `requires:` token, a registry `workflow`
  string, or a script docstring pointer. The missing executable leg is
  named per row.
- **ABSENT** — no registry entry, no `suite_route.py` route, and no
  `command-suite.md` coupling names the skill.

Counts: **COVERED 22 · PARTIAL 11 · ABSENT 40 · total 73.**

Non-obvious registry facts this audit relies on: most registry entries
have empty `skills[]` (only `ci-ship`→`fix-ci`, `review-fix`→
`get-pr-comments`, `spec-sharpen`→`interrogate`, `code-review-deep`→
`gsd-code-review`, `eval-audit`→`gsd-eval-review`, `compat-pass`→
`check-agent-compatibility`, `spike-prototype`→`gsd-spike`,
`ui-review-loop`→`gsd-ui-review`, `statechart-verify`→`statechart`,
`verify-forge`→`create-verification-skill`/`create-formal-verification-skill`,
`plugin-forge`→`create-plugin-scaffold`, `plugin-review`→
`review-plugin-submission` are non-empty), so skill coupling lives
primarily in `suite_route.py` workbook strings and `command-suite.md`
sections, not in `skills[]`. Only `ralph-milestone`
(`omp-plugin/scripts/ralph_milestone.py`) and `workbook-select`
(`omp-plugin/scripts/suite_route.py`) have `entry_point.type == "code"`;
the other 26 entries point at `command-suite.md` contract sections or
upstream `plugins/` skills.

## Verdict table (all 73 skills, exactly once each)

| Skill | Verdict | Coupling evidence (exact path) | Missing leg, if PARTIAL |
|---|---|---|---|
| gsd-add-tests | ABSENT | — | — |
| gsd-ai-integration-phase | ABSENT | — | — |
| gsd-audit-fix | ABSENT | — | — |
| gsd-audit-milestone | COVERED | `suite_route.py` `audit-sweep` workbook "`gsd-audit-milestone / gsd-audit-uat`"; also `lifecycle` entry; registry `audit-sweep` + `lifecycle` (entry_point `command-suite.md#audit-sweep`, `#root-lifecycle-mapping`) | — |
| gsd-audit-uat | COVERED | `suite_route.py` `audit-sweep` workbook (same string as above); registry `audit-sweep` | — |
| gsd-autonomous | COVERED | `suite_route.py` `lifecycle` workbook "`gsd-autonomous`"; `command-suite.md` "Root lifecycle mapping" (`run → gsd-autonomous`) + `ralph-milestone` section (`gsd-autonomous`: discuss → plan → execute → verify) | — |
| gsd-autopause | ABSENT | — | — |
| gsd-capture | ABSENT | — | — |
| gsd-cleanup | ABSENT | — | — |
| gsd-code-review | COVERED | `suite_route.py` `review-fix` workbook "`gsd-code-review`"; `code-review-deep` workbook "`gsd-code-review --depth=deep`"; registry `code-review-deep` `skills: ["gsd-code-review"]` — **duplicate: two routes, one skill, not re-proposed** | — |
| gsd-complete-milestone | ABSENT | — | — |
| gsd-config | PARTIAL | `command-suite.md` `requires: [config, import, phase, quick, review]` tokens in `review-fix`/`code-review-deep` coupling quotes | No `suite_route.py` entry and no registry `skills[]` coupling; config surfaces reach Omp only as an upstream `requires` token |
| gsd-debug | COVERED | `suite_route.py` `ralph-debug` workbook "`gsd-debug` bounded loop"; registry `ralph-debug` (entry_point `command-suite.md#ralph-debug`) | — |
| gsd-discuss-phase | PARTIAL | `command-suite.md` `requires: [discuss-phase, …]` tokens under `plan-forge` and `spec-sharpen` | No router entry routes a discuss shape; planning assumes discussed context exists (E-G3) |
| gsd-docs-update | COVERED | `suite_route.py` `docs-verify` workbook "`gsd-docs-update`"; registry `docs-verify` | — |
| gsd-eval-review | COVERED | `suite_route.py` `eval-audit` workbook "`gsd-eval-review`"; registry `eval-audit` `skills: ["gsd-eval-review"]` | — |
| gsd-execute-phase | COVERED | `suite_route.py` `ralph-exec` workbook "`gsd-execute-phase` unattended loop" **and** `execute-wave` workbook "`gsd-execute-phase` wave"; registry `ralph-exec` + `execute-wave` — **duplicate: two routes, one skill, not re-proposed** | — |
| gsd-explore | ABSENT | — | — |
| gsd-extract-learnings | COVERED | `suite_route.py` `learn-close` workbook "`gsd-extract-learnings`"; registry `learn-close` | — |
| gsd-fast | ABSENT | — | — |
| gsd-forensics | ABSENT | — | — |
| gsd-graphify | ABSENT | — | — |
| gsd-health | ABSENT | — | — |
| gsd-help | COVERED | `suite_route.py` `lifecycle` workbook "`gsd-help`"; `command-suite.md` "Root lifecycle mapping" (`help → gsd-help`) | — |
| gsd-import | PARTIAL | `command-suite.md` `requires: [config, import, phase, quick, review]` tokens (same quotes as gsd-config) | No router entry and no registry coupling for plan import/conflict detection |
| gsd-inbox | ABSENT | — | — |
| gsd-ingest-docs | ABSENT | — | — |
| gsd-manager | ABSENT | — | — |
| gsd-map-codebase | ABSENT | — | — |
| gsd-mempalace-capture | PARTIAL | `omp-plugin/scripts/memory_bridge.py` docstring: local `.planning/mempalace*` pointers are read/merged; `command-suite.md` "Core tools" lists `memory_bridge.py` | Script reads local pointers only and "does not contact a MemPalace service"; no capture leg, no router entry (E-G9) |
| gsd-mempalace-recall | PARTIAL | Same `memory_bridge.py` docstring + "Core tools" row as gsd-mempalace-capture | Recall is pointer-merging only; no router entry, no service leg (E-G9) |
| gsd-milestone-summary | ABSENT | — | — |
| gsd-mvp-phase | ABSENT | — | — |
| gsd-new-milestone | ABSENT | — | — |
| gsd-new-project | ABSENT | — | — |
| gsd-next | PARTIAL | `tools.json` registry `resume-pickup` `workflow: "gsd-resume-work / gsd-next"` | Registry prose only: no `suite_route.py` patterns route a "what next" shape, no done_check leg (E-G8) |
| gsd-ns-context | ABSENT | — (namespace router: "map graphify docs learnings mempalace") | — |
| gsd-ns-ideate | ABSENT | — (namespace router: "explore sketch spike spec capture") | — |
| gsd-ns-manage | ABSENT | — (namespace router: "config workspace workstreams thread update ship inbox") | — |
| gsd-ns-project | ABSENT | — (namespace router: "milestones audits summary") | — |
| gsd-ns-review | ABSENT | — (namespace router: "code review debug audit security eval ui") | — |
| gsd-ns-workflow | ABSENT | — (namespace router: "discuss plan execute verify phase progress") | — |
| gsd-onboard | ABSENT | — | — |
| gsd-pause-work | ABSENT | — | — |
| gsd-phase | PARTIAL | `command-suite.md` `requires: [phase, …]` tokens in nearly every coupling list; discussed phase artifacts are assumed by `plan-forge`/`execute-wave` | Token-only: no router entry performs ROADMAP phase CRUD (add/insert/remove/edit) (E-G2) |
| gsd-plan-phase | COVERED | `suite_route.py` `plan-forge` workbook "`gsd-plan-phase`"; registry `plan-forge` | — |
| gsd-plan-review-convergence | ABSENT | — | — |
| gsd-pr-branch | ABSENT | — | — |
| gsd-profile-user | ABSENT | — | — |
| gsd-progress | COVERED | `suite_route.py` `lifecycle` workbook "`gsd-progress`"; `command-suite.md` "Root lifecycle mapping" (`status → gsd-progress / gsd-stats`) | — |
| gsd-quick | PARTIAL | `tools.json` registry `quick-fanout` `workflow: "gsd-quick with parallel scouts"`; `command-suite.md` `requires: [quick]` tokens | Router routes `gsd-quick-batch` (`quick-fanout` entry), not single-task `gsd-quick` with atomic-commit guarantees (E-G8) |
| gsd-quick-batch | COVERED | `suite_route.py` `quick-fanout` workbook "`gsd-quick-batch`"; registry `quick-fanout` | — |
| gsd-resume-work | COVERED | `suite_route.py` `resume-pickup` workbook "`gsd-resume-work`" **and** `lifecycle` entry — **duplicate: two routes, one skill, not re-proposed**; registry `resume-pickup` + `lifecycle` | — |
| gsd-review | PARTIAL | `command-suite.md` `requires: [review …]` / `[…, review, verify-work]` tokens (`ci-ship`, `review-fix`, `plan-forge` quotes) | Token-only cross-AI plan review: no router entry, no registry coupling |
| gsd-review-backlog | ABSENT | — | — |
| gsd-secure-phase | COVERED | `suite_route.py` `secure-gate` workbook "`gsd-secure-phase`"; registry `secure-gate` | — |
| gsd-settings | ABSENT | — | — |
| gsd-ship | PARTIAL | `command-suite.md` `ci-ship` coupling: "`gsd-core/commands/gsd/ship.md`, `requires: [review, verify-work]`"; registry `ci-ship` entry_point `command-suite.md#ci-ship` | Router `ci-ship` workbook says "shipping playbook" and registry `skills[]` is `["fix-ci"]`: the `gsd-ship` skill itself (create PR → review → prepare merge) is never named/routed (E-G8) |
| gsd-sketch | ABSENT | — | — |
| gsd-spec-phase | COVERED | `suite_route.py` `spec-sharpen` workbook "`gsd-spec-phase`"; registry `spec-sharpen` | — |
| gsd-spike | COVERED | `suite_route.py` `spike-prototype` workbook "`gsd-spike`"; registry `spike-prototype` `skills: ["gsd-spike"]` | — |
| gsd-stats | COVERED | `suite_route.py` `lifecycle` workbook "`gsd-stats`"; "Root lifecycle mapping" (`status → gsd-progress / gsd-stats`) | — |
| gsd-surface | ABSENT | — | — |
| gsd-thread | ABSENT | — | — |
| gsd-ui-phase | COVERED | `suite_route.py` `ui-contract` workbook "`gsd-ui-phase`"; registry `ui-contract` | — |
| gsd-ui-review | COVERED | `suite_route.py` `ui-review-loop` workbook "`gsd-ui-review`"; registry `ui-review-loop` `skills: ["gsd-ui-review"]` | — |
| gsd-ultraplan-phase | ABSENT | — | — |
| gsd-undo | COVERED | `suite_route.py` `phase-undo` workbook "`gsd-undo`"; registry `phase-undo` | — |
| gsd-update | PARTIAL | `command-suite.md` `requires: [update]` tokens (`docs-verify`, `plan-forge` quotes) | Token-only: no router entry, no registry coupling, no Omp-side updater |
| gsd-validate-phase | ABSENT | — | — |
| gsd-verify-work | COVERED | `suite_route.py` `verify-uat` workbook "`gsd-verify-work`"; registry `verify-uat` | — |
| gsd-workspace | ABSENT | — | — |
| gsd-workstreams | ABSENT | — | — |

Duplicate-route summary (COVERED, explicitly not re-proposed below):
`gsd-execute-phase` ×2 (`ralph-exec`, `execute-wave`),
`gsd-code-review` ×2 (`review-fix`, `code-review-deep`),
`gsd-resume-work` ×2 (`resume-pickup`, `lifecycle`),
`gsd-audit-milestone` ×2 (`audit-sweep`, `lifecycle`).

## Ranked candidates (PARTIAL + ABSENT only)

Ranking principles: deterministic stdlib-Python first (the repo's 14
`omp-plugin/scripts/*.py` are stdlib-only, per `command-suite.md`
"Core tools"); read-only/dry-run before mutating; workbook/router legs
(patterns + done_check, mirroring existing `_ENTRIES`) before new
scripts; no new user syntax — every candidate is reached only through
the existing `/gsd-poteto` routing or an existing suite entry; smallest
change that deletes the gap. Each candidate names its data shape first,
then the artifact that reads/writes it.

### E-G1 — planning-health (gsd-health ABSENT, gsd-phase PARTIAL)

- Upstream: `gsd-core/skills/gsd-health/SKILL.md` ("Diagnose planning
  directory health and optionally repair issues", `--repair`/`--context`);
  `gsd-core/skills/gsd-phase/SKILL.md` (ROADMAP/directory invariants).
- Registry: new tool `planning-health`, coverage `covered`.
- Artifact: **new script** `omp-plugin/scripts/planning_health.py`.
  Data shape first: input is a `.planning/` tree; output JSON
  `{root, issues: [{code, path, detail}], summary: {phase_dirs,
  roadmap_phases, dangling_refs}}` where `code ∈ {roadmap_phase_without_dir,
  phase_dir_without_roadmap_entry, missing_state_ref, orphan_artifact,
  unparseable_roadmap}`. Read-only by default; `--repair` is out of
  scope for v4 (report only).
- Verification leg: `tests/test_planning_health.py` unittest over temp
  `.planning/` fixtures (one per issue code) + script `--self-test`,
  mirroring `memory_bridge.py` self-test pattern; path-resolves check
  that every reported `path` exists.
- Effort/risk: S · low — pure file-tree parsing, stdlib only, no writes.

### E-G2 — roadmap-crud (gsd-phase PARTIAL)

- Upstream: `gsd-core/skills/gsd-phase/SKILL.md` ("add, insert, remove,
  or edit phases in ROADMAP.md"); token coupling in `command-suite.md`
  `requires: [phase, …]` lists.
- Registry: new tool `roadmap-crud`, coverage `ww-task`.
- Artifact: **new script** `omp-plugin/scripts/roadmap_crud.py`.
  Data shape first: parsed model
  `{phases: [{num, name, slug, status, milestone_ref}], milestones: [...]}`;
  commands `list|add|insert|remove|rename` operate on that model and
  re-render `ROADMAP.md` in its existing format. Default `--dry-run`
  prints the diff; write requires explicit flag.
- Verification leg: `tests/test_roadmap_crud.py` with fixture ROADMAP.md
  (round-trip parse→render identity, insert renumbers, remove refuses
  when phase dir/PLANs exist); dry-run diff asserted in unittest.
- Effort/risk: M · medium — the only mutating candidate in the top tier;
  mitigated by dry-run default + refusal guards, never renumber silently.

### E-G3 — discuss-forge (gsd-discuss-phase PARTIAL)

- Upstream: `gsd-core/skills/gsd-discuss-phase/SKILL.md` ("Gather phase
  context through adaptive questioning before planning", flags incl.
  `--auto/--chain/--batch/--analyze/--text/--assumptions`).
- Registry: new tool `discuss-forge`, coverage `ww-task`.
- Artifact: **workbook/doc leg + router entry** (no new script).
  Data shape first: the discuss output contract is the existing
  upstream phase `CONTEXT.md`; the Omp leg adds one `_ENTRIES` row in
  `suite_route.py` (`entry: discuss-forge`, workbook ref
  `command-suite.md#discuss-forge`, done_check "CONTEXT.md exists for
  the named phase and names its decisions/open questions") plus one
  `command-suite.md` section adapting `AskUserQuestion` → HITL yield
  (the convention already stated at the top of `command-suite.md`).
  `AskUserQuestion`-free `--auto` mode maps to a stated-defaults yield.
- Verification leg: `tests/test_suite_route.py` gains a routing case
  (discuss-shaped task text → `discuss-forge`); `suite_route.py
  --self-test` green; path-resolves that the workbook anchor exists.
- Effort/risk: S · low — closes the `requires: [discuss-phase]` hole
  that `plan-forge`/`spec-sharpen` already presuppose.

### E-G4 — uat-test-plan (gsd-add-tests ABSENT, gsd-validate-phase ABSENT)

- Upstream: `gsd-core/skills/gsd-add-tests/SKILL.md` ("Generate tests
  for a completed phase based on UAT criteria and implementation");
  `gsd-core/skills/gsd-validate-phase/SKILL.md` ("Retroactively audit
  and fill Nyquist validation gaps for a completed phase").
- Registry: new tool `uat-test-plan`, coverage `ww-task`.
- Artifact: **new script** `omp-plugin/scripts/uat_test_plan.py`
  (read-only; it emits a plan, the worker writes the tests).
  Data shape first: input is a phase's UAT/`VERIFICATION.md`; output
  JSON `{phase, cases: [{id, criterion, source_line, kind,
  evidence_path}]}` with unmapped criteria reported as
  `{kind: "gap", detail}` instead of dropped. Kinds mirror upstream
  Nyquist audit language (implemented-and-evidenced /
  implemented-unproven / missing), reusing the `eval-audit` done_check
  vocabulary already in `suite_route.py`.
- Verification leg: `tests/test_uat_test_plan.py` over fixture
  VERIFICATION/UAT markdown (every criterion line lands in exactly one
  case or gap; line numbers asserted); `--self-test`.
- Effort/risk: M · low — read-only markdown parsing; no test execution,
  no code generation, so no false-green risk.

### E-G5 — ai-spec-check (gsd-ai-integration-phase ABSENT)

- Upstream: `gsd-core/skills/gsd-ai-integration-phase/SKILL.md`
  ("Generate an AI-SPEC.md design contract for phases that involve
  building AI systems"). Pairs with COVERED `gsd-eval-review`.
- Registry: new tool `ai-spec-check`, coverage `covered`.
- Artifact: **new script** `omp-plugin/scripts/ai_spec_check.py`.
  Data shape first: input `AI-SPEC.md` (+ optional `EVAL-REVIEW.md`);
  output JSON `{spec_present, sections: [{name, present}],
  claims: [{id, text, status}]}` with
  `status ∈ {implemented-and-evidenced, implemented-unproven, missing}`
  when an eval review is supplied, else `unchecked`.
- Verification leg: `tests/test_ai_spec_check.py` fixtures (spec
  missing / sections missing / claim statuses); path-resolves for the
  spec path; `--self-test`. Complementary unittest asserts no status
  is ever reported without an evidence path.
- Effort/risk: M · low — read-only; strengthens the existing
  `eval-audit` route instead of duplicating it.

### E-G6 — capture-queue (gsd-capture ABSENT, gsd-review-backlog ABSENT, gsd-inbox ABSENT-doc-only)

- Upstream: `gsd-core/skills/gsd-capture/SKILL.md` ("Capture ideas,
  tasks, notes, and seeds to their destination", `--note/--backlog/
  --seed/--list`); `gsd-core/skills/gsd-review-backlog/SKILL.md`
  ("Review and promote backlog items to active milestone");
  `gsd-core/skills/gsd-inbox/SKILL.md` (GitHub issue/PR triage — doc
  leg only, see below).
- Registry: new tool `capture-queue`, coverage `covered`.
- Artifact: **new script** `omp-plugin/scripts/capture_queue.py` for
  capture/backlog; **workbook/doc leg only** for inbox (triage shape
  documented under `ci-ship`, executed with `gh` by the worker — no
  `gh` wrapper script in v4).
  Data shape first: append-only JSONL at `.gsd/capture/seeds.jsonl`,
  one object per line
  `{id, text, kind: note|backlog|seed, created_phase, dest, status:
  open|promoted|built|dropped, promoted_ref?}`; promotion writes
  `status` + `promoted_ref` (the seed lifecycle `gsd-capture` already
  specifies: `--close SEED-ID --promoted REQ-ID | --built PHASE |
  --dropped "why"`), never deletes lines.
- Verification leg: `tests/test_capture_queue.py` (append/list/promote/
  close round-trip on a temp JSONL; unknown-id close refused);
  `--self-test`; path-resolves `.gsd/capture/` state dir convention
  matches `command-suite.md` (state under `.gsd/
entry>/` convention.
- Effort/risk: S · low — append-only JSONL, no promotion side effects beyond status flips.

### E-G7 — graphify-lite (gsd-graphify ABSENT, gsd-map-codebase ABSENT, gsd-ns-context ABSENT)

- Upstream: `gsd-core/skills/gsd-graphify/SKILL.md` ("Build, query, and
  inspect the project knowledge graph in .planning/graphs/");
  `gsd-core/skills/gsd-map-codebase/SKILL.md` ("produce
  .planning/codebase/ documents").
- Registry: new tool `graphify-lite`, coverage `covered`.
- Artifact: **new script** `omp-plugin/scripts/graphify_lite.py`
  (stdlib `ast` for Python imports; regex import scan for other
  suffixes is explicitly out of v4 scope — Python trees only).
  Data shape first: output JSON written to `.planning/graphs/graph.json`:
  `{nodes: [{id, kind: module|symbol, path}], edges: [{from, to,
  kind: imports|calls}], generated_from: {root, file_count}}`.
  `status`/`query 
subcommands read that JSON; `diff` compares two graph files by
  node/edge id sets. Deterministic: nodes/edges sorted, no timestamps.
- Verification leg: `tests/test_graphify_lite.py` builds a tiny temp
  Python tree (a imports b, b imports stdlib only), asserts exact
  node/edge sets and that stdlib imports are marked external, not
  resolved to paths; `--self-test`.
- Effort/risk: M · medium — bounded to import edges from Python trees;
  call-edge extraction is the stretch goal, dropped first if scope grows.

### E-G8 — next-ship-pick (gsd-next PARTIAL, gsd-ship PARTIAL, gsd-quick PARTIAL)

- Upstream: `gsd-core/skills/gsd-next/SKILL.md` ("detect project state
  and route to the right next GSD action"); `gsd-core/skills/gsd-ship/
  SKILL.md` ("Create PR, run review, and prepare for merge after
  verification passes"); `gsd-core/skills/gsd-quick/SKILL.md` ("Execute
  a quick task with GSD guarantees (atomic commits, state tracking)
  but skip optional agents").
- Registry: extend existing entries (`resume-pickup`, `ci-ship`,
  `quick-fanout`) — no new tool name; coverage class unchanged
  (`ww-task` for resume-pickup, `covered` for ci-ship/quick-fanout).
- Artifact: **workbook/doc leg + router patterns only** (no new script).
  Data shape first: none new — each candidate adds `patterns` regexes
  and a done_check clause to the existing `_ENTRIES` row so the named
  skill appears in its `workbook` string: `resume-pickup` done_check
  gains "next action named is the one `gsd-next` state detection would
  pick"; `ci-ship` workbook string gains "`gsd-ship` create-PR →
  review → prepare-merge" and its done_check gains the PR-URL clause
  already in the router text; `quick-fanout` gains a single-task
  sub-shape naming `gsd-quick` (atomic commit + SUMMARY) distinct from
  `gsd-quick-batch`. This deletes three PARTIALs by naming, not by
  new machinery, honouring "deletion before addition".
- Verification leg: `tests/test_suite_route.py` cases for each new
  shape ("what next", "ship it / create PR", "quick single task");
  `suite_route.py --self-test`; TS twin parity check already in
  `tests/test_suite_route.py` scope covers `suite_route.ts`.
- Effort/risk: S · low — patterns + done_check prose only, no new code paths.

### E-G9 — mempalace-bridge (gsd-mempalace-capture PARTIAL, gsd-mempalace-recall PARTIAL)

- Upstream: `gsd-core/skills/gsd-mempalace-capture/SKILL.md` ("File a
  phase artifact into MemPalace; mirror decision facts into its
  temporal KG"); `gsd-core/skills/gsd-mempalace-recall/SKILL.md`
  ("Recall decisions, patterns, and surprises from MemPalace before
  planning").
- Registry: extend `learn-close`/`resume-pickup` adjacency — new tool
  `mempalace-bridge`, coverage `host-conditional` (a MemPalace service
  is not part of this repo; absent host = refuse, never fake).
- Artifact: **extend existing script** `memory_bridge.py` (no new
  script) + workbook/doc leg in `command-suite.md` "Core tools".
  Data shape first: capture writes the local pointer file the bridge
  already reads — `.planning/mempalace/&lt;phase&gt;.md` pointer files
  (one fact per section: decision / pattern / surprise, with source
  path + sha256 prefix, exactly the merge shape `memory_bridge.py`
  already emits). A capture is a local pointer write; contacting a
  MemPalace service happens only when the host provides one, and the
  bridge reports `host: absent` instead of inventing recall results.
- Verification leg: `tests/test_memory_bridge.py` gains pointer-file
  fixtures (capture-formatted pointer round-trips through the merge;
  absent host yields an explicit absent marker, never empty success);
  script `--self-test`.
- Effort/risk: S · medium — tiny local change, but host-conditional by
  nature; ranked last among script legs because the service half
  cannot be verified inside this repo.

### E-G10 — milestone-close (gsd-complete-milestone ABSENT, gsd-cleanup ABSENT, gsd-milestone-summary ABSENT, gsd-new-milestone ABSENT)

- Upstream: `gsd-core/skills/gsd-complete-milestone/SKILL.md` ("Archive
  completed milestone and prepare for next version");
  `gsd-core/skills/gsd-cleanup/SKILL.md` ("Archive accumulated phase
  directories from completed milestones");
  `gsd-core/skills/gsd-milestone-summary/SKILL.md` ("Generate a
  comprehensive project summary from milestone artifacts").
- Registry: new tool `milestone-close`, coverage `ww-task`.
- Artifact: **new script** `omp-plugin/scripts/milestone_close.py`,
  read-only preflight only (archiving moves stay worker steps, never
  script writes in v4). Data shape first: output JSON
  `{version, checks: [{name, ok, path}], ready}` where checks are
  per-phase PLAN/SUMMARY/VERIFICATION presence (the same artefact
  names as the `lifecycle` done_check in `tools.json`), milestone
  audit artefact presence, and unarchived-phase-dir list for
  `gsd-cleanup`. `ready` is true only when every check is ok.
- Verification leg: `tests/test_milestone_close.py` over a temp
  `.planning/` fixture tree (complete milestone → ready true; one
  missing SUMMARY → ready false naming that path); `--self-test`;
  path-resolves asserts every `ok` path exists.
- Effort/risk: M · low — read-only checks over existing artefact
  names; no archiving, no PROJECT.md rewrite in this leg.

## Explicitly not proposed (ABSENT/PARTIAL, with reason)

- `gsd-ultraplan-phase` — offloads planning to a hosted cloud service;
  not executable/verifiable in this repo (host-conditional at best,
  and `plan-forge` already covers the local shape).
- `gsd-sketch`, `gsd-ui-*` sketching legs — host UI/browser dependent;
  `ui-contract`/`ui-review-loop` already COVERED for the contract side.
- `gsd-manager`, `gsd-thread`, `gsd-workspace`, `gsd-workstreams`,
  `gsd-autopause`, `gsd-pause-work` — interactive/session-state UIs
  duplicating `run_record.py`/`ralph_milestone.py` state machines;
  would add a second state owner, violating one-owner shaping.
- `gsd-config`, `gsd-settings`, `gsd-surface`, `gsd-update`,
  `gsd-profile-user` — host configuration/profile surfaces with no
  stdlib-executable leg here; `gsd-config`/`gsd-update` PARTIAL token
  coupling is accepted as-is.
- `gsd-pr-branch` — history-filtering branch surgery; `ci-ship`
  already lands PRs, and the risk/benefit does not clear the bar for v4.
- `gsd-ns-*` (all six) — namespace routers duplicating the `lifecycle`
  mapping; the one-command/no-new-syntax constraint makes them
  permanently ABSENT by design, not gaps.
- `gsd-audit-fix`, `gsd-forensics`, `gsd-explore`, `gsd-fast`,
  `gsd-map-codebase` (beyond E-G7's import graph), `gsd-onboard`,
  `gsd-ingest-docs`, `gsd-import`, `gsd-mvp-phase`, `gsd-new-project`,
  `gsd-new-milestone` (beyond E-G10 read-only leg),
  `gsd-plan-review-convergence`, `gsd-review` — worker-judgement
  skills already reachable inside existing workbook loops
  (`ralph-debug`, `plan-forge`, `ralph-milestone`); naming them in a
  done_check is E-G8-style prose work if ever needed, not new tools.

## Landing order if scheduled

E-G1 → E-G8 → E-G3 (cheap closures first: one script, router prose,
one router row), then E-G4/E-G5/E-G10 (read-only scripts),
E-G2/E-G6/E-G7 (bounded writes/parsing), E-G9 last (host-conditional).
Each lands as its own phase PR to main, per the v4 per-phase PR rule,
with its named unittest + `--self-test` leg; no candidate requires
edits under `gsd-core/` or `plugins/`.
