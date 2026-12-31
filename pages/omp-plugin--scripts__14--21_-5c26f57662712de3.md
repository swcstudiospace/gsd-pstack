<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/21)","sourcesHash":"cd1cc26750da47f0ab6a737d7e4e690a0a4a378566f224e809dec0d8c7f27ebe","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py","omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py"]} -->
# omp-plugin/scripts (14/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts in `omp-plugin/scripts` provide preflight, progress, provenance, documentation and quality gates, plus bounded milestone-loop state and run-record schema migration.

## Interface

- `omp-plugin/scripts/preflight.py`: `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`, `PreflightError`; CLI `main()` dispatches `check` and `--self-test`.
- `omp-plugin/scripts/progress_report.py`: `compute_report()`, `parse_roadmap()`, `parse_state_phase_headings()`, `parse_state_blocker_bullets()`; CLI `main()` requires `--root` unless `--self-test`.
- `omp-plugin/scripts/provenance_graph.py`: `chain()`, `chain_for_ref()`, `loop_health()`; CLI subcommands `chain`, `chain-for-ref`, `loop-health`.
- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs()`; CLI `main()` requires `--root` unless `--self-test`.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files()`, `check_yaml()`, `check_secrets()`, `check_links()`, `self_test()`; CLI subcommands `yaml`, `secrets`, `links`.
- `omp-plugin/scripts/ralph_milestone.py`: `init_state()`, `step_state()`, `complete_state()`, `status_state()`, `plan_hash_for()`, `resume_key_for()`, `load_state()`, `save_state()`; subcommands `init`, `step`, `complete`, `status`.
- `omp-plugin/scripts/ralph_milestone_tool.py`: `run_milestone_tool()`, `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`; subcommand `run`.
- `omp-plugin/scripts/record_migrations.py`: `MIGRATIONS`, `record_version()`, `migrate_record()`, `store_counts()`, `migrate_store()`; options `--version`, `--counts`, `--migrate`.

Within the given source, callers are the files' own `main()` functions, self-tests, and sibling-script imports; no other callers are shown.

## Contracts

- `omp-plugin/scripts/preflight.py` returns exit `0`, `1`, or `2` for success, failed checks, and usage/unreadable-root errors. Each check returns `id`, `ok`, truncated `detail`, and optional `remedy`. Credential checks report names only. `--skip-gh` records `pr_path` as passed; without `--require-clean`, `worktree` is passed as not required.
- `omp-plugin/scripts/progress_report.py` returns `blockers`, `completed`, `in_progress`, and `next`. Missing `ROADMAP.md` or `STATE.md`, blocker-section bullets, orphan phase directories, completed phases without directories, and fully summarised unchecked phases become blockers. Exit is `1` when blockers exist and `2` for a missing or invalid root.
- `omp-plugin/scripts/provenance_graph.py` sets `end_to_end` only when no problems are collected; missing selection, transitions, or verdict provenance, an unverified bus chain, and unresolved artefact evidence add problems. `loop_health()` omits tools with no runs and clamps scores to `0`–`100`.
- `omp-plugin/scripts/pstack_docs_check.py` sorts findings by `(id, path, detail)` and returns counts by finding id; any finding makes the CLI exit `1`.
- `omp-plugin/scripts/quality_gate.py` excludes `gsd-core` and `plugins` submodule roots from tracked-file scans. Secret violations contain file, line, and pattern name. Link checking rejects absolute and outside-repository targets and reports nonexistent targets.
- `omp-plugin/scripts/ralph_milestone.py` rejects empty milestone, goal, or units and bounds below `1`. `step_state()` increments `stall`; reaching `stall_limit` or exceeding `max_total` returns blocked payloads, while exhausting units returns complete. Exit codes are `0`, `2`, `3`, and `4` for normal, usage/state, blocked, and complete outcomes.
- `omp-plugin/scripts/ralph_milestone_tool.py` creates and saves a running run record before deriving criteria or invoking the loop body. Judgement criteria without hardeners return `escalated_hitl` before looping. Non-complete loop results and failed workbook verdicts persist records as `failed`; only the verdict-gated path transitions a record to `done`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version `1`, rejects non-integer versions, and never mutates the input to `migrate_record()`. The only registered migration is `1 -> 2` and its inverse. `migrate_store()` refuses an existing destination, the source itself, or a destination inside the source, and marks `reconciled` only when record and transition counts are unchanged.

## Connections

- `omp-plugin/scripts/preflight.py` dynamically loads neighbouring `skill_chains.py`, reads registry JSON files, optionally runs `git status`, and optionally resolves `gh`.
- `omp-plugin/scripts/progress_report.py` reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `.planning/phases/`; it does not invoke subprocesses in `compute_report()`.
- `omp-plugin/scripts/provenance_graph.py` imports `lifecycle_events`, `run_graph`, and `runner`, and reads `.gsd/*/runs/*.json`.
- `omp-plugin/scripts/pstack_docs_check.py` reads the `pstack` tree, `cursor-team-kit/skills`, README and guide Markdown, and `skills/setup-pstack/SKILL.md`.
- `omp-plugin/scripts/quality_gate.py` imports `core_contract`, uses `git ls-files` and `git rev-parse`, and uses PyYAML when importable, otherwise its minimal YAML path.
- `omp-plugin/scripts/ralph_milestone.py` delegates JSON persistence to `fsio.atomic_write_json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` dynamically loads `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier`, checks required attributes on already-loaded compatible modules, and defaults its registry to `omp-plugin/registry/tools.json`.
- `omp-plugin/scripts/record_migrations.py` operates only on JSON files under a supplied store directory and writes a separate destination store and receipt.

## Review notes

- Check that exit-code changes preserve each CLI's distinct mapping, especially blocked and complete in `omp-plugin/scripts/ralph_milestone.py` and failed-versus-done persistence in `omp-plugin/scripts/ralph_milestone_tool.py`.
- Check phase-regex changes against both roadmap parsers, because `omp-plugin/scripts/preflight.py` and `omp-plugin/scripts/progress_report.py` accept different heading and checklist forms.
- Check reference matching in `omp-plugin/scripts/provenance_graph.py` for whole-token behaviour and timestamp parsing for stall calculations.
- Check secret and link changes in `omp-plugin/scripts/quality_gate.py` for submodule exclusions, placeholder handling, fenced-code handling, and output that excludes secret values.
- Check migration changes for exact up/down round-trips, non-record verbatim copies, destination refusals, and cleanup after failed store writes.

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
