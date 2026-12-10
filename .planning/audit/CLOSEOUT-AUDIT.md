# Programme closeout audit — SPE-47118 (P-SPE-19), SUPERSEDING

Date: 2026-12-11 · Audited tree: `main` @ `47bac66` (PR #20 merge) ·
Programme: Core upgrade (P-SPE-19), phases P1–P8, SPE-47119..47155.

**This audit expressly supersedes `.planning/audit/PROGRAMME-AUDIT.md`**
(the closing audit filed by the parallel lane, merged via PR #15 off
`f9b60b5`). That audit predates STATE decision 18, asserts a 28→21 tool
de-scope (its decision 17) taken on the false premise that the Phase 3
inventory was "not retrievable on this host", and closes P6/P7 on
evidence that the Phases 5–8 re-audit (2026-12-11) found insufficient.
It is retained in the tree as a historical record only; no claim in it
is operative. STATE decision 20 records this supersession.

Evidence basis: the Ultrathink plan and Phase 3 inventory
(`gsd-poteto-core-inventory.md`, gate-resolved 2026-12-11: 28 named
tools, G1–G7), the Phases 5–8 re-audit and Phase 4 report, the merged
tree at `47bac66` (registry, runner, gates, tests, `.gsd/` records,
`.planning/` tree), CI runs on `main`, and the Linear record read back
at closeout. The full local battery was re-run on the audited tree:
py_compile clean, all 13 module self-tests pass, **334 unit tests OK**,
`catalog_lint` in sync (28 tools, 23 suite-linked, 21 coupled claimed),
`tool_registry` validates the 28-tool registry, single-writer scan OK,
post-merge CI on `main` @ `47bac66` green (run 48667782043).

Vocabulary: **built** = code + tests merged on `main`; **wired** =
reachable through the Core surfaces (registry → runner dispatch →
verdict gate, catalog_lint coupling); **live** = actually executed
against real work with records filed in the tree.

## 1. Three-way reconciliation: plan vs Linear vs merged code

| Phase | Plan (28-tool design) | Linear (at closeout) | Merged code | Built / Wired / Live |
|---|---|---|---|---|
| P1 forensic (SPE-47119) | Evidence-index forensic of the Core tree | Done | Forensic record stands; its PARTIAL verdict (no subcommand surface existed) is the programme's baseline | n/a / n/a / n/a — evidence phase |
| P2 stabilisation (SPE-47125) | CI runs the real suites; drift guards | Done (subs 47126–47128 Done) | PR #10 + Phase 4 completion: CI `foundation` runs unit suites, 13 self-tests, catalog_lint quartet→quintet, quality gate, TS twin | built / wired (CI) / live (green on every programme merge) |
| P3 inventory (SPE-47129) | 28-tool inventory, scored, gate-resolved | Done (gate SPE-47133 with G1–G7 recorded) | Inventory is a planning artefact; its output is realised in the P4 registry | built (artefact) / wired (registry derives from it) / n/a |
| P4 orchestration (SPE-47134) | Registry as single source, dispatch + selection, verdict-gated completion, `.gsd/` run state | Done | Rival PRs #11–#15 pieces reconciled and completed by PR #17 (merge `7bdf325`, decision 18): 28-tool registry, `tool_registry.py` sole validator, shared verdict-leg derivation, HITL park on ambiguity | built / wired / live (dispatch + gate exercised by P6 run and conformance drills) |
| P5 primitives (SPE-47139) | Runner kinds, workbook verifier, loop wrapper | Done (stands per re-audit) | PR #12, adapted by PR #17 | built / wired / live for verifier + records + gate via the P6 run; **not live**: host-injected runner kinds have not spawned a live host subagent — the one surface never claimed otherwise |
| P6 flagship (SPE-47143, sub 47146) | Ralph Loop Milestone Tool, end-to-end on a real milestone, record under `.gsd/` | Done after remediation | PR #13 + #17 (tool), PR #19 (milestone v3 phases 10–11), PR #20 (run record) | built / wired / **live**: run on the repo's real 11-phase planning tree — state machine COMPLETE (exit 4), loop complete 11/11 criteria, both run records `done` through the verdict gate, filed under `.gsd/` |
| P7 conformance (SPE-47147, subs 47148–47150) | All 28 tools conform; missing workbooks authored; WW-task coverage decided | Done after remediation | PR #14 (conformance suite) + PR #17 (full-28 coupling) + PR #18 (two workbooks authored, decision 19) | built / wired (catalog_lint + conformance in CI) / live (334 tests green incl. remediated-coverage tests) |
| P8 adversarial + close (SPE-47151, sub 47155) | Adversarial drills + a closing audit that reconciles against the final tree | Done after remediation (this audit) | Drills: PR #15, `test_adversarial_drills.py` re-executes green against the reconciled primitives; closing audit: this document | built / wired / live (drills execute in CI) |

## 2. The 28-tool catalogue — final state

28/28 tools on `main`, registry-validated, conformance-green. Coverage
end-state (STATE decision 19, from the re-audit's open item):

- verify-forge and plugin-review graduated from WW-task placeholders
  to authored first-party workbooks (`omp-plugin/docs/forge-acceptance-workbook.md`,
  `omp-plugin/docs/readiness-workbook.md`), coupled through the same
  leg derivation and discovery as every other workbook leg.
- WW-task coverage accepted as the standing end-state for compat-pass
  (machine-produced scanner score) and plugin-forge (manifest-schema
  validation) — their checks are mechanical outputs of the named tasks.
- statechart-verify keeps `refuse-when-absent` (gate G2): it completes
  only when the WW statechart toolchain is present.

## 3. Discrepancies found and resolved

a. **The 28→21 de-scope (decision 17) — reversed.** It rested on a
   false premise (the inventory was on the Muse workstation all
   along). Decision 18 supersedes it; PR #17 restored all 28 tools.
b. **P6's missing run record — remediated.** The only prior end-to-end
   evidence was a temp-copy demonstration never filed in the tree.
   PRs #19/#20 stand up milestone v3 on real work and file the genuine
   run under `.gsd/` (the `.planning/` location in the original
   done-when is superseded by decision 18: Core writes run state only
   under `.gsd/`).
c. **P7's two unauthored workbooks — remediated** (PR #18, §2 above).
   SPE-47149, which did not stand as executed, is redone on the
   authored-workbook basis and closed with that receipt.
d. **Record hygiene (re-audit F1) — corrected at closeout.** The
   parallel lane marked phase parents Done while leaving delivered
   sub-issues in Backlog (P5 subs SPE-47140–47142, P6 subs
   SPE-47144/47145, P8 drill subs SPE-47152–47154). Each stands as
   delivered per the re-audit; their Linear states are corrected to
   Done at closeout with audit-citing receipts.
e. **Adjacent-lane change on `main`.** PR #16 (three-bot Muse Review
   caller template, merge `975435b`) landed between PRs #18 and #19
   from the multi-provider review programme. It touches CI caller
   configuration only, is not part of this programme's scope, and does
   not affect any claim above; it is recorded here so the tree's
   history reconciles.
f. **Branch protection.** The `Ultrathink Muse Review` required
   context was removed under the owner's Phase 2 direction ("Drop
   review from protection, merge now", 2026-12-11) and temporarily
   re-added by the parallel lane during P8; the Phase 4 session
   restored the foundation-only state for the reconciliation merges.
   As the final closeout step — after this audit merges — protection
   is restored to the original configuration recorded in the Phase 2
   report (required contexts `foundation` + `Ultrathink Muse
   Review`, all other settings as recorded there); the read-back
   verification is recorded on SPE-47151 and in the programme's
   remediation report.

## 4. Unverified / not claimed

- No live host subagent spawn through the runner's host-injected kinds
  (see P5). The runner's dispatch, gating, parking and record-keeping
  are live-proven; host execution remains the host's surface.
- Host-conditional UI tools (G3) are verified only as far as their
  declared legs resolve; no UI host run is claimed.
- verify-forge's workbook is a verification contract; no forge run
  against a real plugin build is claimed by this programme.

## 5. Verdict

All eight phases stand against the 28-tool design: P1–P5 as built,
P6–P8 as remediated above. The programme's merge rule held throughout
the remediation: every merge on green `foundation` CI, reviews skipped
by owner direction for this programme only.
