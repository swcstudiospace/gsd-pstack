# Phase 92: Swarm and Realm from the dedicated server

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Swarm and Realm from the dedicated server
Milestone: v21 Duet toolkit wiring
Wave: 2
Depends on: phase 90

Problem
  The Duet steer, swarm, realm and Ultrathink skills still point at the old server.

Goal
  Those skills work against the dedicated server.

In scope
  - Rebuild Swarm's native module for the server's Python
  - Install Realm and remove its hardcoded /root state path
  - Repoint the four Duet skills

Out of scope
  - Moving connectors (phase 93)

Acceptance
  - each skill runs a status call on the dedicated server
```

## Sub-issues

- [ ] Rebuild Swarm's native module for the server's Python
- [ ] Install Realm, remove the hardcoded `/root` state path
- [ ] Point `/steer`, `/swarm`, `/realm` and Ultrathink skills at the dedicated server
