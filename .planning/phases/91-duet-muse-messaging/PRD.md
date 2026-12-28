# Phase 91: Muse and Duet messaging across the memory fabric

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Muse and Duet messaging across the memory fabric
Milestone: v21 Duet toolkit wiring
Wave: 2
Depends on: phase 90

Problem
  Duet and Muse sessions cannot message each other on the deployed server.

Goal
  A Duet task and a Muse session send, receive and mark messages through Substrate.

In scope
  - Deploy a Substrate release with agent-to-agent steering messages
  - Operator: allow duet and muse as agent principals
  - Muse session hooks on the Muse machine

Out of scope
  - New message types

Acceptance
  - a message sent from each side shows as delivered and read
```

## Sub-issues

- [ ] Deploy a Substrate release with agent-to-agent steering messages
- [ ] Operator: allow `duet` and `muse` as agent principals
- [x] `duet_steer.py` send and receipts (#140)
- [ ] Muse session hooks on the Muse machine
