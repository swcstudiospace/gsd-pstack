# Workflow stacks

A workflow stack composes existing registered `/gsd-poteto` suite entries
into one ordered pipeline, names the upstream GSD-Core workflows and Cursor
plugin skills it chains, and carries circuit-breaker settings. Stacks are
data resources — nothing here copies upstream content, and adding a stack
does not change the suite router or the 78 existing entries.

- Stacks: `omp-plugin/stacks/<id>.json` (one stack per file)
- Tool: `omp-plugin/scripts/workflow_stack.py` (stdlib only)
- Registry: `workflow-stack` (a registered tool with `suite_entry: null`), so
  `/gsd-poteto workflow-stack <id> <goal>` dispatches it by first token.

## Stack resource shape

```json
{
  "schema_version": 1,
  "id": "plan-build-ship",
  "title": "Plan, build, prove, ship",
  "goal": "Take a phase or change from a verifiable plan through execution and end-to-end verification to a merged PR, stopping at the first failing gate.",
  "when": "a phase or change needs planning, execution, verification and shipping as one ordered chain",
  "steps": [
    {"tool": "plan-forge", "role": "plan"},
    {"tool": "execute-wave", "role": "build"},
    {"tool": "verify-uat", "role": "verify"},
    {"tool": "ci-ship", "role": "ship"}
  ],
  "breaker": {"failure_threshold": 2, "cooldown_seconds": 3600},
  "resources": [
    {"kind": "gsd-workflow", "path": "gsd-core/gsd-core/workflows/plan-phase.md"},
    {"kind": "pstack-playbook", "path": "plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md"},
    {"kind": "cursor-skill", "path": "plugins/cursor-team-kit/skills/review-and-ship/SKILL.md"}
  ]
}
```

Rules (every violation is a named error; validation fails closed):

| Field | Rule |
|---|---|
| `schema_version` | integer `1` |
| `id` | kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`), at most 64 chars, equals the file stem, unique across the stacks directory |
| `title` / `goal` / `when` | non-empty stripped strings, at most 200 / 500 / 300 chars |
| `steps` | 1..12 ordered entries `{"tool", "role"}`; the tool exists in `omp-plugin/registry/tools.json`; no tool twice in one stack; the tool declares a verification leg (playbook, artefact or WW task); every playbook the tool declares resolves under the repo |
| `breaker.failure_threshold` | integer `1..20` (booleans rejected) |
| `breaker.cooldown_seconds` | integer `0..604800` (booleans rejected) |
| `resources` | 0..20 entries `{"kind", "path"}`; path is repo-relative with no `.` or `..` segment and resolves to a file under the repo root (a symlink leaving the repo is rejected); no duplicate path; kind matches the path |
| resource `kind` | `gsd-workflow`: `gsd-core/**.md`; `pstack-playbook`: `plugins/pstack/**/playbooks/*.md`; `cursor-skill`: `plugins/**/SKILL.md` |

## Shipped stacks

| Stack | Steps (in order) | Breaker (fails, cooldown) | Chains |
|---|---|---|---|
| `plan-build-ship` | plan-forge → execute-wave → verify-uat → ci-ship | 2, 3600 s | `plan-phase.md`, `execute-phase.md`, `verify-work.md`, `multi-phase-plan.md`, `shipping.md`, `review-and-ship/SKILL.md` |
| `review-ladder` | code-review-deep → thermo-review → secure-gate → review-fix | 2, 3600 s | `code-review.md`, `thermo-nuclear-code-quality-review/SKILL.md`, `get-pr-comments/SKILL.md`, `review-and-ship/SKILL.md` |
| `debug-to-proof` | investigate → ralph-debug → verify-uat | 2, 1800 s | `debug.md`, `verify-work.md`, `investigation.md`, `bug-fix.md`, `verify-this/SKILL.md` |
| `ui-deliver` | ui-contract → execute-wave → ui-review-loop | 2, 1800 s | `execute-phase.md`, `control-ui/SKILL.md`, `run-smoke-tests/SKILL.md`, `feature.md` |
| `milestone-run` | discuss-forge → spec-sharpen → plan-forge → execute-wave → verify-uat → audit-sweep → learn-close | 2, 86400 s | `autonomous.md`, `discuss-phase.md`, `audit-milestone.md`, `autonomous-run.md`, `multi-phase-plan.md` |

Every stack chains at least one GSD-Core workflow and one Cursor plugin
resource (pstack playbook or team-kit skill). Paths are validated against the
checked-out submodules; none are copied.

## CLI

```
workflow_stack.py [--repo ROOT] validate [--stacks DIR] [--registry PATH]
workflow_stack.py [--repo ROOT] list     [--stacks DIR] [--registry PATH]
workflow_stack.py [--repo ROOT] plan     --stack ID [--stacks DIR] [--registry PATH]
workflow_stack.py --self-test
```

- `validate` prints `{ok, count, stacks, errors}` (stdout JSON) and exits 0 valid / 1 any error. Every valid stack is still listed when another is invalid; the error list names each file and reason.
- `list` prints `{count, stacks:[{id, title, when, steps, breaker}]}` sorted by id; exit 1 when the stack set is invalid.
- `plan --stack ID` prints `{stack, steps:[{index, tool, role, workflow, state_dir, workbooks, artefacts, ww_task}], breaker, resources}` in listed order, deterministic on re-run; exit 1 when the stack is unknown or the set is invalid.
- All three read only: no `.gsd/`, stack or registry writes. Usage errors exit 2 with JSON on stderr.

## Running a stack

1. `/gsd-poteto workflow-stack <stack-id> <goal>` — the runner records a run for
   the `workflow-stack` tool (explicit first token).
2. `workflow_stack.py plan --stack <stack-id>` resolves the ordered steps and
   their workbooks.
3. Run the steps in order, each through its own suite entry
   (`/gsd-poteto <tool> ...`), stopping at the first failure.
4. The per-stack circuit breaker gates whether the next run may start; its
   state machine and CLI (`check` / `record` / `state`) land in phase 48.
