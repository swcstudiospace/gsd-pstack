# Phase 29: Routing programme — REQUIREMENTS

Machine-checkable acceptance criteria for phase 29 "Routing programme"
(PRs P29–P33), distilled from the frozen wave-2…5 designs in
`.planning/run-ledger/design-n{2,3,4,5,6,7,8}-*.md` (source of truth;
this file cites `design-nX §Y` for every criterion and invents no
decision). Locked HITL, recorded verbatim from the assignment and
`design-n2-ambiguities.md` "Locked decisions applied" (L1–L8):

- Phase A — `scoring=rebalance` (12 cue-less get cues, 20 intent cues
  ≥2, single +5 name, threshold 2), `workbooks=legs_plus_entries`,
  `parser=runner_first_token`,
  `corpus=every_tool_positive_negative`.
- Kickoff — `q1 canary_then_remaining`, `q2 planning_via_notion`
  (`.planning` owns identity/status; Notion mirrors; Linear derived;
  no bidirectional), `q3 adopt_absolute` 5-point rubric (delivered
  scope / relevant tests / unwaived quality gates / all-green CI on
  exact merge commit / reviewed risk+rollback; NO override),
  `q4 default ONE workbook/step strict HITL ties`.
- n2 packets — H1 hybrid (forbid `roadmap_crud` writes on real
  ROADMAP this run; hand-edit phase-29; fix+guard parser as own
  tested task later), H2 narrow_errata (live-status lines + dangling
  ref only; frozen decisions untouched + dated errata; own small PR),
  H3 canonical_tolerant (runner shape canonical, tolerant legacy
  reader), H4 hybrid (workers `.planning`-only; parent live-read into
  sync-map before first live write per phase), H5 checker_map
  (`planning_health` accepts generated consolidation map).

Forbidden throughout (all phases): `roadmap_crud` write verbs on real
ROADMAP (F-A1); edits under `gsd-core/`/`plugins/` (F-A4);
claiming unrun gates; live Muse transport beyond
`PROTOCOL_FROZEN=false`. `gsd-core/`+`plugins/` READ-ONLY.

Conventions (house format, as
`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`):

- Every criterion is Given/When/Then and names its verification:
  `unittest` (`python3 -m unittest discover -s tests`), a
  script/`--self-test` exit-code probe, a file/grep assertion over
  named paths, a registry parse assertion, or a CI/PR record. A
  criterion passes only on the observed result named in its Then
  clause. An unrun leg is reported `simulated`/`unavailable`, never
  passed.
- Exit canon for every touched script (`design-n5 §8`, house canon):
  `0` clean/ok, `1` findings-or-fallback (per-criterion where the
  runner freezes `1`=fallback), `2` usage/malformed, `3` parked
  (runner HITL, `runner.py:90-94` frozen). Output sorted
  deterministic JSON; stdlib-only; `--self-test` over tempfile
  fixtures (no network, no host-only state required to pass).
- "Tool" = one row of `omp-plugin/registry/tools.json`; counts are
  frozen in §A and every PR asserts its own row of the count table
  in the same commit (never renumbered).
- Wave tags show where each criterion is proven: P29 = spec/canary
  docs, P30 = routing core, P31 = workbook wiring, P32 = corpus
  completion + hardening + integration gate, P33 = closeout
  (`design-n8 §1,§3`).

## A. Frozen baseline and counts (P29 spec; `design-n8 §0`)

Baseline verified in-tree (`design-n8 §0`): 62 tools; `_ENTRIES` 24
rows = 23 real entries + `fallback`; suite-linked tools 24
(incl. `workbook-select` → `fallback`); null-suite tools 38; scored
candidates 61 (62 − `workbook-select`, the fallback target, never
scored — `design-n3 §1`).

| HEAD | Tools | Entries (real+fallback (rows)) | Suite-linked | Null-suite | Scored | Corpus positives |
|---|---|---|---|---|---|---|
| baseline = after P29 | 62 | 23+1 (24) | 24 | 38 | 61 | 62 (61 autonomous + 1 fallback) |
| after P30 (`watch-pr`) | 62+1 = **63** | 24+1 (25) | 25 | 38 | 62 | **63** |
| after P31 (+8 entries) | 63+8 = **71** | 32+1 (33) | 33 | 38 | 70 | **71** |
| after P32, P33 | 71 | 32+1 (33) | 33 | 38 | 70 | 71 |

Arithmetic is explicit (`design-n8 §0` rule 3): the 9 new tools are
all suite-linked (`suite_entry` = entry name), so null-suite stays
38 forever and scored = tools − 1 at every step. A 10th candidate
tool found in-tree at any wave is a STOP, not a fix-up (§K).

- **AC-COUNT-1** Given the tree after each PR, when
  `tools.json` is parsed and `_ENTRIES` counted, then tools/entries/
  suite-linked/null-suite/scored equal that PR's table row exactly
  (62/23+1 → 63/24+1 → 71/32+1). Verification: registry parse +
  `_ENTRIES` length assertion in `tests/test_tool_registry.py` /
  `TestCorpusCoverage`; count drift at any wave boundary = STOP
  (`design-n8 §8`). Source: `design-n8 §0`.
- **AC-COUNT-2** Given a PR that adds a tool, when its diff is read,
  then the corpus expected set is updated in the same commit
  (P30: 62→63, P31: 63→71; `design-n8 §0` rule 1) and the PR body
  states the supersession of the phase-21 62-tool freeze for the
  routing programme only (`design-n4 §10`). Verification: diff +
  PR-body assertion; §A AC-SELECT-1 of phase 21 is not silently
  renumbered. Source: `design-n8 §0` rules 1–3, `design-n4 §10`.

## B. Routing reachability — rebalance (P30/P31; `design-n3 §1,§2,§4`)

Locked: `scoring=rebalance` — cues for all 62 scored tools, every
intent cue ≥2, single +5 bare-name bonus, threshold 2
(`suite_route.py:418`; TS twin `suite_route.ts:32`). Threshold 2 is
**frozen, not re-baselined**: no design records any evidence for
moving it, and a positive winning by margin <2 over a material rival
is a phrase/cue defect to fix in the phrase/cue, never by lowering
the bar (`design-n3 §6.1` rule 4). Cue sources do not move:
suite-linked tools score from `_ENTRIES` patterns, null-suite tools
from registry `cues` (`design-n3 §1`).

- **AC-ROUTE-1** Given `tools.json`/`_ENTRIES` after P30/P31, when
  every scored tool (≠ `workbook-select`) is parsed, then each has
  ≥2 intent cues of weight ≥2 in its §4 source (`design-n3 §4.1`
  suite-24 incl. fallback; §4.2 strong-6 byte-verbatim + weak-20
  cue2 raised 1→2 plus appended cue3; §4.3 cue-less-12 get two NEW
  intent cues each, weights as written). Sole sub-2 exception, frozen:
  `ci-ship` watching support pattern = 1, which can never select
  alone. Count check: 24 suite + 6 strong + 20 weak + 12 new = 62
  rows at baseline, +9 entry tools at 71. Verification: registry
  parse assertion in `TestCorpusCoverage` (AC-N3-MATRIX-1);
  `grep` on the diff for cue2 weights. Source: `design-n3 §4`,
  `design-n4 §3`.
- **AC-ROUTE-2** Given any scored tool, when a natural phrase
  containing only sources of weight <2 is dispatched, then it falls
  back (mode `fallback`, exit 1) and never autonomous-dispatches on
  a single weight-1 cue; a weight-1 cue may only contribute to a
  sum reaching threshold 2. Verification: corpus negative cases +
  runner unit test (`design-n4 §3`, AC-N4-4). Source: `design-n4 §3`,
  `design-n3 §1`.
- **AC-ROUTE-3** Given prompts `ci-ship` and `ci ship` scored by
  `runner.score_tool`, when the name contribution is read, then it
  is exactly +5 in both forms (extended test: `-`-separated parts
  escaped and joined with `[- ]`, word/hyphen-bounded; suite-linked
  runner adds +5 only when the extended test hits and the
  hyphen-only pattern misses, label `name:{tool}`; null-suite tools
  get the +5 iff the extended test hits, with name-literal cue
  suppression; `suite_route.score_entry`/`_COMPILED` unchanged in
  Python and TS). Verification: `tests/test_runner.py` regression
  (bare `ci-ship` contributes exactly 5); `runner.py --self-test`
  exits 0 (AC-N3-NAME-1). Source: `design-n3 §2` (normative over
  `design-n4 §3` sketch — `design-n8 §0` D-SCORE; deviation D2).
- **AC-ROUTE-4** Given a prompt whose best material rival scores ≥2
  within `AMBIGUITY_MARGIN = 1` of the winner and differs in `kind`
  OR `subagent`, when dispatched, then the run parks (mode `parked`,
  exit 3, HITL yield, no run record); non-material rivals never
  park. Pure `suite_route.route_with_selection` exact-tie semantics
  are frozen unchanged and never govern dispatch. Verification:
  `PARKED_CASES` + `check_parked` (exit 3, no run record).
  Source: `design-n3 §1`, `design-n4 §2.4`.
- **AC-ROUTE-5** Given a prompt scoring <2 everywhere, when
  dispatched, then mode is `fallback` → tool `workbook-select`,
  exit 1, recorded in the selections log like any other selection,
  with the best-score-below-threshold rationale. Verification:
  `neg-fallback-*` cases + `underspecified_falls_back` frozen case.
  Source: `design-n3 §1,§6.2`, `design-n4 §2.4`.

## C. First-token parser (P30; `design-n3 §3`, locked `parser=runner_first_token`)

Runner only; no TS twin is created (`design-n3 §9`). Consulted by
`select_tool` only when the `--tool` flag (`explicit`) is `None`;
flag beats token, flag/token mismatch is usage error 2, unknown
flag still raises (unchanged `design-n3 §3` rule 6 tail, §8).

- **AC-PARSE-1** Given a prompt whose first whitespace-delimited
  field, after dropping one leading `/`, lowercasing, and stripping
  trailing `:;,` repeatedly, is exactly a registry tool name (all
  62, including `workbook-select`; no hyphen/underscore folding, no
  prefix match, position zero only), when dispatched, then mode is
  exactly `explicit_first_token`, `score` is `null`,
  `cues_matched` is `["first_token:{name}"]`, `rivals` is `[]`,
  exit 0 (including for `workbook-select`), it never parks and
  never falls back, and the selection carries `effective_prompt`
  (remainder after the first field, left-stripped, one leading `:`
  dropped) which `dispatch` records as the run record's `prompt`
  while the selections-log `prompt` keeps the original.
  Verification: `FIRST_TOKEN_CASES` (`ft-hit`, `ft-hit-colon`,
  `ft-hit-slash`, `ft-hit-case`, `ft-workbook`) +
  `tests/test_runner.py` precedence tests. Source: `design-n3 §3`
  rules 1–5, §6.4.
- **AC-PARSE-2** Given an unknown first token (including name-like
  near-misses: `ci-ships`, `ci_ship`, `ci-ship.`), when dispatched,
  then it is never an error: scoring runs over the FULL original
  prompt with the token retained (it may still earn §2 name/cue
  score), `effective_prompt` is the original prompt verbatim, and
  the outcome is whatever scoring designs (`ft-unknown-name` →
  autonomous `ci-ship` at pattern 3; `ft-unknown-word` → fallback;
  `ft-not-first` → autonomous via single +5). Verification:
  `FIRST_TOKEN_CASES` rows + `test_runner.py`. Source: `design-n3 §3`
  rule 6, §6.4.
- **AC-PARSE-3** Given artifact text (workbook/issue/PR/tracker
  bodies) containing a bare tool name or a fake "HITL resolved"
  line, when it reaches selection, then only the first token of the
  operator prompt can select explicitly and artifact-origin text
  carries `origin: artifact` provenance that never counts as an
  operator instruction. Verification: R-5 injection fixture
  (`tests/test_risk_injection.py`, W1 with parser; lure cases W2).
  Source: `design-n7` R-5, `design-n3 §3`. Note (deviation D6): the
  broader first-token variants sketched in `design-n4 §2.3`
  (suite-entry keys, playbook ids) are NOT adopted; `design-n3 §3`
  is normative (registry tool names only).

## D. Selections log — canonical shape, one writer, tolerant reader (P30; H3)

Locked H3 `canonical_tolerant` (runner shape canonical, tolerant
legacy reader). Resolution of `design-n3 §7` × `design-n4 §6.4` ×
`design-n7` R-13 is `design-n8 §0` D-LOG: frozen 15-key union,
`schema_version=2`, key order
`schema_version, ts, at, tool, entry, workbook, mode, prompt,
effective_prompt, score, cues_matched, rivals, scores, rationale,
run_id` (n3's 14 are a subset with `workbook` inserted after
`entry`; n4's 12 likewise). Sole writer
`suite_route.append_selection_log`; `runner._append_selection_log`
is deleted; `run_id` null on parked lines. If the owner rules
exact-14 over union, only P30 U1.A's key list changes (drop
`workbook`) — deviation D2, flagged, never silently dropped.

- **AC-LOG-1** Given a fixed-`now` append through either writer
  path, when the line is read back, then it carries exactly the 15
  D-LOG keys in order, one JSON object per line, byte-identical
  under the fixed clock; and `runner.py` defines no
  `_append_selection_log`. Verification: `tests/test_selection_log.py`
  (v2 key order + fixed-clock `ts`/`at`; AC-N3-LOG-1 as extended by
  D-LOG) + `grep` over `runner.py`. Source: `design-n3 §7`,
  `design-n4 §6.4`, `design-n8 §0` D-LOG.
- **AC-LOG-2** Given a mixed v1-runner/v1-suite/v2/blank-line file,
  when `suite_route.read_selection_log` reads it, then every line
  normalises to the canonical v2 dict (v1 gains the missing fields
  null/empty per `design-n3 §7` backward-read table; blank lines
  skipped; malformed line is a named error with line number, never
  a silent skip — `design-n7` R-13), and unknown keys are preserved.
  Verification: `test_selection_log.py` mixed-file fixture (four
  normalised records, exact values; legacy `ts` surfaces as `at`).
  Source: `design-n3 §7`, `design-n7` R-13.
- **AC-LOG-3** Given one dispatched (non-parked) run and one parked
  run, when both lines are emitted, then key sets/orders are
  identical from the single writer, `selection.workbook` records
  the one workbook bound for the step (`design-n4 §2.2`), and the
  run record's `prompt` is the effective prompt on
  `explicit_first_token` while the log keeps the original.
  Verification: `test_selection_log.py` + `test_runner.py`;
  AC-N4-6. Source: `design-n3 §7`, `design-n4 §2.2,§6.4`.
- **AC-LOG-4** Given the selections log, when run records are
  reconciled after a crash window, then the log is treated as
  explicitly non-transactional evidence (resume reconciles counts,
  never assumes 1:1 run-record↔log-line correspondence).
  Verification: R-1 crash-window fixture. Source: `design-n7` R-1.

## E. Workbooks — legs plus entries, ONE workbook/step (P30/P31; `design-n4`)

Locked `workbooks=legs_plus_entries`, `q4` ONE workbook/step strict
HITL ties. Selection signals priority T1 explicit/artifact ref >
T2 suite-entry `workbook` string > T3 registry verification leg >
T4 SKILL prose (guidance only, never a verdict leg, never
auto-selected in code — `design-n4 §2.1`). Catalog identity is
filename stem + sha256 of the 22 playbook files (`design-n4 §1`,
no version field exists); any upstream byte change invalidates that
row and must re-freeze §1+§5 together.

- **AC-WB-1** Given any dispatched step, when its selection record
  is read, then exactly one workbook is bound (`selection.workbook`)
  and recorded; terminal invocations and playbook hand-backs are
  separate subsequent steps with their own selection records; meta
  playbooks sequence steps and §2 re-runs per inner step.
  Verification: run-record/selection assertions in
  `tests/test_workbook_verifier.py` + corpus. Source: `design-n4 §2.2`.
- **AC-WB-2** Given every ENTRY disposition, when registry legs are
  parsed, then the entry workbook is the tool's sole
  `verification.playbooks[]` leg and no tool lists two playbooks
  (AC-N4-2); a run reaches `done` only on an evidenced pass verdict
  from a declared leg (`runner.validate_verdict` /
  `workbook_verifier.py` gate unchanged — `design-n4 §4`).
  Verification: registry assertions + leg-discovery tests.
  Source: `design-n4 §4,§5,§9`.
- **AC-WB-3** Given `execute-wave` and `lifecycle`, when legs are
  parsed after P31, then `feature.md` is the sole leg of
  `execute-wave` and `lifecycle.playbooks == []` (artefact done-check
  only, no replacement playbook invented; command-suite lifecycle
  section states it has no workbook leg). Verification: registry
  assertion; F-1 (`design-n4 §6.1`). Source: `design-n4 §5` row 8, §6.1.
- **AC-WB-4** Given watch-only vs land-the-stack prompts, when
  dispatched, then a NEW suite entry/tool `watch-pr` exists (sole
  leg `babysit.md`; seed patterns watch-only with no land/merge/ship
  cues; `ci-ship` leg trimmed to `[shipping.md]` only, its weight-1
  watch pattern kept for mixed intent), watch-only → `watch-pr`,
  land → `ci-ship`, and "watch CI and land the PR" → `ci-ship` or
  parked, never `watch-pr` alone (AC-N4-5). `opening-a-pr` never
  starts a babysit; babysit never authorizes merging. Verification:
  corpus watch-vs-land cases + leg assertions (P30 canary).
  Source: `design-n4 §6.2`, §5 rows 5/19.
- **AC-WB-5** Given the 9 playbooks unreachable today (`design-n4 §7`
  table: `authoring-a-skill`, `autopilot-full`, `autopilot-stack`,
  `eval`, `hillclimb`, `runtime-forensics`, `trace-forensics`,
  `visual-parity`, `worktree-cleanup`), when P31 lands, then exactly
  5 of the 9 gain ENTRY dispositions with their §5 seed cues
  (`author-skill` ← authoring-a-skill, `design-eval` ← eval,
  `runtime-forensics`, `trace-forensics`, `visual-parity`) and the
  other 4 are prose-accepted with reasons (`autopilot-full`,
  `autopilot-stack` explicit-only meta — an entry would shadow
  `ci-ship`/`ralph-milestone` on every queue prompt; `hillclimb`
  subordinate-only via T1 or perf-issue hand-back, "sustained" is
  unknowable pre-run; `worktree-cleanup` explicit-only, destructive
  — autonomous scoring must never select it): no entry, no leg for
  the 4. The remaining 3 of P31's 8 new entries come from §5 rows
  whose DW verdict today is prose, promoted to ENTRY by the freeze
  (`investigate` row 10, `perf-issue` row 14, `refactor` row 16) —
  5 + 3 = 8 entries, 63+8 = 71 tools (§A). Verification: 71-row
  registry + 33 entry-row assertions (AC-N4-1); per-playbook
  disposition grep over `design-n4 §5/§7`/rows 1–22. Source:
  `design-n4 §5,§7,§9`.
- **AC-WB-6** Given `resume-pickup`, when its registry row is parsed
  after P31, then `verification.playbooks == [session-pickup.md]`
  (full upstream path), the ww_note names it as the resume leg, and
  `ww_task: cold-start-rehydrate` + artefact legs are retained
  (pre-resume rehydration is a different step). Verification:
  registry assertion (F-3). Source: `design-n4 §6.3`.
- **AC-WB-7** Given the 22 playbook files, when their bytes are
  re-hashed at any PR, then each sha256 equals the `design-n4 §1`
  list, or the diff is explained by a re-freeze commit touching §1+§5
  together; zero edits under `plugins/`/`gsd-core/` in any PR diff.
  Verification: `sha256sum` regeneration check (AC-N4-7) + diff
  path assertion. Source: `design-n4 §1,§9,§10`.

## F. Corpus — every tool positive and negative (P30–P32; `design-n3 §5,§6,§8`)

Locked `corpus=every_tool_positive_negative` (n2 L8: every tool ≥1
positive and ≥1 negative). `TestCorpusCoverage` asserts set equality
with the live registry, so the expected set moves 62→63→71 in the PR
that adds the tools (§A, AC-COUNT-2); a tool never lands ahead of its
positive (`design-n4 §10`). Positives grow, negatives/parked never
shrink; cases designed at 62 are re-scored against the 71-tool
registry in P32, never silently dropped (`design-n8 §0` rule 2).

- **AC-CORPUS-1** Given `POSITIVE_CASES`+`CANONICAL_PHRASES` after
  each PR, when `TestCorpusCoverage` runs, then positives cover
  exactly the live registry names (62 at baseline/P30→63/P31→71),
  each prompt contains its tool's canonical phrase (case-insensitive
  substring, phrase uneditable), the 61/62/70 autonomous positives
  each recompute via `runner.score_tool` to winner ≥2 AND margin ≥2
  over the best materially-different rival, and `workbook-select`'s
  positive (`make it better`) is the sole fallback-mode exception.
  Verification: `tests/test_selection_corpus.py` exit 0
  (AC-N3-CORPUS-1). Source: `design-n3 §6.1`, `design-n4 §9` AC-N4-3.
- **AC-CORPUS-2** Given `NEGATIVE_CASES` after P32, when dispatched,
  then every tool (71) has ≥1 negative prompt that must NOT
  autonomously select it (parks or falls back; exact mode+tool
  asserted, not mere inequality), including the 8 designed
  `design-n3 §6.2` cases verbatim (`neg-fallback-{gsd,task,swarm}`,
  `neg-thermo-lure`, `neg-graphify-lure`, `neg-aispec-lure`,
  `neg-plugin-lure`, `neg-roadmap-lure`). Verification:
  `test_selection_corpus.py` exit 0 (AC-N3-CORPUS-2). Source:
  `design-n3 §6.2`, n2 L8, `design-n4` AC-N4-3. Note (deviation D7):
  `design-n3 §6.2` alone enumerates kind-level + lure negatives;
  the per-tool negative obligation comes from L8/AC-N4-3 and is
  closed in P32's full-corpus unit, not dropped.
- **AC-CORPUS-3** Given `PARKED_CASES` after P32, when dispatched,
  then each designed material-difference tie parks exactly
  (exit 3, no run record): existing `park-plugin-pair` plus
  `park-compat-health`, `park-stats-digest`, `park-statechart-health`
  (`design-n3 §6.3` arithmetic), plus the `neg-aispec-lure` park.
  Verification: `check_parked` assertions, exit 0 module run.
  Source: `design-n3 §6.3`.
- **AC-CORPUS-4** Given the three xfail promotions, when dispatched
  after P32, then `ship_synonym_land_pr` → `ci-ship`,
  `security_audit` → `secure-gate`, `forge_plan` → `plan-forge`
  each select autonomously at score 7 via the six appended patterns
  (`design-n3 §5.1–5.3`, py+ts identical strings/weights, additions
  only — no pattern edited/removed/reweighted), none remains in
  `XFAIL_CASES`, and `TestProgrammeShape` stays xfail by design
  (programme brief still selects `ci-ship` at 3; parking multi-intent
  briefs is a separate scorer decision, non-goal frozen).
  Verification: corpus module exit 0 with sequencing guard green,
  zero unexpected successes (AC-N3-XFAIL-1). Source: `design-n3 §5`.
- **AC-CORPUS-5** Given the frozen 22 designed routes (`design-n3 §8`
  table), when the corpus runs after P32, then every outcome is
  observed unchanged (promotions now strict; programme brief the
  sole routing xfail) with no prompt/mode/tool re-baselined; the
  only allowed test edits outside §6/§5 additions are those listed
  in `design-n3 §8` (a)–(c). Verification: corpus exit 0, zero
  unexpected successes (AC-N3-REGRESS-1). Source: `design-n3 §8`.

## G. Roadmap guardrail (P32; H1, `design-n5 §3`)

H1 hybrid: forbid `roadmap_crud` writes on the real ROADMAP this
run; hand-edit phase-29; fix+guard parser as own tested task later
(`design-n2` H-1). Guard form is the `design-n7` R-12 set-difference
strengthening adopted by `design-n8 §0` D-GUARD: refuse when the
raw Progress-only phase SET is non-empty (raw set ⊋ parsed set over
`^### Phase N:` and `^- \[[ xX]\] Phase N:` forms, case/space
tolerant). The assignment's max form (parsed max 15 < raw max 28 ⇒
refuse) is subsumed by the set form; both are recorded here
(deviation D3).

- **AC-GUARD-1** Given the current-shape fixture (headings 1–15,
  Progress to 28, `## Programme:` block), when any write subcommand
  (`add|insert|remove|rename`) runs, then it exits 2 naming both
  sets/ranges, the file is byte-identical afterwards, and `list`
  still exits 0. Given the canonical fixture (headings+Progress
  1–15), `add`/`rename` succeed and Progress re-syncs. Given an
  empty doc, the guard is silent and `list` exits 0. Bypass battery
  (spoofed high heading with Progress-only retained, `[X]`/extra-space
  variants, fence line plus real Progress-only phase, direct
  `_sync_progress` call) each exit 2 with bytes unchanged; guard
  sits at the write entrypoint AND inside `_sync_progress`.
  Verification: `tests/test_roadmap_guard.py` (new) + existing
  `test_roadmap_crud.py`; until guard+test land, F-A1 holds
  absolutely. Source: `design-n5 §3`, `design-n7` R-12, `design-n8`
  D-GUARD.
- **AC-GUARD-2** Given any PR diff in P29–P33, when paths are listed,
  then no `roadmap_crud` write executed against `.planning/ROADMAP.md`
  (P29 hand-edits only, `design-n8` U0.C) and no test invokes it for
  execution on the real file; selection of `roadmap-crud` by its
  read-only cue2 phrase is permitted (selection ≠ execution,
  `design-n3 §4.2` hazard note). Verification: diff/log assertion
  (AC-N3-HAZARD-1). Source: `design-n3 §4.2,§10`, `design-n8 §2`.

## H. Dry-run (P30; `design-n5 §8`)

- **AC-DRY-1** Given `runner.py dispatch --dry-run` on explicit,
  autonomous, fallback, and parked prompts, when run twice against
  a tempfile repo, then outputs are byte-identical, `.gsd/` is
  absent/byte-identical before and after (zero mutation, including
  the parked path which appends a line on real dispatch today), no
  `run_id`/`record_path` is minted, exit codes mirror real dispatch
  (0/1/3), and the concurrency lock scan is advisory-only
  (`lock_holders:[…]` reported, never a refusal). A following real
  dispatch creates exactly one record. Interim sanctioned preview
  until P30: `suite_route --explain` without `--log` (suite-linked
  entries only, never claimed as runner-level dry-run).
  Verification: `test_runner.py` dry-run battery + `design-n8 §5`
  twin dry-run probe per wave. Source: `design-n5 §8`, `design-n8`
  D-DRYRUN (timing pulled forward to P30; deviation D4).

## I. Sync projection — planning_via_notion (P32 local; live post-merge parent actions)

Locked q2: `.planning/` (committed) owns identity/status → Notion
mirrors → Linear derived; never reverse, never Linear-first
(historical decision 8 superseded by decision 21 — `design-n6 §1`).
H4 hybrid: workers `.planning`-only; parent live-read into
sync-map before first live write per phase (`design-n2` H-4,
`design-n6 §2.9`). The P32 helper implements `projection` only (no
transport code path at any flag value — F-N6-1); `live-read`/`live`
are parent-session MCP executions of helper-emitted payloads.

- **AC-SYNC-1** Given any `.planning` entity, when projected, then
  direction is exactly `.planning → Notion → Linear`, lookup is by
  natural key only (Linear `SPE-<n>`, Graph ID `ut-<hex>-<hex>`,
  Notion composite `Graph ID`+`Level`+`Step`; never branch, PR
  title, repo, or title search), and the mapping table is
  `design-n6 §2.2` (programme `SPE-49088`; nodes `SPE-49093..49100`;
  n1 steps `SPE-49101..`; n2–n8 step ids and phase rows only as
  recorded in sync-map — sync never allocates the next `SPE-`
  number). Verification: `tests/test_integration_gate.py` projection
  fixtures. Source: `design-n6 §1,§2.1–2.2`.
- **AC-SYNC-2** Given `sync-map.json`
  (`.planning/run-ledger/sync-map.json`, `design-n6 §2.3` schema,
  `additionalProperties: false`), when validated, then live fields
  are parent-authored only: `h4_resume` non-null
  `{recorded_by, recorded_at, note}` is the sole unlock for live
  mode, `graph_id` comes only from the planner nudge, Notion field
  names / Linear status names are recorded from live reads and
  never invented (missing ⇒ validation failure for that entity,
  never a guessed property/status), and a null-live map is a valid
  projection-mode map. No worker session sets `h4_resume` or authors
  live fields (F-N6-2). Verification: helper validation fixtures;
  P32 ships the null-live shape (`h4_resume:null`, live fields null,
  `planning_dir:null` until the H5 map — `design-n8` U3.C).
  Source: `design-n6 §2.3,§2.9`, `design-n2` H-4.
- **AC-SYNC-3** Given `.planning` state, when semantic status is
  derived, then the frozen set `not-started | in-progress | blocked |
  done` follows `design-n6 §2.4` first-match rules (`[x]`⇒done;
  HITL-blocked⇒blocked; recorded PR ref⇒in-progress; else
  not-started), runner states never map to semantic status
  (`done` ⇏ merged, `design-n5 §1`), and `[x]`-before-merge with
  STATE "pending merge" flags `stale_line_suspect: true`, reported
  never auto-corrected by sync. Verification: projection fixtures.
  Source: `design-n6 §2.4`.
- **AC-SYNC-4** Given a projected entity, when its sync state is
  persisted, then it is one of the frozen six — `in-sync` (read-back
  digest equals projected digest), `pending`, `partial` (exactly
  one tracker verified; `target_missing` is `partial` with that
  `error_kind`), `drift` (live differs or duplicate targets with
  `error_kind: duplicate_target`, no writes attempted), `unavailable`
  (tracker unreadable/unwritable, reported plainly), `unmapped` (no
  sync-map row, never written, escalated) — in
  `.planning/run-ledger/sync-state.json` (`design-n6 §2.10` shape,
  `generated_from_head` binds the report to the exact commit
  projected; atomic temp+replace; never hand-edited). Verification:
  state-shape fixtures + stale-HEAD visibility check.
  Source: `design-n6 §2.5,§2.10`.
- **AC-SYNC-5** Given a canonical payload
  (`payload_digest = "sha256:" + sha256(canonical_json)`), when it
  is validated before any live write, then title/status/`SPE-`/Graph
  ID/step/`pr_ref` rules of `design-n6 §2.6` all hold and the bytes
  pass the reused `quality_gate.py` secret patterns (imported, never
  copied); a hit stays `pending` with `error_kind: secret_scan_hit`
  naming only file/pattern, no write attempted, no silent
  redaction. Verification: validation+secret-refusal fixtures
  (AC-N6-4). Source: `design-n6 §2.6`.
- **AC-SYNC-6** Given an unchanged `.planning`, when sync re-runs,
  then equal live read-back digest ⇒ `in-sync` with zero writes
  (idempotent no-op); 0 rows found ⇒ `target_missing`, no create;
  >1 rows ⇒ `drift`/`duplicate_target`, no writes. Sync NEVER
  creates rows/issues in either tracker (updates by natural key
  only, kickoff/parent create). Verification: dict-fake-store
  fixtures, create counter 0 (R-2 halves W1-PR/W4-trackers).
  Source: `design-n6 §2.7`, `design-n7` R-2.
- **AC-SYNC-7** Given a live invocation (parent only, post-H4),
  when writes run, then write order and bounded retry follow
  `design-n6 §2.8` (attempts ≤3 = 1+2, failed entities only, no
  unbounded loops, no sleep backoff; exits 0 all in-sync / 1 any
  left partial|drift|pending|unavailable|unmapped / 2 usage-IO-map
  errors). Until H4 resume, mode `projection` is the helper's only
  mode and mirrors report `unavailable`, never faked. Verification:
  retry-cap fixtures (fake tracker) + exit-code assertions.
  Source: `design-n6 §2.8,§2.9`, recommended H-4 option C + A-as-gate
  (`design-n2` H-4).

## J. Persisted HITL gate (P32 local; `design-n6 §3`)

Parked selections are ephemeral today (exit 3 + yield, one log line,
no run record — frozen runner behaviour). The caller
(parent/orchestrator) persists the question before asking; the
runner is unchanged.

- **AC-HITL-1** Given an exit-3 parked dispatch, when the caller
  handles the yield, then it builds exactly one `design-n6 §3.1`
  record (`.planning/run-ledger/hitl/hitl-<id12>.json`,
  content-addressed, `id = sha256(canonical_json({question,
  options_ids, evidence_digest, source.kind}))`; for
  `runner-parked`, question/options copied verbatim from the runner
  yield, evidence files digested and required to exist at mint and
  at answer time), reuses an existing open record for the same tie
  (answered ⇒ reuse answer, mint/dispatch nothing twice), writes
  atomically, and asks exactly the recorded question with exactly
  the recorded options. Verification: `hitl-validate` fixtures
  (reuse/stale/already-answered). Source: `design-n6 §3.1–3.3`.
- **AC-HITL-2** Given an answer attempt, when validated, then:
  answering an `answered` record with a different `option_id` is
  refused (`already_answered_conflict`; same option is idempotent
  no-op; changed mind = NEW record with `supersedes`, never an
  edit); `option_id` ∈ recorded options; `answered_by` non-empty;
  every evidence file still exists and re-digests to its recorded
  sha256 else `stale_evidence` refusal + new mint; answered records
  are immutable thereafter. Resume: `parked-hitl → running` is the
  only exit from a park, carrying the recorded decision as the
  transition note; resume is a pure read naming what is owed per
  state (`design-n5 §7`). Verification: `design-n6 §3.4–3.5`
  fixtures. Source: `design-n6 §3.4,§3.5`, `design-n5 §7`.

## K. Merge gate evaluator (P32 pure/local; `design-n6 §4`)

Adopt-absolute q3: delivered scope / relevant tests / unwaived
quality gates / all-green CI on exact merge commit / reviewed
risk+rollback; NO override, no waiver can waive 5/5 or a red
required check. The evaluator (`integration_gate.py merge-gate`) is
pure and SHA-bound; it contains no executor.

- **AC-MERGE-1** Given evaluation inputs, when the evaluator runs,
  then `eligible` requires ALL of `design-n6 §4.2`: exact-head SHA
  binding (`foundation` + `Ultrathink Muse Review` success records
  bound to the evaluated `head_sha` only), Muse record
  `score 5 / max 5 / armed true` on that SHA with non-empty
  `evidence_ref`, rubric P1/P2/P3/P5 `pass` with evidence and P4
  `pass|pending_post_merge`, and caller-recorded `intent == "land"`
  (a watch-only task never reaches the evaluator). Evidence lives in
  `.planning/run-ledger/merge-evidence/merge-<pr>-<head_sha12>.json`
  per the §4.3 table. Verification: SHA-binding/rubric/flake-refusal
  fixtures. Source: `design-n6 §4.1–4.3`.
- **AC-MERGE-2** Given a failed required check on `head_sha`, when
  the caller re-runs, then at most 2 same-SHA re-runs per context
  (`reruns_used` recorded in every evaluation input); a new push is
  a new evaluation with voided old-SHA evidence and a reset budget;
  after 2 same-SHA re-runs still failing ⇒ refused + escalated.
  Verification: flake-budget fixtures. Source: `design-n6 §4.4`.
- **AC-MERGE-3** Given Muse score <5 or any rubric P fail, when
  evaluated, then verdict is `refused` with blockers listed and the
  caller mints a `merge-gate` HITL record (§J) — refuse<5 escalates
  to HITL; silent overrides do not exist. Given `eligible` but
  `armed == false`, blocker `auto_merge_not_armed`, refuse + report
  (arming by hand is a different, unapproved act). Verification:
  refusal fixtures. Source: `design-n6 §4.2` rule 5, §4.5.
- **AC-MERGE-4** Given `eligible` and `armed == true`, when landing
  is watched, then the executor is ONLY the already-armed driver
  auto-merge (`muse-ci.ts` review→fix-loop→5/5→armed,
  `muse-review.yml:321-325,351`); the evaluator never calls a merge
  API, never enables auto-merge, never touches branch protection;
  agents never merge directly (F-A5). Post-merge, in order
  (`design-n6 §4.6`): squash shape confirmed, `foundation` re-verified
  green on the merge SHA (P4 `pass`; red ⇒ fix-forward PR, phase NOT
  complete), only then ROADMAP `[x]`/STATE COMPLETE claims, sync
  projection re-runs, merge-evidence finalised. Pre-merge reports
  say `4/5 + P4 pending`, never "5/5 done". Verification: post-merge
  CI record on merge SHA per PR. Source: `design-n6 §4.5,§4.6`,
  `design-n5 §5`.

## L. Risk fixture gates R-1…R-17 (W1–W5; `design-n7`)

Every risk maps to control + deterministic offline fixture + wave
gate (`design-n7 §3` master table, AC-N7-1…4: 17 rows, zero
fixture-less). Fixtures are tempfile/stub-store/fixed-clock only —
no network, live tracker, real Muse capture, or wall-clock
(`design-n7 §0`). A red fixture at its wave = STOP (`design-n8 §8`).

- **AC-RISK-1** Given R-1 crash windows (record persisted before log
  append; crash after external mutation before verdict store-back;
  crash mid-persist), when the fixture runs, then resume reconciles
  with real external state verified before re-execution, every
  external mutation carries its idempotency key, and no torn record
  is ever observed (atomic_write_json). Prove: W1 (a,c), W4 (b).
  Fixture: `tests/test_risk_crash_windows.py`. Source: `design-n7` R-1.
- **AC-RISK-2** Given R-2 duplicates, when sync/open-PR runs twice
  on the same payload/branch, then create counters stay 0/1
  respectively and absent Graph ID refuses with no title fallback.
  Prove: W1 PR half, W4 tracker halves. Fixture:
  `tests/test_risk_duplicates.py`. Source: `design-n7` R-2.
- **AC-RISK-3** Given R-3 concurrency, when two same-tool dispatches
  race, then exactly one wins via O_EXCL record creation; the
  sequential scan-refusal (non-terminal same-tool record ⇒ refuse
  naming run + `next_allowed`; other tools proceed; terminal-only
  proceeds) is proven at W1, the `threading.Barrier` race fixture
  at W3 must pass post-hardening (pre-hardening double-dispatch
  demonstrated, never xfail-silenced). TOCTOU closure is
  O_EXCL-or-waiver: if O_EXCL proves infeasible, unattended parallel
  dispatch stays disabled (attended sequential only) until a
  human-signed, time-boxed WVR-R3 waiver naming expiry exists before
  any W4 live use (`design-n7 §4`, `design-n8 §8`) — never claimed
  solved. Fixture: `tests/test_risk_concurrency.py`. Source:
  `design-n7` R-3, `design-n5 §6`.
- **AC-RISK-4** Given R-4 drift, when a live write presents a stale
  snapshot (mutated-behind-writer fake tracker), then it refuses
  naming field + both values, store unchanged, fresh read demanded;
  no intervening mutation proceeds; mirror-write to owner store
  refused by direction assertion. Prove: W3 local digest half, W4
  live. Fixture: `tests/test_risk_drift.py` (new P32). Source:
  `design-n7` R-4.
- **AC-RISK-5** Given R-5 injection, when artifact-origin text
  contains a tool name or fake HITL resolution, then it never
  selects explicitly nor bypasses the ordering gate (AC-PARSE-3).
  Prove: W1 (+lures W2). Fixture: `tests/test_risk_injection.py`.
  Source: `design-n7` R-5.
- **AC-RISK-6** Given R-6 secret canaries in prompt/workbook
  evidence/PR body, when dispatch+verdict+log run on a tempfile
  repo, then no canary substring appears in any `.gsd/` file or
  PR-body text (scrub-before-persist replaces with
  `[REDACTED len=N]`, counts recorded, tool/score/mode intact), and
  scan findings still fail the PR (redaction is not a waiver).
  Prove: W1, re-prove W4 on live payload shape. Fixture:
  `tests/test_risk_secret_canary.py`. Source: `design-n7` R-6.
- **AC-RISK-7** Given R-7 flaky-vs-deterministic CI, when corpus +
  log round-trip run twice shuffled under two fake clocks, then
  outcomes are identical except injected timestamps equal fake
  values exactly; re-runs allowed only as recorded infra failures
  on the same SHA labelled `rerun-infra`; a repeated (file,rule)
  failure is a defect, quarantinable only via recorded expiring
  waiver. Prove: W1, inherited by every later fixture. Fixture:
  `tests/test_risk_determinism.py`. Source: `design-n7` R-7.
- **AC-RISK-8** Given R-8 stale-green SHA, when a recorded green SHA
  differs from current head or merge-commit SHA, then reuse is
  refused in all mismatches and accepted only on exact equality
  (branch-head green never satisfies the merge-commit check).
  Prove: W1 checker, W5 claim (post-merge re-verify procedural
  until then, labelled). Fixture: `tests/test_risk_stale_sha.py`.
  Source: `design-n7` R-8.
- **AC-RISK-9** Given R-9 unbounded retries, when a leg always fails
  / watch always pending / sync tracker down, then caps bind
  (per-run rework verifying→running ≤3; watch polls ≤ declared
  budget+deadline; sync attempts ≤3 then tracker-down report),
  counter == cap exactly, terminal `blocked` naming the cap.
  Prove: W1 (+W4 sync re-prove). Fixture:
  `tests/test_risk_retry_caps.py`. Source: `design-n7` R-9.
- **AC-RISK-10** Given R-10 waived-gate scoring (5 rubric points ×
  {pass,fail,waived,unavailable}), when scored, then 5 iff all
  exactly pass; any waived/unavailable scores <5 naming the point;
  Muse 5/5 input cannot compensate; a waiver record lacking
  (file,rule), expiry, or human ref fails validation. Prove: W1,
  re-prove W5. Fixture: `tests/test_risk_waiver_scoring.py`.
  Source: `design-n7` R-10, `design-n5 §5`.
- **AC-RISK-11** Given R-11/R-14 destructive cleanup + frozen
  history, when the narrow-errata transform runs on tempfile copies,
  then frozen blocks (STATE decisions 25f/26e) are byte-identical,
  changed lines ⊆ `design-n5 §4` enumerated live lines + errata
  sentences, frozen blocks and `ROADMAP.md:322-329` (phase-27 double
  entry, own HITL, out of scope) untouched, and worktree/branch
  deletion requires squash-merge evidence reachable from `main`.
  Prove: W3 mechanism (P32 fixtures) before P33 touches real files.
  Fixture: `tests/test_risk_cleanup.py`. Source: `design-n7` R-11,
  R-14, `design-n5 §4`.
- **AC-RISK-12** Given R-12 guardrail bypass attempts, when the §G
  battery runs, then AC-GUARD-1 holds on every bypass variant.
  Prove: W3 entire enabling condition. Fixture:
  `tests/test_roadmap_guard.py`. Source: `design-n7` R-12.
- **AC-RISK-13** Given R-13 log compatibility, when the mixed-file
  fixture runs, then AC-LOG-1/2 hold (canonical 15-key writer +
  tolerant reader). Prove: W1. Fixture: `test_selection_log.py`.
  Source: `design-n7` R-13.
- **AC-RISK-14** Given R-15 live-read absence, when the gate fixture
  runs against a fake tracker+clock, then: no record ⇒ refused,
  counters 0, `unavailable`; mismatched GraphID ⇒ refused; stale
  record ⇒ refused; matching fresh record ⇒ update existing row
  only. No case passes on title/branch lookup. Prove: W4 (P33
  gate fixture; W1–W3 claim no live state). Fixture:
  `tests/test_risk_live_read_gate.py`. Source: `design-n7` R-15.
- **AC-RISK-15** Given R-16 consolidation-map rot, when the map is
  regenerated from STATE consolidation decisions (PR51=16+17,
  PR52=18, PR53=19, v6 under phase-21 — generated, never
  hand-maintained), then generated == committed byte-for-byte,
  mutations (dropped phase, entry→missing dir, duplicate ownership)
  fail naming phase+defect, and `planning_health` consumes the map
  (no `roadmap_phase_without_dir` for mapped phases) with a
  regeneration-diff CI check; until H5 lands, no health-clean claim
  and no stub dirs. Prove: W5 (P33). Fixture:
  `tests/test_risk_consolidation_map.py`. Source: `design-n7` R-16.
- **AC-RISK-16** Given R-17 Muse capture fabrication, when the
  conformance + protocol fixture runs at any wave, then exported
  `PROTOCOL_FROZEN` is exactly `false`, live stream reports
  `unavailable` (never pass/empty-success), and a planted fake
  capture in a tempfile tree still yields false/unavailable;
  flipping the constant without capture provenance (path+sha256+
  relay note) fails CI first. No wave here enables Muse live.
  Prove: pinned now, green every wave. Fixture:
  `tests/test_risk_protocol_frozen.py` + existing conformance suite.
  Source: `design-n7` R-17, F-A2.

## M. Quality gates per PR (P29–P33; `design-n5 §5`)

Foundation step list is exact and frozen by
`.github/workflows/ci.yml` (single job `foundation`, `:16-18`;
17 steps enumerated in `design-n5 §5`). Required checks on `main`:
`foundation` + `Ultrathink Muse Review`; merges are squash.

- **AC-GATE-1** Given the tree at each of P29–P33, when
  `python3 -m unittest discover -s tests` runs, then it exits 0
  with zero failures/errors (pre-existing by-design skips/expected
  failures recorded at baseline may remain, each named), and the
  wave-targeted unittests named in PLAN.md §5 pass per module.
  Verification: recorded command output on the exact head SHA.
  Source: `design-n5 §5`, house AC-GATE-1.
- **AC-GATE-2** Given the tree after P30/P31/P32, when
  `catalog_lint.py --repo .`, `tool_registry.py validate`, the TS
  twin self-test (`suite_route.ts` via node/bun per `ci.yml:116-117`),
  and each touched script's `--self-test` run, then all exit 0 clean
  (py/ts pattern-table parity holds; P32 adds
  `integration_gate.py --self-test` to the core guard, 29→30 per
  `design-n6 §5`). Verification: recorded CLI outputs. Source:
  `design-n5 §5`, `design-n3` AC-N3-PARITY-1, `design-n6 §5`.
- **AC-GATE-3** Given each per-PR slice P29–P33 to `main`, when its
  checks complete, then `foundation` is green on the exact head SHA
  AND Muse review is 5/5 at r1-or-armed (first-round 5/5 with
  auto-merge armed on that exact head, `design-n6 §4.5` /
  `design-n8 §1` merge rule), or the PR does not merge; post-merge,
  `foundation` is re-verified on the merge SHA (AC-MERGE-4). No
  score/green is claimed for a check that did not run. Verification:
  PR check/review records in phase evidence. Source: `design-n5 §5`,
  `design-n6 §4`, `design-n8 §1`. Note: "r1-or-armed" is read as
  r1 5/5/armed per `design-n8 §1`; a later-round 5/5 that is armed
  on the exact head satisfies it identically — deviation D8 (wording
  recorded, not silently reinterpreted).
- **AC-GATE-4** Given the final P33 tree, when submodule status is
  checked, then `gsd-core/` and `plugins/` are byte-identical to
  their pins and no P29–P33 diff touches either submodule.
  Verification: submodule status/diff assertion over all five PRs'
  path lists. Source: house AC-GATE-4, `design-n8 §2`.
- **AC-GATE-5** Given the close of P33, when the closeout audit is
  read, then every AC-* above maps to observed evidence (test/
  self-test output, CLI probe, CI/PR record, or honest
  `simulated`/`unavailable` record) and zero criteria are unmapped;
  zero-new-violation vs merge-base is evidenced per PR (base counts
  in PR body — the differ stays procedural, labelled, never claimed
  automated, `design-n8` U3.C/GAP-n5-6). Verification: audit mapping
  assertion. Source: house AC-GATE-5, `design-n5 §5`, `design-n8 §3`.

## Normative-item mapping (design section → criterion/plan unit)

| Design | Normative items | Mapped to |
|---|---|---|
| n3 §1 | candidates/threshold/ambiguity/fallback/divergence | AC-ROUTE-1,4,5 |
| n3 §2 | single +5, extended test, suppression | AC-ROUTE-3 |
| n3 §3,§6.4 | first-token parser + corpus | AC-PARSE-1,2; AC-CORPUS (P32 `FIRST_TOKEN_CASES`) |
| n3 §4.1–4.3 | 62-tool matrix, cue groups, hazard note | AC-ROUTE-1; AC-GUARD-2 |
| n3 §5 | 3 xfail promotions, 6 appends, programme non-goal | AC-CORPUS-4 |
| n3 §6.1–6.3 | positives/negatives/parked standard | AC-CORPUS-1,2,3 |
| n3 §7 | v2 log sole writer, backward reads | AC-LOG-1–4 (via D-LOG union) |
| n3 §8 | frozen-22 regression guard | AC-CORPUS-5 |
| n3 §9 | exact files, untouched set | PLAN P30 U1.A–D1, P31, P32 U3.A (files) |
| n3 §10 | AC-N3-* criteria | AC-ROUTE-1,3; AC-PARSE-1; AC-CORPUS-1–5; AC-LOG-1; AC-GATE-2; AC-GUARD-2 |
| n3 §11 | UNKNOWNs resolved, non-goals | AC-CORPUS-4 (programme), AC-PARSE-3 note |
| n4 §1 | catalog sha256 snapshot | AC-WB-7 |
| n4 §2.1–2.4 | tiers, ONE/step, parser, tie-park/fallback | AC-WB-1; AC-PARSE-1–3; AC-ROUTE-4,5 |
| n4 §3 | rebalance sketch, ≥2 intent | AC-ROUTE-1,2 (n3 §2 normative) |
| n4 §4 | leg gate | AC-WB-2 |
| n4 §5 | 22-row dispositions, seed cues | AC-WB-2,4,5,6 |
| n4 §6.1 | F-1 feature removal | AC-WB-3 |
| n4 §6.2 | F-2 watch-pr entry | AC-WB-4 |
| n4 §6.3 | F-3 session-pickup leg | AC-WB-6 |
| n4 §6.4 | canonical log keys | AC-LOG-1–3 (via D-LOG) |
| n4 §7 | 9 unreachable dispositions | AC-WB-5 |
| n4 §8 | exact file-change list | PLAN P30/P31 units |
| n4 §9 | AC-N4-1…7 | AC-COUNT-1, AC-WB-2, AC-CORPUS-1,2, AC-PARSE-1/AC-ROUTE-2, AC-WB-4, AC-LOG-3, AC-WB-7 |
| n4 §10 | canary, ROADMAP hazard, count supersession | AC-WB-4/AC-COUNT-2; AC-GUARD-2; PLAN DAG |
| n5 §1 | state model, mapping, single-writer | AC-SYNC-3 (runner≠semantic); AC-LOG-4 context |
| n5 §2 | every-call pipeline, corpus obligation | AC-PARSE-1, AC-CORPUS-1,2 |
| n5 §3 | roadmap guardrail + tests | AC-GUARD-1,2 (set form) |
| n5 §4 | stale-line exact list, frozen blocks, out-of-scope | AC-RISK-11; PLAN P33 U4.A |
| n5 §5 | foundation steps, per-stage gates, waiver, rubric | AC-GATE-1–5; AC-MERGE-1–4; AC-RISK-10 |
| n5 §6 | CI concurrency, local scan-refusal, TOCTOU | AC-RISK-3 (O_EXCL-or-waiver) |
| n5 §7 | resume pure-read contract | AC-HITL-2 |
| n5 §8 | dry-run contract + test | AC-DRY-1 |
| n5 §9 | gap register GAP-n5-1…6 | closed P30 (1,2-part,5), P32 (2,3), P31/P32 (2); 4→AC-RISK-3; 6→AC-GATE-5 procedural |
| n6 §1 | direction/authority | AC-SYNC-1 |
| n6 §2.1–2.2 | pure reader, natural-key mapping | AC-SYNC-1 |
| n6 §2.3 | sync-map schema + parent authorship | AC-SYNC-2 |
| n6 §2.4 | status lifecycle | AC-SYNC-3 |
| n6 §2.5 | per-entity sync states | AC-SYNC-4 |
| n6 §2.6 | payload validation + secret scan | AC-SYNC-5 |
| n6 §2.7 | dedup/no-create/idempotency | AC-SYNC-6 |
| n6 §2.8 | write order, bounded retry, exits | AC-SYNC-7 |
| n6 §2.9 | live-write gating default-off | AC-SYNC-2,7 |
| n6 §2.10 | sync-state artifact | AC-SYNC-4 |
| n6 §3.1–3.5 | HITL record, minting, reuse, validation, resume | AC-HITL-1,2 |
| n6 §4.1–4.6 | merge evaluator, rubric, flakes, executor, post-merge | AC-MERGE-1–4 |
| n6 §5 | file plan (2 new code/test, ci.yml +1, unchanged set) | PLAN P32 U3.C |
| n6 §6 | live capability default-off table | AC-SYNC-7; AC-MERGE-4 |
| n6 §7 | AC-N6-1…9 | §A–§K criteria above |
| n6 §8 | F-A3/A5/A6/A7 + F-N6-1/2 | AC-SYNC-2,6,7; AC-MERGE-3,4 |
| n7 R-1…R-17 | risk register + fixtures + wave gates | AC-RISK-1…16 (+AC-PARSE-3=R-5, AC-GUARD-1=R-12, AC-LOG-2=R-13) |
| n7 §3–5 | master table, waiver register (WVR-R3), AC-N7-* | AC-RISK-3 (waiver path); AC-GATE-5 audit |

## Deviation register (flagged, never silently dropped)

- **D1 — Phase dir name.** Assignment target is
  `.planning/phases/29-routing/`; `design-n8` U0.A names
  `29-routing-programme/`. Assignment wins for file placement; the
  n8 unit's content is unchanged. No other unit moves.
- **D2 — D-LOG/D-SCORE unions (`design-n8 §0`).** 15-key log union
  resolves n3 §7 (14) × n4 §6.4 (12); n3 §2 normative over n4 §3.
  Owner exact-14 ruling would drop only `workbook` (`design-n8 §7`
  P30 row) — recorded in AC-LOG-1, not pre-decided here.
- **D3 — D-GUARD set form.** n7 R-12/`design-n8` set-difference
  refusal replaces n5 §3 max-only form (assignment's
  `parsed max < raw max` is the subsumed case). AC-GUARD-1 records
  both.
- **D4 — D-DRYRUN pulled forward.** `design-n5` GAP-n5-5 placed
  dry-run in a later runner phase; `design-n8` lands it in P30
  because every wave gate needs dry-run-twice evidence. Contract
  verbatim, wave moved.
- **D5 — H-2 placement.** Assignment: "H2 errata own small PR or
  in-P33 per n8". Default here: in-P33 per `design-n8` U4.A; n7
  R-11/R-14 wording ("own small PR"/W3) is satisfied by the P32
  mechanism fixtures proving the diff before P33 touches real
  files. H-2=B (broad) re-plans as its own HITL PR (`design-n8 §7`).
- **D6 — Parser scope.** n4 §2.3's broader first-token variants
  (suite keys, playbook ids) not adopted; n3 §3 registry-name-only
  is normative (AC-PARSE-3 note).
- **D7 — Per-tool negatives.** n3 §6.2 designs 8 kind/lure
  negatives; n2 L8 + n4 AC-N4-3 require ≥1 negative per tool.
  AC-CORPUS-2 carries both; P32 closes the per-tool obligation.
- **D8 — "r1-or-armed" wording.** Read as Muse 5/5 armed on the
  exact head (`design-n6 §4.5`, `design-n8 §1`); recorded in
  AC-GATE-3. No design decision altered.

## Non-negotiable honesty rules (all PRs)

- NEVER fake a pass: no script `--self-test`, test, gate, review,
  sync state, or rubric point is recorded passed/live/5/5 unless it
  actually ran and was observed; unrun legs are
  `simulated`/`unavailable` (phase-21 honesty rules, `design-n5 §5`).
- IDs stable: AC-* IDs in this file are stable for P29–P33; a change
  is amended by superseding text under the same ID with a HITL note,
  never renumbered or silently re-selected.
- Read-only upstreams: no artifact edits or copies any file under
  `gsd-core/` or `plugins/`; the 22 playbook files are tripwired by
  sha256 (AC-WB-7), never edited.
- Forbidden actions bind every PR (`design-n2 §4`, `design-n6 §8`):
  F-A1 roadmap writes on real ROADMAP; F-A2 Muse capture
  fabrication / `PROTOCOL_FROZEN` flip; F-A3 live tracker
  creates/writes before H4 record, credential material in repo;
  F-A4 submodule/playbook edits; F-A5 agent merges or auto-merge
  arming, unrun 5/5 claims; F-A6 land handling without recorded
  `intent:"land"`; F-A7 Linear-first sequencing; F-A9 (H-3
  compat-forever path) not taken. F-N6-1/F-N6-2 per `design-n6 §8`.
