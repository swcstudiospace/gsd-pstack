# Phase 54 — Plan

## Lane A — registry + validator
- `omp-plugin/registry/tools.json`: add root `cue_namespace` (version 1,
  governed_by SPE-48092, families: capability, planning, quality, tooling,
  delivery, operations; each has description + weights [2,3,4,5]); append the
  family as the third element of all 126 cues (46 cued tools).
- `omp-plugin/scripts/tool_registry.py`: `TOOL_SCHEMA.cues` 3 items
  (`[string, integer, kebab-case family]`); root `cue_namespace` schema;
  `validate_registry` checks namespace shape (version 1, non-empty
  `governed_by`, non-empty family map, kebab names, description <= 200,
  unique integer weights 2..5), requires namespace when cues exist, rejects
  unknown family, disallowed weight, duplicate pattern across tools, and
  unallocated family; self-test fixture + new checks.

## Lane B — runner + fixtures + tests
- `omp-plugin/scripts/runner.py`: `score_tool` unpacks 3-tuples, labels
  `cue:<family>:<pattern>`; self-test fixture gets namespace + families.
- Update every fixture that declares cues (`tests/multiwb_support.py`,
  `tests/test_dispatch_trace.py`, `tests/test_fanout_dispatch.py`,
  `tests/test_risk_*.py`, `tests/test_tool_registry.py`).
- New `tests/test_cue_namespace.py`: real registry shape; validator rejects
  missing namespace, unknown family, disallowed weight, duplicate pattern,
  2-tuple cue, unallocated family, bad namespace version/governed_by;
  runner labels carry family; every dispatch outcome writes a selection-log
  line carrying mode, score, cues_matched and rationale.

## Docs
- `tool_registry.py` module docstring + `docs/core/ARCHITECTURE.md` cue
  governance note.

## Acceptance
- `python3 omp-plugin/scripts/tool_registry.py --validate` exits 0;
  `tool_registry.py --self-test`, `runner.py --self-test` exit 0.
- Targeted tests pass; full suite green; mutation-check validator rules.
