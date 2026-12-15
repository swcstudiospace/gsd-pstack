# Phase 29: Routing programme — PLAN

Goal (`REQUIREMENTS.md`, same directory; designs in
`.planning/run-ledger/design-n{2,3,4,5,6,7,8}-*.md`): land the frozen
routing programme as five sequential PRs P29→P33 under the locked
HITL recorded in `REQUIREMENTS.md` — `canary_then_remaining`,
`planning_via_notion`, adopt-absolute 5-point rubric (NO override),
ONE workbook/step strict HITL ties, `scoring=rebalance`,
`workbooks=legs_plus_entries`, `parser=runner_first_token`,
`corpus=every_tool_positive_negative`. This file condenses
`design-n8 §§0–8` (waves/PRs/counts/rollback/H-flags) into house
PLAN format (`21-core-v6-subcommands/PLAN.md`): one section per PR
with exact files, verify commands, rollback, and H-flags. No design
decision is re-decided here; deviations D1–D8 live in
`REQUIREMENTS.md` §Deviation register.

Global rules (`design-n8 §2`, bind every wave): hot files
(`runner.py`, `suite_route.py`, `suite_route.ts`, `tools.json`,
`tests/test_selection_corpus.py`) have exactly one owner unit per
wave; parallel units never share a path. Forbidden throughout:
`roadmap_crud` write verbs on the real `.planning/ROADMAP.md`
(F-A1); any edit under `gsd-core/`/`plugins/` or to the 22 playbook
files (F-A4; sha256 tripwire AC-WB-7); live Linear/Notion writes or
creates (F-A3/F-A7); flipping `PROTOCOL_FROZEN` (F-A2/R-17); agent
merges (F-A5). Every PR merges only at Muse 5/5 r1-or-armed +
`foundation` green on the exact head SHA, squash, with
post-merge `foundation` re-verified on the merge SHA
(AC-GATE-3/AC-MERGE-4); a red wave STOPs and fix-forwards under the
same unit owner (`design-n8 §8`).

## Phased DAG

```
P29 spec+ledgers (canary, docs only)
  └─► P30 routing core: watch-pr entry+tool, parser, single-+5, log canonical, dry-run   (62+1=63 tools, 24+1=25 entry rows)
      └─► P31 workbook wiring: 8 entries, legs fixes, cue rebalance complete             (63+8=71 tools, 32+1=33 entry rows)
          └─► P32 corpus completion + promotions + roadmap guardrail
                  + integration_gate/HITL/sync-map + resilience fixtures                  (71 tools, unchanged counts)
              └─► P33 closeout: H2 errata, H5 checker map, STATE decision,
                      CHANGELOG, audit                                                     (71 tools, unchanged counts)
```

Every edge is strictly B-after-A: a PR starts only when its
predecessor has merged at Muse 5/5 r1-or-armed + green
`foundation` on the exact head (AC-GATE-3). Wave mapping
(`design-n8 §1`): W0→P29, W1→P30, W2→P31+P32(corpus), W3→P32,
W4→P33 (fixture/gate only — live writes remain H4-gated post-merge
parent actions), W5→P33.

Count arithmetic (explicit, `design-n8 §0`, AC-COUNT-1):

| HEAD | Tools | Entries real+fallback (rows) | Suite-linked | Null-suite | Scored | Positives |
|---|---|---|---|---|---|---|
| after P29 | 62 | 23+1 (24) | 24 | 38 | 61 | 62 |
| after P30 | 62+1 = 63 | 24+1 (25) | 25 | 38 | 62 | 63 |
| after P31 | 63+8 = 71 | 32+1 (33) | 33 | 38 | 70 | 71 |
| after P32/P33 | 71 | 32+1 (33) | 33 | 38 | 70 | 71 |

## P29 — Canary spec PR (docs only; enables nothing live)

- Owner: A03 (spec) + ledgers as written; ROADMAP/STATE hand-edit lane.
- Units (disjoint, parallel — `design-n8` U0.A/B/C):

| Unit | Files (exact) | Work |
|---|---|---|
| U0.A | `.planning/phases/29-routing/REQUIREMENTS.md`, `.planning/phases/29-routing/PLAN.md` | This spec pair: ACs importing n3 §10, n4 §9, n5 §§3/5/6/8, n6 §7, n7 §1–5 by reference; PLAN = n8 §§0–8 condensed (deviation D1: dir is `29-routing`, not n8's `29-routing-programme`) |
| U0.B | `.planning/run-ledger/design-n{2,3,4,5,6,7,8}-*.md` (7 files) | Adopt wave-2…5 designs as the phase-29 ledger, as written, no edits |
| U0.C | `.planning/ROADMAP.md`, `.planning/STATE.md` | Hand-edit ONLY (never `roadmap_crud`): phase-29 heading + Progress line + STATE entry as a consistent triple; no other lines |

- Entry: nothing. Exit: AC-COUNT-1 baseline row (62/23+1, positives
  62 asserted by set-equality once P30 lands the corpus unit —
  P29 itself is docs-only and claims no corpus change); spec/ledger
  files exist; Muse 5/5 r1-or-armed + `foundation` green.
- Verify (P29 set): `python3 omp-plugin/scripts/planning_health.py --self-test`;
  `python3 omp-plugin/scripts/quality_gate.py links`;
  `git diff --stat` contains only U0 paths (no `roadmap_crud.py`
  execution anywhere); AC-GATE-3 records.
- Rollback: squash-revert P29 (docs only; no state to unwind).
- H-flags: **H1** binds (hand-edit is safe under every answer;
  H1=B parser-first inserts a parser-fix task before any future
  tool write, P32 guard still lands). **H3/H5** recorded only
  (wording of AC-LOG-1/AC-RISK-15 changes under other answers; no
  unit files move). H2/H4 do not bind P29.

## P30 — Routing core canary (local dispatch only; n3 §§2–3,§7 + n4 §6.2 + n5 §8)

Counts after merge: **62+1 = 63 tools, 24+1 (25) entry rows, 63
positives** (AC-COUNT-1/2). Enables local runner dispatch for
`watch-pr` + parser/scoring/log; no live surface.

| Unit | Files (exact) | Work |
|---|---|---|
| U1.A (hot lane) | `omp-plugin/scripts/runner.py`, `omp-plugin/scripts/suite_route.py` | n3 §2 single-+5 `score_tool`; n3 §3 first-token parser + `select_tool`/`dispatch` wiring (`effective_prompt`, `selection.workbook`); `dispatch --dry-run` per n5 §8 (D4 pulled forward); D-LOG 15-key writer in `suite_route.append_selection_log` + tolerant `read_selection_log`; delete `runner._append_selection_log`; `watch-pr` entry + PRIORITY (below `ci-ship`) + watch-only seed patterns (n4 §6.2) |
| U1.B | `omp-plugin/scripts/suite_route.ts` | Twin mirror of `watch-pr` entry/PRIORITY/patterns only — identical regex strings + weights. No log writer, no parser (n3 §9: TS parity beyond the pattern table not claimed) |
| U1.C | `omp-plugin/registry/tools.json`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/docs/command-suite.md`, `omp-plugin/docs/workbook-routing.md` | `watch-pr` tool row (`suite_entry: watch-pr`, sole leg `babysit.md`, ≥1 cue ≥2); `ci-ship` legs → `[shipping.md]` only; SKILL +1 row + first-token text; command-suite `## watch-pr` (drive/threads-only/check modes) + `ci-ship` trim; workbook-routing watch row |
| U1.D1 (tests, hot) | `tests/test_runner.py`, `tests/test_selection_log.py`, `tests/test_selection_corpus.py`, `tests/test_workbook_verifier.py` | First-token + single-+5 + dry-run-zero-mutation; D-LOG fixed-clock byte-identical + v1-runner/v1-suite/v2/blank normalisation (R-13); `watch-pr` positive, coverage set 62→**63**; watch-vs-land cases (AC-WB-4 subset); leg discovery (watch-pr→babysit, ci-ship→shipping only) |
| U1.D2 (W1 risk fixtures) | `tests/test_risk_crash_windows.py` (R-1a/c), `test_risk_duplicates.py` (R-2 PR-half), `test_risk_concurrency.py` (R-3 sequential), `test_risk_injection.py` (R-5), `test_risk_secret_canary.py` (R-6), `test_risk_determinism.py` (R-7), `test_risk_stale_sha.py` (R-8 checker), `test_risk_retry_caps.py` (R-9), `test_risk_waiver_scoring.py` (R-10), `test_risk_protocol_frozen.py` (R-17) | n7 fixture specs, tempfile/offline/fixed-clock only (AC-RISK-1,2,3-seq,5,6,7,8,9,10,16) |

Parallel: U1.B ∥ U1.C ∥ U1.D2 from design text; U1.A serial hot
lane; U1.D1 after U1.A+B+C in-branch. Entry: P29 merged.
Exit: AC-ROUTE-3, AC-PARSE-1/2, AC-LOG-1–3, AC-DRY-1, AC-WB-4
(canary subset), AC-CORPUS-1 at 63; AC-GATE-1/2/3.

Verify (P30): common set below plus
`python3 -m unittest discover -s tests -p 'test_runner.py'` /
`-p 'test_selection_log.py'` / `-p 'test_selection_corpus.py'` /
`-p 'test_workbook_verifier.py'` / `-p 'test_risk_*.py'` (each
pattern separately); `python3 omp-plugin/scripts/run_record.py scan`
(single-writer); dry-run-twice probe with prompt
`watch the PR and report CI status`.

Rollback: squash-revert P30 as one PR (entry/tool rows, parser,
scoring, log writer, dry-run removed atomically with the 63rd
positive); leg trims restored exactly per n4 §6.2 recorded values.

H-flags: **H3 critical path** (canonical_tolerant assumed).
H3=A (unify on runner shape, no tolerant suite reader): U1.A drops
suite-v1 normalisation, U1.D1 mixed-file case shrinks, older
suite-shaped lines unreadable-by-design (recorded loss). H3=B
(compat forever): U1.A/U1.D1 log work deleted, R-13 fixture
deleted, F-A9 permanent. Owner exact-14 ruling: drop `workbook`
key only (D2). H1/H2/H4/H5 do not bind P30 files.

## P31 — Workbook wiring + rebalance (n4 §§5–8 + n3 §4.2/4.3)

Counts after merge: **63+8 = 71 tools, 32+1 (33) entry rows, 71
positives**. The 8: `author-skill`, `design-eval`, `investigate`,
`perf-issue`, `refactor`, `runtime-forensics`, `trace-forensics`,
`visual-parity` (AC-WB-5). Full-corpus gate is honestly `simulated`
between P31 and P32 merges (positives land; negatives/parked
complete in P32) — no W2-completion claim until P32's corpus unit
is green (`design-n8` U2).

| Unit | Files (exact) | Work |
|---|---|---|
| U2.A (hot) | `omp-plugin/scripts/suite_route.py` | 8 `_ENTRIES` rows + PRIORITY block immediately before `lifecycle`, ordered `perf-issue, refactor, investigate, visual-parity, trace-forensics, runtime-forensics, design-eval, author-skill` (n4 §5); `watch-pr` untouched |
| U2.B | `omp-plugin/scripts/suite_route.ts` | Twin mirror of U2.A's 8 rows/PRIORITY (pattern-table parity only) |
| U2.C | `omp-plugin/registry/tools.json`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/docs/command-suite.md`, `omp-plugin/docs/workbook-routing.md` | +8 tool rows (sole playbook leg each, ≥1 cue ≥2, done-checks); F-1 `lifecycle.playbooks=[]` (AC-WB-3); F-3 `resume-pickup.playbooks=[session-pickup.md]` full path + ww_note fix, `ww_task`/artefacts retained (AC-WB-6); n3 §4.2 weak-20 (cue2 1→2 + cue3) + §4.3 cue-less-12 appended cues (**same unit serialises inside `tools.json`**); SKILL +8 rows and stale count prose → 71; command-suite +8 sections + lifecycle no-leg line + resume leg line; workbook-routing T1–T4 restated (T4 prose-only) |
| U2.D | `tests/test_selection_corpus.py`, `tests/test_tool_registry.py`, `tests/test_workbook_verifier.py` | +8 positives (n4 §5 seed-cue canonical phrases), coverage 63→**71**, margin-≥2 asserts (AC-CORPUS-1); 71-row registry + sole-leg/none-leg asserts (AC-WB-2/3/6); leg discovery over changed rows |

Verify-only (fail = finding, never silent edit):
`tests/test_catalog_lint.py`, `tests/test_pstack_docs_check.py`,
`omp-plugin/scripts/catalog_lint.py`,
`omp-plugin/scripts/workbook_verifier.py`,
`omp-plugin/docs/verification-protocol.md` (n4 §8).
Parallel: U2.A ∥ U2.B ∥ U2.C; U2.D after A+B+C in-branch.
Entry: P30 merged. Exit: AC-COUNT-1 (71 row), AC-ROUTE-1,
AC-WB-2/3/5/6, AC-CORPUS-1 at 71 (positives only), AC-GATE-1/2/3.

Verify (P31): common set plus `-p 'test_selection_corpus.py'` /
`-p 'test_tool_registry.py'` / `-p 'test_workbook_verifier.py'` /
`-p 'test_catalog_lint.py'`; registry parse asserting 71 tools /
33 entry rows; dry-run-twice with prompt
`refactor the parser without changing behavior`.

Rollback: squash-revert P31 (restores legs incl. `lifecycle`
`feature.md` claim and `resume-pickup` empty legs; 8 rows/entries
removed atomically with their positives in U2.D).

H-flags: **none bind** — no H answer changes any P31 file
(H1=B would add a parser task *around* P31, never inside it).

## P32 — Corpus completion + loop hardening + integration gate (n3 §§5–8 + n5 §§3,6 + n6 §§2–5 + n7 W2-close/W3)

Counts unchanged: **71 tools, 32+1 (33) entry rows**. Largest PR by
design; units are file-disjoint and each unit's tests land in the
same PR (`design-n8 §1`). Enables roadmap writes on fixture-shaped
docs only (real-ROADMAP writes stay F-A1-frozen until the separate
H1 parser-fix task, not in this plan) and local HITL minting +
merge evaluator (pure/local); zero-new-violation differ stays
procedural (base counts in PR body, AC-GATE-5).

| Unit | Files (exact) | Work |
|---|---|---|
| U3.A (hot) | `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, `tests/test_selection_corpus.py` | n3 §5 six pattern appends (`ci-ship`×2, `secure-gate`×2, `plan-forge`×2; py+ts identical); promote `ship_synonym_land_pr`/`security_audit`/`forge_plan` xfail→strict, programme-brief xfail **stays** (AC-CORPUS-4); full `NEGATIVE_CASES`/`PARKED_CASES`/`FIRST_TOKEN_CASES` vs the 71-tool registry (AC-CORPUS-2/3, per-tool negatives D7); frozen-22 regression guard (AC-CORPUS-5) |
| U3.B | `omp-plugin/scripts/runner.py`, `omp-plugin/scripts/roadmap_crud.py`, `tests/test_runner.py`, `tests/test_roadmap_guard.py` (new), `tests/test_risk_concurrency.py` (race §) | Concurrency scan-refusal (n5 §6) + **O_EXCL record creation** closing TOCTOU (AC-RISK-3 path 1 preferred; signed expiring WVR-R3 waiver path 2 only, else unattended parallel dispatch stays disabled); dry-run `lock_holders` advisory; D-GUARD set-difference refusal at entrypoint + `_sync_progress` (AC-GUARD-1), `list` unaffected; guard fixture battery (canonical/current-shape/bypass/empty) |
| U3.C | `omp-plugin/scripts/integration_gate.py` (new), `tests/test_integration_gate.py` (new), `.planning/run-ledger/sync-map.json` (new), `.github/workflows/ci.yml` (+1 line) | n6 helper: `project` (pure `.planning` reader → payloads+digests, secret patterns imported from `quality_gate`), `hitl-validate` (§J), `merge-gate` (§K pure SHA-bound evaluator); `--self-test` asserts no transport imports (F-N6-1); `sync-map.json` ships projection-mode null-live shape (`h4_resume:null`, live fields null, `planning_dir:null` — parent-authored, code only validates); ci.yml core guard 29→30 self-tests |
| U3.D | `tests/test_risk_cleanup.py` (new; R-11/R-14 mechanism), `tests/test_risk_drift.py` (new; R-4 local), `tests/test_roadmap_crud.py` (existing — edit only if guard legitimately changes a fixture) | Fixtures proving the P33 cleanup diff ⊆ enumerated lines before P33 touches real files (AC-RISK-11, AC-RISK-4-local) |

Parallel: U3.A ∥ U3.B ∥ U3.C ∥ U3.D (`test_risk_concurrency.py`
owned by U3.B this wave). Entry: P31 merged. Exit: AC-CORPUS-2/3/4/5
(full corpus green at 71), AC-GUARD-1/2, AC-RISK-3 (race), AC-RISK-4
(local), AC-RISK-11/12, AC-SYNC-1–7 (projection mode), AC-HITL-1/2,
AC-MERGE-1–3 (evaluator local), AC-GATE-1/2/3.

Verify (P32): common set plus `-p 'test_selection_corpus.py'` /
`-p 'test_runner.py'` / `-p 'test_roadmap_guard.py'` /
`-p 'test_roadmap_crud.py'` / `-p 'test_integration_gate.py'` /
`-p 'test_risk_*.py'`; `python3 omp-plugin/scripts/integration_gate.py --self-test`;
roadmap-guard asserts byte-identical file on refusal; dry-run-twice
with a parked-tie prompt.

Rollback: squash-revert P32 as one PR; if only U3.B must unwind,
revert just `roadmap_crud.py` + guard-test hunks (guard removal
re-freezes roadmap writes — safe direction); `integration_gate.py`
removal takes its one `ci.yml` line in the same revert.

H-flags: **H1** (guard timing: H1=A forbid-forever still lands the
guard harmlessly; parser task removed from future planning) and
**H4** (map shape: `sync-map.json` ships null-live under any
answer; only the post-merge parent completion path changes).
H2/H3/H5 do not bind P32 files (H3 already landed in P30; H2/H5
bind P33).

## P33 — Closeout (n5 §4 errata + n6 H5 map + n7 W4-fixture/W5)

Counts unchanged: **71 tools, 32+1 (33) entry rows**. Live tracker
writes remain H4-blocked post-merge parent actions (U4.C gate
fixture only — `design-n8 §1` W4 note); P33 merges with a
projection-only claim if no parent H4 record exists.

| Unit | Files (exact) | Work |
|---|---|---|
| U4.A | `.planning/ROADMAP.md`, `.planning/STATE.md` | H2 narrow errata **only** (D5 default in-P33 per n8; own-small-PR alternative recorded): n5 §4 enumerated live lines (ROADMAP phase-20/24 pending parentheticals, STATE header lines, `STATE.md:237` dangling ref) + one dated errata sentence per frozen block (decisions 25f/26e byte-identical); `ROADMAP.md:322-329` phase-27 double entry untouched (own HITL) |
| U4.B | `omp-plugin/scripts/planning_health.py`, `tests/test_planning_health.py`, `.planning/run-ledger/consolidation-map.json` (generated) | H5 checker_map: map GENERATED from STATE consolidation decisions; `planning_health` accepts the map (no `roadmap_phase_without_dir` for mapped phases); regeneration-diff check (AC-RISK-15) |
| U4.C | `tests/test_risk_live_read_gate.py` (new), `.planning/run-ledger/sync-map.json` (parent-completed only if H4 record exists) | R-15 live-read gate fixture (AC-RISK-14); parent live-read into sync-map before first live write per phase — worker sessions never flip `h4_resume` (F-N6-2) |
| U4.D | `.planning/CHANGELOG.md` (estate changelog per repo convention), `.planning/phases/29-routing/` audit record | STATE decision record for the programme close + closeout audit mapping every AC-* to evidence (AC-GATE-5); merge-evidence finalisation per PR (AC-MERGE-4) |

Entry: P32 merged. Exit: AC-RISK-11/14/15, AC-GATE-4/5, AC-MERGE-4
post-merge sequence per PR; phase marked COMPLETE only after
merge-SHA `foundation` green (never before).

Verify (P33): common set plus `-p 'test_planning_health.py'` /
`-p 'test_risk_*.py'` / `-p 'test_selection_corpus.py'`;
regeneration check
`python3 omp-plugin/scripts/planning_health.py --write-consolidation-map && git diff --exit-code -- .planning/run-ledger/consolidation-map.json`;
errata diff ⊆ n5 §4 enumerated lines (R-14 fixture); dry-run-twice
with a fallback prompt.

Rollback: squash-revert P33 (errata + checker map + generated map
removed atomically; frozen blocks were never touched, so no
history rewrite is ever needed).

H-flags: **H2, H4, H5 bind here**. H2=B (broad rewrite): STOP —
U4.A re-planned as its own HITL-gated PR (R-14 risk). H2=C (defer):
U4.A deleted, P-U8 qualification stands. H5=B (stub dirs): U4.B
becomes dir creation (17–19, 22–23, 26–28), checker untouched,
map+regeneration deleted. H5=C (exception list): U4.B deleted, no
health-clean claim ever. H4=B (worker grant): parent-only minting
relaxes to the named session; gate fixture unchanged. H4 with no
parent record: P33 still merges projection-only, live mode stays
off indefinitely (`design-n8 §7`).

## Common verify set (every PR P30–P33; `design-n8 §5`)

Wave gate = common set + per-PR targeted tests above; full
`python3 -m unittest discover -s tests` is the PR CI gate. All
commands exit 0 required; any non-zero = STOP that wave
(`design-n8 §8` fix-forward lane, same unit owner, same files;
two consecutive reds on one unit = escalate as design defect via
HITL record — never improvise a design change in a coding wave).

```
python3 omp-plugin/scripts/catalog_lint.py --repo .
python3 omp-plugin/scripts/tool_registry.py validate            # (registry surface per ci.yml:100-101)
python3 omp-plugin/scripts/suite_route.py --self-test
python3 omp-plugin/scripts/runner.py --self-test
python3 omp-plugin/scripts/quality_gate.py --self-test
# TS twin self-test per ci.yml:116-117 (suite_route.ts pattern parity)
python3 -m unittest discover -s tests
```

Dry-run twice, byte-identical, zero mutation (every wave from P30;
prompt per PR in its section):

```
TMP=$(mktemp -d)
python3 omp-plugin/scripts/runner.py --repo "$TMP" dispatch --prompt "PROMPT" --dry-run --json > "$TMP/out1.json"; echo "exit=$?"
python3 omp-plugin/scripts/runner.py --repo "$TMP" dispatch --prompt "PROMPT" --dry-run --json > "$TMP/out2.json"; echo "exit=$?"
diff "$TMP/out1.json" "$TMP/out2.json" && test ! -e "$TMP/.gsd"
rm -rf "$TMP"
```

Plus per-PR: Muse 5/5 r1-or-armed + `foundation` green on the
exact head SHA; post-merge `foundation` re-verified on the merge
SHA or a fix-forward PR opens and the phase is not complete
(AC-GATE-3, AC-MERGE-4).

## Rollback summary (`design-n8 §6`)

Every PR merges by squash, so rollback = one squash-revert PR per
wave, merged through the same gate (never force-push to `main`):
P29 docs revert; P30 atomic revert incl. exact leg restoration
(n4 §6.2); P31 atomic revert incl. restored `lifecycle`/`resume-pickup`
legs; P32 one-PR revert (or U3.B-only hunk revert, safe direction);
P33 atomic revert (frozen history never touched). Per-unit detail
in each PR section above.

## Stop conditions (`design-n8 §8`)

- Any verify command non-zero → STOP; no PR merge, no next-wave
  unit starts; fix-forward under same owner/files, whole gate
  re-runs green.
- Count drift vs §A table at any boundary → STOP (freeze broken;
  recount is a finding, not a fix-up).
- Corpus margin <2 on any positive, a parked case dispatching, or
  any n7 fixture red at its wave → STOP (fix phrase/cue in owner
  files; never lower the bar).
- Any forbidden-action proximity (F-A1 roadmap write, F-A3/F-A7
  live tracker write/create, F-A4 submodule/playbook edit, F-A2
  `PROTOCOL_FROZEN` flip, F-A5 agent merge) → STOP the wave and PR;
  revert offending hunks before re-verification.
- TOCTOU: O_EXCL infeasible in U3.B → unattended parallel dispatch
  stays disabled until signed expiring WVR-R3 exists before any W4
  live use; P32 may merge with the surface disabled and labelled.
- H2=B or H5=B/C → STOP P33 planning for the affected unit only;
  all other P33 units unaffected.

## Parallelization & dependency notes

- **Hot files are single-owner per wave** (`runner.py`,
  `suite_route.py`, `suite_route.ts`, `tools.json`,
  `tests/test_selection_corpus.py`); cross-wave re-ownership is
  sequential because PRs merge in order (`design-n8 §2`).
- **Tests land with their surface in the same PR** (U1.D1/U2.D/
  U3.A–D): a tool/entry never lands ahead of its corpus positive
  (AC-COUNT-2); risk fixtures land in the wave that first enables
  their surface (W1 set in P30, race/cleanup/drift-local in P32,
  live-read/consolidation in P33).
- **TS twin scope is pattern-table parity only** (n3 §9): no TS
  log writer, parser, or runner twin is created or claimed.
- **Live surfaces stay parent-gated**: P32 ships projection-mode
  sync + pure merge evaluator only; first live write per phase
  requires the parent-recorded H4 live-read in sync-map
  (AC-SYNC-2/7), which no PR in this plan performs by itself.
- **Host legs**: none introduced; every fixture is
  tempfile/offline/fixed-clock. Unrun legs record
  `simulated`/`unavailable`, never pass (honesty rules).
