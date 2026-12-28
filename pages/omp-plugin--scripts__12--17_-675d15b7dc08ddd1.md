<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/17)","sourcesHash":"44456ac9c797d316f98e227b4abf972bfe453f3a72d65c76002f278ab57f5943","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (12/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This group of scripts edits `ROADMAP.md` phases and queries, reaps, records, and resumes Core tool runs stored under `.gsd/`.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: CLI `list|add|insert|remove|rename` plus `--self-test`; exports `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, and `main`. `list` prints the model as JSON; mutations print a unified diff by default.
- `omp-plugin/scripts/run_graph.py`: `build_graph(repo)`, `query_run(repo, run_id)`, and CLI `query <​run_id>|build`; emits nodes, edges, `phase_path`, and `verdict_provenance`.
- `omp-plugin/scripts/run_reaper.py`: `scan(repo, ttl, now)`, `reap(repo, registry, ttl, now, dry_run)`, `exercise(repo, registry)`, `DEFAULT_TTL_SECONDS`, and CLI `scan|reap|exercise`.
- `omp-plugin/scripts/run_record.py`: `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, exceptions `RunRecordError`/`DuplicateRunError`/`IllegalTransitionError`, and CLI `create|show|list|resumable|scan`.
- `omp-plugin/scripts/run_resume.py`: `checkpoints_for(repo, run_id)`, `plan(repo, run_id, steps)`, `exercise(repo, registry)`, `FIXTURE_STEPS`, and CLI `plan|checkpoint|exercise`.

## Contracts

- In `omp-plugin/scripts/roadmap_crud.py`, phase names must be non-blank and contain no character in `_LINE_BOUNDARY_CHARS`; violations raise `_InvalidPhaseName` and exit 2. Any mutation first refuses, exit 2 via `_UnmodelledProgressRefused`, when a case/space-tolerant raw Progress scan lists a phase with no `### Phase N:` heading. `remove_phase`/`rename_phase` raise `RoadmapError` when `phase_artifact_dir` finds a matching directory containing a file whose uppercased name contains `PLAN` or `SUMMARY`. `insert_phase` rejects numbers outside `1..max+1`; unknown phases/milestones raise `RoadmapError` and exit 1. Writes require `--write`; `--write` with `--dry-run` is a parser error. On write, planned directory renames execute before the roadmap write; target/temp collisions raise `_DirRenameRefused` exit 2, and a failed roadmap write triggers `_rollback_phase_dir_renames`.
- In `omp-plugin/scripts/run_graph.py`, records missing `run_id`/`status` or failing `_validate_record` are collected in `skipped` and excluded. Artefact evidence is only `exists` when the resolved path is inside the resolved repo and is a file; its `digest` is SHA-256, otherwise `None`.
- In `omp-plugin/scripts/run_reaper.py`, only non-terminal records with parseable shape/timestamp and `age > ttl` are `orphan`, where age uses the newer of last transition and bus heartbeat. `reap` re-classifies immediately before calling `runner.transition(..., "failed", expect_transitions=seen)` and records mismatches or gate/runner errors in `skipped`.
- In `omp-plugin/scripts/run_record.py`, `create_run` requires `run_id`, `tool`, and `selection`, writes state `planned` via staged `fsio.atomic_write` plus `os.link`, and maps `FileExistsError` to `DuplicateRunError`. `LEGAL_EDGES` allows only `planned->running` and `running->done|failed`. `transition(..., "done")` requires `entry` and a passing lazily loaded `verdict_gate.assert_completable`; a missing gate file raises `RunRecordError`. `_validate_record` strips `_`-prefixed keys, requires `autonomous` selections to have a rationale, and validates `run_id` against `_RUN_ID_RE`.
- In `omp-plugin/scripts/run_resume.py`, a step is checkpointed only if a `run.checkpoint` event with that `step` exists; `resume_from` is the first supplied step not in that set, and `ready_for_verifying` requires status `running` with no missing step.

## Connections

`omp-plugin/scripts/roadmap_crud.py` uses only the standard library and the filesystem paths `.planning/ROADMAP.md` and `.planning/phases/`. `omp-plugin/scripts/run_graph.py` imports sibling `runner` and `lifecycle_fsm`. `omp-plugin/scripts/run_reaper.py` imports `lifecycle_events`, `runner`, and `tool_registry`. `omp-plugin/scripts/run_record.py` imports `fsio` and loads sibling `verdict_gate.py` by path at `done` time. `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`, calling `runner.resume`, `runner.dispatch`, `runner.find_run`, and `lifecycle_events.record_checkpoint`/`drive_transition`/`events_for`.

## Review notes

- Check renumbering changes in `insert_phase`/`remove_phase` against both Progress entries and `plan_phase_dir_renames`, including slug-drift matching in `_rename_source_dir` and temp-name collision checks via `phase_dir_temp_name`.
- Check exit-code mapping in each `main`: `roadmap_crud.py` distinguishes 1 for `RoadmapError`/missing roadmap from 2 for invalid names, D-GUARD, and directory refusals; `run_record.py` maps `RunRecordError` to 1 and no command to 2.
- Check `parse_roadmap`/`render_roadmap` round-trip preservation of prelude, milestone headers, intro text, blank lines, and `trailing_newline`.
- Check that changes to record shapes update `_validate_record` in both `run_graph.py` and `run_record.py`, which validate different fields for different stores.
- Check timestamp parsing in `run_reaper.py`: `_parse_stamp` accepts only `%Y-%m-%dT%H:%M:%SZ`, and unparseable last-transition stamps classify the file `unrecognised`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
