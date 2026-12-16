# Phase 47 — Cross GSD-Core/Cursor workflow stacks and validator

## Why (brief item)
The brief's remaining ask: "Introduce additional cross GSD-Core/Cursor plugin resources. We need more powerful ones. Potentially stacking workflows we already have to run together like a circuit breaker." Today the 78 registered suite entries run one at a time; there is no composite resource that chains them in order, and no breaker to stop a failing chain.

## What a stack is
A stack is a data resource under `omp-plugin/stacks/<id>.json`: an ordered list of existing registered tools (a pipeline), the upstream GSD-Core workflows and Cursor plugin skills it chains (validated repo-relative paths), and the circuit-breaker settings (`failure_threshold`, `cooldown_seconds`). Stacks are new resources; they do not add tools to the router and do not copy upstream content.

## Invariants
- Validation fails closed: unknown tool, duplicate tool in one stack, missing or escaping resource path, kind/path mismatch, bad id, bad breaker numbers all fail with a named error (exit 1) and no partial accept.
- `plan` is deterministic: no clock, no uuid; ordered steps mirror the stack file.
- `validate`, `list`, `plan` never write anything.
- The existing 78-tool router selection is unchanged; the new `workflow-stack` registry entry has `suite_entry: null` (explicit first token and cues only), like `fanout-dispatch`.

## Locked scope
- Phase 47: 5 stack resources, `workflow_stack.py` validate/list/plan, registry entry, tests, docs.
- Phase 48: circuit breaker (`check`/`record`/`state`, atomic persistence) and Tornado bridge exposure.
- NOT in scope: new suite router entries, editing `gsd-core/` or `plugins/` submodules, new dependencies.
