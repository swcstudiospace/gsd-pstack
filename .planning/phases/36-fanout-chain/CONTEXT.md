# Phase 36 — Fan-out dispatch chain — CONTEXT

## Goal

Bind Swarm fan-out mechanically: N work units dispatch as N recorded
subcommand runs, each worker brief carries exactly ONE workbook's
steps, and join gates completion on per-unit evidenced verdicts.
Proven by a 5-worker drill on the live registry + playbook tree.
Registry 77 → 78 (`fanout-dispatch`, kind swarm).

## Decisions

- **D1 — one new tool, not a runner change** (Poteto smallest change):
  `fanout_dispatch.py` composes the existing runner (select_tool,
  dispatch, validate_verdict, transition) — the selection/record/verdict
  contracts are unchanged. The tool is the binding layer; spawning
  stays with the orchestrator (Agent tool / subagent_runner).
- **D2 — data shape named first**: assignment {goal, units:[{id, task,
  tool?}]} in; binding manifest out; join results {fanout_id,
  results:[{id, verdict}]} in; join report out.
- **D3 — refusals park, never guess**: material ambiguity, router
  fallback (no confident subcommand), a tool with no single
  steps-playbook leg (under playbooks/), and same-tool collision all
  park the unit with a reason and NO run record. The runner's
  single-active-slot contract is preserved (first unit wins; runner
  also refuses against live holders from prior fan-outs).
- **D4 — join validates before transitioning**: validate_verdict runs
  BEFORE any state change; a failing/evidence-free verdict is refused
  with the record untouched. A clean verdict drives selected → running
  → verifying → done.
- **D5 — kickoff line-1 exact; steps verbatim**: the kickoff's line 1
  is the SKILL.md contract line; the assignment brief copies the whole
  playbook verbatim with source attribution (lossless, deterministic).
- **D6 — dry-run zero-mutation, byte-identical**: plan and dispatch
  --dry-run mint no ids, write nothing, re-run byte-identical.

## Constraints

v8 CONTEXT §5. No .planning/ writes; run records only via runner.dispatch
(single writer); stdlib only; paths confined under .gsd/fanout-dispatch/.
