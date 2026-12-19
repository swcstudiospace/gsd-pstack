# Phase 87 - v20 closeout audit

Scope: the remaining v17-planner components and flow polish (phases 83-86):
the shared Core contract spine, phase-loop attachment dispatch and worker
failure routing, the `/gsd-poteto` single-entrypoint flow, the cross-cutting
matrix tests and their docs.

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Core contract spine: frozen exit-code table matching every existing module's EXIT_* constants, outcome routes, failure-class routing, validated result envelope | pass | `omp-plugin/scripts/core_contract.py`; `tests/test_core_contract.py` 36 OK; golden `MODULE_EXITS` test; `--self-test`; `docs/core/CORE-CONTRACT.md` |
| 2 | Secret-scan harness: findings report kind/offset/digest only (never the value), canary matching, file scan, redaction; `GSD_CANARY` scrubbed before persisting in the flow | pass | `tests/test_core_contract.py` secret tests; `tests/test_poteto_flow.py::SecretCanaryTests`; `tests/test_v20_matrix.py::CanarySweepTests` (scan of the whole `.gsd/` tree + sync payloads) |
| 3 | Phase-loop attachment dispatch at the four invocation points in phase order, one worker per step; no_manifest/not_attached/no silent skip; verification-participating failure is a gate failure (exit 5); degrade -> partial with reason; skill/workbook/chain failure class codes | pass | `omp-plugin/scripts/phase_loop.py`; `tests/test_phase_loop.py` 30 OK; `--self-test`; `docs/core/PHASE-LOOP.md` |
| 4 | Worker failure classification and bounded routing: transient -> retry (max_attempts 3, backoff 1/2/4), deterministic -> escalate, blocked_on_human -> hitl, config -> preflight_stop; no retry for non-transient | pass | `phase_loop.py` `classify_worker_failure`/`route_worker_failure`/`run_with_retry`; `tests/test_phase_loop.py::FailureRoutingTests/RetryTests`; `tests/test_poteto_flow.py::WorkerFailureTests` |
| 5 | `/gsd-poteto` single entrypoint: preflight fail-closed before any mutation; outstanding phases from ROADMAP; attachments -> worker -> verification gate -> Linear/Notion sync -> PR ensure + merge; complete only on passing gate (no verify state -> exit 5) | pass | `omp-plugin/scripts/poteto_flow.py`; `tests/test_poteto_flow.py` 38 OK; `--self-test`; `docs/core/POTETO-FLOW.md` |
| 6 | Idempotent resume and crash recovery: state `.gsd/_flow/run.json` (atomic), done points skipped, completed phase skipped, blocked_hitl pause -> human answer -> hitl_queue.resume + agentic_verify.resume + worker rerun, refused merge retried, two-run zero duplicate issues/pages/PRs, lost sync state recovered by correlation token | pass | `tests/test_poteto_flow.py::FlowTests` (double-run, blocked/resume, pending merge), `::CrashResumeTests` (worker crash, crash after sync, lost sync state) |
| 7 | Degradation matrix: Linear outage -> pending + continue; Notion outage -> pending + Linear kept; degrade attachment -> partial + reason; missing optional attachment -> skipped reason; cycle in manifest -> preflight findings with cycle path | pass | `tests/test_poteto_flow.py::DegradationTests`, `FlowTests.test_cycle_in_manifest_is_findings_with_path`; `tests/test_phase_loop.py::DispatchPointTests` |
| 8 | Backward compatibility + add-a-skill worked example (AC2/AC11): empty manifest keeps plain flow behaviour; a manifest entry alone invokes the new skill with no code edit | pass | `tests/test_v20_matrix.py::EmptyRegistryRegressionTests`, `AddASkillWorkedExampleTests`, `StepOrderTests` |
| 9 | Docs + CI | pass | `docs/core/CORE-CONTRACT.md`, `PHASE-LOOP.md`, `POTETO-FLOW.md`; README script list + docs index; SKILL.md v20 paragraph; CI py_compile + three `--self-test` lines |
| 10 | Gates + tests | pass | `/tmp/gates.sh` -> `gates fail=0` (incl. the three new self-tests, `code_quality.py`, `catalog_lint.py`, `tool_registry.py`, `quality_gate yaml/secrets/links`, `skill_chains check`); affected modules 298 OK (core_contract, phase_loop, poteto_flow, v20_matrix, skill_chains, agentic_verify, hitl_queue, issue_sync, pr_merge, preflight, v18_composition, superpowers_overlay, workflow_stack) |
| 11 | Mutation checks on the new rules | pass | 22/22 mutants killed (core_contract 8, phase_loop 5, poteto_flow 9); sources restored with sha verified |
| 12 | Merge to Main via PR; Muse skipped per owner HITL answer (temporary required-check window, protection restored byte-identical) | see PR | PR merged on green `foundation`; Muse quota 429 (resets 2026-12-21) |
| 13 | Review-driven hardening (read-only review pool): contract ties, secret patterns, degrade reasons, re-block freshness, merged-state resume | pass | `core_contract.py`: whole PEM block redacted, case-insensitive bearer, lookaround token boundaries, canary-first redaction, non-overlapping canary hits, empty canary rejected, unhashable inputs -> ContractError, error_class<->outcome tie, module exit<->outcome tie, schema_version bool rejected, `scan_paths` OSError, CLI envelope exit code, sibling EXIT_* drift test; `phase_loop.py`: degrade reason detail, findings in reason, `failed_entry` + verification flag on chained failure, severity rank (5 > 6), JSON-null manifest findings, run_chain exception guard, `dispatch_phase` stops on failure, phase range check, unhashable failure_class guard, `classify` CLI unknown codes; `poteto_flow.py`: fresh `[block N]` question per block, scope forced to `phase:<key>` with malformed-question fallback, enqueue/pause codes recorded, `merged` PR state and `already_merged` recognised, `restore_failed` non-retried, `pr_configured`/`merge_ok`/sync-pending resume, state persisted after each step, `av.resume` only from blocked/verification_failed, canary scrubbed from question options/errors/preflight findings, `skip_gh` defaults False |

## B. Verification observed

- New modules: `core_contract.py`, `phase_loop.py`, `poteto_flow.py`,
  `code_quality.py` ok on all new Python files.
- New tests: `tests/test_core_contract.py` 36, `tests/test_phase_loop.py` 30,
  `tests/test_poteto_flow.py` 38, `tests/test_v20_matrix.py` 7 -> 111 OK.
- Affected modules together: 298 OK.
- `--self-test` ok on all three new scripts.
- Gates: `gates fail=0`.
- Mutants: 22/22 killed.

## C. Gaps

- Muse Code Review skipped per owner HITL answer (quota resets 2026-12-21).
- The 62 v17 planner step sub-issues remain open; no new tracker rows were
  created for v20.
- The flow worker step is a caller hook (`work(phase)`); the flow itself
  does not call a model (the orchestrator does), matching the stdlib-only
  convention of the Core modules.
