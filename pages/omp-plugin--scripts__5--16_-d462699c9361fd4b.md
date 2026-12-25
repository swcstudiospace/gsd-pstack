<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/16)","sourcesHash":"01575579a775ac39888071dfd450941017746ae4c71f20ebe5833958e8d1feed","sourceSha":"92806f558d39ce1bfca16fa7dcd14b4a9e3a063b","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (5/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This collection of standalone scripts under `omp-plugin/scripts` builds planning, import-graph, handoff, drift, human-in-the-loop, and merge-gate artefacts as deterministic JSON or filesystem links.

Interface
- `omp-plugin/scripts/graphify_lite.py`: CLI `build`, `query` (alias `status`), `diff`, and `--self-test` via `main()`; library entry points `build_graph()`, `load_graph()`, `query_graph()`, `diff_graphs()`, and `module_id_for()`.
- `omp-plugin/scripts/handoff_packet.py`: CLI positional root, `--root`/`--repo`, `--phase`, `--json`, `--dry-run`, and `--self-test`; library entry points `build_packet()` and `extract_sections()`.
- `omp-plugin/scripts/harness_drift.py`: CLI `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`; library entry points `inventory()` and `build_diff()`.
- `omp-plugin/scripts/hitl_queue.py`: CLI `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test`; library entry points `enqueue()`, `enqueue_batch()`, `answer_question()`, `list_questions()`, `pause()`, `resume()`, `queue_state()`, `load_records()`, `validate_question()`, and `question_key()`.
- `omp-plugin/scripts/integration_gate.py`: CLI `project`, `hitl-validate`, `merge-gate`, and `--self-test`; library entry points include `project()`/`project_planning()`, `plan_entity()`/`plan_sync_entity()`, `upsert_payload()`, `run_sync_attempts()`, `detect_drift()`, `mint_hitl_record()`, `validate_hitl_record()`, `validate_hitl_answer()`/`validate_answer()`, and `evaluate_merge_gate()`/`merge_gate()`.
- `omp-plugin/scripts/install.sh`: Bash installer with no subcommands; it links the `gsd-poteto` skill and optionally installs Python dependencies.
- Within the shown code, callers are each file's `main()` dispatch and its `_self_test()` fixtures, which also invoke the CLI through `subprocess`.

Contracts
- `omp-plugin/scripts/graphify_lite.py` emits one module node per discovered `.py` file, sorted nodes and edges, de-duplicated `imports` edges, and external nodes with `path: null` and `external: true`; files that fail to parse contribute a node and no edges, and an external target colliding with an internal module id produces no edge. `diff` exits 0 for identical node/edge sets and 1 for differences; CLI errors print a JSON object to stderr and exit 2.
- `omp-plugin/scripts/handoff_packet.py` copies extracted lines after stripping bullet, checkbox, and surrounding whitespace markers, de-duplicates list sections preserving order, uses the first non-empty goal, and orders `blockers` as extracted blockers, structural blockers, then `missing section: <​name>` entries. It exits 0 when complete, 1 when a packet is emitted with blockers, and 2 for a missing/non-directory root or invalid `--phase`.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` files under `skills/` and regular files under `agents/`, normalises keys to `skills/...` or `agents/...`, compares SHA-256 digests, and returns sorted `only_in_source`, `only_in_mirror`, and `changed` lists; its CLI exits 0 after printing a diff.
- `omp-plugin/scripts/hitl_queue.py` derives question keys from a truncated SHA-256 of scope, whitespace-normalised statement, and sorted option keys; `enqueue` de-duplicates by key, `enqueue_batch` validates the whole batch before appending, and answers accept only sources `human` or `substrate-precedent`, treat a repeated same-option answer as idempotent, and reject a different option. Malformed queue lines raise `HitlError`, mapped by the CLI to exit 2; `resume` exits 3 while any pause-pending key remains unanswered.
- `omp-plugin/scripts/integration_gate.py` canonicalises JSON with sorted keys for digests, refuses secret-scanned payloads by emitting no payload for that entity, recomputes HITL evidence digests and record ids during validation, rejects stale or out-of-root evidence paths, and treats an answered HITL record's different option as `already_answered_conflict`. `evaluate_merge_gate()` requires the exact head SHA on required checks and the Muse record, score 5 of 5 with `armed` true, `intent: "land"`, rubric constraints including only P4 allowed as `pending_post_merge`, and per-context reruns at most 2; CLI exits are 0, 1, or 2 by subcommand outcome.
- `omp-plugin/scripts/install.sh` runs under `set -euo pipefail`, exits 1 when the destination exists and is not a symlink, otherwise replaces the destination with `ln -sfn`; submodule and dependency-install failures print warnings and execution continues.

Connections
- Python files use the standard library; `omp-plugin/scripts/hitl_queue.py` inserts its own directory into `sys.path`, imports sibling `fsio`, dynamically loads sibling `phase_graph.py`, and optionally imports sibling `substrate_precedent`.
- `omp-plugin/scripts/integration_gate.py` dynamically loads sibling `quality_gate.py` for `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder`, and reads `.planning/ROADMAP.md`, optional `.planning/STATE.md`, sync-map JSON, and evidence files.
- `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` and numbered directories under `.planning/phases/`; `omp-plugin/scripts/graphify_lite.py` walks a Python tree and by default writes `<​root>/.planning/graphs/graph.json`; `omp-plugin/scripts/hitl_queue.py` persists under `<​root>/.gsd/_hitl/queue.jsonl` with a sibling lock file.
- `omp-plugin/scripts/install.sh` depends on Bash, `git`, `python3`, and `pip`, using `${HOME}/.agents/skills/gsd-poteto` as the link destination and the repository `requirements.txt` when present.

Review notes
- Check any change to sorting, de-duplication, key derivation, or canonical JSON in `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, `omp-plugin/scripts/harness_drift.py`, and `omp-plugin/scripts/integration_gate.py`, because outputs and digests are compared byte- or set-wise in the shown self-tests.
- Check exit-code changes separately from payload changes: several tools encode findings in JSON while still exiting 0, 1, 2, or 3 depending on the file and subcommand.
- In `omp-plugin/scripts/hitl_queue.py`, review lock scope, append atomicity in `_append_questions()`, `answer_question()`, and `pause()`, plus the precedent and mirror paths, which catch exceptions and return without changing the queue operation's result.
- In `omp-plugin/scripts/integration_gate.py`, review evidence-path containment, secret-pattern loading, digest recomputation, and every merge-gate blocker branch; in `omp-plugin/scripts/install.sh`, review symlink replacement, the externally-managed Python check, and reuse of an existing `.venv`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
