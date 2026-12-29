# Phase 99: Port routing and briefs

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Port routing and briefs
Milestone: v23 Subcommands in Rattle
Wave: 4
Depends on: phase 95

Problem
  Routing runs on every dispatch and is pattern heavy.

Goal
  workbook-select, cursor-brief and poteto-explain run from gsd.

In scope
  - the three subcommands below

Out of scope
  - --self-test, --help wording and error text stay the Python script's own
  - registry and caller changes (phase 101)

Acceptance
  - stdout and exit code match the Python script byte for byte on fixtures and on this repository
  - tests/test_rattle_parity.py covers each port and fails if the two differ
  - kernel-gate and the required checks are green; Muse review 5/5 with no open comments
  - start and run time measured on a CPU without AVX2 (under QEMU) and on one with it, recorded in
    the PR
  - the router's Python and TypeScript twins still agree
```

## Sub-issues

- [ ] Port `workbook-select` (suite_route.py, 963 lines)
- [ ] Port `cursor-brief` (647 lines, 23 patterns)
- [ ] Port `poteto-explain` (344 lines)
