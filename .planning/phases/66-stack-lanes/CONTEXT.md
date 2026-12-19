# Phase 66 context: workflow-stack lanes (v15)

Goal: optional `steps[].lanes` (1..9 tools) in workflow stacks run side by side
on different subagents, each on its own steps-playbook workbook; new real stack
`parallel-diagnosis`; steering expands lanes into one-wave units on distinct
workers.

## Evidence
- PR #99; `workflow_stack.py` lanes validation + plan, `parallel-diagnosis`
  stack (9th), `session_steer.py` lanes expansion, UI stack detail lanes,
  bridge `stack-plan`; tests + mutants.
