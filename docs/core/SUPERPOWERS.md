# Superpowers layer

The [`obra/superpowers`](https://github.com/obra/superpowers) skill pack is a
pinned git submodule at `superpowers/` (v7.1.0, tracked branch `main`, **not**
in the auto-bump workflow: the overlay quotes its text, so a bump is a
reviewed change). It is layered over GSD-Core the way pstack and the Cursor
plugins are: as a resource, never edited, never copied.

Two surfaces carry it:

1. **Brief overlay** (`omp-plugin/registry/superpowers.json`,
   `omp-plugin/scripts/superpowers_overlay.py`): every fan-out worker brief for
   a subcommand gets a `## Superpowers discipline` section beside its pstack
   workbook: the skills' iron laws, short directives and a source path. A
   workpool, a retry (original brief plus the fabric brief) and a stack step
   all inherit it because they dispatch through `fanout_dispatch.py`.
2. **Stack resources** (`superpowers-skill` kind in `omp-plugin/stacks/*.json`):
   stacks chain GSD-Core workflows, pstack playbooks, Cursor skills and
   Superpowers skills as one cross-resource subcommand, e.g.
   `/gsd-poteto workflow-stack superpowers-delivery <goal>`.

Worker briefs also carry a `## Cross-referenced skills` section for the
subcommand's Cursor-plugin skills, and `skill-chains.json` /
`skill_chains.py` turn a subcommand's cross-references into one runnable
skills -> workbook chain (see `SKILL-CHAINS.md`).

## Precedence (layered)

Both systems apply; where they overlap the stricter rule wins. The kickoff
goal and bar and the poteto contract (line-1 kickoff, no gate above the bar,
reversible work proceeds, HITL only at the listed pauses, merge only at Muse
5/5 with green CI) win over any skill *step*; iron laws are never weakened.
Merging, pushing, deleting branches and writing `STATE.md`/`ROADMAP.md` stay
orchestrator-owned. The rules ship in the overlay's `precedence` list and are
printed into every brief.

## Step flow

Worker skills ride in briefs; orchestrator skills change how `/gsd-poteto`
itself runs a step and are applied by the dispatcher (read the skill, follow it
in layered mode).

| Step | Subcommand | Skills |
|---|---|---|
| discuss | `discuss-forge` | `brainstorming` (orchestrator) |
| plan | `plan-forge` | `writing-plans` (worker) |
| execute | `execute-wave` | `using-git-worktrees`, `subagent-driven-development`, `dispatching-parallel-agents`, `executing-plans` (orchestrator); `test-driven-development` (worker) |
| debug | `ralph-debug` | `systematic-debugging`, `test-driven-development` (worker) |
| review | `code-review-deep` | `requesting-code-review` (orchestrator) |
| address-review | `review-fix` | `receiving-code-review` (worker) |
| verify | `verify-uat` | `verification-before-completion` (worker) |
| ship | `ci-ship` | `finishing-a-development-branch` (orchestrator) |
| author | `author-skill` | `writing-skills` (worker) |

`python3 omp-plugin/scripts/superpowers_overlay.py flow` prints the live map.
Beyond these, `attach` binds worker skills to more subcommands (TDD to the
build tools, systematic-debugging to the investigation tools,
`writing-skills` to `plugin-forge`) and `always` adds
`verification-before-completion` to every unit's brief.
`using-superpowers` (a meta skill that tells an agent to invoke skills before
acting; the skill itself says dispatched subagents ignore it) and
`diagnosing-superpowers` (no GSD step) are `excluded` with reasons.

## Guards

- **No double trigger:** a rendered section carries a single
  `superpowers-applied: <tool>` marker; `has_marker` lets a caller refuse to
  inject twice.
- **No drift:** `superpowers_overlay.py check` (a CI step) fails when the pack
  holds a skill the overlay neither maps nor excludes, a skill is missing, a
  frontmatter name differs, an iron law is no longer verbatim in its
  `SKILL.md`, or a mapped tool is not in the registry.
- **No new prompts:** workers only receive `worker` skills; a worker skill
  that asks a human about a reversible choice is overridden by the precedence
  rules (record the assumption, proceed).

## Switch and degradation

| Condition | Result |
|---|---|
| `"enabled": false` in the registry, or `GSD_POTETO_SUPERPOWERS=off` (`0`, `false`, `no`) | overlay off; briefs and plans byte-identical to before |
| no `omp-plugin/registry/superpowers.json` | same |
| pack not checked out | one `WARNING:` on stderr (and `warnings` in the dispatch/plan JSON), plain GSD-Core |
| a mapped skill missing from the pack | that skill dropped everywhere, one warning |
| malformed registry | usage error naming the key (dispatch makes no side effect) |

To remove the integration entirely: delete `omp-plugin/registry/superpowers.json`
(or set `enabled` false); the submodule and the `superpowers-delivery` stack
are inert without it.

## CLI

```
superpowers_overlay.py check   [--repo R]           exit 1 on drift findings
superpowers_overlay.py resolve --tool T             worker skills for T
superpowers_overlay.py render  --tool T             the brief section
superpowers_overlay.py flow                         step -> skill map (JSON)
```
