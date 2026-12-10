# Phase 11: Restored-tools verification — CONTEXT

Milestone: Core upgrade programme closeout (P-SPE-19 remediation phases).

The Phases 5–8 re-audit (SPE-47150) found that per-tool verification
for the 7 tools restored by the Phase 4 reconciliation (decision 18) —
lifecycle, workbook-select, compat-pass, statechart-verify,
verify-forge, plugin-forge, plugin-review — rested on PR #17's
conformance rewrite rather than on per-tool evidence gathered for the
restored set as such. This phase files that evidence: for each restored
tool, its declared verification legs are derived, resolved, and driven
through the verdict gate in both directions.
