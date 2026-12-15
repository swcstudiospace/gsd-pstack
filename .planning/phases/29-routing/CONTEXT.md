# Phase 29 — Routing (canary) — CONTEXT

Commissioning + discovery digest for phase 29. Source of truth is
`.planning/run-ledger/` (12 files: `discovery-{skill,workbooks,external,planning,ci-quality}`
+ `design-{n2..n8}`). Every headline below cites a ledger file and
section; nothing is re-derived or invented here. Where the ledgers
record a fact as live-unverified, this file says so.

## 1. Commissioning

- Repo `/root/src/repos/gsd-pstack`, branch `feat/routing-v7-spec` off
  `main` @ `8cfa5c1` (commissioning brief). Phase 29 is the canary
  slice of the routing programme; the Muse programme (phases 25–28)
  is separate and blocked (see §4.12).
- Rollout order is locked: canary slice first, then the remaining
  scope (`canary_then_remaining`, kickoff q1, §3).
- This phase's ground truth is the five wave-1 discovery ledgers at
  `8cfa5c1`; wave-2/3/4 design freezes (`design-n2`…`design-n8`) build
  on them and are cited only where they record a lock or a finding.

## 2. Ground truth at `8cfa5c1`

| Fact | Value | Evidence |
|---|---|---|
| HEAD | `8cfa5c1bdea14533171acbb609707967617d51db` on branch `main` | `discovery-planning.md` header (§1 file map context) |
| Registry size | 62 tools (`tools.json`, `jq '.tools\|length'`) | `discovery-planning.md` §1; `discovery-skill.md` §1 |
| Suite entries | 24 rows = 23 real entries + `fallback`; 24 suite-linked tools (incl. `workbook-select` → `fallback`), 38 null-suite tools, 61 scored candidates (62 − `workbook-select`) | `discovery-skill.md` §2; `design-n8-plan.md` §0 |
| `suite_route.py` sha256 | `ef1d5416…` (prefix as recorded) | `discovery-skill.md` §7; `discovery-ci-quality.md` §6 |
| `runner.py` sha256 | `a10cf962…` | `discovery-skill.md` §7; `discovery-ci-quality.md` §6 |
| `tools.json` sha256 | `3ea0eabe…` | `discovery-skill.md` §7; `discovery-ci-quality.md` §6 |
| `.planning/STATE.md` sha256 | `e4d2b74b…` (503 lines) | `discovery-planning.md` §1/§3; `discovery-skill.md` §7 |
| `.planning/ROADMAP.md` sha256 | `47433f56…135123878` (329 lines) | `discovery-planning.md` §1/§2; `discovery-skill.md` §7 |
| `ci.yml` / `muse-review.yml` sha256 | `be4f8747…` / `e5ef70ac…` | `discovery-ci-quality.md` §6 |
| Drift vs parent baseline | none in the listed files at discovery end | `discovery-skill.md` §7; `discovery-ci-quality.md` §6; `discovery-planning.md` header |

Full hashes are recorded only as prefixes in the ledgers (except HEAD
and the ROADMAP suffix above); no fuller value is asserted here.

## 3. Locked HITL decisions (verbatim)

Recorded in lock order: phase-A locks first, then kickoff q1–q4, then
the n2 packets H1–H5. The ledgers record this order but no calendar
dates for the locks (`design-n2-ambiguities.md`, "Locked decisions
applied" + intro: phase-A scoring/workbook/parser/corpus decisions
were "locked in earlier HITL"; "Questions q1–q4 were already answered
this run"). No date is invented here.

### 3.1 Phase A (earlier HITL)

- `scoring=rebalance` (12 cue-less get cues, 20 intent cues >=2,
  single +5 name, threshold 2) — `design-n2-ambiguities.md` L5;
  `design-n3-routing.md` header.
- `workbooks=legs_plus_entries` — `design-n2-ambiguities.md` L6.
- `parser=runner_first_token` — `design-n2-ambiguities.md` L7;
  `design-n3-routing.md` header.
- `corpus=every_tool_positive_negative` — `design-n2-ambiguities.md`
  L8.

### 3.2 Kickoff q1–q4 (already answered this run)

- q1 `canary_then_remaining` — roll out canary slice first, then the
  remaining scope. `design-n2-ambiguities.md` L1.
- q2 `planning_via_notion` — `.planning` owns identity/status; Notion
  mirrors; Linear derived; no bidirectional writes.
  `design-n2-ambiguities.md` L2 (supersedes historical Linear-wins
  decision 8; consistent with decision 21).
- q3 `adopt_absolute` 5-point rubric (delivered scope / relevant
  tests / unwaived quality gates / all-green CI on exact merge
  commit / reviewed risk+rollback; NO override).
  `design-n2-ambiguities.md` L3; `discovery-ci-quality.md` §3
  records adopt-absolute as compatible with STATE decision 21 on its
  face and not previously defined in STATE.
- q4 default ONE workbook/step strict HITL ties — one workbook per
  step; ties and near-ties park for HITL, never autonomous pick.
  `design-n2-ambiguities.md` L4.

### 3.3 n2 packets H1–H5 (wave-2 HITL packets)

Packet text, options and resume conditions are in
`design-n2-ambiguities.md` §3. Status note: the packets were
presented for a human to answer (`design-n2-ambiguities.md` intro);
`design-n6-sync-merge.md` §0 and `design-n8-plan.md` header record
the defaults below as assumed pending owner HITL. They are recorded
here verbatim as commissioned; any owner answer differing from a
default reopens only the section named in `design-n6-sync-merge.md` §0.

- H1 hybrid (forbid roadmap_crud writes on real ROADMAP this run;
  hand-edit phase-29; fix+guard parser as own tested task later) —
  `design-n2-ambiguities.md` H-1, option C (recommended there).
- H2 narrow_errata (live-status lines + dangling ref only; frozen
  decisions untouched + dated errata; own small PR) —
  `design-n2-ambiguities.md` H-2, option A (recommended there, as its
  own small PR separate from coding PRs).
- H3 canonical_tolerant (runner shape canonical, tolerant legacy
  reader) — `design-n2-ambiguities.md` H-3; `design-n7-risks.md` §0
  deviation (a): canonical = runner shape extended with
  `entry,workbook,scores`, reader still tolerant (R-13).
- H4 hybrid (workers `.planning`-only; parent live-read into
  sync-map before first live write per phase) —
  `design-n2-ambiguities.md` H-4, option C for coding with A as the
  gate before the first live write.
- H5 checker_map (planning_health accepts generated consolidation
  map) — `design-n2-ambiguities.md` H-5, option A (map generated from
  STATE's recorded consolidation decisions).

## 4. Headline findings (distilled from the ledgers)

1. **12 cue-less tools.** 12 of 62 tools have no cue at all;
   `design-n3-routing.md` §4.3 gives each two new intent cues.
   Ledger basis: `design-n2-ambiguities.md` SK-11 (brief-stated
   12 cue-less, 20 sub-threshold intent cues; registry `cues`
   non-empty for only 26/62 per `discovery-skill.md` §1 — counting
   basis difference recorded in SK-11, not reconciled by invention).
2. **20 sub-threshold intent cues.** 20 tools carry intent cues below
   the threshold of 2; lock L5/`scoring=rebalance` requires intent
   cues ≥2 where intent patterns exist, threshold 2 retained.
   `design-n2-ambiguities.md` SK-11 + L5; `design-n3-routing.md` §4.2
   (the weak-20).
3. **45/62 tools have no corpus positive case.** Every tool must gain
   ≥1 positive and ≥1 negative case under L8
   `corpus=every_tool_positive_negative`. `design-n2-ambiguities.md`
   SK-12 (brief-stated open finding; requirement settled, corpus
   build is coding work).
4. **No parser.** Host first-token stripping is absent in the runner:
   the runner honours an explicit tool only via `--tool`
   (`runner.py:668`); lock L7 `parser=runner_first_token` settles
   layer and semantics. `discovery-skill.md` §5.1;
   `design-n2-ambiguities.md` SK-3.
5. **Dual log schemas.** One file, two writer shapes, no reader:
   runner writes `{at, prompt, mode, tool, score, cues_matched[],
   rivals[], rationale}` (+`run_id` when dispatched)
   (`runner.py:407-416`); `suite_route.py` writes `{tool, entry,
   mode, rationale, scores[{entry,score}], ts}` (`:539-577`).
   `discovery-skill.md` §5.4; `design-n2-ambiguities.md` SK-4 + H-3.
6. **Playbook reachability: wired 3 / leg 5 / prose 5 / unreachable 9**
   (22 playbooks; strongest-mechanism verdicts per
   `discovery-workbooks.md`, "Reachability verdicts — definitions";
   tally restated in `design-n2-ambiguities.md` WB-REACH). Strictly,
   the unreachable set is empty — workbook-routing prose reaches all
   22; the verdict records that no deterministic Omp mechanism
   reaches the 9.
7. **`feature.md` misassignment.** The `lifecycle` tool's registry
   verification leg is the Feature build playbook (`tools.json:228`),
   but the command-suite lifecycle mapping (`CS:236-248`) maps
   lifecycle ops to `gsd-progress`/`gsd-stats`/`gsd-autonomous`/
   `gsd-resume-work`/`gsd-audit-milestone`/`gsd-help` — no op is
   Feature. `discovery-workbooks.md` F-1; `design-n2-ambiguities.md`
   WB-F1/EXT-B7.
8. **Babysit split → `watch-pr` new entry.** No babysit router entry
   exists; watch-vs-land is prose-only (`CS:27-33`, `WR:35`) and the
   babysit mode (`drive`/`threads-only`/`check`) is invisible to the
   router. `discovery-workbooks.md` F-2. Freeze decision: a new
   suite entry `watch-pr` (not a `ci-ship` sub-mode), sole leg
   `babysit.md`, canary-first. `design-n4-workbooks.md` §6.2;
   `design-n8-plan.md` §0/P30.
9. **`roadmap_crud` hazard.** Heading regexes see phases 1–15 only
   (`roadmap_crud.py:31-33`); tool-visible max phase is 15 vs claimed
   max 28, and any write's `_sync_progress` (`:275-288`) would delete
   Progress entries 16–28. `discovery-planning.md` C-7/U-6 (§5
   phase-29 collision check); forbidden action F-A1 in
   `design-n2-ambiguities.md` §4. Phase 29 itself is free in every
   view.
10. **Stale lines.** Phases 20/24 closeouts are checked `[x]` yet say
    "pending merge at time of writing" against merged facts in the
    same files; STATE branch/range lines are stale at HEAD.
    `discovery-planning.md` C-1, C-2, C-3 (U-8); cleanup scope is
    H2/narrow_errata (§3.3).
11. **Muse programme separate + blocked.** `PROTOCOL_FROZEN =
    false` (`omp-plugin/providers/muse-app/transport.ts:22`); phase
    26 is a hard gate, phase 27-live stays unavailable, and the
    interim phase-27 skeleton must not be read as "phase 27 done".
    It does not block routing-programme coding at 29+.
    `discovery-planning.md` §4 + U-11; `design-n2-ambiguities.md`
    P-U11 + F-A2.

Forbidden actions carried into this phase are F-A1…F-A9 in
`design-n2-ambiguities.md` §4 (no `roadmap_crud` writes on the real
ROADMAP, no capture fabrication, no live creates beyond programme
rows, no edits under `gsd-core/`/`plugins/`, no merges or unrun gate
claims, no router-only watch-vs-land, no Linear-first sequencing, no
concurrent ROADMAP/STATE writers, no single-shape `selections.jsonl`
readers). `gsd-core/` and `plugins/` are read-only.

## 5. Tracking

All current-programme tracker identifiers below are
assignment-stated and live-unverified: every live MCP read from the
discovery worker session was refused `BLOCKED needs: human-approval`,
and no `SPE-49093`/`SPE-4910*` string occurs in-tree
(`discovery-external.md` header + §1.2; corroborated in
`discovery-planning.md` §10). No titles, statuses, labels, parents or
assignees are asserted for any of them.

| Item | Value | Evidence |
|---|---|---|
| Programme parent | `SPE-49088` | `discovery-external.md` §1.2 (assignment-stated, live-unverified) |
| Programme subs | `SPE-49089..SPE-49092` | commissioning brief (not in any ledger; live-unverified) |
| Ultrathink graph | `ut-814f705aee`; node issues `SPE-49093..SPE-49100` (8 nodes; `SPE-49093` = n1) | graph id: commissioning brief (ledger: current Graph ID absent from local ultrathink state, EXT-B4 in `discovery-external.md` §6 / `design-n2-ambiguities.md`); nodes: `discovery-external.md` §1.2, `design-n2-ambiguities.md` H-4 |
| Step sub-issues | `SPE-49101..SPE-49156` | commissioning brief (full-graph range; live-unverified). The external ledger records only the n1 subset: `SPE-49101..SPE-49107` (7 steps under `SPE-49093`) — `discovery-external.md` §1.2, `design-n2-ambiguities.md` H-4 |
| Team / workspace | team key `SPE` ("Spectrum Web Co"), workspace `swcstudio` | `discovery-external.md` §1.1 (STATE:219, 287-288; local config identifier only) |
| Notion datasource | `collection://be3418f0-d2d8-411b-8677-fa8a95ee63be`; rows keyed by (`Graph ID`, `Level` ∈ {Task, Sub-Issue}, `Step`); kickoff creates rows, sync never does | `discovery-external.md` §2 + §4 |
| Notion programme pages | current-programme rows **unverified-remote** (`notion_search` BLOCKED); historical pages only in-tree (v2/v4 `432bc1a0…`, v4 graph `435bc1a0…`, v5 `436bc1a0…`; v6 + Muse pages named only, no URL recorded) | `discovery-external.md` §2 |

Tracking direction is locked by q2/H4 (§3): `.planning` owns
identity/status, Notion mirrors, Linear is derived, no bidirectional
writes; live writes wait for the H4 resume condition (parent
live-read recorded in `.planning/` before the first live write per
phase).

## 6. How to use this file

- n1 discovery verdicts, baseline commands and the contradiction list
  are summarised in the sibling `SUMMARY-discovery.md`.
- Design freezes build on these locks: `design-n3-routing.md`
  (routing), `design-n4-workbooks.md` (22 playbooks, 9 new entries),
  `design-n5-loop-gates.md` (loop/gates), `design-n6-sync-merge.md`
  (sync/merge), `design-n7-risks.md` (R-1…R-17 fixtures),
  `design-n8-plan.md` (sequenced plan P29…P33). This CONTEXT file
  commissions; it does not re-freeze any of them.
