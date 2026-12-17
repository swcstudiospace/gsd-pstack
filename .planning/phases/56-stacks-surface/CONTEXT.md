# Phase 56 — Stack surface: UI panel, wall-clock default, more stacks

## Why
The bridge exposes `stacks`, `stack-plan` and `stack-breaker` (phase 48) but
the Omp UI never shows them, so operators cannot see which subcommands and
workbooks a stack calls or whether its circuit breaker is open. The breaker
CLI still requires `--now` on every check/record even interactively. And the
cross GSD-Core/Cursor stack library has only five stacks.

## Decision
- UI: a "Workflow stacks" section under the run tree that lists each stack
  (from `stacks`), its ordered step tools and breaker state (from
  `stack-breaker`), and shows the selected stack's resolved plan (`stack-plan`
  steps, workbooks, resources) in the existing detail box. Same textContent
  rendering and closure-token rules as the run tree.
- CLI: `workflow_stack.py check|record` default `--now` to the current UTC
  time when omitted (explicit `--now` stays deterministic; helpers never read
  the clock).
- Resources: add three new stacks built from existing suite entries, upstream
  GSD-Core workflows and Cursor plugin skills (paths must exist and kind-match
  the validator).
