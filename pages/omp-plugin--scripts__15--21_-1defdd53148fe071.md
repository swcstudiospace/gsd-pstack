<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/21)","sourcesHash":"23e55f88afd12015df7272d63c761b362d63a7b5bd512e7713a3d605a9148acc","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/record_signing.py","omp-plugin/scripts/review_gate.py","omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_memory.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py"]} -->
# omp-plugin/scripts (15/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides offline CLI tools for signing, reviewing, editing, scheduling, querying, remembering, observing, and reaping Core runs. 

## Interface

- `omp-plugin/scripts/record_signing.py` exports `sign_record`, `verify_record`, `role_view`, `views_disjoint`, `canonical`, `load_key`, `signature_for`, `sig_path`, `SigningError`, `ROLE_VIEWS`; CLI `sign|verify|view` and `--self-test`, exits 0/1/2.
- `omp-plugin/scripts/review_gate.py` exports `classify_items`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `redact`, `has_secret`, `fetch_live`, `fetch_pr_files`, `run`; CLI `--body [--summary] [--checks-json] [--required] [--live-pr --repo]`, exits 0 for score 5, 1 below, 2 usage, 3 degraded live leg.
- `omp-plugin/scripts/roadmap_crud.py` exports `parse_roadmap`, `render_roadmap`, `to_model`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `slugify`, `Phase`, `Milestone`, `RoadmapDocument`, `RoadmapError`; CLI `list|add|insert|remove|rename`, dry-run unless `--write`.
- `omp-plugin/scripts/run_dag.py` exports `load_deps`, `declare`, `check`, `DagError`; CLI `declare|check` over `run-deps.json`, check exits 0 only when `ready`.
- `omp-plugin/scripts/run_graph.py` exports `build_graph` and `query_run`; CLI `query RUN_ID|build` returning nodes, edges, `phase_path`, and `verdict_provenance`.
- `omp-plugin/scripts/run_memory.py` exports `outcome_entry`, `record_outcome`, `backfill`, `recall`, `uplift_packet`, `compare_uplift`, `MemoryError`; CLI `record|backfill|recall|uplift|compare`.
- `omp-plugin/scripts/run_observability.py` exports `health`, `costs`, `query`; CLI `health|costs|query` with filter arguments.
- `omp-plugin/scripts/run_reaper.py` exports `scan`, `reap`, `exercise`; CLI `scan|reap [--dry-run]|exercise`.

## Contracts

- `record_signing.py`: `sig_path` accepts only `^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$` without `..`; `load_key` requires a key from `CORE_SIGNING_KEY` or `--key-file` of at least 16 bytes. `verify_record` returns `verified: False` with a reason for missing, malformed, unreadable, or mismatched sidecar/record instead of raising; digests/signatures are compared as bytes via `hmac.compare_digest`. Sidecar read/write uses parent dir-fds with `O_NOFOLLOW`; `ROLE_VIEWS` fields are disjoint beyond `run_id`.
- `review_gate.py`: score is `floor(5*checked/10)`, capped at 4 unless all ten `ITEM_IDS` are checked and supplied check evidence is all `success` on one valid head SHA; empty/missing required checks, mixed SHAs, or non-`success` states are not green. Inputs over 2,000,000 bytes, non-file inputs, and malformed checks JSON raise `UsageError`.
- `roadmap_crud.py`: phase names must be non-blank and contain no `str.splitlines()` boundary character. `remove_phase`/`rename_phase` raise `RoadmapError` when the phase directory contains PLAN/SUMMARY files. Progress entries listing phases without headings are refused before sync; renumber plans refuse existing targets, duplicate targets, or missing directories for completed phases, and execution renames via temporary names with rollback.
- `run_dag.py`: `declare` replaces one run's list, sorted and deduplicated under a file lock, and raises `DagError` for self-dependency or any cycle. `check` returns `ready` only when every prerequisite state is `done`, `blocked-failed` for `failed` or unknown states, `waiting` otherwise including `missing`, and `unknown-run` when neither record nor declaration exists.
- `run_graph.py` and `run_observability.py`: unreadable or malformed records go to `skipped` and do not block other records. Artefact evidence is digested only when the resolved path is inside the repo and is a file. In `health`, terminal runs stay `terminal`; non-terminal runs with no activity or a future stamp read `stalled`; `costs` sets `reconciled` only when attributed totals equal a fresh raw recount.
- `run_memory.py`: only `done`/`failed` runs are recorded; `recall` requires a positive integer limit. A duplicate already-acked entry returns without pushing again; acking is monotone, so an accepted entry behind earlier pending entries or a failed `backfill` entry is not acked past them unless `skip_failed` is set. `uplift_packet` hashes brief plus recalled outcomes, excluding the recall mode label.
- `run_reaper.py`: only records classified `orphan` are passed to `runner.transition(..., "failed", expect_transitions=seen)` after reclassification immediately before reaping; `live`, `terminal`, and `unrecognised` entries are reported without that call.

## Connections

- `record_signing.py` loads sibling `run_record.py` by file location via `importlib.util`; `run_dag.py` imports `fsio` and `run_record`; `run_graph.py` imports `runner` and `lifecycle_fsm`; `run_observability.py` and `run_reaper.py` import `runner` and `lifecycle_events`, with the reaper also importing `tool_registry`.
- `review_gate.py` imports `core_contract` for scrubbing/secret patterns, shells to `gh` only for `--live-pr`, and lazily loads `substrate_diff_risk` and `substrate_verdicts` siblings, degrading to the unrouted result on load/advice failure.
- `run_memory.py` imports `memory_fabric`, `run_record`, and `substrate_client`, using scope `core-run-memory` and tool name from `RUN_MEMORY_TOOL` defaulting to `memory_publish`.
- `roadmap_crud.py` uses only stdlib modules shown and operates on `.planning/ROADMAP.md` and `.planning/phases/` by default.

## Review notes

- Check any change to canonicalisation, domain prefix `record:`, key handling, role field lists, or anchored-fd path handling in `record_signing.py`.
- Check score caps, SHA aggregation, required-check filtering, secret-pattern additions, and `gh` output validation in `review_gate.py`.
- Check renumbering order, Progress sync, directory-name matching, temp-name collisions, and rollback passes in `roadmap_crud.py`.
- Check cycle detection under the lock, unknown-state handling, and monotone ack/cursor logic in `run_dag.py` and `run_memory.py`.
- Check record-shape validation, repo-containment for artefacts, timestamp sorting, future-stamp handling, and pre-reap reclassification in `run_graph.py`, `run_observability.py`, and `run_reaper.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/record_signing.py`
- `omp-plugin/scripts/review_gate.py`
- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_memory.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
