# Phase 95: Shared pieces the other ports need

> Owner decision 2026-12-29: build this in Rust, not Rattle, under W3 of the Core programme (Plane GSDPSTACK-45).
> Rust libraries cover most of these shared pieces, so re-scope this phase before starting it.

One Plane work item. The code block is its description and each line under Sub-issues is one child.

```text
PRD: Shared pieces the other ports need
Milestone: v23 Subcommands in Rattle
Wave: 2
Depends on: phase 94

Problem
  Rattle's standard library has no JSON reader and no regular expressions, and 31 of the 37 scripts
  use patterns.

Goal
  The ports share one tested JSON reader, line and pattern matching, and locked atomic writes.

In scope
  - JSON reader with Python's treatment of escapes, big integers, floats and NaN
  - hand-written matchers, each tested against the Python pattern it replaces
  - Markdown and front-matter line scanning
  - flock and atomic rename for state writers

Out of scope
  - a general regular expression engine

Acceptance
  - differential tests over generated inputs for the reader and every matcher
  - no input makes the program abort
```

## Sub-issues

- [ ] JSON reader
- [ ] Pattern and line matching
- [ ] Markdown line scanning
- [ ] Locked atomic writes
- [ ] Differential tests over generated input
