# Phase 94: Rattle foundation and the first port

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Rattle foundation and the first port
Milestone: v23 Subcommands in Rattle
Wave: 1
Depends on: nothing

Problem
  Each Python subcommand takes over 100 ms to start on the dedicated server. Rattle held only the
  run kernel.

Goal
  One gsd program holds the ported subcommands, with shared pieces, a parity test and CI.

In scope
  - rattle/tools library: command line, paths and directory walk, JSON writer, SHA-256
  - rattle/gsd program
  - harness-drift port
  - parity test in kernel.yml

Out of scope
  - switching the registry to the port

Acceptance
  - stdout and exit code match the Python script byte for byte on fixtures and on this repository
  - tests/test_rattle_parity.py covers each port and fails if the two differ
  - kernel-gate and the required checks are green; Muse review 5/5 with no open comments
  - start and run time measured on a CPU without AVX2 (under QEMU) and on one with it, recorded in
    the PR
```

## Sub-issues

- [x] Shared library: command line, walk, JSON writer, SHA-256
- [x] Port `harness-drift`
- [x] Differential test and CI wiring
- [x] Quick build without proofs for editing
