# Phase 65 plan

1. `core_app`: request ids, JSON write_error, NotFoundHandler, access log,
   Metrics, /ready, /metrics, `log_function`, `default_handler_class`.
2. `bridge_pool.py` read-only pool/fabric/steering subcommands.
3. Workpools UI panel with stale-response guards.
4. Tests: ops, bridge pool, isolation, UI; mutation-checked.
5. Evidence: PR #98 `b8f39ff` (phase 65).
