# Programme audit — SPE-47118 (P1–P8 closing verification)

Date: 2026-12-10 · Branch: `feat/spe-47151-p8-closing-audit` off `main` @
`f9b60b5` (PR #14 merge). Programme: SPE-47118, phases P1–P8; P1–P7 landed
via PRs #10–#14, P8 is this audit (SPE-47151).

Evidence basis (read, not re-run by this lane): `.planning/STATE.md`,
`docs/suite/SYNTHESIS.md` §"Core upgrade programme P7",
`docs/quality/BAR.md` gate B7, `.github/workflows/ci.yml`, and `git log`
on `main`. Every claim below cites a PR, commit, test path, or doc line.
Claims with no such pointer are listed under §4 Unverified, not asserted.

## 1. Three-way audit: Ultrathink plan vs Linear record vs merged code

| Phase | Ultrathink plan (SPE-47118 P1–P8 + owner decisions) | Linear record | Merged code (`git log` on `main`) |
|---|---|---|---|
| P1 | Forensic / baseline phase of the programme (STATE decision 16 references "the Phase 1 forensic" as the baseline P2 stabilises) | SPE-47119 — done | No programme PR in the #10–#14 range; forensic baseline predates PR #10 (decision 16, STATE.md:108–116) |
| P2 | Stabilisation: CI runs the real test suites + TS twin under a full-table drift guard (owner-directed, STATE decision 16) | SPE-47125 — done, PR #10 | `16bf3ce` fix(core) Phase 2 stabilisation, merged `42bd205` (PR #10): `.github/workflows/ci.yml`, `catalog_lint.py`, `tests/test_catalog_lint.py` |
| P3 | Design/contracts phase preceding the P4 orchestration contract | SPE-47129 — done | No separate PR cited in the #10–#14 range; P4 (PR #11) is the first code-bearing programme PR after P2 |
| P4 | Orchestration contract: registry + lint, verdict gating, single-writer run records, selection logging | SPE-47134 — done, PR #11 | `b3dae0e` merged `a098593` (PR #11): `omp-plugin/registry/tools.json`, `registry_lint.py`, `verdict_gate.py`, `run_record.py`, `tests/test_registry_lint.py`, `test_verdict_gate.py`, `test_run_record.py`, `test_selection_log.py` |
| P5 | Executable primitives: subagent runner, workbook verifier, loop wrapper | SPE-47139 — done, PR #12 | `46612ad` merged `95e8dd7` (PR #12): `subagent_runner.py`, `workbook_verifier.py`, `loop_wrapper.py` + their tests |
| P6 | Flagship: Ralph Loop Milestone Tool | SPE-47143 — done, PR #13 | `9c6aad7` merged `e3f63f7` (PR #13): `ralph_milestone_tool.py` + `tests/test_ralph_milestone_tool.py`, registry update |
| P7 | Catalogue conformance over the suite entries; de-scoped by owner HITL decision C (STATE decision 17) | SPE-47147 — done-de-scoped, PR #14 | `1ccefa2` merged `f9b60b5` (PR #14): `tests/test_catalogue_conformance.py`, STATE decision 17, SYNTHESIS P7 section |
| P8 | Closing verification and audit: three-way audit, adversarial drills, CI green on `main`, closeout record (this file) | SPE-47151 — this audit | Branch `feat/spe-47151-p8-closing-audit` off `main` @ `f9b60b5`; this doc + STATE closeout lines |

### Discrepancies (all explained; no unexplained discrepancies beyond these)

a. **ROADMAP v1/v2 milestone vs Linear programme phases — distinct scopes,
   both complete.** `.planning/ROADMAP.md` tracks milestone v1 (phases 1–5)
   and v2 Core Quality (phases 6–9) under Linear project P-SPE-17
   (SPE-47096..47100), closed by PR #8 (`709e9ed`, merge `e61e4a5`) and the
   planning-closure backfill PR #9 (`47eb76b`) — "9/9" in ROADMAP terms.
   The SPE-47118 programme (P1–P8, SPE-47119..47151) is a separate, later
   tracking scope on top of that base. Same repo, different phase numbering;
   neither completion claim contradicts the other (STATE.md:3–6, 132–143).

b. **P7 catalogue: 28 candidates vs 21 shipped — de-scoped by owner
   decision, remainder unverified.** Scope is the existing 21 suite entries
   only (owner HITL decision C, 2026-12-10; STATE decision 17,
   STATE.md:117–130; SYNTHESIS.md:239–254). The full 28-candidate catalogue
   in `~/workspace/gsd-poteto-core-inventory.md` §6–7 (SPE-47132) is not
   retrievable on this host (`ls` — No such file or directory), so
   candidates beyond the 21 are de-scoped pending inventory retrieval,
   recorded not silently dropped. Restore path: retrieve the inventory
   (§6–7, SPE-47132), then re-scope SPE-47147.

c. **Stale "pending at join" wording in phase SUMMARYs — cosmetic.**
   `.planning/phases/06-planning-truth/06-01-SUMMARY.md`,
   `07-ci-gates/07-01-SUMMARY.md`, `08-tests-ts/08-01-SUMMARY.md`, and
   `09-wiring-audit/09-01-SUMMARY.md` still read "PR/CI pending at join".
   Superseded by the PR #8 merge (`e61e4a5`) and PR #9 backfill
   (`47eb76b`); wording only, no status impact.

## 2. Components: Built / Wired / Live (separately)

"Live" = demonstrated at join via the named test, CI step, or demo pointer.
CI wiring is `foundation` gate B7 (`docs/quality/BAR.md:69`;
`.github/workflows/ci.yml:66–96`).

| Component | Built | Wired | Live (evidence pointer) |
|---|---|---|---|
| Registry + lint (`omp-plugin/registry/tools.json`, `registry_lint.py`) | P4, PR #11 (`b3dae0e`) | CI: `registry_lint.py --self-test` + `registry_lint.py validate` (ci.yml:71, 80); BAR B7 | Registry holds exactly 21 entries (validated at audit read); `tests/test_registry_lint.py` under `unittest discover` (ci.yml:88) |
| `verdict_gate` | P4, PR #11 (`b3dae0e`) | CI self-test (ci.yml:72); BAR B7 | `tests/test_verdict_gate.py` (ci.yml:88) |
| `run_record` + scan (single-writer `.planning/runs`) | P4, PR #11 (`b3dae0e`) | CI self-test + `run_record.py scan` (ci.yml:73, 82); BAR B7 | `tests/test_run_record.py` (ci.yml:88); scan exits clean in CI |
| Selection logging (`suite_route` + log) | P4, PR #11 (`b3dae0e`, `suite_route.py` changed) | CI self-test (ci.yml:67) + full-table TS parity guard (P2, PR #10) | `tests/test_selection_log.py` (ci.yml:88) |
| `subagent_runner` | P5, PR #12 (`46612ad`) | CI self-test (ci.yml:74); BAR B7 | `tests/test_subagent_runner.py` (ci.yml:88). Runner *kinds* remain host-injected — see §4 |
| `workbook_verifier` | P5, PR #12 (`46612ad`) | CI self-test (ci.yml:75); BAR B7 | `tests/test_workbook_verifier.py` (ci.yml:88); `verify_and_complete` at `workbook_verifier.py:267` |
| `loop_wrapper` | P5, PR #12 (`46612ad`) | CI self-test (ci.yml:76); BAR B7 | `tests/test_loop_wrapper.py` (ci.yml:88); stall → `escalated_hitl` (`loop_wrapper.py:200`), `format_hitl_evidence` (:224) |
| `ralph_milestone_tool` | P6, PR #13 (`9c6aad7`) | CI self-test (ci.yml:77); BAR B7 | `tests/test_ralph_milestone_tool.py` (ci.yml:88); live demo record on a real milestone per P6 lane evidence |
| Catalogue conformance (21 entries) | P7, PR #14 (`1ccefa2`) | BAR B7 names `tests/test_catalogue_conformance.py`; run by `unittest discover` (ci.yml:88) | `tests/test_catalogue_conformance.py` asserts exactly 21 entries (its :80–81) |
| `memory_bridge` | Pre-existing (Core expansion, PR #6 `dc64cce`; SYNTHESIS.md:125–126) | SKILL wiring: `omp-plugin/skills/gsd-poteto/SKILL.md:119` (P9-v2); CI self-test (ci.yml:68) | `tests/test_memory_bridge.py` |
| TS twin | v2 phase 8, PR #8 (`709e9ed`); parity guard hardened P2/PR #10 | CI: `node omp-plugin/scripts/suite_route.ts --self-test` (ci.yml:96) | `suite_route.ts` is the only `.ts` file in the repo (excluding submodules); full-table parity vs `suite_route.py` guarded by `catalog_lint.py` |

## 3. Adversarial cases (P8 done-when #1–3)

Drill harness: `adversarial_drills.py` (sibling P8 lane, composed over the
existing primitives — no duplicated logic). Filed records:
`.planning/audit/drills/`. **Records are generated by the orchestrator at
join; this audit does not claim their contents.** Primitives each case
exercises (verified present at audit read):

| # | Case | Primitive exercised |
|---|---|---|
| 1 | Failing workbook blocks run completion | `workbook_verifier.verify_and_complete` (`workbook_verifier.py:267`) — failing check propagates `VerdictError` (re-exported at :104) |
| 2 | Run killed mid-flight resumes from record, or reports interruption honestly | `run_record.create_run` (:225), `transition` (:400), `find_resumable` (:453) |
| 3 | Stalled loop escalates to HITL with iteration evidence | `loop_wrapper` stall → `escalated_hitl` (:200); `format_hitl_evidence` (:224) |

## 4. Unverified list (explicit; nothing here is claimed live)

- **Catalogue candidates beyond the 21** — de-scoped (discrepancy b);
  `~/workspace/gsd-poteto-core-inventory.md` absent on this host, so the
  remainder (28 − 21) is unverified until SPE-47132 inventory retrieval.
- **`ui-contract` / `ui-review-loop` live browser surface** — coupled paths
  resolve on disk (SYNTHESIS.md:103, 162), but CDP/browser execution was
  not exercised; path resolution is not a live browser surface
  (STATE.md:127–130, SYNTHESIS.md:255–257).
- **`statechart-verify`** — TLC/Lean toolchain absent on this host
  (STATE.md:127).
- **`verify-forge` workbook** — no named first workbook (truncated in
  source, as recorded; STATE.md:128–129).
- **`swarm` / `gsd-core` runner kinds** — host-injected; no live spawn
  demonstrated in CI. `subagent_runner` unit/self-tests pass (PR #12), but
  a live host spawn is not evidenced here.
- **Adversarial drill records** — `.planning/audit/drills/` contents are
  generated at join (§3); until then the three cases are primitive-backed
  but not record-evidenced in this doc.
- **P1/P3 code evidence** — Linear-closed per programme record; no
  programme PR in the #10–#14 range (§1). Not contradicted, but not
  git-evidenced in that range.
