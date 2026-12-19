# Phase 68 context: Superpowers overlay

Goal: layer the pinned `superpowers` skill pack (obra v7.1.0) over every
GSD-Core subcommand so `/gsd-poteto` runs with Superpowers logic triggering as
well, without copying skill text and without changing behaviour when off.

Planner graph `ut-1068380c28-e48641bf` (Linear SPE-51723..51730 with 61
sub-issues).

## Inspection facts (repo evidence)

- Pack: `superpowers/` (untracked clone of `https://github.com/obra/superpowers`,
  HEAD `522986d`, tag v7.1.0, branch `main`), 15 skills under `skills/`, no
  nested submodules. Adopted as a third submodule, pinned, outside
  `submodule-bump.yml`.
- Skill names do not collide with `gsd-*`. `using-superpowers` says dispatched
  subagents ignore it (SUBAGENT-STOP), so workers never load it.
- Brief injection point: `fanout_dispatch._render_assignment`; stacks resolve
  through `workflow_stack.plan_stack`; both are the only paths to worker briefs,
  so one overlay reaches workpools, retries and stack steps.
- Muse 5/5 + green `foundation` are enforced (PRs #97-#100 merged by the gate):
  the planner's q3 is settled by evidence. q4 is settled: "subcommand and
  workbook autonomously" is existing `suite_route`/`runner` behaviour.

## HITL answers

- Precedence: "I want them used together. You'll need to layer them in
  together." => layered; both apply, stricter rule wins; poteto contract wins
  over skill steps.
- Default state: "merge Superpowers into GSD-Core as with pstack and Cursor,
  or build it as an extension of Cursor plugins creating cross-resource
  workflows as subcommands." => both: pinned submodule resource + overlay
  (on by default, one switch) and a `superpowers-skill` stack resource kind
  with the `superpowers-delivery` stack.

## Decisions

- Data, not prose: `omp-plugin/registry/superpowers.json` holds skill ids and
  short directives; iron laws are validated verbatim against the pack.
- Audience split: worker skills ride in briefs; orchestrator skills are flow
  steps the dispatcher applies.
- Drift is a CI failure (`check`); a missing pack/skill is a warning.
