# Workflow stacks

A workflow stack composes existing registered `/gsd-poteto` suite entries
into one ordered pipeline, names the upstream GSD-Core workflows and Cursor
plugin skills it chains, and carries circuit-breaker settings. Stacks are
data resources — nothing here copies upstream content; adding a new stack
resource does not change the suite router or the 79-tool registry
(`workflow-stack` is itself one of those 79, a first-class coupled suite
entry).

- Stacks: `omp-plugin/stacks/<id>.json` (one stack per file)
- Tool: `omp-plugin/scripts/workflow_stack.py` (stdlib only)
- Registry: `workflow-stack` (a registered tool and first-class coupled suite
  entry — `suite_entry: "workflow-stack"` in `suite_route.py` /
  `suite_route.ts`, `command-suite.md` and `gsd-poteto/SKILL.md`), so it is
  selected by `suite_route` (bare name, stack ids like `plan-build-ship`, and
  stack-the-workflows phrasing) as well as explicit
  `/gsd-poteto workflow-stack <id> <goal>` by first token.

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
| `steps` | 1..12 ordered entries `{"tool", "role"}` plus an optional `"lanes"`; the tool exists in `omp-plugin/registry/tools.json`; no tool twice in one stack (lanes included); the tool declares a verification leg (playbook, artefact or WW task); every playbook the tool declares resolves under the repo |
| `steps[].lanes` | optional, 1..9 tool names that run in PARALLEL with the step's own tool, each on its own subagent with its own steps-playbook workbook(s); every lane obeys the `steps` rules and must own at least one `/playbooks/` workbook; the step passes only when every lane passes |
| `breaker.failure_threshold` | integer `1..20` (booleans rejected) |
| `breaker.cooldown_seconds` | integer `0..604800` (booleans rejected) |
| `resources` | 0..20 entries `{"kind", "path"}`; path is repo-relative with no `.` or `..` segment and resolves to a file under the repo root (a symlink leaving the repo is rejected); no duplicate path; kind matches the path |
| resource `kind` | `gsd-workflow`: `gsd-core/**.md`; `pstack-playbook`: `plugins/pstack/**/playbooks/*.md`; `cursor-skill`: `plugins/**/SKILL.md`; `superpowers-skill`: `superpowers/skills/*/SKILL.md` |

## Shipped stacks

| Stack | Steps (in order) | Breaker (fails, cooldown) | Chains |
|---|---|---|---|
| `plan-build-ship` | plan-forge → execute-wave → verify-uat → ci-ship | 2, 3600 s | `plan-phase.md`, `execute-phase.md`, `verify-work.md`, `multi-phase-plan.md`, `shipping.md`, `review-and-ship/SKILL.md` |
| `review-ladder` | code-review-deep → thermo-review → secure-gate → review-fix | 2, 3600 s | `code-review.md`, `thermo-nuclear-code-quality-review/SKILL.md`, `get-pr-comments/SKILL.md`, `review-and-ship/SKILL.md` |
| `debug-to-proof` | investigate → ralph-debug → verify-uat | 2, 1800 s | `debug.md`, `verify-work.md`, `investigation.md`, `bug-fix.md`, `verify-this/SKILL.md` |
| `ui-deliver` | ui-contract → execute-wave → ui-review-loop | 2, 1800 s | `execute-phase.md`, `control-ui/SKILL.md`, `run-smoke-tests/SKILL.md`, `feature.md` |
| `parallel-diagnosis` | investigate **+ trace-forensics + runtime-forensics (three parallel lanes)** → ralph-debug → verify-uat → ci-ship | 2, 1800 s | `debug.md`, `verify-work.md`, `investigation.md`, `trace-forensics.md`, `runtime-forensics.md`, `bug-fix.md`, `shipping.md`, `verify-this/SKILL.md` |
| `superpowers-delivery` | discuss-forge → plan-forge → execute-wave → code-review-deep → review-fix → verify-uat → ci-ship | 2, 3600 s | `discuss-phase.md`, `plan-phase.md`, `execute-phase.md`, `multi-phase-plan.md`, `feature.md`, `shipping.md`, `review-and-ship/SKILL.md` and eight `superpowers/skills/*/SKILL.md` (see `SUPERPOWERS.md`) |
| `milestone-run` | discuss-forge → spec-sharpen → plan-forge → execute-wave → verify-uat → audit-sweep → learn-close | 2, 86400 s | `autonomous.md`, `discuss-phase.md`, `audit-milestone.md`, `autonomous-run.md`, `multi-phase-plan.md` |

Every stack chains at least one GSD-Core workflow and one Cursor plugin
resource (pstack playbook or team-kit skill). Paths are validated against the
checked-out submodules; none are copied.

## CLI

```
workflow_stack.py [--repo ROOT] validate [--stacks DIR] [--registry PATH]
workflow_stack.py [--repo ROOT] list     [--stacks DIR] [--registry PATH]
workflow_stack.py [--repo ROOT] plan     --stack ID [--stacks DIR] [--registry PATH]
workflow_stack.py [--repo ROOT] check    --stack ID --now TS [--stacks DIR] [--registry PATH] [--state-dir DIR]
workflow_stack.py [--repo ROOT] record   --stack ID --results FILE --now TS [--stacks DIR] [--registry PATH] [--state-dir DIR]
workflow_stack.py [--repo ROOT] state    --stack ID [--state-dir DIR]
workflow_stack.py --self-test
```

- `validate` prints `{ok, count, stacks, errors}` (stdout JSON) and exits 0 valid / 1 any error. Every valid stack is still listed when another is invalid; the error list names each file and reason.
- `list` prints `{count, stacks:[{id, title, when, steps, breaker}]}` sorted by id; exit 1 when the stack set is invalid.
- `plan --stack ID` prints `{stack, steps:[{index, tool, role, workflow, state_dir, workbooks, artefacts, ww_task}], breaker, resources}` in listed order, deterministic on re-run; exit 1 when the stack is unknown or the set is invalid.
- `check --stack ID --now TS` reports whether the breaker admits a run at `TS` (read-only): exit 0 allowed / 3 open (fail fast) / 1 invalid / 2 usage.
- `record --stack ID --results FILE --now TS` applies one run result to the breaker: exit 0 recorded / 3 refused (breaker open, nothing written) / 1 invalid / 2 usage.
- `state --stack ID` prints the stored breaker state (initial `closed` when no file exists): exit 0 / 1 invalid / 2 usage.
- `validate`, `list`, `plan`, `check` and `state` read only: no `.gsd/`, stack or registry writes. `record` writes only the breaker state file, and only when the breaker admits the run. Usage errors exit 2 with JSON on stderr.

## Running a stack

1. Select `workflow-stack` via `suite_route` (bare name, stack id or
   stack-the-workflows phrasing) or `/gsd-poteto workflow-stack <stack-id>
   <goal>`; the runner records a run for the `workflow-stack` tool.
2. `workflow_stack.py plan --stack <stack-id>` resolves the ordered steps and
   their workbooks.
3. Run the steps in order, each through its own suite entry
   (`/gsd-poteto <tool> ...`), stopping at the first failure.
4. Check the breaker before starting: `workflow_stack.py check --stack <id> --now <ts>`
   (exit 0 allowed, exit 3 open -> do not start; retry after `retry_at`).
5. After the run, record its outcome: `workflow_stack.py record --stack <id>
   --results <file> --now <ts>` (exit 0 recorded, exit 3 refused).

### Superpowers in a plan

When the Superpowers overlay is active, `plan` lists the worker skills each
step (and lane) will carry under `superpowers`, and `warnings` when the pack is
expected but absent. With the overlay off the plan shape is unchanged.

### Steps with lanes

A step with `lanes` fans out: its tool and every lane start together on
different subagents, each deploying its own subcommand's workbook, and the
next step starts only after all of them pass. `plan` lists each lane's tool,
workflow, state directory and workbooks. `session_steer.py from-stack` expands
the lanes into units that share one wave (distinct workers, `pool_size` = the
widest step), retries a failed lane on a fresh worker while its siblings keep
their results, and holds the following steps (`gate-failed`) when a lane
exhausts its retries. The breaker is per stack run, unchanged: a step's
`ok` in `record` means every lane passed.

## Circuit breaker

One breaker state file per stack: `.gsd/workflow-stacks/<id>/breaker.json`
(written atomically by `record`: temp file + fsync + `os.replace`; a symlinked
state file or a stack directory escaping the state dir is refused).

```json
{"schema_version": 1, "stack": "plan-build-ship", "state": "closed",
 "consecutive_failures": 0, "opened_at": null,
 "trips": 0, "closes": 0, "last_run_at": null, "last_outcome": null}
```

`state` is `closed`, `open` or `half_open`. Pass `--now YYYY-MM-DDTHH:MM:SSZ`
(UTC) for deterministic transitions; when omitted, `check` and `record`
default to the current UTC time. The `workflow_stack.py` helper functions
still take an explicit timestamp and never read the wall clock.

| From | Event | Result |
|---|---|---|
| `closed` | run passes | stays `closed`, `consecutive_failures` 0, `last_outcome` pass |
| `closed` | run fails, failures < `failure_threshold` | stays `closed`, `consecutive_failures` + 1 |
| `closed` | run fails, failures reach `failure_threshold` | `open`, `opened_at` = now, `trips` + 1 |
| `open` | `now < opened_at + cooldown_seconds` | refused (exit 3), state untouched |
| `open` | `now >= opened_at + cooldown_seconds`, run passes (probe) | `closed`, `closes` + 1, failures reset |
| `open` | `now >= opened_at + cooldown_seconds`, run fails (probe) | `open`, `opened_at` = now, `trips` + 1 |
| `half_open` (stored) | run passes / fails | `closed` (`closes` + 1) / `open` (`trips` + 1) |

`check` reports the effective state at `now`: `half_open` with `probe: true`
when an `open` breaker's cooldown has elapsed; otherwise the stored state.

`--results` is a JSON object:

```json
{"stack": "plan-build-ship",
 "steps": [{"index": 1, "tool": "plan-forge", "ok": true, "evidence": "..."},
           {"index": 2, "tool": "execute-wave", "ok": true, "run_id": "run-..."}]}
```

`stack` is optional (when present it must name the stack); `steps` must be
either every step of the stack, in order, all `ok: true`, or a prefix ending in
one `ok: false` (a stack stops at the first failure). Indices are 1-based and
contiguous, tools must match the stack's step order, `ok` is a boolean,
`evidence` is a string <= 500 chars and `run_id` a string <= 100 chars. Any
other shape exits 1 with no state change.
