# Phase 97: Port the planning readers

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Port the planning readers
Milestone: v23 Subcommands in Rattle
Wave: 3
Depends on: phase 95

Problem
  The checks that read .planning/ run at every phase step.

Goal
  Ten planning checks run from gsd.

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

- [ ] Port `planning-stats` (438 lines)
- [ ] Port `planning-health` (1061 lines)
- [ ] Port `progress-report` (323 lines)
- [ ] Port `nyquist-gap-audit` (266 lines)
- [ ] Port `milestone-close-check` (397 lines)
- [ ] Port `plan-import-check` (529 lines)
- [ ] Port `verification-map-check` (281 lines)
- [ ] Port `orchestrate-plan-check` (452 lines)
- [ ] Port `ai-spec-check` (484 lines)
- [ ] Port `pr-tidy-check` (481 lines)
