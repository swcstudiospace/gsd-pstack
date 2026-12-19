# Phase 81 context: code polish (v19)

Three polish items found by reading the v18 code and the repo health tool:

1. `agentic_verify.py` recorded HITL questions keyed by
   (phase, claim, classification) while its docstring promised ONE batched
   question per phase. Now one question per phase carries `claims`,
   `evidence_ids` and `logical_refs` for every failing claim.
2. `planning_health.py` reported 8 `roadmap_phase_without_dir` issues
   (phases 30-33 from v7, 63-66 from v15). The missing phase directories were
   created with CONTEXT/PLAN artifacts derived from roadmap + commit evidence;
   `planning_health.py` now reports zero issues (phase_dirs 70, 78 roadmap
   phases with consolidation map).
3. End-to-end composition test `tests/test_v18_composition.py`: preflight ->
   agentic_verify escalation -> hitl queue pause/answer/resume -> issue_sync
   (second sync zero creates, human fields preserved) -> pr_merge (ensure_pr
   idempotent, evaluate, Muse-quota bypass merge with guard restore and audit).
