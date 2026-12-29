# Phase 90: A duet identity in Substrate

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: A duet identity in Substrate
Milestone: v21 Duet toolkit wiring
Wave: 1
Depends on: nothing in this repository

Problem
  Live steering for Duet tasks (phase 89) is written but has no identity to run as.

Goal
  Duet tasks can open, read and close a live Substrate session against the live server.

In scope
  - Add the duet surface to agent-substrate
  - Operator: issue its token, turn live steering on, restart the server

Out of scope
  - Messaging between agents (phase 91)

Acceptance
  - open, queue, read and close proven against the live server
```

## Sub-issues

- [ ] Add the `duet` surface to agent-substrate
- [ ] Operator: token, live steering on, server restart
- [ ] Prove open, queue, read and close live
