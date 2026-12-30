<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/19)","sourcesHash":"141986cfa4eb61923c17134b76a23f62459f271d03669d66fdf6ba24a607db30","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh"]} -->
# omp-plugin/scripts (7/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone command-line tools for fan-out dispatch, filesystem state handling, import-graph generation, handoff extraction, harness-drift reporting, and a persisted human-in-the-loop queue.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/fanout_dispatch.py`: `plan`, `dispatch`, `join`, `validate_assignment`, `resolve_binding`, `unit_workbooks`, and `load_registry` are invoked by its `main` CLI subcommands `plan`, `dispatch`, `join`, and `--self-test`. It produces manifests, assignment briefs, and kickoffs under `.gsd/fanout-dispatch/` but does not spawn workers.
- `omp-plugin/scripts/fsio.py`: exports `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy`; imported by `omp-plugin/scripts/fanout_dispatch.py` and `omp-plugin/scripts/hitl_queue.py`.
- `omp-plugin/scripts/graphify_lite.py`: exports `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; its CLI provides `build`, `query`/`status`, `diff`, and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py`: exports `extract_sections` and `build_packet`; its CLI accepts a positional root, `--root`, or `--repo`, plus `--phase`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py`: exports `inventory` and `build_diff`; its CLI accepts `--repo`, `--source-root`, `--mirror-root`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py`: exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `list_questions`, `pause`, and `resume`; its CLI provides `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test`.
- `omp-plugin/scripts/install.sh`: links `omp-plugin/skills/gsd-poteto` to `$HOME/.agents/skills/gsd-poteto`, optionally initialises submodules, and optionally installs `requirements.txt`.

## Contracts (invariants and failure behaviour the code enforces)

- `omp-plugin/scripts/fanout_dispatch.py` validates assignment shape, unit-id format and uniqueness, and explicit tool names before side effects. Parked units cover ambiguity, fallback selection, missing or non-`playbooks/` workbook legs, unresolved workbook files, multi-workbook `verify` count mismatch, and same-tool collisions. Real dispatch creates the fan-out directory with exclusive creation, rewrites the manifest after each recorded unit, and marks the manifest `aborted` while moving recorded runs to `failed` if dispatch raises. Join validates the verdict before transitions, re-executes only manifest `verify` predicates after digest and fan-out/unit binding checks, runs every predicate in workbook order, and refuses units with missing, mismatching, or non-zero predicates. `--accept-unverified` only applies when both binding fields are absent. `plan` and `dispatch --dry-run` perform no writes. Exit codes distinguish bound/done success, parked/refused/no-result, usage errors, and an existing fan-out directory.
- `omp-plugin/scripts/fsio.py` writes through an unpredictable exclusive temporary file, applies the requested mode, fsyncs the file, then replaces the target; JSON writes also fsync the parent directory. `locked` uses exclusive `flock` on a sidecar and refuses symlinked lock paths via `O_NOFOLLOW`.
- `omp-plugin/scripts/graphify_lite.py` emits one module node per discovered `.py` file, sorted nodes and edges, and only `imports` edges. Unresolvable imports become external nodes; external resolutions colliding with internal module ids emit no edge. Files that fail to parse contribute a node but no edges.
- `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` then phase markdown files, copies extracted lines without synthesising list content, de-duplicates list sections preserving order, and reports unreadable sources, missing phase directories, and missing required sections as blockers. It exits 0 for a complete packet, 1 when blockers remain, and 2 for a missing root or invalid phase.
- `omp-plugin/scripts/harness_drift.py` inventories only `skills/**/SKILL.md` and regular files under `agents/`, compares SHA-256 digests, and always exits 0 for a diff run.
- `omp-plugin/scripts/hitl_queue.py` stores append-only JSON lines under `.gsd/_hitl/queue.jsonl`. Question keys derive from scope, normalised statement, and sorted option keys. Enqueue de-duplicates by key; batch validation appends nothing on any finding. Answers accept only `human` or `substrate-precedent` sources, repeat answers with the same option are idempotent, and a different option returns a conflict. `pause` records sorted open keys; `resume` exits 3 while any remain open. Malformed queue lines raise `HitlError`.

## Connections (what it depends on)

- `omp-plugin/scripts/fanout_dispatch.py` loads sibling modules `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains` at import time, lazily loads `dispatch_events` for event emission, and uses `fsio` plus the standard library.
- `omp-plugin/scripts/hitl_queue.py` loads sibling `phase_graph` for JSON-lines access, uses `fsio.locked`, and optionally imports `substrate_precedent`; precedent and mirror operations return or continue without that module.
- `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, and `omp-plugin/scripts/harness_drift.py` use only the standard library and filesystem inputs; their self-tests invoke their own scripts via `subprocess`.
- `omp-plugin/scripts/install.sh` depends on Bash, `git`, `python3`, `pip`, `$HOME`, the repository layout, and optionally `.gitmodules` and `requirements.txt`.

## Review notes (what to check when it changes)

- Check changes to `omp-plugin/scripts/fanout_dispatch.py` for pre-validation before writes, manifest ordering, digest and binding checks, terminal-run handling, process-group timeout handling, and whether parked paths create no run record.
- Check `omp-plugin/scripts/fsio.py` changes for temporary-file exclusivity, mode preservation, symlink handling, and directory-fsync error handling.
- Check `omp-plugin/scripts/graphify_lite.py` changes for relative-import anchoring, longest-prefix resolution, external-node collision handling, and deterministic ordering.
- Check `omp-plugin/scripts/handoff_packet.py` heading classification against overlapping terms, since classification order determines section assignment.
- Check `omp-plugin/scripts/harness_drift.py` root normalisation for bare `skills` or `agents` directories.
- Check `omp-plugin/scripts/hitl_queue.py` lock coverage around every check-then-append sequence, batch atomicity, and precedent-application ordering relative to answer recording.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
