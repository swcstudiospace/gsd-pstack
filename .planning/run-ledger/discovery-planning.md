# Discovery ledger — planning tree (n1.7 index)

Structural validation of `.planning/` at HEAD
`8cfa5c1bdea14533171acbb609707967617d51db` (branch `main`, read via
`git branch --show-current` + `git log --oneline -8`). Read-only pass:
no test suites, gates, linters, or formatters were run (per assignment);
every "would emit / would mint" claim below is a static inference from
the cited source lines, marked as such. Repo and external text is
treated as untrusted data. Digests re-read this pass match the parent
brief baseline exactly:

| File | sha256 (prefix) | Lines |
|---|---|---|
| `.planning/STATE.md` | `e4d2b74b…` | 503 |
| `.planning/ROADMAP.md` | `47433f56…` | 329 |
| `.planning/PROJECT.md` | (509 B, read whole) | 10 |
| `omp-plugin/registry/tools.json` | `3ea0eabe…` | — |
| `omp-plugin/scripts/suite_route.py` | `ef1d5416…` | 656 |
| `omp-plugin/scripts/runner.py` | `a10cf962…` | 723 |

Labels used in §10: `BLOCKS-CODING` (cannot safely write code against
this), `BLOCKS-LIVE-WRITES` (cannot safely mirror/write remote
trackers), `BLOCKS-MERGE` (a merge-ready verdict cannot be honestly
issued). Unknown classes: `missing`, `malformed`, `conflicting`,
`inaccessible`, `unverifiable-remote`.

## 1. Ledger file map (inputs to this index)

| Path | Role in this ledger | Notes |
|---|---|---|
| `.planning/ROADMAP.md` | Milestone/phase claims v1–v6 + Muse programme | 329 lines; see §2 |
| `.planning/STATE.md` | Status truth + decisions 1–27 + landing records | 503 lines; see §3 |
| `.planning/PROJECT.md` | Goal/non-goals (10 lines, read whole) | No phase/milestone claims |
| `.planning/phases/01-*` … `16-core-v5` | Per-phase PLAN/SUMMARY/VERIFICATION/CONTEXT (01–15); CONTEXT/PLAN/REQUIREMENTS (16) | Dirs present: 01–16 contiguous prefix |
| `.planning/phases/20-core-v5-closeout/` | `AUDIT.md` only | Closeout dir for consolidated v5 |
| `.planning/phases/21-core-v6-subcommands/` | CONTEXT/PLAN/REQUIREMENTS/AUDIT-EVIDENCE | Covers phases 21–23 |
| `.planning/phases/24-core-v6-closeout/` | `AUDIT.md` only | Closeout dir for v6 |
| `.planning/phases/25-muse-provider/` | CONTEXT/PLAN/PROTOCOL/REQUIREMENTS | Muse spec (phases 25–28 planned here) |
| `.planning/audit/` | `CLOSEOUT-AUDIT.md`, `PROGRAMME-AUDIT.md`, `v4-candidates-{gsdcore,plugins,livelegs}.md`, `drills/` | Historical audit evidence; drills hold run records, not locks |
| `.planning/run-ledger/` | **This file is its first entry** (dir was empty at read) | No pre-existing ledger entries |
| `.github/workflows/ci.yml` | `foundation` job definition (156 lines) | §7 baseline pointers |
| `omp-plugin/scripts/roadmap_crud.py` (1052 lines) | ROADMAP parser/editor | §2, §5, §8 |
| `omp-plugin/scripts/planning_health.py` (843 lines) | Read-only planning-tree health check | §3 (C-5/C-6), §8 |
| `omp-plugin/registry/tools.json` | `programme="gsd-poteto Core upgrade (P-SPE-19), Phase 4 registry (SPE-47135)"`, `registry_version=1`, `.tools\|length = 62` (jq read) | §7 |
| `omp-plugin/providers/muse-app/transport.ts` | `PROTOCOL_FROZEN: boolean = false` at `:22` | §4 live-transport state |

## 2. ROADMAP parse — milestones, phases, and the heading gap

`## Milestone` headings (grep `^## ` on ROADMAP.md):

| Line | Heading | Phases claimed | `### Phase` headings? |
|---|---|---|---|
| 3 | `## Milestone v1: gsd-poteto` | 1–5 (Progress :9–13) | Yes — :15,25,35,44,54 |
| 63 | `## Milestone v2: Core Quality` | 6–9 (Progress :80–83) | Yes — :85,102,117,131 |
| 144 | `## Milestone v3: Core upgrade closeout (P-SPE-19 remediation)` | 10–11 (Progress :153–154) | Yes — :156,170 |
| 182 | `## Milestone v4: GSD-Core/Cursor crossover expansion` | 12–15 (Progress :199–202) | Yes — :208,222,235,249 |
| 263 | `## Milestone v5: Core (phases 16–20)` | 16–20 (Progress :273–277) | **No** — checklist only |
| 293 | `## Milestone v6: Subcommands (phases 21–24)` | 21–24 (Progress :303–306) | **No** — checklist only |
| 315 | `## Programme: Muse provider (phases 25–28) — IN PROGRESS, BLOCKED` | 25–28 (Progress :322–329) | **No** — checklist only, and not a `Milestone` heading |

Facts established by grep (`^### Phase`, `^## `):

- `### Phase N:` headings exist **only for phases 1–15**. Phases 16–28
  exist in ROADMAP solely as `- [x]/[ ] Phase N:` Progress lines.
- There is **no routing-programme section**: no `## Milestone v7`, no
  `## Programme: …Routing…`, no Phase ≥29 line anywhere in
  `.planning/` (grep `routing programme|Routing` hits only the older
  agent-autonomous-routing decisions, e.g. STATE.md:80,140). The
  routing programme is absent from the local tree yet — see U-1/U-2.
- Progress lists are monotonic in phase number **except** the Muse
  block, where Phase 27 (interim) precedes Phase 26 (:322–329) and
  Phase 27 appears **twice** (`[x] … (interim)` :323–325 and
  `[ ] Phase 27 (live)` :328). See C-4.
- The Muse block is a `Programme:` heading, not `Milestone:`.
  `roadmap_crud.py:31` matches only `^## Milestone\s+`, so a
  `## Programme:` section is swallowed as body/intro text of the
  preceding milestone by that parser (parse loop stops only at
  Milestone/Phase headings, `roadmap_crud.py:176–190`). A routing
  programme written in the same style would inherit the same
  invisibility. See C-7.

## 3. STATE cross-check — contradictions (exact file:line)

| ID | Contradiction | Evidence (file:line) |
|---|---|---|
| C-1 | Phase 20 / v5 closeout: checked `[x]` yet "pending merge"; STATE header says the v5 closeout PR **merged** | `ROADMAP.md:277` `[x] Phase 20 … (pending merge at time of writing…)`; `ROADMAP.md:290-291` "The closeout PR is pending merge at time of writing — not yet merged." vs `STATE.md:3` "v5 … COMPLETE (… + v5 closeout PR merged — see decision 25)". Root cause frozen in `STATE.md:422-424` (decision 25f, "pending merge at time of writing"), never amended after the merge it records. |
| C-2 | Phase 24 / v6 closeout: same stale-pending pattern, and STATE contradicts **itself in one bullet** | `ROADMAP.md:306` `[x] Phase 24 … (pending merge at time of writing…)` vs `ROADMAP.md:312-313` "Phase-24 closeout PR #59 merged `46e176b` (Muse 5/5 round 1, foundation green)"; `STATE.md:3` "v6 COMPLETE (… + this closeout PR pending …)" vs `STATE.md:5` "PR #59 phase 24 closeout `46e176b`" as merged, and the frozen `STATE.md:472-475` (decision 26e, "the closeout PR itself is pending merge at time of writing"). |
| C-3 | STATE branch/range lines are stale at HEAD | `STATE.md:6` "Branch: `feat/core-v6-closeout` (this closeout PR)" — current branch is `main` at `8cfa5c1`. `STATE.md:5` summary range "PRs #1–#59 merged" omits PR #60/#61 named merged in the same bullet and PR #62, which is HEAD itself (`8cfa5c1 docs(muse): interim STATE decision 27 … (#62)`). `STATE.md:4` session anchor likewise still names the v6-closeout branch off `ad0d00b`. |
| C-4 | Muse Phase 27 has two statuses and out-of-order numbering | `ROADMAP.md:323-325` `- [x] Phase 27 (interim): pre-freeze extension skeleton … (PR #61)` listed **before** `ROADMAP.md:326` `- [ ] Phase 26 … BLOCKED`, while `ROADMAP.md:328` carries `- [ ] Phase 27 (live)`. One phase number, two Progress entries, opposite check states. |
| C-5 | Consolidated phase dirs conflict with the health-checker's dir-per-phase rule | ROADMAP claims phases 1–28 (checklist union), but dirs exist only for {01–16, 20, 21, 24, 25} (`ls .planning/phases/`). Missing dirs: **17, 18, 19, 22, 23, 26, 27, 28**. Consolidation is by design in STATE (PR #51 = phases 16+17, PR #52 = 18, PR #53 = 19 — `STATE.md:393-399`; v6 waves under phase-21 dir — `STATE.md:455-467`), yet `planning_health.py:370-381` (static read) emits `roadmap_phase_without_dir` for every checklist phase without a dir when the ROADMAP parses. The tree cannot be planning-health-clean under both conventions at once. *(Static inference; the checker was not run this pass.)* |
| C-6 | Dangling STATE reference | `STATE.md:237` cites `.planning/phases/08-tests-ts/SUMMARY.md`; the actual file is `.planning/phases/08-tests-ts/08-01-SUMMARY.md` (dir listing read). By `planning_health`'s STATE-ref rules (`planning_health.py:156-166` parser; `missing_state_ref` code :146) this would fire as a dangling ref. *(Static inference.)* All other unique `.planning/…` refs in STATE.md resolved on disk except the glob `.planning/audit/v4-candidates-*.md` (`STATE.md:270`), which the checker explicitly skips as a placeholder token. |
| C-7 | `roadmap_crud` model diverges from the claimed tree (see §5/§8) | Heading regexes `roadmap_crud.py:31-33`; phase status is derived only from heading phases + Progress match (`roadmap_crud.py:165-260` parse). Tool-visible max phase = **15**, claimed max = **28**. |

Minor (not a contradiction): `STATE.md:3` marks "v3 **COMPLETE**" with
no phase citation, where sibling milestones cite ranges
(`ROADMAP.md:153-154` supplies phases 10–11).

Stale-`pending` sweep (grep `pending`, both files): the only hits are
C-1/C-2 above plus `STATE.md:127` ("DE-SCOPED pending inventory
retrieval", decision 17 context, historical and superseded by
decision 18, `STATE.md:140`ff) — no other live pending lines.

## 4. Muse programme (phases 25–28) — state and dependencies

| Phase | ROADMAP state | Evidence |
|---|---|---|
| 25 Spec + protocol ledger | `[x]` done | `ROADMAP.md:322` PR #60 merged `5848bf5`; `STATE.md:490-493` (Muse 5/5 r1 @`0aea063`). Dir `.planning/phases/25-muse-provider/` = CONTEXT/PLAN/PROTOCOL/REQUIREMENTS (read/listed). |
| 26 Capture + protocol freeze | `[ ]` **BLOCKED** | `ROADMAP.md:326-327`; `STATE.md:495-501` "no browser relay, no `$DISPLAY`, no HAR … owned headless Chrome is an empty profile"; unblock = owner relay+login, HAR drop, or X session (`CONTEXT.md` capture-blocker section, :144ff per grep). Wire model id remains `UNKNOWN` by locked decision (`STATE.md:486-488`). |
| 27 Extension + mocked tests | `[x]` **interim only** / `[ ]` live | Interim skeleton PR #61 merged `b7ece4a` (`ROADMAP.md:323-325`, `STATE.md:493-495`); live transport still gated: `PROTOCOL_FROZEN = false` (`omp-plugin/providers/muse-app/transport.ts:22`), stream reports `unavailable`. |
| 28 Install/docs/smoke/closeout | `[ ]` not started | `ROADMAP.md:329`; entry requires phase 27 merged (`.planning/phases/25-muse-provider/PLAN.md`, Phase 28 section). |

Dependency chain (`25-muse-provider/PLAN.md`): strict B-after-A DAG
25 → 26 → 27 → 28 (:25, :32). The load-bearing edge is 26→27:
phase 27 transport/stream mapping consumes **only** the merged
phase-26 `PROTOCOL.md` freeze + `fixtures/` (:32-38); if 26 cannot
complete, 27 may land only freeze-independent parts reporting
unavailable (:37-38, :104ff "26 is a hard gate, not a lane"). The
interim Phase-27 skeleton is exactly that exception — it must not be
read as "phase 27 done" (see C-4). Within 27, EXT/MOCK/NODE/PY lanes
are file-disjoint and parallel **against the freeze** (:106ff), so
even parallel coding waits on 26.

## 5. Phase-29 numbering collision check

Three different "used numbers" views coexist:

| View | Source | Claimed/max |
|---|---|---|
| ROADMAP checklist union | Progress lines, ROADMAP.md:9–329 | **1–28 contiguous** |
| Phase dirs on disk | `ls .planning/phases/` | {01–16, 20, 21, 24, 25}; max **25** |
| `roadmap_crud` heading model | `roadmap_crud.py:31-33,165-260` | {1–15}; max **15** |

- **29 is free in every view**: no `29-*` dir, no `Phase 29` line,
  no heading (grep/ls this pass). Numbers 26–28 are **reserved** by
  the Muse programme (checklist-claimed) despite having no dirs —
  a routing programme must not take them. Numbers 17–19 and 22–23
  are dir-free but checklist-claimed (consolidated, C-5) — also not
  free. Next free number = **29**.
- **Collision hazard is in the tooling, not the numbering**:
  `add_phase` mints `max(existing)+1` from heading phases only
  (`roadmap_crud.py:572-582`), i.e. 16 on today's file — colliding
  with claimed phase 16. `insert_phase` rejects any num above
  `max_num+1` = 16 (`roadmap_crud.py:598-602`), so `insert 29`
  would be refused as out of range. Worse, `_sync_progress`
  rebuilds each milestone's Progress block from its heading-phase
  list (`roadmap_crud.py:275-288`); on an add/insert/remove/rename
  write, the v5/v6 Progress entries (16–20, 21–24) would be
  **replaced by entries derived from an empty phase list** — i.e.
  deleted. Any tool-driven ROADMAP write today is destructive to
  the checklist-only phases. *(Static inference from source; not
  executed.)* Phase 29 must therefore be added by hand (heading +
  Progress + dir, consistently) or after the parser model is fixed
  to see checklist-only phases — a coding decision for that phase,
  noted here as U-6.

## 6. Dependency notes (planning level)

- Sequential milestone dependence is recorded, not structural: v2
  base `main @ f9287d5` (PR #7) with v1 "not re-executed"
  (`ROADMAP.md:63-73`); v3 base `582c115` PR #18 (`ROADMAP.md:144ff`);
  v5/v6 both pin "unchanged since `ad143d7`" (`ROADMAP.md:263ff,293ff`).
- Muse 26→27→28 is the only hard in-tree DAG edge (§4). Routing
  programme dependencies cannot be stated locally: no spec exists in
  tree (U-1). At minimum it depends on (a) the 29+ numbering
  reservation (§5) and (b) a ROADMAP heading form the tooling can
  see (§2, C-7) if `roadmap_crud` is ever used on it.
- Mirror dependence: STATE records ".planning wins over mirrors"
  (`STATE.md:268`, v4 clarifications q1/q2), consistent with the
  commissioning brief for this run (`.planning` owns identity/status,
  Notion mirrors, Linear derived). Current mirror contents are not
  in this tree and were not read — U-2/U-10.

## 7. Quality baseline evidence pointers (nothing re-run)

CI `foundation` job (`.github/workflows/ci.yml`), step map:

| Step | Lines | Content |
|---|---|---|
| Check out (submodules) | :20-26 | `submodules: true` (validator fails closed uninitialized) |
| Install Python deps | :27-28 | `pip install -r requirements.txt` |
| Planning frontmatter presence | :30-38 | ROADMAP/STATE/README must exist, be non-empty (`test -s`), first line `^#` |
| Submodule entries | :40-48 | `.gitmodules` path/branch pins |
| Shell syntax + upstream plugin presence | :50-64 | `bash -n` installers; `validate-plugins.sh` |
| Core tools guard | :66-99 | `py_compile` sweep (:69, incl. `planning_health.py`, `roadmap_crud.py`) + per-script `--self-test` (:70-98; planning_health :86, roadmap_crud :87) + `catalog_lint.py --repo .` (:99) |
| Registry validation | :100-101 | `tool_registry.py` |
| Single-writer scan | :102-103 | `run_record.py scan` |
| Unit tests | :104-109 | `python3 -m unittest discover -s tests` |
| TS twin self-test | :110-117 | Node 22, `suite_route.ts --self-test` |
| Quality gate | :118-124 | `quality_gate.py` self-test / yaml / secrets / links |
| Repo-relative markdown links | :126-156 | Broken relative links in README/ROADMAP/STATE fail |

Note: CI runs `planning_health.py --self-test` and
`roadmap_crud.py --self-test` (:86-87) but **no step runs
`planning_health.py` against this repo's own `.planning/` tree** —
so C-5/C-6 would not fail CI. Their severity is truthfulness, not
an existing red gate.

Recorded test/catalog counts in STATE (each scoped to its tree/date;
**none re-run this pass**):

| Claim | Source |
|---|---|
| 746 unittests OK (1 skipped live-UI, 4 expected failures); `catalog_lint` exit 0; registry 42 | `STATE.md:365-367` (v4 final tree) |
| 766 OK (PR #52, +20 core_app) | `STATE.md:395` (within :393-399) |
| 796 OK pre-loop base `b535b72` (PR #53) | `STATE.md:399` |
| wave-1 190 OK, wave-2 158 OK, full suite **1147 OK** (1 skipped, 4 xfail) at `b9ca6c1`; `catalog_lint` "62 tools in sync"; quality_gate links OK | `STATE.md:455-457` (decision 26b); repeated `phases/24-core-v6-closeout/AUDIT.md:58-59,100,105` ("Not re-run by this audit") |
| node --test 12/12, conformance 10/10, full suite **1157 OK** (Muse skeleton, PR #61) | `STATE.md:493-495` |

Current-tree static facts: registry `.tools|length = 62` (jq) with
digest matching baseline (§1) — consistent with the 62-tool claims,
but a live `catalog_lint` verdict at HEAD is **unproven by this
pass** (U-3).

## 8. Empty-roadmap behaviour of current tooling

- **`planning_health.py`** — missing, unreadable, or zero-phase-entry
  ROADMAP ⇒ `unparseable_roadmap` issue (`planning_health.py:68-71`
  contract; emitted :276-285), and ROADMAP↔dir cross-checks are
  then skipped (:370 guard) because "an empty parse cannot be
  trusted as zero phases". A readable zero-phase ROADMAP with an
  absent `phases/` dir specifically does **not** raise
  `missing_phases_dir` (empty-template exception, :341-347 comment;
  pinned by `tests/test_planning_health.py:849-854`, whose name says
  "stays clean" while still asserting exactly
  `["unparseable_roadmap"]` — clean only of the *second* code).
  Missing-ROADMAP and no-entries cases pinned at
  `tests/test_planning_health.py:341-355`.
- **`roadmap_crud.py`** — missing file ⇒ exit 1, `roadmap not found`
  (`roadmap_crud.py:764-771`). Empty text parses to zero milestones
  (prelude-only model, :165-190); `list` on it prints an empty model
  and exits 0 (:777-779) — no emptiness error. `add` on a milestone-less
  doc synthesises `## Milestone v1: Untitled` (`_new_milestone`,
  :550-562) and mints phase 1 (:578-582). All static reads.
- **CI** — an empty ROADMAP.md fails the frontmatter-presence step
  (`test -s`, `ci.yml:35`) before any tool runs.

Consequence: an empty ROADMAP is **not** a green bootstrap state in
any of the three gates (it is at best "only one issue code" in
planning_health). A routing programme must not be bootstrapped by
emptying/replacing ROADMAP.md; it must extend the existing file
(and see the C-7 parser hazard before using `roadmap_crud` writes).

## 9. Concurrent-run lock evidence

- `find .planning -iname '*lock*' -o -iname '*.pid'` ⇒ **none**.
  No lock files, PID files, or run markers anywhere under
  `.planning/`; `.planning/run-ledger/` was empty before this file.
- The only run-like records in-tree are historical drill fixtures:
  `.planning/audit/drills/runs/drill-killed-run.json`,
  `drill-failing-workbook.json` (+ `drills.json` cases) — evidence,
  not locks.
- Run state by convention lives outside `.planning`: "Core run
  state lives under `.gsd/` only" (`STATE.md:151-154`): dispatch
  records under `.gsd/`, and `.planning/` file remains lifecycle truth
  written by GSD-Core writers. A find for `*lock*`/`*.pid` under
  `.gsd/` also returned nothing this pass; `.gsd/` holds run-record
  dirs (`_dispatch/`, `runs/`, `ci-ship/`, `ralph-milestone/`) but no
  lock convention was found in either tree.
- The only concurrency control evidenced is CI-level:
  `.github/workflows/ci.yml:12-14` (`concurrency:` group per
  workflow+ref, `cancel-in-progress: true`). That serialises/cancels
  CI runs; it is not a local planning-tree lock.
- Conclusion: **no `.planning` lock/run-marker convention exists in
  the tree as read.** Two writers editing ROADMAP/STATE concurrently
  have no lock evidence to consult — single-writer discipline is
  conventional, not enforced locally (U-7).

## 10. Routing programme — absence in tree

- No ROADMAP section, phase dir, heading, or checklist line for a
  routing programme exists locally (§2, §5 greps): there is no
  `## Milestone v7`, no `## Programme: …routing…`, and no phase ≥29.
- No `SPE-49093` / `SPE-4910*` string occurs anywhere under
  `.planning/`, `omp-plugin/`, or `docs/` (grep this pass). The
  commissioning brief for this run names a Linear node and steps;
  from the repo alone that node is **unverifiable-remote** — its
  existence, wording, and current status cannot be confirmed or
  refuted from tree contents, and must not be quoted as local fact.
- Nothing local therefore constrains a future routing programme's
  scope except the numbering reservation (29+, §5), the parser
  hazard (C-7), and the Muse 26–28 reservation (§4). Its spec
  content is wholly missing locally (U-1).

## 11. n1.7 index — unknowns register

| ID | Unknown | Class | Label | Evidence / consequence |
|---|---|---|---|---|
| U-1 | Routing programme spec (scope, phases, steps) absent from tree | `missing` | BLOCKS-CODING | §2/§10 greps: no section/dir/string. Coding phase 29+ from repo evidence alone is impossible; spec must be commissioned into `.planning/` first. |
| U-2 | Remote Linear node/steps named only in the run brief | `unverifiable-remote` | BLOCKS-LIVE-WRITES | §10: zero in-tree hits. Mirror/liveness checks against remote rows cannot be evidenced locally. |
| U-3 | Live `catalog_lint` / `planning_health` verdict at HEAD | `unverifiable-remote` (not run, per assignment) | BLOCKS-MERGE | §7: only historical recorded verdicts (latest: 62 in sync, 1147 OK at `b9ca6c1`, `STATE.md:455-457`). A merge-ready baseline claim needs a real run by the gate owner — and CI does not run planning_health against this tree (`ci.yml:86` is `--self-test` only). |
| U-4 | Phase 27 interim-vs-live double entry | `conflicting` | BLOCKS-MERGE | C-4 (`ROADMAP.md:323-328`). Any reader/tool summing Progress gets both states; planning_health dedupes to one number (`planning_health.py:156-166` set semantics), hiding the conflict. |
| U-5 | Missing dirs for claimed phases 17–19, 22–23, 26–28 | `conflicting` | BLOCKS-CODING | C-5. Consolidated-dir convention (STATE) vs dir-per-phase checker rule (`planning_health.py:370-381`, static). Needs a recorded convention decision before the tree can be health-clean. |
| U-6 | `roadmap_crud` sees max phase 15, not 28; writes would delete Progress 16–28 | `malformed` | BLOCKS-CODING, BLOCKS-LIVE-WRITES | C-7/§5 (`roadmap_crud.py:31-33,275-288,572-602`, static). Hand-edit ROADMAP or fix the parser model first; never run add/insert/remove/rename writes blind. |
| U-7 | No `.planning` lock/run-marker convention | `missing` | BLOCKS-LIVE-WRITES | §9: finds empty; only CI concurrency (`ci.yml:12-14`). Concurrent ROADMAP/STATE writers are unguarded locally. |
| U-8 | Stale "pending merge" lines for merged closeouts (phases 20/24) | `conflicting` | BLOCKS-MERGE | C-1/C-2 exact lines. COMPLETE claims elsewhere in the same files contradict them; a truthfulness-reading reviewer cannot reconcile without this ledger. |
| U-9 | Dangling STATE ref `08-tests-ts/SUMMARY.md` | `malformed` | BLOCKS-MERGE | C-6 (`STATE.md:237`; actual `08-01-SUMMARY.md`). Would fire `missing_state_ref` if planning_health were run on this tree (static). |
| U-10 | Current Notion/Linear mirror state | `inaccessible` | BLOCKS-LIVE-WRITES | No mirror contents in tree; STATE asserts `.planning` wins over mirrors (`STATE.md:268`) but mirror drift itself is unobservable from here. |
| U-11 | Muse wire protocol / model id (phase 26 freeze) | `missing` (by design, blocked) | BLOCKS-CODING (Muse 27-live only) | §4: `PROTOCOL_FROZEN=false` (`transport.ts:22`), capture blocked (`STATE.md:495-501`). Does **not** block routing-programme coding at 29+, which is independent of the Muse freeze. |
| U-12 | Whether an empty-ROADMAP template is an intended bootstrap | `conflicting` | BLOCKS-CODING | §8: planning_health leaves a readable empty ROADMAP with only `unparseable_roadmap` (no `missing_phases_dir`, `tests/test_planning_health.py:849-854`), `roadmap_crud list` exits 0 on empty, yet CI fails empty files (`ci.yml:35`). No single "clean empty" state exists. |
| U-13 | Test count at HEAD (post-PR #62) | `unverifiable-remote` (not re-run) | BLOCKS-MERGE | §7: last recorded full-suite count is 1157 OK at PR #61 (`STATE.md:493-495`); PR #62 is a docs commit by title (`git log`), but no count at `8cfa5c1` is recorded in-tree. |

### Ledger file map for this index (output side)

| Output | Path | Role |
|---|---|---|
| This ledger (n1.7) | `.planning/run-ledger/discovery-planning.md` | §1 file map, §2 ROADMAP parse, §3 STATE contradictions C-1…C-7, §4 Muse 25–28, §5 phase-29 collision, §6 dependencies, §7 quality-baseline pointers, §8 empty-roadmap behaviour, §9 lock evidence, §10 routing absence, §11 unknowns U-1…U-13 |

Method footer: produced by static reads/greps/listing/digest checks
only (commands cited inline). No suites, gates, linters, formatters,
or tool executions against the tree were run; every tool-behaviour
claim is labelled static inference with source lines. `gsd-core/` and
`plugins/` were not touched (read-only per commissioning constraints).