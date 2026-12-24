# Phase 31 context: workbook wiring (v7)

Goal: wire eight further suite entries to sole pstack workbook legs, fix
lifecycle/artefact legs and rebalance cue weights; registry 63 -> 71.

## Evidence
- PR #66, merged `ea48c0a`.
- 8 new entries + tools: perf-issue, refactor, investigate, visual-parity,
  trace-forensics, runtime-forensics, design-eval, author-skill (sole playbook
  legs; TS twin byte parity).
- `lifecycle.playbooks=[]` with `feature.md` the sole leg of execute-wave;
  `resume-pickup` sole leg `session-pickup.md`.
- Cue rebalance: weak-20 cue2 1->2 + cue3 each; cue-less-12 get 2 cues each;
  corpus coverage 63 -> 71.
