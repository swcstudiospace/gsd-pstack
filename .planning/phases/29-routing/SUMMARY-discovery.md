# Phase 29 — n1 discovery SUMMARY

Wave-1 discovery digest for the routing programme, distilled from the
five ledgers in `.planning/run-ledger/` at `8cfa5c1`
(`8cfa5c1bdea14533171acbb609707967617d51db`, branch `main`):
`discovery-skill.md`, `discovery-workbooks.md`,
`discovery-external.md`, `discovery-planning.md`,
`discovery-ci-quality.md`. Read-only pass: no gates, formatters or
test suites were run by any discovery ledger (skip-gates directive);
every "would emit" claim in the ledgers is a static inference marked
as such. Classification of all 51 unknowns is in
`design-n2-ambiguities.md` §2 (summarised in §4 below).

## 1. Baseline commands + hashes

Commands recorded by the ledgers (results NOT RUN in discovery —
`UNKNOWN` locally, CI-only evidence where noted):

| Command | Source |
|---|---|
| `python3 omp-plugin/scripts/suite_route.py --self-test` | `discovery-skill.md` §7; inside the 29-script guard, `ci.yml:72` (`discovery-ci-quality.md` §1) |
| `python3 omp-plugin/scripts/catalog_lint.py --repo .` | `discovery-skill.md` §7; `ci.yml:99` (`discovery-ci-quality.md` §1) |
| `python3 omp-plugin/scripts/tool_registry.py` (registry validation) | `ci.yml:100-101` (`discovery-ci-quality.md` §1) |
| `python3 omp-plugin/scripts/run_record.py scan` (single-writer scan) | `ci.yml:102-103` (`discovery-ci-quality.md` §1) |
| `python3 -m unittest discover -s tests` | `ci.yml:104-109` (`discovery-ci-quality.md` §1); count at HEAD `UNKNOWN` (§5 there; last recorded full-suite count 1157 OK at PR #61 per `discovery-planning.md` U-13) |
| `node omp-plugin/scripts/suite_route.ts --self-test` (Node 22, type-stripping, no build step) | `ci.yml:116-117`, setup `:110-115` (`discovery-ci-quality.md` §1) |
| Quality-gate self-tests (yaml/secrets/links) + `quality_gate.py` legs | `ci.yml:118-125` (`discovery-ci-quality.md` §1, §5); results `UNKNOWN` locally |
| `gh api repos/swcstudiospace/gsd-pstack/branches/main/protection` (live probe, read during discovery) | `discovery-ci-quality.md` §2: required checks `foundation` + `Ultrathink Muse Review`, `enforce_admins=true`, approvals demanded = 0 |

Hash drift check (`discovery-skill.md` §7, `discovery-ci-quality.md`
§6, `discovery-planning.md` header): `suite_route.py` `ef1d5416…`,
`runner.py` `a10cf962…`, `tools.json` `3ea0eabe…`, `STATE.md`
`e4d2b74b…`, `ROADMAP.md` `47433f56…` — all equal the parent baseline
prefixes; **no drift in listed files**. Registry: 62 tools, 24 suite
rows (23 + fallback), 38 null-suite (`discovery-skill.md` §1–§2).

## 2. Per-ledger verdicts

| Ledger | Verdict (one line) | Key sections |
|---|---|---|
| `discovery-skill.md` | 62-tool registry fully inventoried; inputs/preconditions/outputs-type/side-effects/idempotency are not registry fields (zero-hits for 62/62); cues exist for 26/62; host first-token stripping absent in runner; two `selections.jsonl` writer shapes, no reader; in-source stale prose "28 registered tools" vs 62. | §1 schema, §2 kind×coverage×suite_entry, §5 runner mechanics, §7 hashes, §8 UNKNOWN summary |
| `discovery-workbooks.md` | 22 playbooks reachability tally wired 3 / leg 5 / prose 5 / unreachable 9 (strictly unreachable = ∅, WR prose reaches all 22); F-1 `feature.md` is the `lifecycle` leg against the CS lifecycle mapping; F-2 `babysit.md` has no router entry (watch-vs-land prose-only); F-3 registry denies the existing `session-pickup.md`. | F-1/F-2/F-3 flagged evidence; reachability definitions |
| `discovery-external.md` | Live Linear/Notion contents for the current programme could not be re-read (every MCP read `BLOCKED needs: human-approval`); structure sourced from brief + in-tree records only; historical programmes pattern-recorded; no credential env names in worker env (host MCP OAuth only). | header live-access table; §1.2 current programme; §2 Notion datasources; §6 blockers B-1…B-8 |
| `discovery-planning.md` | `.planning/` structure validated at `8cfa5c1`: ROADMAP claims phases 1–28, dirs exist only for {01–16, 20, 21, 24, 25}; contradictions C-1…C-7 (§3 below); routing programme absent from tree (U-1/U-2 unverifiable-remote); no `.planning` lock convention (U-7); Muse 25–28 blocked at phase 26 (`PROTOCOL_FROZEN=false`). | §2 ROADMAP parse, §3 contradictions, §5 phase-29 collision, §10 routing absence, §11 unknowns U-1…U-13 |
| `discovery-ci-quality.md` | Foundation workflow inventoried step-by-step (17 steps, no Greptile step — zero-hit); branch protection read live (required: `foundation` + `Ultrathink Muse Review`); no "Code Actions" gate exists (zero-hit); squash-in-practice since PR #20 with no written mandate found; current-tree unittest count UNKNOWN. | §1 foundation, §2 branch protection, §3 Code Actions, §4 merge history, §5 baseline, §6 rerun commands |

## 3. Contradiction list C-1…C-7 (summary)

Source: `discovery-planning.md` §3 (table rows C-1…C-7).

| ID | Contradiction | Evidence |
|---|---|---|
| C-1 | Phase 20 / v5 closeout: checked `[x]` yet "pending merge"; STATE header says the v5 closeout PR merged | `ROADMAP.md:277,290-291` vs `STATE.md:3`; frozen root cause `STATE.md:422-424` (decision 25f) |
| C-2 | Phase 24 / v6 closeout: same stale-pending pattern; STATE contradicts itself in one bullet | `ROADMAP.md:306` vs `:312-313` (PR #59 merged `46e176b`); `STATE.md:3` vs `:5`; frozen `STATE.md:472-475` (decision 26e) |
| C-3 | STATE branch/range lines stale at HEAD | `STATE.md:6` still names `feat/core-v6-closeout` (HEAD is `main` @ `8cfa5c1`); `STATE.md:5` range omits PRs #60/#61/#62 named in the same bullet |
| C-4 | Muse Phase 27 has two statuses and out-of-order numbering | `ROADMAP.md:323-325` `[x] Phase 27 (interim)` before `:326` `[ ] Phase 26 … BLOCKED`; `:328` also carries `[ ] Phase 27 (live)` |
| C-5 | Consolidated phase dirs conflict with the health-checker's dir-per-phase rule | dirs {01–16, 20, 21, 24, 25} vs claimed 1–28; missing 17, 18, 19, 22, 23, 26, 27, 28; consolidation is recorded design (`STATE.md:393-399,455-467`) yet `planning_health.py:370-381` emits `roadmap_phase_without_dir` (static inference, checker not run) |
| C-6 | Dangling STATE reference | `STATE.md:237` cites `.planning/phases/08-tests-ts/SUMMARY.md`; actual file is `08-01-SUMMARY.md` (would fire `missing_state_ref`, static inference) |
| C-7 | `roadmap_crud` model diverges from the claimed tree | heading regexes `roadmap_crud.py:31-33`; tool-visible max phase 15 vs claimed max 28 (see U-6: writes would delete Progress 16–28) |

## 4. Unknowns classification counts (CODING / LIVE / MERGE / NONE)

Source: `design-n2-ambiguities.md` §2, the 51-row classification table
(P-U1…U13, P-C1…C7, EXT-B1…B8, SK-1…SK-12, WB-F1…F3+WB-REACH,
CI-1…CI-7). Tier meanings there: `CODING` = BLOCKS-CODING,
`LIVE` = BLOCKS-LIVE-WRITES, `MERGE` = BLOCKS-MERGE, `NONE` blocks
nothing this run.

Blocking-tier cell counts (each row counted once, by its §2 cell):

| Tier cell | Rows |
|---|---|
| CODING | 12 |
| CODING (Muse 27-live only) | 1 |
| CODING (bootstrap only) | 1 |
| CODING (schema-limited) | 1 |
| CODING, LIVE | 6 |
| LIVE | 10 |
| MERGE | 13 |
| NONE | 7 |
| **Total** | **51** |

Disposition counts (same 51 rows): `SETTLED-EVIDENCE` 15,
`SETTLED-HITL` 12, `STILL-OPEN → H-1` 2, `STILL-OPEN → H-2` 8,
`STILL-OPEN → H-3` 1, `STILL-OPEN → H-4` 6, `STILL-OPEN → H-5` 2,
`STILL-OPEN-DESIGN` 1, `STILL-OPEN-V` 4.

## 5. Resume conditions

No discovery unknown is closed by this pass where its ledger row says
otherwise; coding resumes per design packet, live work per H4:

- **H-1 (roadmap_crud writes):** F-A1 holds absolutely until answered;
  after the hybrid answer, phase-29's ROADMAP entry is hand-edited,
  and a tool write on the real ROADMAP is permitted only after the
  parser fix lands with tests proving Progress 16–28 survives a
  round-trip on a fixture copy (`design-n2-ambiguities.md` H-1 +
  F-A1 in §4).
- **H-2 (stale lines):** no worker edits the stale lines except as
  the packet's answer directs; merge verdicts for affected phases
  carry the P-U8 qualification until the narrow-errata PR lands
  (`design-n2-ambiguities.md` H-2).
- **H-3 (selection log):** no new code parses `selections.jsonl`
  assuming either single shape until answered (F-A9); log
  writer/reader work starts only under the chosen option
  (`design-n2-ambiguities.md` H-3, SK-4).
- **H-4 (live reads/writes):** no live Linear/Notion write until
  recorded live fields (titles/status/parents/labels, Graph ID, Step
  mapping) exist in `.planning/`; parent supplies the current
  `graphId`/stateFile from the planner nudge either way (EXT-B4);
  F-A3 holds until then (`design-n2-ambiguities.md` H-4;
  `discovery-external.md` §6 B-1…B-5).
- **H-5 (consolidated dirs):** until answered, no claim of
  planning-health cleanliness is made and no stub dirs are created
  (P-U3 also stays `STILL-OPEN-V` regardless) (`design-n2-ambiguities.md`
  H-5).
- **Verification owed (no decision needed):** gate-owner rerun of the
  §1 baseline commands records the exact unittest count and
  links/quality-gate results at HEAD (P-U3/P-U13, CI-5/CI-7,
  `STILL-OPEN-V`); merge claims evidence all five adopt-absolute
  points per PR, unwaived (L3, F-A5).
- **Design extraction owed:** each contract entry's write set stated
  from `command-suite.md` text; a silent contract stays parked, never
  guessed (SK-2, `STILL-OPEN-DESIGN`).
- **Muse (separate programme):** `PROTOCOL_FROZEN` stays `false`
  and phase 27-live stays unavailable until a real phase-26 freeze
  exists; this does not block routing coding at 29+
  (`discovery-planning.md` U-11; `design-n2-ambiguities.md` P-U11/F-A2).
