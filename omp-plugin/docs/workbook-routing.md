# Workbook routing (Omp)

Upstream playbooks live under `plugins/pstack/skills/poteto-mode/playbooks/`. Open the matched file there and follow its steps. Nothing from those files is copied here; paths below are the only reference.

Relative from this file (`omp-plugin/docs/`): `../../plugins/pstack/skills/poteto-mode/playbooks/<title>.md`.
Relative from the worker brief (`omp-plugin/skills/gsd-poteto/`): `../../../plugins/pstack/skills/poteto-mode/playbooks/<title>.md`.

## Task shape to playbook path

| Task shape | Upstream playbook path |
|---|---|
| New user-visible behavior or vertical slice | `plugins/pstack/skills/poteto-mode/playbooks/feature.md` |
| Behavior-preserving restructure or cleanup | `plugins/pstack/skills/poteto-mode/playbooks/refactoring.md` |
| Failing behavior with a reproduction | `plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md` |
| Latency, throughput, or resource regression | `plugins/pstack/skills/poteto-mode/playbooks/perf-issue.md` |
| Open-ended search over an objective (tune, improve, explore) | `plugins/pstack/skills/poteto-mode/playbooks/hillclimb.md` |
| Open question about how the system behaves | `plugins/pstack/skills/poteto-mode/playbooks/investigation.md` |
| Live-process or production-state diagnosis | `plugins/pstack/skills/poteto-mode/playbooks/runtime-forensics.md` |
| Post-hoc log, trace, or dump analysis | `plugins/pstack/skills/poteto-mode/playbooks/trace-forensics.md` |
| Throwaway spike to settle a fork in the road | `plugins/pstack/skills/poteto-mode/playbooks/prototype.md` |
| Screen or output must match a reference rendering | `plugins/pstack/skills/poteto-mode/playbooks/visual-parity.md` |
| Multi-step effort needing a staged plan first | `plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md` |
| Drafting a new reusable skill | `plugins/pstack/skills/poteto-mode/playbooks/authoring-a-skill.md` |
| Designing or running a scored evaluation | `plugins/pstack/skills/poteto-mode/playbooks/eval.md` |
| Watching CI or PR status to green | `plugins/pstack/skills/poteto-mode/playbooks/babysit.md` |
| Landing a green stack | `plugins/pstack/skills/poteto-mode/playbooks/shipping.md` |
| Opening a pull request | `plugins/pstack/skills/poteto-mode/playbooks/opening-a-pr.md` |
| Resuming interrupted work in this repo | `plugins/pstack/skills/poteto-mode/playbooks/session-pickup.md` |
| Parking work safely mid-flight | `plugins/pstack/skills/poteto-mode/playbooks/pause-safely.md` |
| Reclaiming worktrees after merged or abandoned work | `plugins/pstack/skills/poteto-mode/playbooks/worktree-cleanup.md` |
| Unattended single run to completion | `plugins/pstack/skills/poteto-mode/playbooks/autonomous-run.md` |
| Unattended full-stack run | `plugins/pstack/skills/poteto-mode/playbooks/autopilot-full.md` |
| Unattended stacked change run | `plugins/pstack/skills/poteto-mode/playbooks/autopilot-stack.md` |

Watch-vs-land precedence (per `command-suite.md`): a task that includes landing/merging follows the shipping playbook (ci-ship wins); watch-only follows the babysit playbook.

No listed shape fits, or the work is large, cross-cutting, or unattended: route to the upstream `figure-it-out` skill instead of forcing a playbook.

## Cursor-to-Omp mapping

| Upstream (Cursor) mechanic | Omp equivalent |
|---|---|
| `subagent_type: "poteto-agent"` | Omp workpool item or child worker under the assigning orchestrator |
| `Task` tool with `run_in_background` | Background bash job plus `wait`, or a workpool item; orchestrator joins at the gate |
| Per-role model slugs and `~/.cursor/rules/pstack-models.mdc` overrides | Orchestrator-assigned model or effort level on the Omp worker; no local model file |
| `/setup-pstack` role and budget setup | Orchestrator configuration; workers never run setup |
| `/deslop` and `cursor-team-kit` pre-commit gates (`control-ui`, `control-cli`, `no-comments`) | Main-agent verification at join; workers yield evidence and stop before verify |
| `todolist` tool for playbook steps | The workpool item order in the assignment; one `yield` per item |
| Opening a `poteto-agent` chat with an absolute skill path | Kickoff line pointing at `omp-plugin/skills/gsd-poteto/worker-omp.md` plus the goal and task |
