# Phase 80 plan

1. `core_app/bridge_pool.py`: `_phase`, `_verify_state`, `_hitl_queue`,
   `_issue_sync`, `_pr_state`; register the four names.
2. `tests/test_core_bridge_pool.py`: add names to SUBCOMMANDS; tests for each
   view, 404/400 paths, read-only guarantee.
3. `docs/core/HTTP-BRIDGE.md` rows; `docs/core/V18-COMPONENTS.md` section 8.
