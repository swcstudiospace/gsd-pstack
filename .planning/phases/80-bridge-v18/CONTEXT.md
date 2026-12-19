# Phase 80 context: bridge read-only v18 views (v19)

Expose the four v18 state stores over the Core HTTP bridge (`POST /dispatch`,
bearer token, read-only) following the v15 `bridge_pool.py` pattern.

## Subcommands
- `verify-state` (`phase`): `agentic_verify.get_status` summary; 404
  `verify_state_not_found`; 503 on unreadable state.
- `hitl-queue` (`scope?`, `status?`): `hitl_queue.list_questions`; scope format
  validated with `SCOPE_RE`; missing queue is empty.
- `issue-sync` (none): `issue_sync.status` summary; missing state is an empty
  `ok` view.
- `pr-state` (`phase`): `pr_merge.load_state`; 404 `pr_state_not_found`.

## Evidence
- `core_app/bridge_pool.py` handlers + registration; `tests/test_core_bridge_pool.py`
  (SUBCOMMANDS auth/help coverage + 12 new tests); `docs/core/HTTP-BRIDGE.md`.
