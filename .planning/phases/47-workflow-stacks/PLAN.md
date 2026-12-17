# Phase 47 PLAN

## Data shape
`omp-plugin/stacks/<id>.json`:
```
{"schema_version": 1, "id": "<kebab>", "title": str, "goal": str, "when": str,
 "steps": [{"tool": "<registered tool name>", "role": str}, ...],
 "breaker": {"failure_threshold": 1..20, "cooldown_seconds": 0..604800},
 "resources": [{"kind": "gsd-workflow"|"cursor-skill"|"pstack-playbook", "path": str}, ...]}
```
- Every step's tool must exist in `tools.json` and declare a verification leg; tools unique in a stack.
- Resources must exist under the repo; kind must match the path prefix (`gsd-core/...md`, `plugins/pstack/**/playbooks/*.md`, `plugins/**/SKILL.md`); no absolute path or `..`.
- Stacks: `plan-build-ship`, `review-ladder`, `debug-to-proof`, `ui-deliver`, `milestone-run`.

## workflow_stack.py CLI (stdlib only)
- `validate [--stacks DIR] [--registry PATH] [--repo ROOT]` -> JSON `{ok, count, stacks, errors}`; exit 0 valid / 1 errors / 2 usage.
- `list` -> JSON `{count, stacks:[{id,title,when,steps,breaker}]}` sorted by id.
- `plan --stack ID` -> JSON `{stack, steps:[{index,tool,role,state_dir,workbooks,artefacts,ww_task}], resources, breaker}`; exit 0 / 1 unknown or invalid / 2 usage.
- `--self-test` fixture repo drills.
- Errors to stderr as JSON; results stdout JSON; no writes.

## Lanes (file-disjoint)
- S: `omp-plugin/stacks/*.json`
- W: `omp-plugin/scripts/workflow_stack.py`
- R: `omp-plugin/registry/tools.json` (new `workflow-stack` entry), count updates in `tests/test_catalogue_conformance.py`, `tests/test_near_miss.py`, `tests/test_ralph_milestone_tool.py`, `tests/test_selection_corpus.py`, `tests/test_tool_registry.py`
- T: `tests/test_workflow_stack.py`
- D: `docs/core/WORKFLOW-STACKS.md`, `docs/core/CROSS-PROJECT.md`, `omp-plugin/docs/command-suite.md` (Core tools row), `omp-plugin/skills/gsd-poteto/SKILL.md`

## Success criteria
1. All 5 real stacks validate against the real registry and repo; every referenced resource resolves.
2. Negative cases fail with a named reason and exit 1: unknown tool, duplicate tool, missing resource, kind/path mismatch, traversal, bad breaker, id/filename mismatch, duplicate stack id.
3. `plan` is byte-identical on re-run and lists each step's verification legs.
4. `workflow-stack` is dispatchable as a first token (`/gsd-poteto workflow-stack <stack>`) and the registry validates; catalog_lint, full suite, self-tests and quality gates green.
5. Mutation check kills wrong-kind/path checks and duplicate-id checks.
