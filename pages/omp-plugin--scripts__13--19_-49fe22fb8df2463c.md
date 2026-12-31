<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/19)","sourcesHash":"c345f2539fc10dc4df887a3207f9bf5fc1bbb603090205cefce8c4024b645c2f","sourceSha":"2fb679fe0e06159cc3368ac4b9b82495864fe652","sources":["omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (13/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides provenance and health queries, documentation and repository quality checks, schema migration, review-evidence scoring, and bounded milestone-loop state handling under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/provenance_graph.py` exports `chain`, `chain_for_ref`, `loop_health`, and `DEFAULT_STALL_SECONDS`; its CLI provides `chain`, `chain-for-ref`, and `loop-health` subcommands plus `--self-test`.
- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs`; its CLI requires `--root` unless `--self-test` is given and prints the findings payload as JSON.
- `omp-plugin/scripts/quality_gate.py` exports `tracked_files`, `check_yaml`, `check_secrets`, `check_links`, and `self_test`; its CLI provides `yaml`, `secrets`, and `links` subcommands plus `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py` exports `StateError`, `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, and `self_test`; its CLI provides `init`, `step`, `complete`, and `status`.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main`; its CLI provides `run` plus `--self-test`.
- `omp-plugin/scripts/record_migrations.py` exports `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, and `migrate_store`; its CLI supports `--self-test`, `--version`, `--counts`, and `--migrate` with `--store`, `--to`, `--out`, and `--receipt`.
- `omp-plugin/scripts/review_gate.py` exports `ITEM_IDS`, `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, and `run`; its CLI requires `--body` unless `--self-test` is given and accepts `--summary`, `--checks-json`, repeated `--required`, `--live-pr`, and `--repo`.

## Contracts

- In `omp-plugin/scripts/provenance_graph.py`, `chain` sets `end_to_end` only when `problems` is empty; problems are added for a failed bus hash chain, missing selection mode, missing transitions, missing verdict provenance, and unresolved artefact evidence. `chain_for_ref` matches `ref` only as a whole token in `_ref_fields` output. `_score` computes rates from recorded counts, applies `100 * completion - 50 * failure - 25 * stall`, rounds to 3 decimals, and clamps to `[0, 100]`.
- In `omp-plugin/scripts/pstack_docs_check.py`, `check_docs` returns findings sorted by `(id, path, detail)` with per-id counts; the CLI returns 1 when findings exist, 0 when none exist, and 2 for a missing or non-directory root.
- In `omp-plugin/scripts/quality_gate.py`, `check_yaml` requires workflow files to carry `name`, `on`, and `jobs` in both PyYAML and minimal modes; `check_secrets` emits only `file:line` and pattern name; `check_links` rejects absolute links and links resolving outside the repository root.
- In `omp-plugin/scripts/ralph_milestone.py`, `load_state` raises `StateError` for missing, unreadable, non-dict, or incomplete state; `init_state` raises `StateError` for empty milestone or goal, empty units, or bounds below 1; exit codes are 0, 2, 3 for `BLOCKED`, and 4 for `COMPLETE`.
- In `omp-plugin/scripts/ralph_milestone_tool.py`, malformed bounds, statuses, workbook shapes, criteria, and hardeners raise `RalphMilestoneError`; `run_milestone_tool` creates and saves a `running` record before deriving criteria, returns `escalated_hitl` before looping when judgement criteria lack hardeners, and returns `rework_required` with `record_state` `failed` when verdict-gate exceptions occur after loop completion.
- In `omp-plugin/scripts/record_migrations.py`, `migrate_record` deep-copies its input and raises `ValueError` when no migration step exists toward the target; `migrate_store` raises `ValueError` when the destination exists, equals the source, or is inside the source, removes a partially created destination on exception, and sets `reconciled` only when record and transition counts are unchanged.
- In `omp-plugin/scripts/review_gate.py`, `compute_score` caps the score at 4 when not all items are checked or when supplied check evidence is not green; `evaluate_checks` requires all evaluated checks to be `success` on a single valid head SHA; `main` returns 2 on `UsageError`, 3 when `--live-pr` degrades, 0 only for score 5, and otherwise 1.

## Connections

- `omp-plugin/scripts/provenance_graph.py` inserts its own directory into `sys.path` and imports `lifecycle_events`, `run_graph`, and `runner`; its self-test also imports `lifecycle_fsm`.
- `omp-plugin/scripts/pstack_docs_check.py` uses only the standard library in the shown code and reads the pstack tree, guide documents, and `cursor-team-kit/skills` relative to the resolved plugins root.
- `omp-plugin/scripts/quality_gate.py` imports `core_contract`, shells out to `git` via `_git`, and imports `yaml` only when available.
- `omp-plugin/scripts/ralph_milestone.py` imports `fsio` for `atomic_write_json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` lazily loads sibling modules `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` from its own directory and reads the registry at `registry/tools.json` by default.
- `omp-plugin/scripts/record_migrations.py` uses only the standard library in the shown code.
- `omp-plugin/scripts/review_gate.py` imports `core_contract`, shells out to `gh` only through `_gh_json`, and lazily loads `substrate_diff_risk` and `substrate_verdicts` siblings.

## Review notes

- Check exit-code changes, JSON field names, and sorted or deterministic output in every `main` and `_payload`-style return.
- Check that `omp-plugin/scripts/provenance_graph.py` still verifies the bus chain before reporting `end_to_end`, and that stall detection still uses the latest transition or bus timestamp.
- Check that `omp-plugin/scripts/quality_gate.py` still names only `file:line` and pattern name for secrets, and that fence blanking still preserves line numbers for link reports.
- Check that `omp-plugin/scripts/ralph_milestone.py` still computes `plan_hash` from milestone and goal only at `init_state`, and that `pointer`, `iteration`, and `stall` advance only in `step_state` and `complete_state`.
- Check that `omp-plugin/scripts/ralph_milestone_tool.py` still persists the run record before any loop work and still routes non-`done` terminal paths through `_finish_failed`.
- Check that `omp-plugin/scripts/record_migrations.py` still round-trips the registered `(1, 2)` step and still refuses existing, identical, or nested destinations.
- Check that `omp-plugin/scripts/review_gate.py` still redacts output through `redact` and still requires a single head SHA for green check evidence.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/provenance_graph.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
