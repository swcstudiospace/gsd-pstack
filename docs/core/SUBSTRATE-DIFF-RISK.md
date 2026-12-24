# Diff-risk advice and recording in the Core flow (C2d)

Core consumer of Substrate 40 Phase 6 F33 (`diff_risk`, `diff_risk_record`). At dispatch the runner asks what changes of this shape have drawn at the phase-audit gate, and after the audit it records the outcome against the same shape, so the memory learns from the run.

## Switches (off by default)

- `GSD_SUBSTRATE_DIFF_RISK=on` enables advice and recording. Any other value makes no Substrate call and runs no git command.
- `GSD_SUBSTRATE_REPO` optionally names the repository (`owner/name`) attached to a recording.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded answer.

Substrate serves the tools only when its own `SUBSTRATE_DIFF_RISK` flag is on.

## Where it runs

The changed files are the worktree's changes against `HEAD` (tracked edits with line counts, plus untracked files counted by lines), capped at 500 files.

- At `post-execute`, before the seam's attachments dispatch: `diff_risk {files, gate: "phase-audit"}`. The summary (strictness advice, basis, the exact-shape rate and the baseline) is appended to the phase record's `diff_risk`.
- After the `phase-audit` dispatch: `diff_risk_record {ref: "core-phase-<key>", gate: "phase-audit", outcome, files}` with the dispatch outcome (pass or fail). One observation per phase and gate on the Substrate side, however often a seam is re-dispatched. Recorded under `diff_risk_records`.

Neither direction changes a phase's course in this change: the advice is recorded for the run's context, and routing gate strictness from it is a later change. Paths are reduced to a coarse shape on the Substrate side and never stored there.

## Limits

- The shape is coarse by design (size, width, risk classes); the advice is correlational.
- Untracked files are counted by lines read locally (capped); binary files count as zero changed lines.
- Not exercised against a live Substrate in this change.

## Routing (F33 completion)

`review_gate.py` routes the advice into its own score when `GSD_SUBSTRATE_DIFF_RISK=on` (the same switch as advice/recording in the flow): on a live PR run it fetches the PR's per-file line counts and asks `diff_risk` for the `phase-audit` gate. A `strict` shape requires check evidence for a 5 — with no check evidence supplied the score is capped at 4 with a warning, and the routing summary (`strictness`, `basis`, exact-shape samples) is recorded in the result as `diff_risk_routing`. `relaxed`, `normal`, insufficient data, or a degraded answer change nothing: routing only ever tightens, never lifts a score. A failed files fetch degrades to no routing with a warning.
