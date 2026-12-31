<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/21)","sourcesHash":"7e1306c474e01e53d5cd3f7d496af724ecab03f5d2debaac0480289688d8b0ff","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_cards.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh"]} -->
# omp-plugin/scripts (8/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory provides standalone deterministic reporting, handoff, inventory, and human-in-the-loop queue tools, plus an installer for the `gsd-poteto` skill.

## Interface

- `omp-plugin/scripts/graphify_lite.py` exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; `main` dispatches `build`, `query`/`status`, `diff`, and `--self-test`. Its self-test invokes the CLI through `subprocess`.
- `omp-plugin/scripts/handoff_packet.py` exports `extract_sections` and `build_packet`; `main` accepts a positional root, `--root`/`--repo`, `--phase`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py` exports `inventory` and `build_diff`; `main` accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py` exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, and `resume`; `main` dispatches `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, and `state`.
- `omp-plugin/scripts/hitl_cards.py` exports `CardError`, `raise_card`, `answer_card`, and `verify_cards`; `main` dispatches `raise`, `answer`, and `verify`, passing `--source` explicitly to `answer_card`.
- `omp-plugin/scripts/install.sh` has no exported functions; executing it links its sibling skill directory into `${HOME}/.agents/skills/gsd-poteto`.

## Contracts

- `graphify_lite.py`: files and outputs are sorted, duplicate edges collapse, duplicate module ids keep the first sorted file, and unparseable files still contribute a node but no edges. External imports become `external: true` nodes with `path: null`; an external target colliding with an internal id emits no edge. `build_graph` raises `NotADirectoryError` for a non-directory root; CLI failures print JSON to stderr and return 2, while `diff` returns 1 for differing graphs and 0 for identical graphs.
- `handoff_packet.py`: `build_packet` returns `(packet, incomplete)`. Sections are classified by case-insensitive heading substrings, table and heading lines are skipped, bullet/number markers and checkboxes are stripped, list items are de-duplicated preserving order, and `goal` is the first non-empty goal section joined with spaces. Missing required sections and structural read failures are appended to `blockers`; `main` returns 1 when incomplete and 2 for a missing root or non-positive `--phase`.
- `harness_drift.py`: `inventory` includes only `SKILL.md` files under `skills/` and regular files under `agents/`, normalised to `skills/...` or `agents/...`. `build_diff` reports sorted `only_in_source`, `only_in_mirror`, and `changed` entries with both SHA-256 digests; `main` returns 0 after printing the diff.
- `hitl_queue.py`: validation enforces scope/statement/context/option-key shapes and requires `recommended` to be an option key. `enqueue` de-duplicates by `question_key`; `enqueue_batch` validates all questions before appending any. Answering accepts only `human` or `substrate-precedent`, repeats of the same option are idempotent, and a different option is a finding. Malformed queue lines raise `HitlError`; `main` returns 2 for usage errors, 1 for findings/conflicts, and 3 from `resume` while pending questions remain open.
- `hitl_cards.py`: `raise_card` validates and checks the run record before enqueueing, treats changed `blocking`/`context`/`recommended` under the same key as `CardError`, and re-enqueues a record card missing from the queue. `answer_card` checks run ownership and existing decisions before calling the queue, and adopts an already-queued answer instead of answering again. `verify_cards` returns findings for mismatches in either direction. `main` returns 0, 1, or 2 and converts other exceptions to a JSON refusal with exit 1.
- `install.sh`: it exits 1 if the destination exists and is not a symlink, otherwise replaces the link with `ln -sfn`. Submodule and dependency failures print warnings and execution continues.

## Connections

- `graphify_lite.py`, `handoff_packet.py`, and `harness_drift.py` use only Python standard-library imports shown in the sources.
- `hitl_cards.py` dynamically loads sibling `hitl_queue` and `run_record` modules from its own directory and calls their queue and run-record functions.
- `hitl_queue.py` inserts its directory into `sys.path`, imports `fsio` for locking and atomic JSON writes, dynamically loads sibling `phase_graph` for JSONL read/append, and optionally imports `substrate_precedent` when available.
- `install.sh` depends on Bash, `git` when submodule metadata is present, and `python3`/pip when `requirements.txt` exists; it may create `${REPO_ROOT}/.venv` for an externally managed system Python.

## Review notes

- Check sorting, de-duplication, and first-wins behaviour when changing graph, packet, or drift output, since callers compare JSON text and exit codes.
- Check collision and relative-import cases in `graphify_lite.py`, especially beyond-top-level imports and submodule-versus-attribute resolution.
- Check heading classification order and blocker ordering in `handoff_packet.py`; later headings can change which section receives items.
- Check the lock/append ordering and crash-window paths in `hitl_queue.py` and `hitl_cards.py`, including deduped re-raises, queued-but-unsaved answers, and orphan queue questions.
- Check that `hitl_cards.py` still validates ownership before any queue mutation and that refused answers leave queue state unchanged.
- Check `install.sh` against an existing non-link destination, a fresh clone without submodules initialised, and an externally managed Python without pip.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_cards.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
