# ROADMAP — gsd-poteto (milestone v1)

## Milestone v1: gsd-poteto

Deliver a working poteto-mode playbook for GSD: repo foundation, poteto command,
omp adaptation, tracker integration (Linear + Notion + HITL), and gates + landing.

### Phase 1: Repo foundation

Goal: Stand up the gsd-pstack repo skeleton (submodule layout, installer entry points)
so later phases have a stable base to build on.

Success criteria:
1. Repo layout with gsd-core + plugins referenced as submodules is in place.
2. Fresh-clone install path resolves both submodules without manual intervention.
3. Bump-bot decision (submodules vs. vendoring) is recorded in STATE.md.

### Phase 2: Poteto command

Goal: Implement the poteto-mode command that picks a playbook per phase type and
dispatches wave units to background workers.

Success criteria:
1. Poteto command selects the correct playbook for each phase type.
2. Wave units dispatch as background tasks with GSD ownership of state.
3. Unattended multi-phase run completes without manual orchestration.

### Phase 3: Omp adaptation

Goal: Adapt the runner to the omp-plugin environment without forking core behavior.

Success criteria:
1. Adapter layer targets omp-plugin paths without modifying gsd-core or plugins.
2. No forked or duplicated core logic remains in the adapter.
3. Omp session runs the poteto flow end to end against the adapter.

### Phase 4: Trackers Linear + Notion + HITL

Goal: Wire Linear and Notion trackers plus human-in-the-loop gates into the
poteto workflow.

Success criteria:
1. New Linear project is created and linked to milestone execution.
2. Notion pages reflect phase status through the run.
3. HITL checkpoints pause execution and resume on approval.

### Phase 5: Gates + landing

Goal: Enforce quality gates and land the milestone (merge, close-out, audit trail).

Success criteria:
1. Required gates run green before landing.
2. Direct initial push strategy lands the milestone branch cleanly.
3. Milestone close-out records evidence for all five phases.
