<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/20)","sourcesHash":"da653f380b3c70ee90c5bd2b38aa16687f410b0675c15aa96d58bce6f2f5fe8c","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/policy_gate.py","omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py"]} -->
# omp-plugin/scripts (12/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module contains standalone Python scripts for planning statistics, manifest validation, policy evaluation, selection explanation, and single-entrypoint phase execution.

## Interface

- `omp-plugin/scripts/planning_stats.py` exports `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, `parse_commits`, `compute_stats`, and `main`; `main` handles `--root`, `--commits-file`, and `--self-test` and prints sorted JSON.
- `omp-plugin/scripts/plugin_schema_check.py` exports `validate`, `discover`, `infer_kind`, `display_path`, `check_manifests`, `find_schema_dir`, `load_schemas`, `expand_paths`, and `main`; positional paths are files or directories, with `--root`, `--plugin-schema`, `--marketplace-schema`, and `--self-test`.
- `omp-plugin/scripts/policy_gate.py` exports `PolicyError`, `validate_policy`, `load_policy`, `tier_for`, `evaluate`, `refuse`, `record_allow`, and `main`; `main` provides `evaluate --order [--policy] [--refusals-dir]` and `--self-test`.
- `omp-plugin/scripts/poteto_explain.py` exports `UsageError`, `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, `explain`, `dumps`, and `main`; at import it loads sibling `runner` and exposes its `tool_registry` and `suite_route`.
- `omp-plugin/scripts/poteto_flow.py` exports `FlowError`, `load_state`, `save_state`, `phase_key`, `discover_phases`, `sync_items`, `run`, `report_worker`, `status`, and `main`; `main` provides `status`, `run`, and `report` subcommands.

## Contracts

- `omp-plugin/scripts/planning_stats.py`: `compute_stats` returns `findings`, `git`, `phases`, `plans`, `requirements`, and `timeline`; finding codes are `missing_roadmap`, `missing_state`, `roadmap_phase_without_dir`, and `phase_dir_without_roadmap_entry`, sorted by code, path, and detail. `parse_commits` raises `ValueError` for shapes other than a list, a mapping with a commits list, or a mapping with an integer commits count. `main` returns 0 without findings, 1 with findings, and 2 for missing or non-directory root and unreadable or malformed commits files.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate` resolves only `#/$defs/` references and checks `const`, `oneOf`, `type`, `minLength`, `pattern`, `uniqueItems`, `items`, `required`, `properties`, `additionalProperties`, and `minProperties`; unknown types in `_is_type` fall through to valid. `check_manifests` deduplicates paths and sorts results by displayed path. `main` returns 0 when all results are valid, 1 otherwise, and 2 when schema loading raises `OSError`, `ValueError`, or `KeyError`.
- `omp-plugin/scripts/policy_gate.py`: `validate_policy` raises `PolicyError` unless tiers are exactly `low`, `medium`, `high` with strictly increasing finite `max_score` ending at 1.0, non-decreasing approvals and cost caps, and non-relaxing `dry_run_first`. `evaluate` returns refusal for a non-object order or invalid `risk_score` before other checks, then collects violations for unknown fields, tool, flags, distinct normalised approvals, exact `True` dry-run attestation, and required finite non-negative `forecast_cost`. Records are created with `O_NOFOLLOW` components and `O_EXCL` leaf creation.
- `omp-plugin/scripts/poteto_explain.py`: `validate_prompt` rejects NUL, empty, and over-4000-character prompts; `validate_name` and `validate_phase` enforce their regexes. `explain` always sets `would_write` to `[]`, sets `selection.would_persist` to `False`, and returns 1 for problems, 3 for degraded lifecycle cases defined in code, otherwise 0.
- `omp-plugin/scripts/poteto_flow.py`: `load_state` raises `FlowError` for unreadable JSON, unknown `schema_version`, or non-object `phases`. `run` raises `FlowError` when `from_phase > to_phase`, returns 1 on preflight failure, and uses exit codes 0, 1, 2, 3, and 5 in its phase handling.

## Connections

All five use the Python standard library only in the shown imports. `omp-plugin/scripts/planning_stats.py` reads `.planning/ROADMAP.md`, `STATE.md`, `REQUIREMENTS.md`, phase directories, and file modification times. `omp-plugin/scripts/plugin_schema_check.py` reads `plugin.json`/`marketplace.json` and schemas from `plugins/schemas`. `omp-plugin/scripts/poteto_explain.py` loads `runner.py` and optionally `lifecycle_next.py` beside itself. `omp-plugin/scripts/poteto_flow.py` imports `fsio` and lazily loads `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, substrate modules, `issue_sync.py`, and `pr_merge.py`; it reads `.planning/ROADMAP.md` and writes under `.gsd/_flow` and `.gsd/_graph` through those modules.

## Review notes

Check regex and filename changes in `omp-plugin/scripts/planning_stats.py` against phase, checklist, and `PLAN`/`SUMMARY` pairing. Check schema-keyword additions in `omp-plugin/scripts/plugin_schema_check.py` against `_ref_target`, `_validate_object`, and deduplication. Check tier ordering, normalisation, and record-writing changes in `omp-plugin/scripts/policy_gate.py`. Check dry-run calls, sibling loading, and exit-code precedence in `omp-plugin/scripts/poteto_explain.py`. Check status derivation from the phase graph, digest comparison, lock use, and step ordering in `omp-plugin/scripts/poteto_flow.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/policy_gate.py`
- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
