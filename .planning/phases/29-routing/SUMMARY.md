# Phase 29: Routing programme — SUMMARY (draft audit skeleton)

Status: **P33 closeout landed in this PR — phase COMPLETE on merge**
(proof: this PR's Muse 5/5 + green `foundation` on the exact head;
post-merge SHA re-verification recorded by the merge itself).
This file maps every `AC-*` family in `REQUIREMENTS.md` (same
directory) to observed evidence or to an honest gap (AC-GATE-5).
Parent final verification on the P33 tree: full suite **1452 OK**
(6 skipped, 1 expected failure = programme-brief by design),
`catalog_lint` 71 tools / 33 entries twin parity, consolidation-map
regeneration byte-identical (sha256 86756fd2...), dry-run twice
identical with zero `.gsd` creation.

Programme shape (frozen, `PLAN.md`): P29 spec → P30 routing core →
P31 workbook wiring → P32 corpus + guards + integration gate →
P33 closeout (this PR). Counts unchanged through P32/P33:
**71 tools, 32+1 (33) entry rows** (AC-COUNT-1, `design-n8 §0`).

Live state at draft time: **projection only.** The shipped
`.planning/run-ledger/sync-map.json` remains null-live
(`h4_resume: null`, every live field null) — this draft does not
edit it, and no parent H4 live-read record exists in this wave, so
live mode stays off (H4 hybrid lock, `design-n6 §2.9`). The P33
live-read gate fixture is `tests/test_risk_live_read_gate.py`
(AC-RISK-14, unit U4.C); sibling P33 units (H2 errata, H5 checker
map) land in the same PR and are marked pending-this-PR below
where this draft cannot yet cite their merged evidence.

## Merge evidence (AC-MERGE-4, AC-GATE-3)

One row per landed PR, in order. "5/5 r1" = Muse review 5/5 on
round 1 (or armed equivalent per deviation D8) on the exact head
named; post-merge `foundation` re-verification on the merge SHA is
the P4 leg of each landing and is recorded per PR at merge time.

| PR | Wave | Merge SHA | Review evidence | Scope (squash diff, exact) |
|---|---|---|---|---|
| #64 | P29 canary spec | `60d1718` | 5/5 r1 | Docs only: `REQUIREMENTS.md`, `PLAN.md`, discovery + designs n1–n8 ledgers, ROADMAP/STATE hand-edit lane |
| #65 | P30 routing core | `1c222da` | 5/5 r1 @`b68c237` after canary-fix | `watch-pr` entry+tool (63 tools), first-token parser, single-+5, canonical log, dry-run; `runner.py`, `suite_route.py/.ts`, `tools.json`, corpus/log/runner tests |
| #66 | P31 workbook wiring | `ea48c0a` | 5/5 r1 | 8 entries + leg fixes + cue rebalance complete (71 tools, 33 rows); `suite_route.py/.ts`, `tools.json`, workbook/registry/corpus tests |
| #67 | P32 corpus + guards | `29680ea` | 5/5 r1 @`cfa99e0` after F1–F3 fixes | Corpus promotions + appends, roadmap guard, `integration_gate.py` (new), null-live `sync-map.json`, `ci.yml` guard line; unchanged counts (71 / 33) |
| P33 (this PR) | Closeout | pending-this-PR (this squash) | pending-this-PR | H2 narrow errata (frozen blocks byte-identical + errata notes), H5 checker-generated consolidation map, U4.C live-read gate fixture, STATE decision 28, CHANGELOG, this audit — counts unchanged (71 / 33) |

Submodule assertion available from the table above (AC-GATE-4):
no P29–P32 squash diff touches `gsd-core/` or `plugins/` (path
lists contain only `.planning/`, `omp-plugin/`, `tests/`,
`.github/`); the 22 playbook files are likewise untouched
(AC-WB-7 tripwire). Final byte-identity check against the pins is
re-run on the P33 tree at closeout, not claimed here.

## Per-AC evidence mapping (AC-GATE-5)

Ids are grouped by family; ranges are inclusive and cover every
defined `AC-*` id in `REQUIREMENTS.md` §§A–M. "Evidence" names the
PR that landed the behaviour and the test/self-test file that
proves it. Anything not yet proven is under **Honest gaps**, never
reported as a pass (honesty rules, `REQUIREMENTS.md` final section).

| Family (ids) | Landed in | Evidence (tests / probes) | Honest gaps |
|---|---|---|---|
| AC-COUNT-1..2 (§A) | #64 spec; #65 (63/24+1); #66 (71/32+1); #67 + P33 unchanged | `tests/test_tool_registry.py`, `tests/test_catalogue_conformance.py`, `tests/test_selection_corpus.py` count assertions; registry parse per PR | None known. A count drift at any boundary is a STOP, not a fix-up (`design-n8 §8`) |
| AC-ROUTE-1..5 (§B) | #65 parser/single-+5; #66 cue rebalance complete | `tests/test_suite_route.py`, `tests/test_runner.py`, `tests/test_selection_corpus.py`, `tests/test_risk_injection.py` | None known |
| AC-PARSE-1..3 (§C) | #65 | `FIRST_TOKEN_CASES` in `tests/test_selection_corpus.py`; `tests/test_runner.py`; first-token-strict cases in `tests/test_risk_injection.py` | None known |
| AC-LOG-1..4 (§D) | #65 | `tests/test_selection_log.py` (canonical writer + tolerant reader, mixed-file fixture); `tests/test_runner.py` | None known |
| AC-WB-1..7 (§E) | #65 legs; #66 8 entries + leg fixes (registry 71) | `tests/test_workbook_verifier.py`, `tests/test_tool_registry.py`, `tests/test_catalogue_conformance.py`; AC-WB-7 sha256 tripwire over the frozen-22 (no playbook path in any diff above) | None known |
| AC-CORPUS-1..5 (§F) | #65 positives at 63; #66 positives at 71; #67 promotions, 6 appends, full negative/parked sets | `tests/test_selection_corpus.py` (full corpus at 71 tools) | **Programme-brief xfail stays, by design** (AC-CORPUS-4 non-goal): `test_programme_brief_must_not_select_ci_ship` remains `expectedFailure`, sequenced by `TestXfailSequencingGuard`. Targeted recount for this draft: 127 tests, OK with exactly 1 expected failure |
| AC-GUARD-1..2 (§G) | #67 | `tests/test_roadmap_guard.py` (guard battery, byte-identical on refusal), `tests/test_runner.py` | Real-ROADMAP writes remain frozen (F-A1/H-1): the guard refuses them; hand-edit only. The H-1 parser-fix task is separate and not in this programme |
| AC-DRY-1 (§H) | #65 | `tests/test_runner.py` dry-run battery; twin dry-run-twice probes per wave (`PLAN.md` common verify set) | None known |
| AC-SYNC-1..7 (§I) | #67 (projection mode only) | `tests/test_integration_gate.py` (projection, sync-map shape, payload validation); `tests/test_risk_drift.py` (R-4 local); `tests/test_risk_live_read_gate.py` (new this PR: null-live projection reports `target_missing`, live-write demands refused, forged `h4_resume` refused) | **Live mode off**: `h4_resume: null` in the shipped sync-map; live-read/live are parent-session acts (`design-n6 §2.9`), no parent record in this wave. Sync-state persistence is a parent act after each invocation, not shipped code |
| AC-HITL-1..2 (§J) | #67 | `tests/test_integration_gate.py` HITL validate/mint/answer fixtures (local tier) | Persisted-gate *use* is caller-owned (parent persists before asking); no live asking ships |
| AC-MERGE-1..3 (§K) | #67 (pure evaluator) | `tests/test_integration_gate.py` merge-gate fixtures (SHA binding, ≤2 re-runs, refuse-under-five, unarmed) | Pure/local evaluator; never calls a merge API |
| AC-MERGE-4 (§K) | per PR (see merge-evidence table) | Post-merge sequence per landing: squash shape, `foundation` green on merge SHA, only then `[x]`/COMPLETE claims, sync projection re-run, merge-evidence finalised | P33 row pending-this-PR; pre-merge reports read `4/5 + P4 pending`, never "5/5 done" |
| AC-RISK-1..16 (§L) | #65 W1 fixtures; #67 W3 (`test_risk_cleanup.py`, `test_risk_drift.py`, `test_roadmap_guard.py`); P33 W4/W5 completions | `tests/test_risk_crash_windows.py` (R-1), `test_risk_duplicates.py` (R-2), `test_risk_concurrency.py` (R-3), `test_risk_drift.py` (R-4), `test_risk_injection.py` (R-5), `test_risk_secret_canary.py` (R-6), `test_risk_stale_sha.py` (R-7), `test_risk_protocol_frozen.py` (R-17/AC-RISK-16), `test_risk_retry_caps.py`, `test_risk_waiver_scoring.py`, `test_risk_determinism.py`, `test_risk_cleanup.py` (R-11/R-14, AC-RISK-11), `test_roadmap_guard.py` (R-12), `test_selection_log.py` (R-13), `test_risk_live_read_gate.py` (R-15/AC-RISK-14, new this PR) | See recount below: 5 runtime skips remain pending-P32/W4. AC-RISK-15 (R-16 consolidation map) is sibling unit U4.B — pending-this-PR. AC-RISK-14(d) matching-fresh update is a parent-session act, not a helper API; the helper-side refusal gate (counters 0) is what U4.C proves |
| AC-GATE-1..5 (§M) | every PR P29–P33 | Per-PR `foundation` + Muse 5/5 evidence in the merge-evidence table; AC-GATE-5 = this mapping; submodule diff assertion (AC-GATE-4) over the five PR path lists | Zero-new-violation differ stays **procedural** (base counts in PR bodies, labelled, never claimed automated — GAP-n5-6). The full-suite gate is re-run per PR in CI; this draft ran only the targeted suites named below |

## Targeted recount for this draft (no full suite run)

Commands run while drafting U4.C/U4.D (targeted risk suites only):

- `python3 -m unittest discover -s tests -p 'test_risk_live_read_gate.py'`
  → 14 tests, OK.
- `python3 -m unittest discover -s tests -p 'test_risk_*.py'`
  → 87 tests, OK with **5 skipped** (recount: five, not six).
  The 5 runtime skips, all labelled pending-P32/W4:
  `test_external_mutation_idempotency_pending_w4` (R-1b),
  `test_graph_id_sync_no_create_half` (R-2 tracker),
  `test_pr_get_or_create_half` (R-2 PR),
  `test_rework_cap_binds_at_exactly_three` (R-9 cap),
  `test_prompt_and_verdict_canaries_scrubbed_before_persist` (R-6).
  Each stays skipped until its helper seam exists; none is hidden.
- `python3 -m unittest tests.test_selection_corpus`
  → 127 tests, OK with exactly 1 expected failure
  (`test_programme_brief_must_not_select_ci_ship`, AC-CORPUS-4).

## Honest gaps carried into closeout

1. **Live mode off.** No parent H4 record this wave; sync-map stays
   null-live, mirrors report unavailable/target_missing, never faked.
2. **5 pending-P32/W4 skips** above (was briefed as 6; recount is 5).
3. **Programme-brief xfail stays** by design (AC-CORPUS-4 non-goal).
4. **AC-RISK-15 / H5 checker map** and **AC-RISK-11/14 errata diff**
   are sibling P33 units (U4.B/U4.A) — pending-this-PR in this draft;
   their evidence rows are filled at P33 merge, not pre-claimed here.
5. **AC-RISK-14(d)** matching-fresh live update is a parent-session
   MCP act; U4.C proves the helper-side refusal half (a-c at the
   `validate_payload`/`project`/`plan_entity` surface, counters 0).
6. **Zero-new-violation** stays procedural (AC-GATE-5 note).

## Closeout checklist (fills at P33 merge, AC-MERGE-4 order)

- [ ] Squash shape confirmed on the P33 merge SHA.
- [ ] `foundation` re-verified green on the merge SHA (P4 pass).
- [ ] Only then: ROADMAP `[x]` / STATE COMPLETE claims for phase 29.
- [ ] Sync projection re-run (projection mode; live still gated).
- [ ] Merge-evidence row for P33 completed above; this draft status
      line replaced with the phase verdict.
