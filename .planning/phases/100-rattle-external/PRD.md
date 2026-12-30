# Phase 100: The four that start other programs

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: The four that start other programs
Milestone: v23 Subcommands in Rattle
Wave: 5
Depends on: phases 95 to 97

Problem
  Rattle's library cannot start a process, and these call git, gh or a unit's verify command.

Goal
  Each has a stated home: ported behind a shell wrapper that passes git or gh output in, or kept in
  Python.

In scope
  - merge-conflict-scan, work-digest and review-gate take captured output as input
  - fanout-dispatch runs verify commands and stays in Python

Out of scope
  - adding process start to Rattle's library

Acceptance
  - stdout and exit code match the Python script byte for byte on fixtures and on this repository
  - tests/test_rattle_parity.py covers each port and fails if the two differ
  - kernel-gate and the required checks are green; Muse review 5/5 with no open comments
  - start and run time measured on a CPU without AVX2 (under QEMU) and on one with it, recorded in
    the PR
```

## Sub-issues

- [ ] Port `merge-conflict-scan` with a wrapper for git
- [ ] Port `work-digest` with a wrapper for git
- [ ] Port `review-gate` with a wrapper for gh
- [ ] Record that `fanout-dispatch` stays in Python
