# Design n8 — frozen sequenced execution plan (waves, PRs, rollback)

Status: **FROZEN execution plan** (wave 5, graph n8). Executable without
new decisions except the five owner HITL answers H-1…H-5 (§7 flags every
step each answer can change). `gsd-core/` and `plugins/` are read-only in
every wave. No gates were run for this file; every command below is the
wave gate to run, not a claim it passed.

Inputs: `design-n2-ambiguities.md` (H-1…H-5, F-A1…F-A9),
`design-n3-routing.md` (62-tool matrix, parser, single +5, v2 log, corpus),
`design-n4-workbooks.md` (22 playbooks, 9 new entries, legs),
`design-n5-loop-gates.md` (state model, guardrail, gates, concurrency,
dry-run), `design-n6-sync-merge.md` (`integration_gate.py`, sync-map,
HITL records, merge evaluator), `design-n7-risks.md` (R-1…R-17 fixtures,
W1…W5 gates, waiver register). Locked: `canary_then_remaining`;
`planning_via_notion`; adopt-absolute 5/5; ONE workbook/step — strict HITL
ties; `rebalance` / `legs_plus_entries` / `first-token` / `full-corpus`.

**Assumed H-defaults (pending owner HITL; §7 gives the delta per answer):**
H-1 hybrid (hand-edit ROADMAP this run; guardrail + parser fix as own
tested tasks first) · H-2 narrow errata (enumerated live lines only) ·
H-3 canonical writer + tolerant reader · H-4 `.planning`-only coding +
parent live-read gate before any live write · H-5 consolidation map
generated from STATE decisions.

## 0. Count reconciliation — n3 × n4 interplay (resolved here, normative)

Baseline **verified in-tree this pass** (not taken on trust):
`tools.json` = **62 tools**; `suite_route._ENTRIES` = **24 rows**
(23 real entries + `fallback`); tools with `suite_entry` = 24 (incl.
`workbook-select` → `fallback`); null-suite tools = 38; scored candidates
= 61 (62 − `workbook-select`). n3's "24 incl. fallback" (§4.1) and n4's
"23+fallback" are the same baseline in two notations; this plan always
writes `real+fallback (rows)`.

n4 adds **9** tools/entries = canary `watch-pr` + 8 others
(`author-skill`, `design-eval`, `investigate`, `perf-issue`, `refactor`,
`runtime-forensics`, `trace-forensics`, `visual-parity`; n4 §5/§7).
Arithmetic, per PR (tools / real entries+fallback (rows) / suite-linked
tools / null-suite / scored / corpus positives):

| HEAD | Tools | Entries | Suite-linked | Null-suite | Scored | Positives |
|---|---|---|---|---|---|---|
| baseline = after P29 | 62 | 23+1 (24) | 24 | 38 | 61 | 62 (61 autonomous + 1 fallback) |
| after P30 (canary `watch-pr`) | 62+1 = **63** | 24+1 (25) | 25 | 38 | 62 | **63** |
| after P31 (+8 entries) | 63+8 = **71** | 32+1 (33) | 33 | 38 | 70 | **71** |
| after P32, P33 | 71 | 32+1 (33) | 33 | 38 | 70 | 71 |

Rules that make the interplay safe (no step may violate):

1. **n3's "exactly 62 positives" is the P29-baseline assertion only.**
   `TestCorpusCoverage` asserts *set equality with the live registry*;
   the PR that adds a tool updates the expected set in the same commit
   (P30: 62→63, P31: 63→71). A tool never lands ahead of its positive
   (n4 AC-N4-3, canary rule §10).
2. **Positives grow, negatives/parked don't shrink**: the n3-designed
   `NEGATIVE_CASES`/`PARKED_CASES` sets (P32) are written against the
   final 71-tool registry; cases designed at 62 whose rival set changes
   under the 9 new tools are re-scored in P32, never silently dropped.
3. **Assumption stated**: the 9 new tools are all suite-linked with
   `suite_entry` = their entry name, so null-suite stays 38 forever and
   scored = tools − 1 (`workbook-select`) at every step. If a coding
   wave finds a 10th candidate tool in-tree, STOP (§8) — counts above
   are the freeze.

**D-LOG (schema union — resolves n3 §7 × n4 §6.4 × n7 R-13).** n3 freezes
14 v2 keys (incl. `schema_version, ts, at, effective_prompt`); n4 §6.4
freezes 12 keys (incl. `workbook`, no `schema_version`/`ts`/
`effective_prompt`). Frozen union, both writers, this key order:
`schema_version, ts, at, tool, entry, workbook, mode, prompt,
effective_prompt, score, cues_matched, rivals, scores, rationale,
run_id` — **15 keys**, `schema_version=2`. n3's 14 are a subset (order
preserved, `workbook` inserted after `entry`); n4's 12 are a subset.
`read_selection_log` normalises both v1 shapes (n3 §7) and passes v2
through. If the owner rules exact-14 over union, only P30 unit U1.A's
writer key list changes (drop `workbook`); U1.D then asserts 14 — flagged
in §7, no other unit moves.

**D-SCORE.** n4 §3 is a sketch; n3 §2 is normative where they differ
(extended bare-name test, runner adds +5 only when the hyphen pattern
misses). Implement n3 §2; the n4 outcome (exactly one +5) is identical
for hyphen-form names.

**D-DRYRUN (timing pulled forward).** n5 places the runner in the
"scoring phase" gap register (GAP-n5-1/2) and dry-run in "runner phase"
(GAP-n5-5). This plan lands `dispatch --dry-run` (n5 §8 contract verbatim)
in **P30**, because every wave gate below requires dry-run-twice
byte-identical evidence. Contract unchanged; only the wave moves.

**D-GUARD.** n7 R-12 strengthens n5 §3 max-only refusal to a
Progress-set difference (`parsed set ⊊ raw set` ⇒ exit 2). Implement the
n7 set form at both the write entrypoint and inside `_sync_progress`;
n5's max form is subsumed (a set difference implies max difference or a
hole the max form misses).

## 1. PR decomposition (5 PRs, sequential merges, canary first)

| PR | Wave | Title / scope | H-flags (§7) |
|---|---|---|---|
| **P29** | W0 | **Canary spec PR (first).** Phase-29 spec + ledger adoption; docs only, zero code, zero live writes | H-1 hand-edit path; H-3/H-4/H-5 recorded-assumption only |
| **P30** | W1 | Routing-core canary: first-token parser, single +5, canonical log (D-LOG), `watch-pr`, `dispatch --dry-run` | **H-3 critical path** |
| **P31** | W2 | Workbook wiring: remaining 8 entries/tools, F-1/F-3 legs, cue rebalance, docs | — (none binds) |
| **P32** | W3 (+W2 corpus completion) | Corpus completion + §5 promotions; roadmap guardrail; O_EXCL concurrency; dry-run lock advisory; `integration_gate.py` + HITL/sync-map local surfaces; R-11/R-12/R-4(local) fixtures | H-1 guard lands (tool writes still frozen); H-4 map ships null-live |
| **P33** | W4-fixture + W5 | Closeout: H-2 errata, H-5 consolidation map in `planning_health`, R-15 live-read gate fixture, merge-evidence procedure | **H-2, H-4, H-5 bind here** |

Merge rule (every PR, n6 §4): `foundation` + `Ultrathink Muse Review`
green on the exact head SHA, Muse 5/5 `armed` (armed auto-merge is the
only executor; agents never merge, F-A5), rubric P1/P2/P3/P5 evidenced +
P4 `pending_post_merge` pre-merge; post-merge `foundation` re-verified on
the merge SHA (n6 §4.6) or a fix-forward PR opens and the phase is **not**
complete. P32 is the largest PR by design (corpus + three disjoint new-code
surfaces); it stays reviewable because its units (§3) are file-disjoint
and each unit's tests land in the same PR.

n7 wave mapping: W0→P29, W1→P30, W2→P31+P32(corpus), W3→P32,
W4→P33 (fixture/gate only — live writes remain H-4-blocked post-merge
parent actions, §6), W5→P33.

## 2. Global rules (bind every wave)

- **Hot files have exactly one owner unit per wave**: `runner.py`,
  `suite_route.py`, `suite_route.ts`, `tools.json`,
  `tests/test_selection_corpus.py`. Parallel units in a wave never share
  a path (checked per wave tables below). Cross-wave re-ownership is
  sequential (PRs merge in order), which is safe.
- **Forbidden throughout**: `roadmap_crud` write verbs on the real
  `.planning/ROADMAP.md` (F-A1, until the H-1 parser fix + round-trip
  test — not in this plan's PRs); any edit under `gsd-core/`/`plugins/`
  or to the 22 playbook files (F-A4; n4 §1 sha256 list is the tripwire);
  live Linear/Notion writes or creates (F-A3/F-A7); flipping
  `PROTOCOL_FROZEN` (F-A2/R-17); agent merges (F-A5).
- **Every wave gate** runs the common set (§5) plus its targeted tests.
  A red gate = STOP (§8); waves never advance red, PRs never merge red.

## 3. Waves — units, exact files, dependencies

### W0 / P29 — canary spec PR (docs only; enables nothing live)

| Unit | Files (exact) | Work |
|---|---|---|
| U0.A | `.planning/phases/29-routing-programme/REQUIREMENTS.md`, `.planning/phases/29-routing-programme/PLAN.md` | Phase-29 spec: Given/When/Then ACs importing n3 §10, n4 §9, n5 §§3/5/6/8, n6 §7, n7 §5 by reference; PLAN.md = this file's §§0–8 condensed (waves/PRs/counts) |
| U0.B | `.planning/run-ledger/design-n2-ambiguities.md`, `design-n3-routing.md`, `design-n4-workbooks.md`, `design-n5-loop-gates.md`, `design-n6-sync-merge.md`, `design-n7-risks.md`, `design-n8-plan.md` | Adopt wave-2…5 designs as the phase-29 ledger (files as written; no edits) |
| U0.C | `.planning/ROADMAP.md`, `.planning/STATE.md` | **Hand-edit only** (never `roadmap_crud`): add phase-29 heading + Progress line + STATE entry, consistent triple (H-1 hybrid resume condition). No other lines touched |

Parallel: U0.A ∥ U0.B ∥ U0.C (disjoint paths). Depends on: nothing.
Enables: W1. Verify (§5 W0 set). Rollback: squash-revert P29 (docs only;
no state to unwind).

### W1 / P30 — routing-core canary (local dispatch only; n7 W1)

| Unit | Files (exact) | Work |
|---|---|---|
| U1.A (hot lane) | `omp-plugin/scripts/runner.py`, `omp-plugin/scripts/suite_route.py` | n3 §2 `score_tool` single-+5; n3 §3 first-token parser + `select_tool`/`dispatch` wiring (`effective_prompt`, `selection.workbook`); `dispatch --dry-run` per n5 §8/D-DRYRUN; D-LOG 15-key writer in `suite_route.append_selection_log` + tolerant `read_selection_log`; delete `runner._append_selection_log`; `watch-pr` entry + PRIORITY (below `ci-ship`) + seed patterns (n4 §6.2) + `--self-test` watch/watch-land cases |
| U1.B | `omp-plugin/scripts/suite_route.ts` | Twin mirror of U1.A's `watch-pr` entry/PRIORITY/patterns only (identical regex strings + weights). No log writer, no parser (n3 §9: TS behavioural parity beyond the pattern table is not claimed) |
| U1.C | `omp-plugin/registry/tools.json`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/docs/command-suite.md`, `omp-plugin/docs/workbook-routing.md` | `watch-pr` tool row (`suite_entry: watch-pr`, sole leg `babysit.md`, ≥1 cue ≥2); `ci-ship` legs → `[shipping.md]` only; SKILL suite table +1 row + first-token text; `## watch-pr` section (drive/threads-only/check modes) + `ci-ship` trim; workbook-routing watch row |
| U1.D1 (tests, hot) | `tests/test_runner.py`, `tests/test_selection_log.py`, `tests/test_selection_corpus.py`, `tests/test_workbook_verifier.py` | First-token + single-+5 + dry-run-zero-mutation tests (`test_runner.py`); D-LOG fixed-clock byte-identical + v1-runner/v1-suite/v2/blank normalisation (R-13); watch-pr positive + coverage set 62→**63** + watch-vs-land cases (AC-N4-5 subset); leg discovery (watch-pr→babysit, ci-ship→shipping only) |
| U1.D2 (new fixtures, W1 risks) | `tests/test_risk_crash_windows.py` (R-1a/c), `tests/test_risk_duplicates.py` (R-2 PR-scope), `tests/test_risk_concurrency.py` (R-3 sequential), `tests/test_risk_injection.py` (R-5), `tests/test_risk_secret_canary.py` (R-6), `tests/test_risk_determinism.py` (R-7), `tests/test_risk_stale_sha.py` (R-8 checker), `tests/test_risk_retry_caps.py` (R-9), `tests/test_risk_waiver_scoring.py` (R-10), `tests/test_risk_protocol_frozen.py` (R-17) | n7 fixture specs, tempfile/offline/fixed-clock only |

Parallel: U1.B ∥ U1.C ∥ U1.D2 from design text; U1.A is the serial hot
lane; U1.D1 depends on U1.A+B+C merged in-branch (tests assert landed
tables). Inter-wave: W1 needs W0 merged (phase-29 exists). Enables:
local runner dispatch for `watch-pr` + parser/scoring/log; **no**
autonomous enablement for the other 8 entries (they don't exist yet),
no live writes. Rollback: squash-revert P30; restore `ci-ship` legs to
`[shipping.md, babysit.md]` (prior values recorded n4 §6.2); v1 log
lines already written remain readable by the reverted-or-replaced
reader only if the revert keeps `read_selection_log` — therefore the
rollback is a revert PR, never a force-push/reset of shared history.

### W2 / P31 — workbook wiring + rebalance (n7 W2; counts 63→71)

| Unit | Files (exact) | Work |
|---|---|---|
| U2.A (hot) | `omp-plugin/scripts/suite_route.py` | 8 `_ENTRIES` rows + PRIORITY block immediately before `lifecycle`, ordered `perf-issue, refactor, investigate, visual-parity, trace-forensics, runtime-forensics, design-eval, author-skill` (n4 §5); `watch-pr` untouched |
| U2.B | `omp-plugin/scripts/suite_route.ts` | Twin mirror of U2.A's 8 rows/PRIORITY (pattern-table parity only) |
| U2.C | `omp-plugin/registry/tools.json`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/docs/command-suite.md`, `omp-plugin/docs/workbook-routing.md` | +8 tool rows (sole playbook leg each, ≥1 cue ≥2, done-checks); F-1 `lifecycle.playbooks=[]`; F-3 `resume-pickup.playbooks=[session-pickup.md]` (full upstream path) + ww_note fix (`ww_task`/artefacts retained); n3 §4.2 weak-20 (cue2 1→2 + cue3) + §4.3 cue-less-12 appended cues (**same unit serialises inside `tools.json`**); SKILL +8 rows, stale "28 registered tools" → first-token + count 71; CS +8 sections + lifecycle no-leg line + resume leg line; WR T1–T4 restated (T4 prose-only) |
| U2.D | `tests/test_selection_corpus.py`, `tests/test_tool_registry.py`, `tests/test_workbook_verifier.py` | +8 positives (canonical phrases from n4 §5 seed cues), coverage set 63→**71**, margin-≥2 asserts (n3 §6.1 rule 4); 71-row registry + sole-leg/none-leg asserts (AC-N4-1/2); leg discovery over changed rows |

Verify-only (fail = finding, never silent edit): `tests/test_catalog_lint.py`,
`tests/test_pstack_docs_check.py`, `omp-plugin/scripts/catalog_lint.py`,
`omp-plugin/scripts/workbook_verifier.py`,
`omp-plugin/docs/verification-protocol.md` (n4 §8).
Parallel: U2.A ∥ U2.B ∥ U2.C; U2.D after A+B+C in-branch. Depends: W1
merged. Enables: autonomous selection surface for all 71 tools **only
after P32 completes the corpus** — between P31 and P32 merges, selection
of the 8 new tools is present but the full-corpus gate is honestly
`simulated` (positives land, negatives/parked complete in P32); no claim
of W2 completion until P32's corpus unit is green. Rollback:
squash-revert P31 (restores legs incl. lifecycle `feature.md` claim and
`resume-pickup` empty legs; 8 rows/entries removed atomically with
their positives in U2.D).

### W3 / P32 — corpus completion + loop hardening + integration gate (n7 W2-close + W3)

| Unit | Files (exact) | Work |
|---|---|---|
| U3.A (hot) | `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, `tests/test_selection_corpus.py` | n3 §5 six pattern appends (`ci-ship`×2, `secure-gate`×2, `plan-forge`×2, py+ts identical strings); promote `ship_synonym_land_pr`/`security_audit`/`forge_plan` xfail→strict (programme-brief xfail **stays**, n3 §5.3 non-goal); full `NEGATIVE_CASES`/`PARKED_CASES`/`FIRST_TOKEN_CASES` (n3 §6.2–6.4) proven against the 71-tool registry; frozen-22 regression guard (n3 §8) |
| U3.B | `omp-plugin/scripts/runner.py`, `omp-plugin/scripts/roadmap_crud.py`, `tests/test_runner.py`, `tests/test_roadmap_guard.py` (new), `tests/test_risk_concurrency.py` (race section) | Concurrency scan-refusal (n5 §6) + **O_EXCL record creation** closing the TOCTOU race (n7 R-3 path 1 — preferred; waiver path 2 only if a human signs WVR-R3 before W4, §8); dry-run `lock_holders` advisory (n5 §8.3); D-GUARD set-difference refusal at entrypoint + `_sync_progress` (R-12), `list` unaffected, file byte-identical on refusal; guard fixture battery (canonical / current-shape / bypass / empty) |
| U3.C | `omp-plugin/scripts/integration_gate.py` (new), `tests/test_integration_gate.py` (new), `.planning/run-ledger/sync-map.json` (new), `.github/workflows/ci.yml` | n6 helper: `project` (pure `.planning` reader → payloads+digests, secret-pattern reuse from `quality_gate`), `hitl-validate` (§3.3–3.4 reuse/stale/already-answered), `merge-gate` (§4.1–4.3 pure SHA-bound evaluator); `--self-test` asserts **no transport imports** (F-N6-1). `sync-map.json` ships projection-mode shape (`h4_resume:null`, live fields null, `planning_dir:null` until H-5 map — parent-authored file, code only validates it). `ci.yml` +1 line (`integration_gate.py --self-test`, core guard 29→30) |
| U3.D | `tests/test_risk_cleanup.py` (new; R-11/R-14 mechanism on tempfile copies), `tests/test_risk_drift.py` (new; R-4 local part), `tests/test_roadmap_crud.py` (existing canonical tests — edit only if the guard legitimately changes a fixture) | Fixtures proving the P33 cleanup diff ⊆ enumerated lines before P33 touches real files |

Parallel: U3.A ∥ U3.B ∥ U3.C ∥ U3.D (disjoint; note `test_risk_concurrency.py`
is owned by U3.B this wave — U1.D2's sequential section is already merged).
Depends: W2 merged. Enables: roadmap writes **on fixture-shaped docs
only** (real-ROADMAP writes still F-A1-frozen until the separate H-1
parser-fix task, not in this plan); local HITL minting + merge evaluator
usable (pure/local, n6 §6). Zero-new-violation differ stays **procedural**
(base counts in PR body, n5 §5) — labelled, never claimed automated.
Rollback: squash-revert P32 as one PR; if only U3.B must unwind, revert
just the `roadmap_crud.py` + guard-test hunks (guard removal re-freezes
roadmap writes — safe direction); `integration_gate.py` removal also
removes its one `ci.yml` line in the same revert.

### W4+W5 / P33 — closeout (errata, consolidation map, live-read gate fixture)

| Unit | Files (exact) | Work |
|---|---|---|
| U4.A | `.planning/ROADMAP.md`, `.planning/STATE.md` | H-2 narrow errata **only**: n5 §4 enumerated live lines (ROADMAP phases 20/24 pending parentheticals, STATE header lines, `STATE.md:237` dangling ref) + one errata sentence per frozen block (decisions 25f/26e byte-identical); `ROADMAP.md:322-329` phase-27 double entry untouched (own HITL) |
| U4.B | `omp-plugin/scripts/planning_health.py`, `.planning/run-ledger/consolidation-map.json` (new, generated), `tests/test_planning_health.py`, `tests/test_risk_consolidation_map.py` (new), `.planning/run-ledger/sync-map.json`, `.github/workflows/ci.yml` | H-5 option A: `planning_health` gains `--write-consolidation-map` generation mode + map consumption (mapped phases never emit `roadmap_phase_without_dir`); committed generated map (17–19, 22–23, 26–28 ownership from STATE records); regeneration-diff CI line (regenerate → `git diff --exit-code` on the map); `sync-map.json` `planning_dir` fields filled **from the generated map's result** (n6 §0 sequencing note — not a second hand map); R-16 mutation fixtures |
| U4.C | `tests/test_risk_live_read_gate.py` (new; R-15 a–d, fake tracker+clock), `tests/test_risk_duplicates.py` (tracker section), `tests/test_risk_crash_windows.py` (R-1b section), `tests/test_risk_drift.py` (live section), `tests/test_risk_stale_sha.py` (claim section), `tests/test_risk_waiver_scoring.py` (W5 section) | W4/W5 fixture completions. **No live write ships in P33**: the gate refuses unless a parent-recorded live-read record exists, is fresh, and its Graph ID matches the target (parent-authored post-merge, F-N6-2); otherwise mirrors report unavailable, never faked. |
| U4.D | `.planning/phases/29-routing-programme/CLOSEOUT.md` (new) | Merge-evidence procedure: per-PR rubric table (n6 §4.3), §4.6 post-merge sequence, and the generated-paths register — `.planning/run-ledger/sync-state.json`, hitl records, merge-evidence files (all generated by callers post-freeze, never fabricated in a coding PR). |
Parallel: U4.A ∥ U4.B ∥ U4.C ∥ U4.D (U4.B owns sync-map.json this wave; U4.A owns ROADMAP/STATE). Depends: W3 merged (guard + cleanup fixture + integration gate). Enables: health-clean claim only via the generated map (H-5A), errata-clean live lines (H-2A); live sync stays default-off until the post-merge parent H-4 record exists. Rollback: squash-revert P33; errata revert restores stale lines (safe, worse truthfulness only); removing the map consumption re-freezes health-clean claims.

## 4. Inter-wave dependencies (hard edges, in order)

W0 → W1 (phase-29 exists before any code) → W2 (watch-pr + parser + log
landed; TS parity proven) → W3 (71-tool tables frozen; corpus completes
against them; guard lands before any errata edit is machine-checked) →
W4/W5. No edge may be skipped or reordered: P31 needs P30's
`test_selection_corpus.py` coverage-set mechanism; P32 corpus needs
P31's final registry; P33 errata needs P32's cleanup fixture (R-11/R-14)
green first; P33 map consumption needs P32's `sync-map.json` shape.

## 5. Verification commands (per wave; run all, exit 0 required)

Common set (every code wave W1–W4/W5; W0 runs the subset marked):

    python3 omp-plugin/scripts/catalog_lint.py --repo .
    node omp-plugin/scripts/suite_route.ts --self-test
    python3 omp-plugin/scripts/suite_route.py --self-test
    python3 omp-plugin/scripts/runner.py --self-test
    python3 omp-plugin/scripts/quality_gate.py --self-test

Dry-run twice, byte-identical, zero mutation (W1 onward; prompt per wave
in brackets — W1 `watch the PR and report CI status`, W2 `refactor the
parser without changing behavior`, W3 a parked tie, W4/W5 a fallback
prompt):

    TMP=$(mktemp -d)
    python3 omp-plugin/scripts/runner.py --repo "$TMP" dispatch --prompt "PROMPT" --dry-run --json > "$TMP/out1.json"; echo "exit=$?"
    python3 omp-plugin/scripts/runner.py --repo "$TMP" dispatch --prompt "PROMPT" --dry-run --json > "$TMP/out2.json"; echo "exit=$?"
    diff "$TMP/out1.json" "$TMP/out2.json" && test ! -e "$TMP/.gsd"
    rm -rf "$TMP"

Targeted unittests per wave (stdlib unittest, `-p` pattern; full
`python3 -m unittest discover -s tests` is the PR CI gate, targeted is
the wave gate):

- W0 (docs subset): `python3 omp-plugin/scripts/planning_health.py --self-test`; `python3 omp-plugin/scripts/quality_gate.py links`; `git diff --stat` contains only the §3 W0 paths (no `roadmap_crud.py` execution anywhere).
- W1/P30: `-p 'test_runner.py' -p 'test_selection_log.py' -p 'test_selection_corpus.py' -p 'test_workbook_verifier.py' -p 'test_risk_*.py'` (each pattern separately), plus `python3 omp-plugin/scripts/run_record.py scan` (single-writer).
- W2/P31: `-p 'test_selection_corpus.py' -p 'test_tool_registry.py' -p 'test_workbook_verifier.py' -p 'test_catalog_lint.py'`; registry parse asserting 71 tools / 33 entry rows (§0).
- W3/P32: `-p 'test_selection_corpus.py' -p 'test_runner.py' -p 'test_roadmap_guard.py' -p 'test_roadmap_crud.py' -p 'test_integration_gate.py' -p 'test_risk_*.py'`; `python3 omp-plugin/scripts/integration_gate.py --self-test`; roadmap-guard fixture asserts byte-identical file on refusal.
- W4/W5/P33: `-p 'test_planning_health.py' -p 'test_risk_*.py' -p 'test_selection_corpus.py'`; regeneration check: `python3 omp-plugin/scripts/planning_health.py --write-consolidation-map && git diff --exit-code -- .planning/run-ledger/consolidation-map.json`; errata diff ⊆ n5 §4 enumerated lines (R-14 fixture).

## 6. Rollback per wave (summary; per-unit detail in §3)

Every PR merges by squash, so rollback = one squash-revert PR per wave,
merged through the same gate (never force-push to `main`): P29 docs
revert §3; P30 revert restores `ci-ship` two-leg state and v1 writers
(reader-compatible per D-LOG tolerant read — revert PR keeps
`read_selection_log` if v2 lines exist in any retained log); P31 revert
removes 8 tools/entries/positives atomically and restores F-1/F-3 prior
legs; P32 revert is all-or-nothing except the guard-only hunk path
noted in §3 (guard removal is the safe direction — it re-freezes
roadmap writes); P33 revert restores stale lines and un-consumes the
map (health-clean claims freeze again). Post-merge red `foundation`
on the merge SHA (n6 §4.6 step 2) opens a fix-forward PR and the phase
stays incomplete — that is the rollback trigger, not an exception.

## 7. H-dependency flags per PR (what changes if an owner answer differs)

| PR | Binds | If the answer differs from the assumed default |
|---|---|---|
| P29 | H-1 (hand-edit), H-3/H-5 recorded only | H-1=B (parser-first): U0.C unchanged (hand-edit is safe under every answer); a parser-fix task is inserted before any future tool write — P32's guard still lands. H-3=A/B or H-5=B/C: spec text in U0.A changes wording only; no unit files move |
| P30 | **H-3** | H-3=A (unify on runner shape, no tolerant suite reader): U1.A drops suite-v1 normalisation, U1.D1's R-13 mixed-file case shrinks — wave still lands, older suite-shaped lines become unreadable-by-design (recorded loss). H-3=B (compat forever): U1.A/U1.D1 log work deleted entirely; R-13 fixture deleted; F-A9 stays permanent. D-LOG owner ruling exact-14: drop `workbook` key only (§0) |
| P31 | none | No H answer changes any P31 file. (H-1=B would add a parser task *around* P31, never inside it) |
| P32 | H-1 (guard timing), H-4 (map shape) | H-1=A (forbid forever): U3.B guard still lands (harmless), parser task removed from future planning. H-4 any answer: `sync-map.json` still ships null-live in U3.C; only the post-merge parent completion path changes (P33/U4.C gate unchanged) |
| P33 | **H-2, H-4, H-5** | H-2=B (broad rewrite): STOP — U4.A scope is re-planned as its own HITL-gated PR (frozen-history violation risk, R-14). H-2=C (defer): U4.A deleted; merge verdicts keep the P-U8 qualification. H-5=B (stub dirs): U4.B becomes dir creation (17–19, 22–23, 26–28), checker untouched, map+regeneration deleted. H-5=C (exception list): U4.B deleted; no health-clean claim ever. H-4=B (worker grant): parent-only minting (F-N6-2) relaxes to the named session; gate fixture unchanged. H-4=C-assumed with no parent record: P33 still merges (projection-only claim), live mode stays off indefinitely |

## 8. Stop conditions (red wave → fix-forward lane; never advance)

- **Any §5 command exits non-zero in a wave** (parity, self-test,
  targeted unittest, dry-run mutation or non-identical twin output):
  STOP that wave. No PR merge, no next-wave unit starts. A fix-forward
  lane opens under the **same unit owner, same files**; the whole wave
  gate re-runs green before advance. Two consecutive reds on the same
  unit → escalate as a design defect (HITL record, n6 §3) — never
  improvise a design change inside a coding wave.
- **Count drift**: `tools.json` / `_ENTRIES` counts ≠ §0 table at any
  wave boundary → STOP (freeze broken; recount is a finding, not a fix-up).
- **Corpus margin under 2 on any positive, or a parked case dispatching, or any n7 fixture red at its wave → STOP (phrase/cue defect: fix in U-owner's files, never lower the bar).
- **Forbidden-action proximity**: any diff/log showing a `roadmap_crud` write on the real ROADMAP (F-A1), a live tracker write or create (F-A3/F-A7), a `gsd-core/`/`plugins/`/playbook edit (F-A4), a flipped `PROTOCOL_FROZEN` (F-A2/R-17), or any agent merge (F-A5) → STOP the wave and the PR; revert the offending hunks before any re-verification.
- **TOCTOU fallback**: if O_EXCL creation proves infeasible in U3.B, unattended parallel dispatch stays disabled (attended sequential only) until a human-signed, time-boxed WVR-R3 waiver naming expiry before any W4 live use exists (n7 §4) — the wave may merge with the surface disabled and labelled, never claimed solved.
- **H-2=B or H-5=B/C answers** (§7): STOP P33 planning, re-plan the affected unit under its own HITL; all other P33 units unaffected.

## 9. Verification of this plan (machine-checkable)

- **AC-N8-1 (counts)**: tokens `62+1 = **63**`, `63+8 = **71**`, `23+1 (24)` → `32+1 (33)` present in §0. (grep on this file.)
- **AC-N8-2 (units)**: every unit row in §3 names exact file paths and its wave's §5 commands; no two parallel units in a wave share a path (hot-file single-owner rule, §2). (Row inspection per wave table.)
- **AC-N8-3 (PR/H flags)**: §1 lists P29–P33 with the canary P29 first; §7 has one row per PR naming H-1…H-5 binding or "none" (P31).
- **AC-N8-4 (rollback/stop)**: §3 per-unit rollback + §6 summary + §8 fix-forward lane present; no wave advances on red.
- **AC-N8-5 (no new decisions)**: every open choice is routed to an H-packet (§7), D-LOG/D-SCORE/D-DRYRUN/D-GUARD (§0), or the WVR-R3 waiver path (§8) — nothing else requires a decision to execute.

Method: designs n2–n7 read whole; baseline counts verified against the
tree (`tools.json` parse, `_ENTRIES` length, `ci.yml` command lines).
No gates/formatters/suites run. One file written: this plan.