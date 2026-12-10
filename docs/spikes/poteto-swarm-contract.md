# Spike: poteto-mode + Swarm workpool contract

Evidence for n1.4, n1.5. Read-only inventory; no behavior changed.

## poteto-mode entrypoint (observed)

- Skill: `plugins/pstack/skills/poteto-mode/SKILL.md` (11.0K, 110 lines),
  frontmatter `disable-model-invocation: true`.
- Operator kickoff rule (worker.md): every spawned agent's first line reads
  `<path>/worker.md` — ported to `worker-omp.md` in omp-plugin.
- Playbook catalog: 22 files under
  `plugins/pstack/skills/poteto-mode/playbooks/` — autonomous-run,
  autopilot-full/stack, babysit, bug-fix, eval, feature, hillclimb,
  investigation, multi-phase-plan, opening-a-pr, pause-safely, perf-issue,
  prototype, refactoring, runtime-forensics, session-pickup, shipping,
  trace-forensics, visual-parity, worktree-cleanup (+ bugbot-triage).
- Selection triggers live in SKILL.md "Playbooks" section (task-shape match;
  large/cross-cutting/unattended or no-fit → figure-it-out skill).
- Principle leaves: `plugins/pstack/skills/principle-<kebab>/` (verified:
  principle-prove-it-works, principle-sequence-verifiable-units, +40 more).
- Subagent defaults assume Cursor host (`Task` tool, model slugs, MCP anywhere).
  Never executed poteto-mode in this program — treat timeouts/output schema as
  unknown; integration is fail-closed (unknown workbook or malformed verdict =
  explicit failure, never success).

## Peer-plugin dependency (observed)

- poteto-mode references `cursor-team-kit` (`/deslop`, `control-ui/cli`) and
  routed skills (`swarm`, `arena`, `interrogate`). Full `plugins/` collection
  (incl. `third_party/`) retained as submodule so workbook selection cannot
  break at runtime. Startup validator (`scripts/validate-plugins.sh`,
  Wave 2) asserts: `plugins/pstack/skills/poteto-mode/SKILL.md`,
  `playbooks/`, `worker.md`, and required peer dirs resolve.

## Swarm workpool (observed)

- MCP server: repo `.mcp.json` → `agent-swarm` =
  `python3 /root/src/repos/agent-swarm/scripts/swarm_mcp.py`.
- Domain roster: agents a01–a30 (orchestrator, req, architect, ux, backend,
  frontend, data, qa, reviewer, security, devops, release, observability,
  maintenance, docs, cloud, platform, supply-chain, event, finops, k8s,
  gitops, mesh, cluster-security, resilience, smart-contract, contract-audit,
  chain-infra, dapp-wallet, custody-compliance).
- Omp fan-out primitive: `workpool(agent, {name, context, freshAgents})` +
  `wait` tool; results auto-deliver. Bounded concurrency via `freshAgents` /
  pool limits; per-item timeouts enforced by caller.
- Isolation gap (n5.3 recorded risk): no proven Omp worktree mechanism found.
  Default: branch-per-subagent for shared-checkout writes + single-writer
  aggregation of planning state (never concurrent writes to STATE.md/ROADMAP.md).
  30 concurrent subagents is an upper bound, not a default.
