# Design n4 — Workbook selection freeze (22 playbooks)

Status: **FROZEN design** (wave 2, graph n4). Implementation is a later
coding wave; this file changes no product file. `plugins/` and `gsd-core/`
are READ-ONLY and untouched by every change in §8. No gates, formatters,
or test suites were run (assignment: skip gates); claims cite files read
in this pass or wave-1 discovery: `.planning/run-ledger/discovery-workbooks.md`
(DW), `.planning/run-ledger/discovery-skill.md` (DS).

Locked inputs (not re-decided): `canary_then_remaining`;
`planning_via_notion`; adopt-absolute 5/5 rubric (delivered scope,
relevant tests, unwaived quality gates, all-green CI on merge commit,
reviewed risk+rollback); **ONE workbook/step, strict HITL ties**;
`scoring=rebalance` (cues on all tools, intent ≥ 2, single +5 name,
threshold 2); `workbooks=legs_plus_entries`; `parser=runner_first_token`;
`corpus=every_tool_positive_negative`.

## 1. Catalog snapshot (identity = filename + sha256)

**No playbook carries a version field.** The 22 files under
`plugins/pstack/skills/poteto-mode/playbooks/` open with a `### Title`
heading and a bold ownership line; no frontmatter, no `version:` key
exists to pin. Identity therefore freezes as filename stem (= stable
playbook id, DW) + sha256 of file bytes (`sha256sum` in this pass):

| Playbook id | sha256 |
|---|---|
| `authoring-a-skill` | `f6a13a445c360b48d6cd72780ac01955f45b82826476efe0e67c7559329407aa` |
| `autonomous-run` | `613c7b3079779ecfa27e1fb41a082711b5a1207e720b87f75c3aaa9b25aac480` |
| `autopilot-full` | `2a8856b7e11590f6faba87c11520e0a20f46c78dbfdaac5eceab48ea308bf787` |
| `autopilot-stack` | `3dc6961df12a74a917571c21de482b42939b728cb4879d1852c51fd9fbabd152` |
| `babysit` | `06fed1fa997c8899d7365fb0f21c0177084fcb8d0561841d2eca753660f63a85` |
| `bug-fix` | `eef68686ea0128d36979c39ce88f5cd5c248eb4e58f1ca3229692b9902961170` |
| `eval` | `196940939bf05151705705e333ef73e12beabe8c362f4a4593aa69fe6705cb9f` |
| `feature` | `beb7b527049eab12052deac8a32e6ee7f6cf26e7ebffb3c3f5d6cead1ec7df7e` |
| `hillclimb` | `a1d71e026d648991646533539939641f33508d5a02340f5041482ddd58116216` |
| `investigation` | `1009fdb6596a9c06cb93e224ec86bfb60226f2c603474c968a4f2c2983e96a69` |
| `multi-phase-plan` | `98e0ed1acc5410fd23ed52cc399346c7c3f83f9f6f7068f8cc52d95ff84ab653` |
| `opening-a-pr` | `a14cf04833cd6a3eb899fb8814759c937294d0faa3da1ef09d568f45002026b4` |
| `pause-safely` | `77968cfe5f4a71a8cd33e0ae8ffcdbd88dd693a212c240457773e6c40c96c21d` |
| `perf-issue` | `0eb3130e34798cdc0971eb1b3582856cb81023ccab0abeb64301458660be15a1` |
| `prototype` | `7aa1f52c691c3d46d5afc527b23f90977fce869ce33573c73c81a4c7f0cde962` |
| `refactoring` | `f11ff3c3ff0ea09d3ce2db0a3c11be3a3c11c279c04b83324723d0e0f984755b` |
| `runtime-forensics` | `79634d9bbc1a6fef3fa5c852c1c723d525f7fab45568e9637121e4afc058405f` |
| `session-pickup` | `15a6b61eeb89e2dd66ab8254f7c6807694a06eb103342983a7620f10c942ecf9` |
| `shipping` | `486a6211859eeacfc9a85c7a9d2632b7dddecad189a6b2551212ef274ef1d85c` |
| `trace-forensics` | `a2d5e20b544835755407b9bdd945e2b595d2e5f826b44c438cbadf92e7efd797` |
| `visual-parity` | `950ca51999a6454c98eee6bcbc3d1bbe501a4e3a5d5439b6f6ddc378991b256c` |
| `worktree-cleanup` | `2d4d3dcc9e4ddff4770c5f2a254c7915e6bbed968861cfa0c3c45bd04f99b3a5` |

Any upstream byte change invalidates that row; the coding PR touching
the new bytes must re-freeze the row + §5 wiring in the same change.

## 2. Selection model

### 2.1 Signals priority (per step; first tier that fires wins)

| Tier | Signal | Semantics |
|---|---|---|
| T1 | Explicit user/artifact ref | First-token parser (§2.3), or the step artifact only one playbook consumes (existing capture → `trace-forensics`; prior trail → `session-pickup`; PR/stack → shipping/babysit). Beats scoring. |
| T2 | Suite entry `workbook` string | Routed `_ENTRIES[].workbook` names the playbook (`suite_route.py`, twin `suite_route.ts`). DW `wired` mechanism. |
| T3 | Registry verification leg | Selected tool's `verification.playbooks[]` in `registry/tools.json`. Tool selected by scoring; playbook is its completion leg. DW `leg` mechanism. |
| T4 | SKILL prose | `SKILL.md:62-69` + `workbook-routing.md` shape table. Guidance for a human reader only: never overrides T1–T3, never a verdict leg, never auto-selected in code. |

The suite → workbook → figure-it-out ladder (`workbook-routing.md:53-57`)
is retained *inside* `workbook-select` as its internal fallback order.

### 2.2 ONE workbook/step (strict)

One workbook bound per step, recorded as `selection.workbook` (§6.4).
Terminal invocations (`opening-a-pr` ending feature/bug-fix/perf-issue/
refactoring/visual-parity/hillclimb/authoring-a-skill, DW graph) are a
separate subsequent step with their own selection record. Hand-backs
(forensics/investigation → Bug fix/Perf/Feature; `session-pickup` →
routed playbook) end the step; the receiver is selected fresh, T1 via
the hand-back artifact ref else scoring. Meta playbooks
(`autopilot-full/stack`) sequence steps; §2 re-runs per inner step.

### 2.3 Parser = runner first token (locked)

Today `runner.py` has no first-token split: dispatch takes `--tool` +
`--prompt`; explicit only via flag (DS:165). Frozen, in `runner.py`
`dispatch`/`select_tool` (no TS runner exists; `suite_route.ts` is the
sole TS twin):

1. Token 1 (lowercased, exact) ∈ registry tool names ∪ suite entry keys
   → explicit mode for that tool; remainder is the prompt. Near-misses
   are scoring input, not explicit.
2. Token 1 ∈ §1 playbook ids → explicit for its ENTRY tool, or its LEG
   tool, or (PROSE playbooks) `workbook-select` with
   `selection.workbook` = that playbook path + recorded rationale.
3. Otherwise score the whole text (§3). `--tool` flag keeps working and
   agrees with token-1 explicit when both present (flag wins; mismatch
   is usage error 2, never silent guess).

### 2.4 Ties park; no-match falls back (both recorded)

- **Tie ⇒ park HITL, never auto-pick.** Dispatch layer is `runner.py`:
  materially-different rival (different `kind` or `subagent`,
  `runner.py:248-250` in DS numbering) scoring ≥ threshold within
  `AMBIGUITY_MARGIN = 1` → `parked`, exit 3, HITL yield object with
  candidates (`runner.py` select/dispatch, read this pass). This
  supersedes `route_with_selection`'s exact-tie-only `ambiguous` at the
  dispatch layer (DS:170 layer disagreement): its 1-point autonomous
  win must not dispatch. `route()` PRIORITY tie-break remains display/
  legacy-CLI only.
- **No-match ⇒ `fallback` → tool `workbook-select`**, leg
  `omp-plugin/docs/workbook-routing.md` (REG `workbook-select`), with
  rationale recorded in run record + selections ledger (6.4):
  best-score-below-threshold text (existing runner rationale string).
  Inside workbook-select: WR shape table match, else figure-it-out
  (WR:37) stated in rationale. Figure-it-out is never a tool/workspace
  selection of its own.

## 3. Scoring sketch: rebalance, no new invention

Reuse the existing two layers verbatim; do not invent a 100-point scale:

- `suite_route.score_entry(text, entry)`: sum of `_ENTRIES` pattern
  weights (1-5), each pattern counted once on search
  (`suite_route.py:440-441` DS numbering; read this pass).
- `runner.score_tool`: suite score (when `suite_entry` set) + registry
  `cues` weights + name boost. **Single +5 name (frozen):** the +5 lives
  in exactly one place per tool. Suite-linked tools get it from
  suite_route's compiled bare-entry pattern only; runner drops its own
  name +5 for those tools (kills today's +10 double-count, DS:175 —
  that double-count is why a bare-named entry beats a shaped rival).
  Tools with `suite_entry: null` keep runner's +5 name regex as their
  sole name boost. Explicit mode (§2.3) bypasses scoring entirely.
- **Intent at least 2:** an autonomous candidate is eligible only when
  its intent score (patterns + cues, excluding explicit mode) reaches
  `CONFIDENCE_THRESHOLD = 2` (`suite_route.py`, read this pass). A single
  weight-1 cue therefore cannot autonomously dispatch; it can only
  contribute to a sum reaching 2.
- No other weights change. New entries (§5) seed patterns from the WR
  shape text + playbook head line, in the existing 2-5 weight idiom;
  seed cue lists are in §5 notes and must land as corpus cases (§9)
  before the entry is strict.

Rebalance work items (coding wave, values from brief + DS:28):

- 12 cue-less tools and 20 sub-threshold (weight-1-only) intent cues:
  every one of the 62(+9) tools must end with at least one cue of
  weight at least 2, or a documented name/suite-only justification in
  the registry row. (DS:28 counts cues non-empty on 26/62 by its
  metric; the coding wave recounts from `tools.json` directly and the
  recount output is the acceptance artifact — do not trust either
  count blind.)
- 45/62 tools have no corpus positive (brief). Corpus freeze: §9.
- Babysit/watch patterns: see 6.2; landing cues stay on `ci-ship` only.

## 4. Workbook-dependent steps: which entries require a leg

Rule (unchanged mechanism, frozen scope): a run reaches `done` only on
an evidenced pass verdict from a leg the tool declares. Authority:
`omp-plugin/docs/verification-protocol.md` Per-unit real-artifact gate
("Each unit ends in a check against the real artifact... A passing
compile, a file timestamp, a cached log, or a self-report does not pass
the gate" and "A yield without a pointer to real-artifact evidence is
incomplete"), enforced by `runner.validate_verdict` (verdict leg must
be in declared playbooks+artefacts+ww_task, result pass, at least one
check with evidence object) and `workbook_verifier.py` (legs derived
from registry `verification.playbooks[] + artefacts[]`, DW). SKILL:120
states the same gate in prose. This design changes *which* playbooks
are declared legs (§5/§6), not the gate.

Leg-required entries (verdict leg = playbook path unless noted):

| Entry/tool | Declared leg(s) after freeze | Changed? |
|---|---|---|
| `ralph-exec` | `autonomous-run.md` | no |
| `execute-wave` | `feature.md` | no (sole owner after 6.1) |
| `ci-ship` | `shipping.md` only | yes: babysit removed (6.2) |
| `watch-pr` (new) | `babysit.md` only | new (6.2) |
| `ralph-debug` | `bug-fix.md` | no |
| `plan-forge` | `multi-phase-plan.md` | no |
| `spike-prototype` | `prototype.md` | no |
| `resume-pickup` | `session-pickup.md` (+ artefacts, ww_task retained) | yes: leg added (6.3) |
| `lifecycle` | **none** — artefact done-check only | yes: feature removed (6.1) |
| `workbook-select` (fallback) | `workbook-routing.md` + selected workbook done-check recorded as checks | no |
| 8 new entries (5) | their playbook, sole leg each | new |
| `ui-contract`, `ui-review-loop` | none declared (`playbooks: []`, host-conditional ww_note, REG read this pass) | no: host leg absent means unavailable/simulated verdict, never pass |

All other current suite entries keep their current declared legs
(artefact-only or host-conditional as in REG today); §5 only adds or
moves the playbook legs above. PROSE playbooks (§5) can never satisfy a
verdict unless declared above — a prose-selected step records its
playbook Reply/done line as check evidence in the run record, and the
tool's own declared leg (if any) still gates `done`.

## 5. Per-playbook wiring decisions (22 rows, frozen)

Disposition vocabulary: **ENTRY** = suite entry (router + registry tool,
`legs_plus_entries`: entry workbook is also the tool's sole verdict leg);
**LEG** = registry leg only, no entry of its own; **PROSE** = no entry,
no leg; reachable only by T1 explicit or subordinate invocation stated
in a selected playbook/CS entry (T4). DW verdict = today (tally wired 3,
leg 5, prose 5, unreachable 9).

| # | Playbook | DW today | Frozen disposition | Tier | Seed cues (new entries; WR shape + PB head) |
|---|---|---|---|---|---|
| 1 | `authoring-a-skill` | unreachable | **ENTRY `author-skill`** | T2 (T1 token) | "drafting a new reusable skill"(5), "author.*skill"(4), "modify.*SKILL"(3) |
| 2 | `autonomous-run` | leg (`ralph-exec`) | LEG (`ralph-exec`, unchanged) | T3 | — |
| 3 | `autopilot-full` | unreachable | PROSE, explicit-only meta | T1 only | autonomous scoring must not select (§7) |
| 4 | `autopilot-stack` | unreachable | PROSE, explicit-only meta | T1 only | as above; no-merge variant of #3 |
| 5 | `babysit` | leg (`ci-ship` 2nd) | **ENTRY `watch-pr`** + sole leg of new tool | T2 | 6.2: watch-only cues; landing cues stay off this entry |
| 6 | `bug-fix` | leg (`ralph-debug`) | LEG (unchanged) | T3 | — |
| 7 | `eval` | unreachable | **ENTRY `design-eval`** | T2 | "designing.*scored evaluation"(5), "preregister"(4), "blind.*evaluat"(3); distinct from `eval-audit` |
| 8 | `feature` | leg (`execute-wave` + `lifecycle`) | LEG (`execute-wave` sole owner) | T3 | 6.1 removes lifecycle claim |
| 9 | `hillclimb` | unreachable | PROSE, subordinate follow-on | T1 or perf-issue hand-back (PB:23) | "sustained" unknowable pre-run; never autonomous-primary |
| 10 | `investigation` | prose | **ENTRY `investigate`** | T2 | "open question.*how.*behaves"(4), "investigate whether"(4), "explain how"(3, capped: no code-change verbs) |
| 11 | `multi-phase-plan` | leg (`plan-forge`) | LEG (unchanged) | T3 | — |
| 12 | `opening-a-pr` | prose | PROSE, terminal step | T1 or terminal invocation (§2.2) | explicit non-start of babysit (PB:9) preserved |
| 13 | `pause-safely` | prose | PROSE, explicit-only subordinate | T1 only (PB:3 "explicit only") | CS `phase-undo` coupling stays prose (CS:993) |
| 14 | `perf-issue` | prose | **ENTRY `perf-issue`** | T2 | "latency.*regression"(5), "throughput.*regress"(4), "slower than baseline"(4) |
| 15 | `prototype` | wired (`spike-prototype`) | ENTRY (unchanged, leg kept) | T2 | — |
| 16 | `refactoring` | prose | **ENTRY `refactor`** | T2 | "behavior-preserving.*restructur"(5), "refactor.*without changing behavior"(5), "cleanup.*no behavior change"(3) |
| 17 | `runtime-forensics` | unreachable | **ENTRY `runtime-forensics`** | T1 artifact (live) / T2 | "live process.*diagnos"(5), "production.*leak/spin"(4), "instrument the live"(4); no existing-artifact cue |
| 18 | `session-pickup` | wired, leg missing | ENTRY (`resume-pickup`) + **leg added** | T2 (+T3 after 6.3) | 6.3 |
| 19 | `shipping` | wired (`ci-ship`) | ENTRY (`ci-ship`, sole leg after 6.2) | T2 | landing cues unchanged |
| 20 | `trace-forensics` | unreachable | **ENTRY `trace-forensics`** | T1 artifact (existing) / T2 | "post-hoc.*trace"(5), "cpuprofile"(4), "existing capture.*analy"(4); no live-instrument cue |
| 21 | `visual-parity` | unreachable | **ENTRY `visual-parity`** | T2 | "pixel-exact"(5), "match.*reference rendering"(4), "visual regression.*migrat"(3) |
| 22 | `worktree-cleanup` | unreachable | PROSE, explicit-only | T1 only | destructive (PB:11 gates are the review); autonomous scoring must not select |

Counts after freeze: ENTRY 12 playbooks wired via entries (3 existing +
9 new entries counting `watch-pr`; `resume-pickup`/`spike-prototype`/
`ci-ship` pre-exist), LEG-only 4 (`autonomous-run`, `bug-fix`, `feature`
sole-via-`execute-wave`, `multi-phase-plan` — 4 rows: #2,#6,#8,#11),
PROSE 6 (#3,#4,#9,#12,#13,#22). Every ENTRY playbook is also its tool's
registry leg (`legs_plus_entries`); no entry carries two playbook legs
(the F-2 lesson, 6.2). New suite entries: `watch-pr`, `author-skill`,
`design-eval`, `investigate`, `perf-issue`, `refactor`,
`runtime-forensics`, `trace-forensics`, `visual-parity` = **9**.
Entries 23+fallback → 32+fallback; tools 62 → **71**. PRIORITY inserts:
`watch-pr` directly below `ci-ship` (landing still wins); the other 8
inserted as a block immediately before `lifecycle`, ordered
`perf-issue, refactor, investigate, visual-parity, trace-forensics,
runtime-forensics, design-eval, author-skill` (specific before generic;
`lifecycle`/`fallback` stay last). Both forensics entries sit adjacent:
a live-vs-artifact text tie parks (§2.4) rather than guessing — correct.

## 6. Concrete fixes (the flagged defects)

### 6.1 F-1: `feature.md` lifecycle misassignment — remove, no replacement

DW F-1: REG `lifecycle` declares `feature.md` (REG:228) while CS Root
lifecycle mapping (CS:236-248) maps ops to gsd-progress/stats,
gsd-autonomous, gsd-resume-work, gsd-audit-milestone, gsd-help — none is
Feature, and Feature's Reply (built/PR) is not a lifecycle artefact.

Freeze: `lifecycle.verification.playbooks` becomes empty. **No playbook
replaces it**: the declared done-check is artefact existence ("the
mapped stage's artefact exists", REG read this pass), which is an
artefact check, not a playbook leg; inventing a lifecycle playbook leg
would repeat the misassignment. `feature.md` remains sole leg of
`execute-wave` only, so one leg = one completion meaning (DW F-1).
Registry-only change (plus any test asserting the old leg, §8); CS
lifecycle section gains one line stating lifecycle has no workbook leg.

### 6.2 F-2: babysit vs shipping — pick NEW ENTRY `watch-pr` (not a sub-mode)

Decision: **new suite entry `watch-pr`**; `ci-ship` sub-mode rejected.
Rationale: (a) ONE workbook/step + strict ties — a sub-mode keeps two
workbooks behind one entry and the mode (`drive`/`threads-only`/`check`,
declared in babysit PB:5 first line) stays invisible to the router,
which is exactly DW F-2's defect; (b) landing verbs flipping watch-only
intent to shipping is a safety-relevant misroute — a distinct entry
with zero landing cues cannot be flipped by them; (c) watch-vs-land
precedence survives structurally: `ci-ship` PRIORITY stays above
`watch-pr`, and `ci-ship` keeps all land/merge/ship patterns, so a
mixed task still auto-selects/parks toward `ci-ship`, never silently
watch-only. `opening-a-pr` still never starts a babysit (PB:9);
babysit still never authorizes merging (PB:10).

Freeze details: `ci-ship.verification.playbooks` = `[shipping.md]`
only (today `[shipping.md, babysit.md]`, REG:125-126 read this pass).
New tool `watch-pr`: `suite_entry: watch-pr`, sole leg `babysit.md`,
done-check = babysit mode declared first line + status/merge-ready
report (PB:5) recorded as checks. Seed patterns (watch-only, no
land/merge/ship): "watch.*(ci|pr|checks).*(green|status)"(5),
"(babysit|watch-only)"(4), "check.*pr status.*report"(3),
"threads-only"(4). Remove the weight-1 watch pattern from `ci-ship`?
No: mixed "watch and land" must still reach `ci-ship` via its weight-5
combined pattern (ROUTER:87-102, read this pass); a resulting tie or
margin-1 parks for HITL (2.4) — intended.
Files touched (§8 groups them): `suite_route.py` + `suite_route.ts`
(entry/PRIORITY/patterns, catalog_lint parity), `SKILL.md` suite table
row, `command-suite.md` new `## watch-pr` section + `ci-ship` trim,
`tools.json` (new row + ci-ship leg trim), `workbook-routing.md`
(watch row now states watch-pr entry), tests (§9).

### 6.3 F-3: `session-pickup` registry denial — add the leg, fix the note

DW F-3: ROUTER `resume-pickup` names `playbooks/session-pickup.md`
(ROUTER:280) but REG `resume-pickup` has `playbooks: []` and
ww_note "no resume playbook exists..." (REG:379-383; re-read this pass:
same text, plus `ww_task: cold-start-rehydrate`).

Freeze: `resume-pickup.verification.playbooks` = `[session-pickup.md]`
(full upstream path, matching sibling rows); ww_note replaced by a note
naming `session-pickup.md` as the resume leg. `ww_task:
cold-start-rehydrate` and the artefact legs (memory_bridge) **stay** —
they cover pre-resume rehydration, a different step (§2.2), and
`validate_verdict` already admits ww_task as a leg. CS `resume-pickup`
section gains the leg line. No router change (already wired, T2).

### 6.4 Dual `selections.jsonl` schemas — one canonical shape

Two writers, one path, two shapes (DS:178-181; re-read this pass):
runner writes `{at, prompt, mode, tool, score, cues_matched, rivals,
rationale}` (+`run_id` when not parked) via `_append_selection_log`
(`runner.py:211-217`); `suite_route.append_selection_log` writes
`{tool, entry, mode, rationale, scores, ts}` (`suite_route.py:539+`).
No reader parses either (DS:181), so canonicalisation is safe.

Freeze canonical keys (runner shape extended, superset — no field
dropped): `at, prompt, mode, tool, entry, workbook, score, cues_matched,
rivals, rationale, scores, run_id`. `entry`/`workbook`/`scores` come
from the suite layer (`selection.entry`, `_ENTRIES[].workbook`, top-3
scores as in `route_with_selection`); `run_id` null on parked lines.
`runner.py` dispatch adds the three fields to `log_entry` and to the
run-record `selection` object; `suite_route.append_selection_log` is
rewritten to emit the canonical shape (mapping its record argument,
`ts`→`at`, missing fields null/empty) and remains the only sanctioned
writer besides runner — both writers emit identical key sets/order.
`suite_route.ts` has no selections writer today (grep this pass: no
`append_selection_log`/`selections` hits) — freeze records that fact;
if the coding wave finds one, it mirrors the canonical shape.

## 7. The 9 unreachable playbooks: disposition table

DW verdict `unreachable` today = WR-prose only (DW tally row). Frozen
disposition + reason each (detail in §5):

| Playbook | Disposition | Reason |
|---|---|---|
| `authoring-a-skill` | NEW ENTRY `author-skill` | Primary user task ("drafting a new reusable skill", WR:23), distinct artifact (a SKILL.md); no existing tool covers it — leg-only would need an invented host tool. |
| `autopilot-full` | prose-accepted, explicit-only | Meta-runner over a PR queue (PB:3,27-shape): an entry would shadow `ci-ship`/`ralph-milestone` on every queue prompt. Explicit T1 selects it; each inner step re-selects per §2. |
| `autopilot-stack` | prose-accepted, explicit-only | No-merge variant of autopilot-full (PB:3); same shadowing argument, plus its defining trait is a prohibition (do not merge) that scoring cannot see. |
| `eval` | NEW ENTRY `design-eval` | Primary task with frozen-before-running protocol (PB:17); must not merge into `eval-audit`, which audits past work (ROUTER:335-348) — opposite temporal direction. |
| `hillclimb` | prose-accepted, subordinate | "Sustained/open-ended" is only knowable mid-run; `perf-issue` PB:23 already routes there. Auto-selecting it primary would swallow one-off perf fixes. T1 explicit still works. |
| `runtime-forensics` | NEW ENTRY `runtime-forensics` | Live-process input is an observable artifact class (leak/spin/production signal, PB:7) disjoint from trace-forensics' existing-capture input; hand-back to Bug fix/Perf unchanged. |
| `trace-forensics` | NEW ENTRY `trace-forensics` | Existing capture artifact (PB:5) is a T1 artifact ref; distinct entry keeps the live-vs-artifact discriminator out of prose. Tie with runtime-forensics parks (§2.4). |
| `visual-parity` | NEW ENTRY `visual-parity` | Primary shape with a blocking prerequisite (baseline harness, PB:5 step 1); "must match a reference rendering" (WR:21) has no competing entry. |
| `worktree-cleanup` | prose-accepted, explicit-only | Deletes user state; "the gates above are the review" (PB:11). Autonomous scoring must never select a destructive playbook; T1 naming only, with the PB snapshot/audit steps as the safety path. |

## 8. Exact file-change list (coding wave; nothing else)

| File | Change |
|---|---|
| `omp-plugin/scripts/suite_route.py` | 9 `_ENTRIES` rows + PRIORITY inserts (§5); `append_selection_log` canonical shape (6.4); self-test cases for watch-pr + mixed watch-land park |
| `omp-plugin/scripts/suite_route.ts` | Twin mirror of the above entries/PRIORITY (catalog_lint parity is CI-gated, `ci.yml` via `catalog_lint.py`); selections writer only if found (6.4) |
| `omp-plugin/scripts/runner.py` | First-token parser (2.3); single-+5 guard (3); canonical log/run-record fields incl. `selection.workbook` (6.4); dispatch-level strict tie unchanged (already margin-1 park) |
| `omp-plugin/registry/tools.json` | 9 new tool rows (entry, `suite_entry`, sole playbook leg, at least one cue weight at least 2, done-check); `ci-ship` legs trim (6.2); `lifecycle` legs empty (6.1); `resume-pickup` leg + ww_note (6.3); cue rebalance for cue-less/sub-threshold rows (3) |
| `omp-plugin/skills/gsd-poteto/SKILL.md` | Suite table +9 rows; workbook-selection bullets restated as T1-T4 (T4 prose-only); stale "first argument may name one of 28 registered tools" text (DS:165) replaced by first-token rule (2.3) with correct tool count |
| `omp-plugin/docs/command-suite.md` | 9 new entry sections (`watch-pr` records drive/threads-only/check modes; `ci-ship` trimmed); `lifecycle` no-leg line (6.1); `resume-pickup` leg line (6.3) |
| `omp-plugin/docs/workbook-routing.md` | Precedence restated (T1-T4 + fallback ladder); watch row → `watch-pr`; explicit-only rows marked (`autopilot-full/stack`, `worktree-cleanup`, `pause-safely`, terminal `opening-a-pr`) |
| `tests/test_suite_route.py` | New-entry scoring + tie/park cases; watch-vs-land precedence cases both directions |
| `tests/test_runner.py` | First-token explicit (tool/entry/playbook token, flag wins, mismatch=2); single-+5 (bare-named suite tool scores exactly one +5 name boost); canonical selections line keys; parked line `run_id` null |
| `tests/test_tool_registry.py` | Leg assertions: lifecycle empty, ci-ship sole shipping, resume-pickup session-pickup, 9 new rows sole-leg + cue-present |
| `tests/test_selection_corpus.py` | Every-tool positive+negative corpus (9); xfail promotions only same-PR as the scoring fix (existing guard) |
| `tests/test_workbook_verifier.py` | Leg discovery over changed rows (lifecycle none, watch-pr babysit, resume-pickup session-pickup) |

Verify-only (no change expected; fail = coding-wave finding, not silent
edit): `tests/test_catalog_lint.py`, `tests/test_pstack_docs_check.py`,
`omp-plugin/scripts/catalog_lint.py`, `omp-plugin/scripts/workbook_verifier.py`,
`omp-plugin/docs/verification-protocol.md` (cited authority, unchanged).
Explicitly untouched: everything under `plugins/`, `gsd-core/`, and all
22 playbook files (§1 digests are the tripwire).

## 9. Acceptance (machine-checkable, coding wave)

- **AC-N4-1 (counts):** parsed `tools.json` has 71 tools; `_ENTRIES` has
  32 real entries + fallback; PRIORITY order matches §5 inserts;
  `catalog_lint.py --repo .` exits 0 (py/ts parity).
- **AC-N4-2 (legs):** registry assertions in §8 pass; every ENTRY
  playbook is the sole `verification.playbooks[]` entry of its tool;
  `lifecycle.playbooks == []`; no tool lists two playbooks.
- **AC-N4-3 (corpus, every_tool_positive_negative):** for each of the 71
  tools, `tests/test_selection_corpus.py` carries at least one positive
  prompt selecting it (explicit or autonomous) and at least one negative
  prompt that must not autonomously select it (parks or falls back);
  the 45/62 no-positive gap (brief) is closed by construction, and
  existing xfail cases promote only in the fixing PR (existing guard).
- **AC-N4-4 (parser/scoring):** first-token cases in `test_runner.py`
  pass; bare-named suite-linked tool's score contains exactly one +5;
  a weight-1-only prompt falls back, never autonomous-dispatches.
- **AC-N4-5 (watch-vs-land):** corpus cases: watch-only → `watch-pr`;
  land-the-stack → `ci-ship`; "watch CI and land the PR" → `ci-ship` or
  parked, never `watch-pr` alone.
- **AC-N4-6 (selections schema):** one dispatched run + one parked run
  emit canonical key sets (§6.4) from both writers; a strict JSON-lines
  parse of a mixed ledger succeeds (today's mixed shapes would fail a
  single-schema parse — that failure is the regression test).
- **AC-N4-7 (snapshot):** §1 sha256 list regenerated in the coding PR
  matches tree bytes, or any diff is explained by a re-freeze commit
  touching §1+§5 together.

## 10. Rollout and hazards

- **Canary first (`canary_then_remaining`):** land `watch-pr` (§6.2) +
  parser + single-+5 + canonical schema as the canary (highest
  misroute risk, F-2 safety), prove AC-N4-4/5/6, then the remaining 8
  entries + cue rebalance + corpus completion. Do not land entries
  ahead of their corpus positives (AC-N4-3).
- **ROADMAP hazard (planning ledger, do not import into code):** the
  coding wave must never run `roadmap_crud` writes/`_sync_progress` on
  this repo's `.planning/ROADMAP.md` (parser sees max phase 15,
  discovery-planning U-6; writes would delete Progress 16-28 claims).
  Record progress by hand-edit/ledger only.
- **Count freeze supersession:** tools 62→71 and entries 23→32 supersede
  the phase-21 62-tool freeze for the *routing* programme only; the
  nineteen untouched v6 tools keep their names/order/IDs. The coding
  PR body must state this supersession explicitly (Requirements §A
  AC-SELECT-1 is a phase-21 artifact, not silently renumbered).
- **Risk if unlanded:** F-2 remains a live misroute (watch-only intent
  flipping to merge-capable shipping); F-1/F-3 keep verdict legs lying
  about completion. Rollback = revert the entry/tool rows; legs are
  additive except the two trims (6.1, 6.2), whose previous values are
  recorded in §6 for exact restoration.

*Method: whole read of DW + planning discovery, REQUIREMENTS head/format,
`suite_route.py`/`runner.py`/`workbook_verifier.py`/`verification-protocol.md`/
`workbook-routing.md`/`SKILL.md`/`command-suite.md` sections cited, REG
legs extracted by jq-equivalent python read, playbook sha256 by
`sha256sum`. No gates run. One file written: this design.*