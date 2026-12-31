<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/20)","sourcesHash":"cd1cc26750da47f0ab6a737d7e4e690a0a4a378566f224e809dec0d8c7f27ebe","sourceSha":"e72af1b35d42c46f1bef724ca95ce71f3fdab841","sources":["omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py","omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py"]} -->
# omp-plugin/scripts (13/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone read-only checks, reports, provenance and loop state machines, and a record migrator for `/gsd-poteto` and Core runs under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/preflight.py`: CLI `check` and `--self-test`; `check_root(root, require_env, require_clean, gh_bin, skip_gh, git_runner, env)`, `parse_roadmap_phases(text)`, `validate_env_names(...)`, `PreflightError`, `EXIT_OK`/`EXIT_FINDINGS`/`EXIT_USAGE`.
- `omp-plugin/scripts/progress_report.py`: `compute_report(root)`, `parse_roadmap(text)`, `parse_state_phase_headings(text)`, `parse_state_blocker_bullets(text)`, CLI `--root`/`--self-test`.
- `omp-plugin/scripts/provenance_graph.py`: `chain(repo, run_id)`, `chain_for_ref(repo, ref)`, `loop_health(repo, stall_after, now)`, CLI `chain`/`chain-for-ref`/`loop-health`/`--self-test`.
- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs(root)`, CLI `--root`/`--self-test`.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, `check_links(root, rels)`, `self_test()`, CLI `yaml`/`secrets`/`links`.
- `omp-plugin/scripts/ralph_milestone.py`: `init_state(...)`, `step_state(repo)`, `complete_state(repo)`, `status_state(repo)`, `plan_hash_for(...)`, `resume_key_for(...)`, `load_state`/`save_state`, CLI `init`/`step`/`complete`/`status`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exported in `__all__`: `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`.
- `omp-plugin/scripts/record_migrations.py`: `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, `migrate_store`, CLI `--self-test`/`--version`/`--counts`/`--migrate`.

All are invoked as scripts via `main()`/`sys.exit(main())`; each also exposes importable functions used by its own self-test.

## Contracts

- Exit codes differ per file: `preflight.py` 0 pass, 1 findings, 2 usage/unreadable root; `progress_report.py`, `pstack_docs_check.py`, `quality_gate.py` 0 clean, 1 blockers/findings/violations, 2 usage or I/O; `provenance_graph.py` `chain` returns 1 when not `end_to_end`, other commands 0, errors 2; `ralph_milestone.py` 0 ok/next, 3 `BLOCKED`, 4 `COMPLETE`, 2 usage/missing state.
- `preflight.py` records checks `roadmap`, `state`, `registry`, `credentials`, `pr_path`, `worktree` as `{id, ok, detail[, remedy]}`; credential output names missing variables only, and details are truncated to 240 characters.
- `progress_report.py` derives `completed`, `in_progress`, `next` (`execute-plan`/`complete-phase`/`plan-phase`/null) and sorted `blockers`; missing `ROADMAP.md`/`STATE.md`, blocker bullets, orphan phase dirs, completed phases without dirs, and stale unchecked phases are blockers.
- `provenance_graph.py`: `end_to_end` is true only with selection mode, transitions, verdict provenance, no failed bus-chain verification, and resolvable artefact evidence. `chain_for_ref` matches whole tokens only in selection rationale, transition notes, and verdict evidence. `loop_health` scores `round(100*completion - 50*failure - 25*stall, 3)` clamped to [0,100]; tools with no runs are absent.
- `pstack_docs_check.py` emits `{"counts":{"by_id":...},"findings":[...]}` sorted by `(id, path, detail)`; findings cover dangling links/anchors, unknown/renamed slash commands, count mismatches, unknown agents/models, and README inventory gaps.
- `quality_gate.py` excludes `gsd-core/` and `plugins/` submodule roots via `SUBMODULE_ROOTS`; secret violations contain only `file:line` and pattern name.
- `ralph_milestone.py`: `plan_hash = sha256(milestone_id + goal)[:12]`, `resume_key = [redacted]; `init_state` rejects empty milestone/goal, no units, or bounds <​1.
- `ralph_milestone_tool.py`: malformed requests raise `RalphMilestoneError` before record creation; after creation every terminal path persists the record, and `done` is reached only through the verdict gate, workbook failure yielding `rework_required`. Unhardened judgement criteria return `escalated_hitl` before looping.
- `record_migrations.py`: only step (1,2) is registered; up adds `schema_version: 2`/`migrated_from: 1`, down removes exactly those keys. `migrate_record` does not mutate input and raises `ValueError` on a chain gap. `migrate_store` refuses existing, identical, or nested destinations, copies non-record JSON verbatim, and sets `reconciled` only when record and transition counts are unchanged.

## Connections

- Filesystem: `.planning/ROADMAP.md`, `.planning/STATE.md`, `.planning/phases/`, `omp-plugin/registry/tools.json` and `skill-chains.json` (`preflight.py`, `progress_report.py`); `.gsd/<​tool>/runs/*.json` (`provenance_graph.py`, `record_migrations.py`); `.gsd/ralph-milestone/state.json` (`ralph_milestone.py`); pstack `skills/`, `agents/`, `docs/guide/`, `README.md` (`pstack_docs_check.py`).
- Sibling modules: `preflight.py` loads `skill_chains.py` by path via `importlib`; `provenance_graph.py` imports `lifecycle_events`, `run_graph`, `runner`; `quality_gate.py` imports `core_contract` and optionally PyYAML; `ralph_milestone.py` uses `fsio.atomic_write_json`; `ralph_milestone_tool.py` dynamically loads `loop_wrapper`, `run_record`, `verdict_gate`, `workbook_verifier` and requires named attributes on each.
- External processes: `git status --porcelain` (`preflight.py`, only with `--require-clean`), `git ls-files`/`rev-parse` (`quality_gate.py`), and `gh` resolution via `shutil.which` (`preflight.py`).

## Review notes

- Check exit-code changes against each file's own mapping, not a shared convention.
- Check any new check in `preflight.py` and `pstack_docs_check.py` keeps findings sorted/shaped as existing callers and self-tests expect.
- Verify secret/credential paths still emit names and locations only, never values.
- For `ralph_milestone_tool.py`, verify record creation still precedes work and that no path reaches `done` without `verdict_gate`/`workbook_verifier`.
- For `record_migrations.py`, verify new steps preserve the up/down inverse property and the destination-refusal guards.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
- `omp-plugin/scripts/provenance_graph.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
