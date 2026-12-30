# Phase 96: Port the repository scanners

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Port the repository scanners
Milestone: v23 Subcommands in Rattle
Wave: 3
Depends on: phase 95

Problem
  Scanners walk a tree and report, and each starts a Python interpreter.

Goal
  Ten scanners run from gsd.

In scope
  - the ten subcommands below

Out of scope
  - --self-test, --help wording and error text stay the Python script's own
  - registry and caller changes (phase 101)

Acceptance
  - stdout and exit code match the Python script byte for byte on fixtures and on this repository
  - tests/test_rattle_parity.py covers each port and fails if the two differ
  - kernel-gate and the required checks are green; Muse review 5/5 with no open comments
  - start and run time measured on a CPU without AVX2 (under QEMU) and on one with it, recorded in
    the PR
```

## Sub-issues

- [ ] Port `codebase-inventory` (489 lines)
- [ ] Port `graphify-lite` (490 lines)
- [ ] Port `marketplace-inventory` (774 lines)
- [ ] Port `docs-ingest-inventory` (391 lines, patterns)
- [ ] Port `new-plugin-pr-check` (394 lines, patterns)
- [ ] Port `pstack-docs-check` (471 lines, patterns)
- [ ] Port `cursor-sdk-scan` (681 lines, patterns)
- [ ] Port `cli-agent-lint` (418 lines, patterns)
- [ ] Port `blast-radius-scan` (484 lines, patterns)
- [ ] Port `bench-claim-check` (352 lines, patterns)
