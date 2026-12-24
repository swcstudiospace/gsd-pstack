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

## Review-driven hardening (scout findings folded in before merge)

- `pr_merge.py`: `evaluate` now requires a 40-hex `head_sha` (`pr_head_sha_invalid`);
  `validate_bypass` requires a non-empty `head_ref`; Muse records must carry an
  integer `comments_open` (`muse_invalid`) and `armed: true` (`muse_not_armed`);
  `merge_pr` refuses an already-merged state (`already_merged`), wraps
  `guard.relax` inside the `try/finally`, returns `EXIT_REFUSED` with
  `restore_failed` when the guard snapshot is not restored; `redact` adds a
  word-boundary for `sk-` and `gh[oprus]_` prefixes; `render_pr_body` skips
  non-dict verification/HITL items and redacts Muse values.
- Regex anchoring: `fullmatch` for phase/claim keys, HITL scopes/option keys
  and branch keys so a trailing newline is rejected.
- `agentic_verify.py`: `_state_path` rejects escaping/invalid phase keys;
  a `complete` gate rechecks the current digest; the self-assertion compare is
  whitespace-normalized.
- `issue_sync.py`: state is saved after every entity (a mid-run crash keeps
  completed ids); Notion is not mirrored when the Linear step failed.
