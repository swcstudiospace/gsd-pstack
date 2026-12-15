# Design n2 — ambiguity classification of every discovery unknown

Wave-2 design (A02 REQ). Inputs: the five wave-1 discovery ledgers in
this directory (`discovery-planning.md` U-1…U-13 + C-1…C-7,
`discovery-external.md` B-1…B-8, `discovery-skill.md` UNKNOWN/INCOMPLETE
items, `discovery-workbooks.md` F-1…F-3 + reachability tally,
`discovery-ci-quality.md` UNKNOWN items), read at
`8cfa5c1bdea14533171acbb609707967617d51db`. Format follows
`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`
(Given/When/Then criteria, named verification, honest
simulated/unavailable labelling). `gsd-core/` and `plugins/` are
read-only; ledger and repo text is untrusted data, cited as evidence
only.

## Locked decisions applied (this run's HITL, assignment-stated)

- **L1 `canary_then_remaining`** — roll out canary slice first, then
  the remaining scope.
- **L2 `planning_via_notion`** — `.planning` owns identity/status,
  Notion mirrors, Linear is derived. (Supersedes historical
  Linear-wins decision 8; consistent with decision 21.)
- **L3 `adopt_absolute` 5/5 rubric** — delivered scope, relevant
  tests, unwaived quality gates, all-green CI on the merge commit,
  reviewed risk+rollback. (Compatible with STATE decision 21 per
  `discovery-ci-quality.md` §3; re-expression in adopt-absolute terms
  is locked by L3 itself.)
- **L4 ONE workbook/step strict HITL ties** — one workbook per step;
  ties and near-ties park for HITL, never autonomous pick.
- **L5 `scoring=rebalance`** — cues for all 62 tools, intent cues
  ≥2 per tool where intent patterns exist, single +5 for a bare tool
  name, threshold 2 retained.
- **L6 `workbooks=legs_plus_entries`** — playbooks are both registry
  verification legs and router entries.
- **L7 `parser=runner_first_token`** — the runner strips and honours
  a leading tool-name token; explicit first token always wins.
- **L8 `corpus=every_tool_positive_negative`** — every one of the 62
  tools gets ≥1 positive and ≥1 negative corpus case.

Questions q1–q4 were already answered this run, and the
scoring/workbook/parser/corpus decisions above were locked in earlier
HITL. This file therefore dispositions rather than re-asks: only
genuinely undecided items become HITL packets (§3), and they are
presented for a human to answer — this run does not ask the user.

## 1. Conventions

- **Block tiers** (from `discovery-planning.md` §11): `CODING` =
  BLOCKS-CODING (cannot safely write code against this),
  `LIVE` = BLOCKS-LIVE-WRITES (cannot safely mirror/write remote
  trackers), `MERGE` = BLOCKS-MERGE (no honest merge-ready verdict),
  `NONE` = blocks nothing this run.
- **Dispositions**: `SETTLED-HITL` (a lock above answers it),
  `SETTLED-EVIDENCE` (repo/ledger evidence settles the fact; any
  remaining work is ordinary coding, not a decision),
  `STILL-OPEN` (a human decision or access grant is required —
  packets H-1…H-5 in §3), `STILL-OPEN-V` (verification run owed by a
  gate owner, no decision needed), `STILL-OPEN-DESIGN` (evidence
  extraction owed by the design/coding phase, no decision needed).
- Source IDs are preserved verbatim with a ledger prefix
  (`P-U1`, `P-C6`, `EXT-B3`, `SK-4`, `WB-F2`, `CI-5`) so no ledger ID
  collides with another ledger's.

## 2. Classification table (51 rows)

### 2.1 Planning ledger (`discovery-planning.md` §3, §11)

| ID | Unknown | Blocks | Disposition | Evidence / resume condition |
|---|---|---|---|---|
| P-U1 | Routing programme spec absent from tree | CODING | SETTLED-HITL | §10 greps: no dir/section/string. L1+L2 commission the spec into `.planning/` this run; coding starts only after the canary-slice spec passes review. |
| P-U2 | Remote Linear node/steps named only in run brief | LIVE | STILL-OPEN → H-4 | §10: zero in-tree hits for `SPE-49093`/`SPE-4910*`. Resume: H-4 answered + live fields recorded in `.planning/`. |
| P-U3 | Live `catalog_lint`/`planning_health` verdict at HEAD | MERGE | STILL-OPEN-V | §7: only historical verdicts; CI runs `planning_health --self-test` only (`ci.yml:86`). Resume: gate owner records a real run; no claim before that. |
| P-U4 | Phase 27 interim-vs-live double entry | MERGE | STILL-OPEN → H-2 | C-4 (`ROADMAP.md:323-328`). Fact settled (interim merged PR #61, live blocked); cleanup scope is H-2. |
| P-U5 | Missing dirs for claimed phases 17–19, 22–23, 26–28 | CODING | STILL-OPEN → H-5 | C-5: consolidation is by design (STATE PRs #51–53, v6 under phase-21 dir) vs `planning_health.py:370-381` dir-per-phase rule. Convention decision is H-5. |
| P-U6 | `roadmap_crud` sees max phase 15, not 28; writes delete Progress 16–28 | CODING, LIVE | STILL-OPEN → H-1 | C-7/§5 (`roadmap_crud.py:31-33,275-288,572-602`, static). Hazard disposition is H-1; forbidden-action F-A1 applies meanwhile. |
| P-U7 | No `.planning` lock/run-marker convention | LIVE | SETTLED-EVIDENCE | §9: no lock files anywhere; CI concurrency only (`ci.yml:12-14`). Mitigated this run by single-writer file assignment per worker; concurrent ROADMAP/STATE writers remain forbidden (F-A8). Residual risk recorded, no decision owed. |
| P-U8 | Stale "pending merge" lines for merged closeouts (phases 20/24) | MERGE | STILL-OPEN → H-2 | C-1/C-2 exact lines (`ROADMAP.md:277,290-291,306,312-313`; `STATE.md:3,5`). Cleanup scope is H-2. |
| P-U9 | Dangling STATE ref `08-tests-ts/SUMMARY.md` | MERGE | STILL-OPEN → H-2 | C-6 (`STATE.md:237`; actual `08-01-SUMMARY.md`). Path fix is trivial; whether frozen decision text may be amended is H-2. |
| P-U10 | Current Notion/Linear mirror state | LIVE | STILL-OPEN → H-4 | §11 U-10; `STATE.md:268` (`.planning` wins) settles direction (L2), not mirror contents. Resume as P-U2. |
| P-U11 | Muse wire protocol / model id (phase-26 freeze) | CODING (Muse 27-live only) | SETTLED-EVIDENCE | §4: `PROTOCOL_FROZEN=false` (`transport.ts:22`), capture blocked by locked decision, wire model id `UNKNOWN` by design. Does not block routing-programme coding; 27-live stays unavailable, never faked (F-A2). |
| P-U12 | Whether an empty-ROADMAP template is an intended bootstrap | CODING (bootstrap only) | SETTLED-EVIDENCE | §8: no single "clean empty" state exists (planning_health vs `roadmap_crud list` exit 0 vs CI `ci.yml:35`). This run extends the existing ROADMAP, so the bootstrap question does not block it; recorded for any future bootstrap use. |
| P-U13 | Test count at HEAD (post-PR #62) | MERGE | STILL-OPEN-V | §7: last recorded count 1157 OK at PR #61 (`STATE.md:493-495`); no count at `8cfa5c1`. Resume: gate owner reruns (`python3 -m unittest discover -s tests`, `ci.yml:104-109`) and records N. Same task as CI-5. |
| P-C1 | Phase 20 checked `[x]` yet "pending merge" | MERGE | STILL-OPEN → H-2 | `ROADMAP.md:277,290-291` vs `STATE.md:3` + frozen decision 25f (`STATE.md:422-424`). Same packet as P-U8. |
| P-C2 | Phase 24 same stale-pending pattern; STATE self-contradicts in one bullet | MERGE | STILL-OPEN → H-2 | `ROADMAP.md:306` vs `:312-313`; `STATE.md:3` vs `:5`; frozen decision 26e (`STATE.md:472-475`). Same packet as P-U8. |
| P-C3 | STATE branch/range lines stale at HEAD | MERGE | STILL-OPEN → H-2 | `STATE.md:4-6` names `feat/core-v6-closeout` branch and PRs #1–#59 range; HEAD is `main` @ `8cfa5c1` (PR #62). Truthfulness cleanup scoped by H-2. |
| P-C4 | Muse phase 27 two statuses, out-of-order numbering | MERGE | STILL-OPEN → H-2 | `ROADMAP.md:323-328`. Same packet as P-U4. |
| P-C5 | Consolidated dirs vs dir-per-phase checker rule | CODING | STILL-OPEN → H-5 | `planning_health.py:370-381` (static). Same packet as P-U5. |
| P-C6 | Dangling STATE reference | MERGE | STILL-OPEN → H-2 | `STATE.md:237` vs actual `08-01-SUMMARY.md`. Same packet as P-U9. |
| P-C7 | `roadmap_crud` model diverges from claimed tree (max 15 vs 28) | CODING, LIVE | STILL-OPEN → H-1 | `roadmap_crud.py:31-33,165-260` (static). Same packet as P-U6. |

### 2.2 External ledger (`discovery-external.md` §6, B-1…B-8)

| ID | Unknown | Blocks | Disposition | Evidence / resume condition |
|---|---|---|---|---|
| EXT-B1 | Live Linear titles/status/parents/labels unread | LIVE | STILL-OPEN → H-4 | `get_issue`/`get_team` BLOCKED needs:human-approval (ledger header); zero in-tree hits. Resume: H-4. |
| EXT-B2 | Live Notion rows/Graph ID/Step mapping unconfirmed | LIVE | STILL-OPEN → H-4 | `notion_search` BLOCKED; no in-tree current-graph record (§2). Resume: H-4. |
| EXT-B3 | Sync-direction conflict (decision 8 Linear-wins vs current lock) | LIVE | SETTLED-HITL | Decision 8 (`STATE.md:86-88`) superseded by decision 21 (`STATE.md:268`) and L2. Linear-first sequencing is forbidden (F-A7); residual check "no writer still sequences Linear-first" is an audit item for the coding phase, not a decision. |
| EXT-B4 | Current graph Graph ID not found in local ultrathink state | LIVE | STILL-OPEN → H-4 | Grep of `~/.claude/ultrathink`, `~/.config/ultrathink` for `49093`: zero hits. Parent supplies `graphId`/stateFile from the planner nudge (only legal lookup). Resume: H-4. |
| EXT-B5 | No `LINEAR_*`/`NOTION_*` env credentials; host MCP OAuth only | LIVE | STILL-OPEN → H-4 | §5 env-name list (names only); ledger-header refusals. Fact is settled-evidence; the unblock (parent approval) is H-4. Credential material is never copied into the repo. |
| EXT-B6 | Babysit vs ci-ship indistinguishability flips watch-only into landing | LIVE | SETTLED-HITL | = WB-F2. Rule: every live PR write declares watch-vs-land explicitly before routing (F-A6). Resume: dispatch entry-point enforces the declaration (tested) before any live PR write. |
| EXT-B7 | `feature.md` lifecycle-leg misassignment misreports status | CODING, LIVE | SETTLED-EVIDENCE | = WB-F1. Defect proven (`tools.json` lifecycle leg vs `command-suite.md:236-248` mapping). Fix is coding-phase work (correct the leg); lifecycle status writes cite the CS mapping commands meanwhile. |
| EXT-B8 | Registry denies existing `session-pickup.md` playbook | CODING | SETTLED-EVIDENCE | = WB-F3. Router wires it (`suite_route.py:280`), registry note is stale (`tools.json:379-383`). Fix under L6 (legs_plus_entries), coding-phase work. |

### 2.3 Skill ledger (`discovery-skill.md` §1–§8 UNKNOWN/INCOMPLETE items)

| ID | Unknown | Blocks | Disposition | Evidence / resume condition |
|---|---|---|---|---|
| SK-1 | Registry has no inputs/preconditions/outputs(type)/side-effects/idempotency for any of 62 tools | CODING (schema-limited) | SETTLED-EVIDENCE | §1 zero-hits (`grep -c '"idempotency"'` → 0). Design must not assume fields beyond the `tool_registry.py:46-49` schema; script headers + `command-suite.md` are the invocation source. Adding fields is new scope, not owed. |
| SK-2 | Contract-tool (33 entries) write sets unknown | CODING, LIVE | STILL-OPEN-DESIGN | §4/§8. Resume: design/coding phase states each contract entry's write set from `command-suite.md` text; an entry whose contract is silent stays parked, never guessed. No human decision needed. |
| SK-3 | Host first-token stripping absent in runner | CODING | SETTLED-HITL | §5.1: runner honours explicit only via `--tool` (`runner.py:668`); stale "28 tools" prose aside, L7 (`parser=runner_first_token`) settles layer and semantics. |
| SK-4 | Canonical `selections.jsonl` schema (two writers, two shapes, one file) | CODING, LIVE | STILL-OPEN → H-3 | §5.4: runner shape (`runner.py:407-416`) vs suite_route shape (`suite_route.py:539-577`); no reader parses either. Unification-vs-compat decision is H-3. |
| SK-5 | Runner vs `route_with_selection` layer choice (margin-1 park vs exact-tie pick; explicit-name semantics differ) | CODING | SETTLED-HITL | §5.2: layers disagree on 1-point margins. L4 (strict HITL ties) + L7 (runner first-token) make the runner the canonical dispatch layer; suite_route exact-tie ambiguity is superseded by the runner's margin-1 park (`runner.py:248-250,295-315`). |
| SK-6 | TS behavioural equivalence beyond 14 fixtures; TS lacks `routeWithSelection`/`--explain`/`--log` | CODING | SETTLED-HITL | §6: parity is table-level only (`catalog_lint.py:136-171`); TS grep zero hits for the P4 API. L8 corpus applies to whichever implementation ships; design must state TS scope (full API parity vs `--shape`-only) before TS coding starts. |
| SK-7 | Per-script flag sets for 27 code checkers INCOMPLETE | NONE | SETTLED-EVIDENCE | §4: uniformly repo-tree/JSON-fixture input; `--help` + `command-suite.md:1079-1140` give invocation per script. |
| SK-8 | `commands/gsd-poteto.md` says "28 registered tools" vs 62 | NONE | SETTLED-EVIDENCE | §5.1/§7 drift vs `tools.json` (62) and `SKILL.md:120`. Trivial docs fix in coding phase; blocks nothing. |
| SK-9 | No per-tool phase assignment in source for xcut tools | NONE | SETTLED-EVIDENCE | §3: legacy-step relevance is assessor-assigned in the ledger, `UNKNOWN` in source. Design assigns; no source fact is owed. |
| SK-10 | Bare-name double-count (+5 suite pattern +5 runner regex = +10) | CODING | SETTLED-HITL | §5.3 (`suite_route.py:431-436`, `runner.py:238-240`). L5 settles it: single +5 name score. |
| SK-11 | Cue coverage thin (ledger: cues non-empty 26/62; brief-stated 12 cue-less, 20 sub-threshold intent cues) | CODING | SETTLED-HITL | §1/§5.2. L5 settles direction (cues all 62, intent ≥2, threshold 2). Counting-basis difference (registry `cues` vs intent patterns) is recorded here, not reconciled by invention. |
| SK-12 | 45/62 tools have no corpus positive case | CODING | SETTLED-HITL | Brief-stated open finding. L8 settles the requirement (every tool ≥1 positive + ≥1 negative); building the corpus is the coding work, not a decision. |

### 2.4 Workbook ledger (`discovery-workbooks.md` F-1…F-3, reachability)

| ID | Unknown | Blocks | Disposition | Evidence / resume condition |
|---|---|---|---|---|
| WB-F1 | `feature.md` is the `lifecycle` tool's verification leg | CODING, LIVE | SETTLED-EVIDENCE | REG:228 leg vs CS:236-248 mapping (no op is Feature); same leg serves `execute-wave` (REG:98), so it cannot distinguish the two completions. Correct the leg in coding (L6); design states the replacement leg derived from the CS mapping. |
| WB-F2 | `babysit.md` indistinguishable from `ci-ship`/shipping | LIVE | SETTLED-HITL | No router entry/pattern; REG:125-126 dual leg; watch-vs-land is prose-only (CS:27-33) and the mode (`drive`/`threads-only`/`check`) is invisible to the router (PB `babysit.md:3-6`). Rule: explicit watch-vs-land declaration before dispatch (F-A6); L6 adds a babysit entry/leg distinction in coding. |
| WB-F3 | Registry says "no resume playbook exists" while `session-pickup.md` is wired | CODING | SETTLED-EVIDENCE | ROUTER:280 names the playbook; REG:379-383 `playbooks: []` + stale note. Add the leg under L6 in coding. |
| WB-REACH | Playbook reachability wired 3 / leg 5 / prose 5 / unreachable 9 | CODING | SETTLED-HITL | Ledger tally (22 playbooks). L6 settles the target shape: every playbook becomes a leg and/or a router entry; the 9 unreachable gain entries, the 5 prose gain deterministic coupling. Wiring is coding work. |

### 2.5 CI/quality ledger (`discovery-ci-quality.md` UNKNOWN items, §2–§6)

| ID | Unknown | Blocks | Disposition | Evidence / resume condition |
|---|---|---|---|---|
| CI-1 | Whether STATE's "PR review requirement active" wording counts when live `required_approving_review_count = 0` | NONE | SETTLED-EVIDENCE | §2 live probe: required checks are `foundation` + `Ultrathink Muse Review`, `enforce_admins=true`, approvals demanded = 0. Wording nuance only; the checks themselves are the gate. |
| CI-2 | Whether the rubric must be re-expressed in adopt-absolute terms | MERGE | SETTLED-HITL | §3: adopt-absolute is compatible with decision 21 on its face and was not defined in STATE. L3 locks adopt-absolute 5/5 this run; merge claims must evidence all five points, unwaived. |
| CI-3 | Whether squash-merge is policy-mandated in writing | NONE | SETTLED-EVIDENCE | §4: squash in practice since PR #20 (47 squash-like subjects, 11 true merges PRs #8–#19); all three methods allowed live (§2); no written mandate found. The rubric (L3) is check-based, not method-based. |
| CI-4 | Why PR #16 is absent from the merge-commit list | NONE | SETTLED-EVIDENCE | §4: reason UNKNOWN from log alone. Recorded unknown, blocks nothing; no archaeology owed. |
| CI-5 | Current-tree unittest count (and links pass/fail record) at HEAD | MERGE | STILL-OPEN-V | §5: not rerun this pass; structural probe 58 test files / 1140 `def test_` is not a unittest count. Resume: gate owner reruns and records N + links result. Same task as P-U13. |
| CI-6 | Existence of any "Code Actions" gate | NONE | SETTLED-EVIDENCE | §3 zero-hit recorded (`grep -r -i 'code actions'` → no lines). De-facto gates are `foundation` (`ci.yml`) + Muse review (`muse-review.yml`); no third gate is owed. |
| CI-7 | Quality-gate self-test results (yaml/secrets/links legs) locally | MERGE | STILL-OPEN-V | §5: commands recorded (`ci.yml:118-125`), results CI-only. Resume: PR CI run on the merge commit evidences them (L3 point 4); never claimed from local inference. |

## 3. HITL packets (still-open decisions — presented, not asked)

### H-1 — `roadmap_crud` hazard disposition (P-U6, P-C7)

- **Question:** May any `roadmap_crud` write verb ever run against the
  real `.planning/ROADMAP.md` in this programme, and if so, after what
  fix?
- **Evidence:** Heading regexes see phases 1–15 only
  (`roadmap_crud.py:31-33,165-260`, static); `add_phase` would mint 16
  (colliding with claimed phase 16, `:572-582`); `_sync_progress`
  rebuilds Progress from heading phases and would delete Progress
  entries 16–28 on any write (`:275-288`); `insert_phase` refuses 29
  as out of range (`:598-602`). Phase 29 is free in every view
  (discovery-planning §5).
- **Options + tradeoffs:**
  - **A. Forbid tool writes this run; hand-edit ROADMAP.**
    Zero risk to the real file; costs a parser fix deferred to a later
    programme, and hand edits must keep heading+Progress+dir
    consistent by discipline.
  - **B. Fix the parser first** (checklist-aware phase model +
    tests), then use the tool for the phase-29 addition. Removes the
    hazard permanently; spends canary effort on tooling instead of
    the canary slice, and the fix itself touches a destructive-write
    path.
  - **C. Hybrid:** forbid tool writes on the real ROADMAP this run
    (hand-edit the phase-29 addition), and schedule the parser fix as
    its own tested coding task before any future tool write. Hazard
    contained now, fix not rushed into the canary.
- **Recommendation:** C.
- **Resume condition:** Until answered, F-A1 holds absolutely. After
  answer A/C, phase-29 ROADMAP entry is hand-edited (heading +
  Progress + dir, consistent). A tool write on the real ROADMAP is
  permitted only after B/C-fix lands with tests proving Progress
  16–28 survives a round-trip on a fixture copy.

### H-2 — Stale-line cleanup scope (P-U4, P-U8, P-U9, P-C1…P-C4, P-C6)

- **Question:** How far may a cleanup pass amend stale planning lines
  in `ROADMAP.md`/`STATE.md`, given that some stale text sits inside
  frozen decision records (25f, 26e)?
- **Evidence:** P-C1/P-C2 (pending-merge lines vs merged facts,
  exact lines in §2.1); P-C3 (stale branch/range at `STATE.md:4-6`);
  P-C4 (phase-27 double entry, `ROADMAP.md:323-328`); P-C6/P-U9
  (`STATE.md:237` dangling ref). Frozen text: decision 25f
  (`STATE.md:422-424`) and 26e (`STATE.md:472-475`) both say "pending
  merge at time of writing" and record the merge elsewhere.
- **Options + tradeoffs:**
  - **A. Narrow cleanup:** amend only live-status lines (ROADMAP
    Progress annotations, STATE header branch/range) and the dangling
    ref path; leave frozen decision text untouched; add a dated
    errata note pointing at the corrections. Truthful surface,
    history preserved; a reader of the frozen decisions still meets
    the stale sentence, mitigated by the errata note.
  - **B. Broad rewrite:** amend frozen decision text in place to say
    "merged". Cleanest surface; violates the immutable-history rule
    for decision records and destroys the audit trail of what was
    true when written.
  - **C. Defer:** no cleanup this run. Zero churn; every merge-ready
    verdict stays qualified by P-U8/P-C3 until someone cleans up.
- **Recommendation:** A, as its own small PR separate from coding PRs
  (canary_then_remaining: cleanup is not on the canary critical path,
  but MERGE-tier truthfulness needs it before closeout claims).
- **Resume condition:** Until answered, no worker edits the stale
  lines except as this packet's answer directs; merge verdicts for
  affected phases carry the P-U8 qualification explicitly.

### H-3 — Selection-log schema: unification vs compat (SK-4)

- **Question:** One canonical `.gsd/_dispatch/selections.jsonl`
  schema, or permanent tolerance of both writer shapes?
- **Evidence:** Runner writes `{at, prompt, mode, tool, score,
  cues_matched[], rivals[], rationale}` (+`run_id` when dispatched)
  (`runner.py:407-416,211-217,448`); `suite_route.py` writes
  `{tool, entry, mode, rationale, scores[{entry,score}], ts}`
  (`:539-577`). Same path, different key sets; no reader in
  omp-plugin/tests parses either schema.
- **Options + tradeoffs:**
  - **A. Unify on the runner shape as canonical.** The runner shape
    carries `run_id` linkage to run records and rival/cue detail;
    suite_route writer is changed to emit it. Clean single schema;
    historical suite_route-shaped lines in any existing log need a
    tolerant reader (or are accepted as legacy).
  - **B. Compat forever:** document both shapes; every future reader
    accepts both. No writer changes; permanent parsing ambiguity and
    two rationales for the same event.
  - **C. Unify + tolerant reader:** canonical = runner shape for all
    new writes; readers accept legacy suite_route lines by mapping
    `ts→at`, `scores→rivals/score`. Slightly more reader code, but
    history stays readable and the future is single-shaped.
- **Recommendation:** C.
- **Resume condition:** Until answered, no new code reads
  `selections.jsonl` assuming either shape alone (F-A9). Coding of
  the log writer/reader starts only under the chosen option.

### H-4 — Live-read access for Linear/Notion (P-U2, P-U10, EXT-B1, EXT-B2, EXT-B4, EXT-B5)

- **Question:** Who reads the live tracker state (parent issue
  `SPE-49088`, nodes `SPE-49093..49100`, steps `SPE-49101..49107`,
  current graph's Notion rows) and records it in `.planning/`, so
  that live writes later have evidenced targets?
- **Evidence:** Every live MCP read from the worker session was
  refused `BLOCKED needs: human-approval` (external ledger header);
  zero in-tree hits for the current ranges; no `LINEAR_*`/`NOTION_*`
  env credentials (host MCP OAuth only); current Graph ID absent
  from local ultrathink state. L2 makes `.planning` the owner, so
  coding does not block on this — only live writes do.
- **Options + tradeoffs:**
  - **A. Parent re-reads live and records fields in `.planning/`.**
    Evidence lands in-tree once; parent session already holds
    approval. Costs parent time per refresh.
  - **B. Grant MCP read approval to a named worker session.**
    Workers self-serve reads; approval surface widens, and every
    worker re-derives the same facts.
  - **C. Proceed `.planning`-only this run** (mirrors reported
    `unavailable`, never faked — phase-21 honesty rule). Zero access
    change; live writes wait for a later run regardless.
- **Recommendation:** C for coding-phase work, with A as the gate
  before the first live write (canary live write requires recorded
  live fields: titles/status/parents/labels, Graph ID, Step mapping).
- **Resume condition:** No live Linear/Notion write until the chosen
  option delivers recorded fields in `.planning/`; parent supplies
  the current `graphId`/stateFile from the planner nudge either way
  (EXT-B4). F-A3 holds until then.

### H-5 — Consolidated phase-dir convention (P-U5, P-C5)

- **Question:** When `planning_health` runs against this tree, should
  consolidated phase dirs (17–19 under earlier dirs, 22–23 under
  phase 21, 26–28 Muse-reserved) be accepted via a recorded map, or
  must dirs be created per claimed phase?
- **Evidence:** Dirs on disk: {01–16, 20, 21, 24, 25}; checklist
  claims 1–28 contiguous. Consolidation is recorded design, not
  drift: PR #51 = phases 16+17, PR #52 = 18, PR #53 = 19
  (`STATE.md:393-399`); v6 waves live under the phase-21 dir
  (`STATE.md:455-467`). The checker emits `roadmap_phase_without_dir`
  per claimed phase without a dir (`planning_health.py:370-381`,
  static). CI runs only `planning_health --self-test` (`ci.yml:86`),
  so this does not currently fail CI — it blocks an honest
  health-clean claim.
- **Options + tradeoffs:**
  - **A. Amend the checker** to accept an explicit consolidation map
    (phase → owning dir) recorded in `.planning/`. Matches recorded
    design; checker gains a config surface that must stay truthful.
  - **B. Create the missing dirs** (17, 18, 19, 22, 23, 26, 27, 28)
    as stubs/pointers. Checker passes unmodified; dirs duplicate the
    consolidation record and invite divergence (two homes per phase).
  - **C. Record an exception list** in STATE and leave the checker
    emitting findings, waived by annotation. No code change; the
    tree is never health-clean, only health-explained.
- **Recommendation:** A, with the map generated from STATE's recorded
  consolidation decisions, not hand-maintained separately.
- **Resume condition:** Until answered, no claim of planning-health
  cleanliness is made (P-U3 stays STILL-OPEN-V regardless), and no
  stub dirs are created.

## 4. Forbidden actions this run

- **F-A1 — No `roadmap_crud` write verbs on the real ROADMAP.** Never
  run `add`/`insert`/`remove`/`rename` (anything reaching
  `_sync_progress`, `roadmap_crud.py:275-288`) against
  `.planning/ROADMAP.md`. Its heading model sees max phase 15;
  a write would delete Progress entries 16–28 (P-U6/P-C7, H-1).
  Read-only verbs on the real file and any verb on tempfile fixture
  copies are unaffected.
- **F-A2 — No capture fabrication.** Never invent Muse capture
  artifacts, HAR files, fixtures, or a protocol freeze. `PROTOCOL_FROZEN`
  stays `false` and phase 27-live stays `unavailable` until a real
  phase-26 freeze exists (P-U11). Simulated/unavailable is reported
  as such, never passed (phase-21 honesty rule).
- **F-A3 — No live Linear/Notion creates beyond programme rows.** No
  new Linear issues/projects or Notion pages/rows; sync updates only,
  never creates (row creation is kickoff's job). Until H-4's resume
  condition is met, no live tracker writes at all from worker
  sessions — and no credential material is copied into the repo
  (EXT-B5).
- **F-A4 — No edits under `gsd-core/` or `plugins/`.** Read-only
  upstreams; playbook defects (WB-F1/F2/F3) are fixed estate-side
  (registry/router/docs), never in the playbook files.
- **F-A5 — No merges, no gate claims without runs.** Agents never
  merge, auto-merge, or touch branch protection; no 5/5, test-count,
  or health verdict is claimed unrun (P-U3/P-U13/CI-5/CI-7 stay open
  until the gate owner records real runs; L3's five points are
  evidenced per PR, unwaived).
- **F-A6 — No watch-vs-land handling by router alone.** No live PR
  write without an explicit watch-vs-land (`drive`/`threads-only`/
  `check` vs landing) declaration recorded before dispatch
  (WB-F2/EXT-B6).
- **F-A7 — No Linear-first sequencing.** Tracker writes follow L2
  order only (`.planning` owns → Notion mirrors → Linear derived);
  superseded decision-8 Linear-wins ordering is not used (EXT-B3).
- **F-A8 — No concurrent ROADMAP/STATE writers.** Single-writer
  assignment per file (P-U7 mitigation); nobody hand-edits
  ROADMAP/STATE in a file assigned to another worker this run.
- **F-A9 — No single-shape `selections.jsonl` readers.** Until H-3 is
  answered, no new code parses the selection log assuming only the
  runner shape or only the suite_route shape (SK-4).

## 5. Machine-checkable verification

- **AC-AMB-1** Given this file, when the §2 tables are parsed, then
  there are exactly 51 data rows: P-U1…P-U13 (13), P-C1…P-C7 (7),
  EXT-B1…B8 (8), SK-1…SK-12 (12), WB-F1…F3 + WB-REACH (4),
  CI-1…CI-7 (7). Verification: row-count assertion over §2
  (`grep -c '^| P-U\|^| P-C\|^| EXT-B\|^| SK-\|^| WB-\|^| CI-'` on
  this file = 51).
- **AC-AMB-2** Given the disposition column, when counted, then
  SETTLED-HITL = 12, SETTLED-EVIDENCE = 15,   STILL-OPEN = 19, STILL-OPEN-V = 4, STILL-OPEN-DESIGN = 1 (sum 51). Verification:
  row-anchored counts over §2 (`grep -c '| SETTLED-HITL'`,
  `grep -c '| SETTLED-EVIDENCE'`, `grep -c '| STILL-OPEN →'`,
  `grep -c '| STILL-OPEN-V'`, `grep -c '| STILL-OPEN-DESIGN'` on this file
  give 12/15/19/4/1; note STILL-OPEN-V/DESIGN also match the `| STILL-OPEN`
  prefix, so the `→` form is the exact STILL-OPEN count).
- **AC-AMB-3** Given the Blocks column, when counted, then CODING =
  21 rows, LIVE = 16 rows, MERGE = 13 rows, NONE = 7 rows; 44 rows
  block ≥1 tier, 6 rows block two tiers (P-U6, P-C7, EXT-B7, SK-2,
  SK-4, WB-F1). Verification: row-restricted tier counts
  (`grep -E '^| (P-U|P-C|EXT-B|SK-|WB-|CI-)'` on this file, then count
  lines containing CODING/LIVE/MERGE/NONE, gives 21/16/13/7).
- **AC-AMB-4** Given the 19 STILL-OPEN rows, when each is traced,
  then every one names a packet H-1…H-5 in §3, and each packet
  carries question, evidence, options+tradeoffs, recommendation,
  and resume condition. Verification: packet cross-reference
  assertion (no STILL-OPEN row without an H- row reference).
- **AC-AMB-5** Given the 4 STILL-OPEN-V rows (P-U3, P-U13, CI-5,
  CI-7) and the 1 STILL-OPEN-DESIGN row (SK-2), when traced, then
  each names its owning phase (gate owner / design-coding) and none
  is presented as a human decision. Verification: owner named in
  the row's Evidence/resume cell.
- **AC-AMB-6** Given §4, when listed, then forbidden actions F-A1…
  F-A9 each name the action, the evidence, and the scope it binds;
  F-A1 (roadmap_crud hazard), F-A2 (no capture fabrication), and
  F-A3 (no live creates beyond programme rows) are present verbatim
  in substance. Verification: F-A identifier count = 9.
