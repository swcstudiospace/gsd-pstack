# Phase 93: Native connectors

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Native connectors
Milestone: v21 Duet toolkit wiring
Wave: 3
Depends on: phase 92

Problem
  The Ultrathink MCP site is not reachable from Claude as a custom connector on the dedicated
  server.

Goal
  Claude reaches it over mTLS from the long-term machine.

In scope
  - Serve the MCP site over its mTLS upstream
  - Add it to Claude as a custom connector (operator)
  - Move the connectors to the long-term machine

Out of scope
  - New connector tools

Acceptance
  - a tool call from Claude returns from the dedicated server
```

## Sub-issues

- [ ] Serve the Ultrathink MCP site over its mTLS upstream
- [ ] Operator: add it to Claude as a custom connector
- [ ] Move the connectors to the long-term machine
