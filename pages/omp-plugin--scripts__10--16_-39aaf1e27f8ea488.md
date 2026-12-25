<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"13ac426d1702f4ce8d7fabcec5d18fb4f631bb208ab1f151727081325cf2a948","sourceSha":"bb8098b86cec64e4b1a7d341081e4c8b750297c5","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python checkers, quality gates, and bounded-loop state tools for pstack documentation, repository hygiene, Ralph milestones, run-record migration, and review evidence in `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs(root)`, returning `{"counts": {"by_id": {...}}, "findings": [...]}`; `main()` accepts `--root` and `--self-test`. Its CLI prints JSON to stdout for findings results and errors to stderr for usage errors.
- `omp-plugin/scripts/quality_gate.py` provides `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, `check_links(root, rels)`, `self_test()`, and `main()` with `yaml`, `secrets`, and `links` subcommands, plus `--root` and `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py` provides `StateError`, `state_path()`, `plan_hash_for()`, `resume_key_for()`, `save_state()`, `load_state()`, `next_unit()`, `remaining_count()`, `base_payload()`, `blocked_payload()`, `init_state()`, `step_state()`, `complete_state()`, `status_state()`, `self_test()`, `build_parser()`, and `main()` with `init`, `step`, `complete`, and `status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria()`, `harden_criteria()`, `read_phase_statuses()`, `roadmap_body()`, `run_milestone_tool()`, `self_test()`, and `main()` with a `run` subcommand.
- `omp-plugin/scripts/record_migrations.py` provides `record_version()`, `MIGRATIONS`, `migrate_record()`, `store_counts()`, `migrate_store()`, `self_test()`, and `main()` with `--version`, `--counts`, `--migrate`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py` provides `UsageError`, `redact()`, `has_secret()`, `classify_items()`, `check_state()`, `evaluate_checks()`, `compute_score()`, `build_result()`, `validate_checks()`, `fetch_live()`, `run()`, and `main()` with `--body`, `--summary`, `--checks-json`, `--required`, `--live-pr`, `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py` sorts findings by `(id, path, detail)` and counts them by `id`; it emits findings for missing trees or documents, dangling links or anchors, unknown or renamed slash commands, mismatched numeric count claims, unknown `subagent_type` values, model references absent from `skills/setup-pstack/SKILL.md`, and inventory entries missing from `README.md`. Exit codes shown are `0` for no findings, `1` for findings, and `2` for usage errors.
- `omp-plugin/scripts/quality_gate.py` reports YAML, secret, and link violations as strings; secret violations name `file:line` and a pattern name, link checks reject absolute targets and skip `http:​//`, `https:​//`, `mailto:`, and fragment-only targets, and workflow YAML must include `name`, `on`, and `jobs`.
- `omp-plugin/scripts/ralph_milestone.py` computes `plan_hash` as the first 12 hex characters of `sha256(milestone_id + goal)` and `resume_key` as `plan_hash:iteration`; `load_state()` raises `StateError` for missing, unreadable, non-dict, or incomplete state. `step_state()` and `complete_state()` return `COMPLETE`, `BLOCKED`, or `NEXT` payloads, with exit codes `0`, `3`, and `4` represented by `EXIT_OK`, `EXIT_BLOCKED`, and `EXIT_COMPLETE`.
- `omp-plugin/scripts/ralph_milestone_tool.py` validates bounds, criterion shapes, phase statuses, and workbook triples with `RalphMilestoneError`; judgement criteria without a hardener produce `escalated_hitl` before looping, and post-loop workbook or verdict failures produce `rework_required` with the record marked `failed`, not `done`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version `1`, registers only `(1, 2)` in `MIGRATIONS`, deep-copies records during migration, raises `ValueError` for gaps in the migration chain, refuses existing, identical, or nested destinations in `migrate_store()`, and copies non-record JSON files verbatim while listing them in the receipt.
- `omp-plugin/scripts/review_gate.py` classifies checklist items across supplied texts as checked, unchecked, or missing; `compute_score()` caps the score at `4` unless all items are checked and supplied check evidence is green, and `evaluate_checks()` requires a single valid head SHA and `success` states for green evidence. Its CLI returns `0` for score `5`, `1` for lower scores, `2` for usage errors, and `3` when live-PR lookup degrades.

## Connections

- `omp-plugin/scripts/pstack_docs_check.py` reads a pstack tree containing `README.md`, `docs/guide/`, `skills/`, `skills/poteto-mode/playbooks/`, `agents/`, `skills/setup-pstack/SKILL.md`, and optionally `cursor-team-kit/skills` from the plugins root.
- `omp-plugin/scripts/quality_gate.py` depends on `git ls-files` output, excludes `gsd-core` and `plugins` submodule roots, and imports PyYAML only when available, otherwise using its minimal YAML path.
- `omp-plugin/scripts/ralph_milestone.py` imports sibling module `fsio` and stores state at `.gsd/ralph-milestone/state.json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` dynamically loads sibling scripts `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier`, reads `.planning/phases/` status files for its default body, and uses a registry path defaulting to `registry/tools.json` beside the parent directory.
- `omp-plugin/scripts/record_migrations.py` operates on directory trees of `*.json` files and writes a migrated destination tree plus a receipt JSON file.
- `omp-plugin/scripts/review_gate.py` reads local markdown and checks JSON files, optionally invokes `gh` for `--live-pr`, and optionally loads sibling modules `substrate_diff_risk` and `substrate_verdicts`.

## Review notes

- Check exit-code and JSON-shape changes against every caller-visible path, especially usage errors, degraded live-PR handling, blocked or complete milestone states, and migration reconciliation failures.
- Check that sorting, counting, anchor generation, count-claim parsing, slash-command classification, and score calculation remain deterministic when inputs repeat ids, headings, links, or check names.
- Check file-boundary behaviour: missing or unreadable files, non-record JSON, existing or nested destinations, invalid schema versions, malformed criteria, and non-integer bounds.
- Check sibling loading and registry handling in `omp-plugin/scripts/ralph_milestone_tool.py` and `omp-plugin/scripts/review_gate.py`, because both load adjacent modules by path and degrade or fail differently when those files or entries are absent.
- Check output redaction and secret-pattern handling in `omp-plugin/scripts/quality_gate.py` and `omp-plugin/scripts/review_gate.py` whenever patterns, scopes, or printed fields change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
