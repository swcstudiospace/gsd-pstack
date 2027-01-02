# Phase 101: Switch callers to gsd

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Switch callers to gsd
Milestone: v23 Subcommands in Rattle
Wave: 5
Depends on: phases 96 to 99

Problem
  The registry and skills still run the Python scripts.

Goal
  Callers run gsd where it is built and measured faster, and Python stays as the fallback.

In scope
  - registry entry points and docs
  - install step that builds or fetches gsd on x86-64 Linux
  - fallback to Python on other platforms, since Rattle targets x86-64 Linux only

Out of scope
  - removing the Python scripts

Acceptance
  - a port that is not faster than Python on the host is not switched over there
  - the whole test suite passes with and without gsd present
```

## Sub-issues

- [x] Registry and caller switch with fallback
- [x] Install step for the binary
- [x] Publish measured timings
