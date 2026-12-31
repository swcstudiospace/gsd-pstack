<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/21)","sourcesHash":"409b3b5fbfa89c8b20a299383cb40f50a2a07846d81106ca63c25ed2406ea73e","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/policy_gate.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (12/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts are standalone Python CLI tools that inspect planning trees, imported plans, plugin manifests, and policy orders, emitting deterministic JSON.

## Interface

- `omp-plugin/scripts/plan_import_check.py`: CLI `--plan`, `--root`, `--self-test`; exports `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, `check_plan`, `main`. Its `_self_test` invokes it via `subprocess`.
- `omp-plugin/scripts/planning_health.py`: CLI positional/`--root`/`--repo`/`--planning`, `--write-consolidation-map`, `--self-test`; exports `parse_roadmap_phases`, `parse_state_refs`, `check_planning_dir`, `check_repo`, `build_consolidation_map`, `write_consolidation_map`, `main`.
- `omp-plugin/scripts/planning_stats.py`: CLI `--root`, `--commits-file`, `--self-test`; exports `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, `parse_commits`, `compute_stats`, `main`.
- `omp-plugin/scripts/plugin_schema_check.py`: CLI `paths`, `--root`, `--plugin-schema`, `--marketplace-schema`, `--self-test`; exports `validate`, `discover`, `infer_kind`, `check_manifests`, `load_schemas`, `expand_paths`, `main`.
- `omp-plugin/scripts/policy_gate.py`: CLI `evaluate --order [--policy] [--refusals-dir]`, `--self-test`; exports `PolicyError`, `validate_policy`, `load_policy`, `tier_for`, `evaluate`, `refuse`, `record_allow`, `main`.
- `omp-plugin/scripts/poteto_explain.py`: CLI `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, `PROMPT...`; exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, `explain`, `main`. At import it loads sibling `runner` via `_load_sibling`.

## Contracts

- All use exit `0` for clean/allowed, `1` for findings/conflicts/refusal, `2` for usage or malformed input, except `omp-plugin/scripts/poteto_explain.py` which also uses `3` for degraded lifecycle and `omp-plugin/scripts/policy_gate.py` which names these `EXIT_OK/EXIT_REFUSED/EXIT_USAGE`. Outputs shown in code are sorted JSON: plan conflicts by `(id, plan_ref, decision_ref, detail)`, health issues by `(code, path, detail)`, stats findings by `(code, path, detail)`, schema results by display path.
- `omp-plugin/scripts/plan_import_check.py` upper-cases ids, compares text after removing the id, backticks, `*`, case, whitespace runs, and leading/trailing punctuation in `_STRIP_CHARS`; first decision source wins in `load_decisions`; a conflicting id is removed from `accepted` in `check_plan`. Markdown JSON detection is by `.json` suffix or first non-space `{`/`[`.
- `omp-plugin/scripts/planning_health.py` uses the closed `CODES` tuple; skips roadmap/phase-dir cross-checks when roadmap is unparseable or phases unreadable; resolves STATE references through `planning / remainder` then `Path.resolve()` and checks `relative_to(containment_resolved)`; a missing, malformed, or dangling consolidation map returns no suppressions in `_consolidated_phase_numbers`.
- `omp-plugin/scripts/planning_stats.py` counts distinct roadmap phase numbers, checked checklist phases, PLAN files via stem tokens, SUMMARY partners via replacing `PLAN` in the stem, and requirement checkboxes; missing REQUIREMENTS yields `(0, 0)`, missing ROADMAP/STATE produce findings. `parse_commits` rejects shapes other than a list, a mapping with `commits` list, or a mapping with integer `commits` count.
- `omp-plugin/scripts/plugin_schema_check.py` `validate` implements only `$ref` to `#/$defs/`, `const`, `oneOf`, `type`, `minLength`, `pattern`, `uniqueItems`, `items`, `required`, `properties`, `additionalProperties`, `minProperties`; unknown `type` values return true in `_is_type`, non-`#/$defs/` refs are unresolvable. `check_manifests` de-duplicates by resolved path when the file exists, otherwise by string, and counts an entry valid only when `validate` returns no errors.
- `omp-plugin/scripts/policy_gate.py` `validate_policy` requires exactly `low/medium/high` tiers, strictly increasing `max_score` ending at `1.0`, non-decreasing approvals and caps, and non-relaxing `dry_run_first`. `evaluate` rejects unknown order fields, non-list `flags`/`approvals`, blank approver identities, non-`True` dry-run attestation, and missing/non-finite/over-cap `forecast_cost`; distinct approvers are counted after `strip().casefold()`. `_write_record` opens the records directory component-by-component with `O_NOFOLLOW` and creates the leaf with `O_EXCL|O_NOFOLLOW`; in `main`, an allow whose `record_allow` raises `OSError`/`PolicyError` returns exit `2`.
- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode = True`, always sets `would_write: []`, calls `runner.dispatch(..., dry_run=True)`, validates `--tool` against `NAME_RE` and registry membership, `--phase` against `PHASE_RE`, and rejects NUL, empty, or over-4000-character prompts.

## Connections

All shown scripts import only the standard library plus, for `omp-plugin/scripts/poteto_explain.py`, sibling modules loaded from `SCRIPT_DIR`: `runner` (providing `tool_registry` and `suite_route`) and optionally `lifecycle_next`. They read `.planning/ROADMAP.md`, `STATE.md`, `CONTEXT.md`, `REQUIREMENTS.md`, and `phases/` trees; `omp-plugin/scripts/plugin_schema_check.py` reads schemas found by `find_schema_dir` under `plugins/schemas`; `omp-plugin/scripts/policy_gate.py` reads order/policy JSON and writes decision records under the refusals directory; `omp-plugin/scripts/planning_health.py` writes only via `write_consolidation_map` to `run-ledger/consolidation-map.json`.

## Review notes

Check regex or tokenisation changes against synthesised `D-<​n>` ids, angle-bracket and `:<​line>`/`#anchor` STATE refs, doubled slashes, bare `.planning`, and placeholder tokens containing `*` or `<​`. Check any path change against the containment-root selection in `_repo_target`, `_resolve_target`, and `check_planning_dir`, and against broken-symlink reporting paths. Check schema-validator changes for the unsupported-keyword fall-through in `validate`/`_is_type`. Check policy changes for tier monotonicity, bool-as-int exclusions in `_finite_float` and tier validation, and the anchored-fd record write. Check `poteto_explain` changes for any path where `dry_run=True`, `would_write: []`, or the tool/phase allowlists are bypassed.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/policy_gate.py`
- `omp-plugin/scripts/poteto_explain.py`
