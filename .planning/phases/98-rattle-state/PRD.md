# Phase 98: Port the subcommands that write state

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Port the subcommands that write state
Milestone: v23 Subcommands in Rattle
Wave: 4
Depends on: phases 95 and 97

Problem
  These change files under .gsd/ or .planning/ that Python readers also use.

Goal
  Nine of them run from gsd with the same records.

In scope
  - the nine subcommands below

Out of scope
  - --self-test, --help wording and error text stay the Python script's own
  - registry and caller changes (phase 101)

Acceptance
  - stdout and exit code match the Python script byte for byte on fixtures and on this repository
  - tests/test_rattle_parity.py covers each port and fails if the two differ
  - kernel-gate and the required checks are green; Muse review 5/5 with no open comments
  - start and run time measured on a CPU without AVX2 (under QEMU) and on one with it, recorded in
    the PR
  - records are byte identical and both implementations take the same lock
```

## Sub-issues

- [ ] Port `capture-queue` (377 lines)
- [ ] Port `thread-store` (379 lines)
- [ ] Port `handoff-packet` (418 lines)
- [ ] Port `sync-ledger` (763 lines)
- [ ] Port `workbook-sync` (497 lines)
- [ ] Port `workflow-stack` (1244 lines)
- [ ] Port `workflow-forensics` (423 lines)
- [ ] Port `ralph-milestone` (354 lines)
- [ ] Port `lifecycle-next` (825 lines)
