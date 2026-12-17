# Phase 51 plan

1. `core_app/bridge.py`: replace all-or-nothing `_libs(config)` with
   `_libs(config, needed)` loading only the requested scripts and caching each successful
   `(repo, script)` module; a load failure evicts the partial sys.modules entry and raises
   503 `failed to load omp-plugin script <name>.py`. Each handler requests its own set:
   tools=tool_registry; route=tool_registry+runner; runs=dispatch_events;
   run-tree=dispatch_events+dispatch_runtree; events=dispatch_events; trace=dispatch_trace;
   fanout-plan=tool_registry+fanout_dispatch; stacks/stack-plan/stack-breaker=workflow_stack.
2. New `tests/test_core_bridge_isolation.py`: broken/missing script 503s only dependents
   (naming the script), other subcommands stay 200; failure is not cached (fix recovers);
   missing scripts dir still fails all.
3. `docs/core/HTTP-BRIDGE.md`: update the load-together limit.

Acceptance: existing bridge tests unchanged and passing, new isolation tests pass.
