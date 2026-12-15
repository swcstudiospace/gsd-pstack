# Phase 35 — Orphaned-tool wiring — PLAN

One wave, six work units (U1–U5 inline, U6 dispatched worker;
disjoint write scopes). Verify at join: full suite + catalog_lint +
six self-tests.

## U1 — Registry entries (inline)

Append six entries to `omp-plugin/registry/tools.json` (format:
indent 2, sort_keys, ensure_ascii=False, trailing newline):
workbook-sync, cursor-brief, lifecycle-next, poteto-explain,
review-gate, sync-ledger. Each: kind (task, except lifecycle-next
gsd), suite_entry null, cues, code entry_point, artefact legs
(script + test suite), done_check, termination, failure, coverage
covered, state_dir `.gsd/<name>`. Validate with
`tool_registry.validate_registry` + `catalog_lint --repo .`.

## U2 — Corpus positives + count pins (inline)

- `tests/test_selection_corpus.py`: six canonical positives in
  SINGLE_TASK_CASES; P35_ORPHAN_TOOLS tuple; positive-coverage +
  margin-≥2 tests; count pins 71 → 77.
- `tests/test_tool_registry.py`, `tests/test_catalogue_conformance.py`,
  `tests/test_ralph_milestone_tool.py`: count pins 71 → 77 (+ names).
- Negative set regenerates from the live registry; run the corpus.

## U3 — CI guards (inline)

`.github/workflows/ci.yml` Core tools guard: py_compile + --self-test
for all six scripts (self-tests verified exit 0 locally first).

## U4 — Core tools doc rows (inline)

`omp-plugin/docs/command-suite.md` Core tools table: one row per
tool (script, role with exit codes, invocation). No trio entry.

## U5 — Planning records (inline)

Phase 35 CONTEXT/PLAN/SUMMARY; STATE (phase 34 merged evidence +
phase 35 record); ROADMAP progress (34 checked, 35 in progress).

## U6 — lifecycle_next unittest suite (dispatched worker)

`tests/test_lifecycle_next.py`: observe/select/apply + 8 states +
CLI exit codes + --self-test; stdlib, tempfile-isolated,
deterministic, full-suite-safe. Worker writes ONLY this file.

## Join verification

1. `python3 -m unittest discover -s tests` green (venv with pinned
   tornado).
2. `catalog_lint --repo .` exit 0 (77 tools).
3. Six `--self-test` exit 0.
4. `quality_gate.py links` OK.
