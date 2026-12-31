<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/21)","sourcesHash":"485d44e8aaabc6eede04ae5bce056b5b7b13d0ccb45062be9fb1f8fb2ee0b001","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/gate_strictness.py","omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_cards.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh"]} -->
# omp-plugin/scripts (8/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory contains standalone stdlib-only tools for gating, graph building, handoff extraction, drift reporting, and human-in-the-loop queues, plus a skill installer shell script.

## Interface

- `omp-plugin/scripts/gate_strictness.py`: exports `classify(path)`, `route(files)`, and `DEPTHS`; CLI is `route --input FILE` or `route --files a,b`, plus `--self-test`.
- `omp-plugin/scripts/graphify_lite.py`: exports `module_id_for(rel_posix)`, `build_graph(root)`, `load_graph(path)`, `query_graph(graph, node_id)`, and `diff_graphs(old, new)`; CLI subcommands are `build`, `query` (alias `status`), and `diff`.
- `omp-plugin/scripts/handoff_packet.py`: exports `extract_sections(text)` and `build_packet(root, phase)`; CLI takes a positional path or `--root`/`--repo`, optional `--phase N`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py`: exports `inventory(root)` and `build_diff(source_root, mirror_root)`; CLI takes `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, and `--self-test`.
- `omp-plugin/scripts/hitl_cards.py`: exports `CardError`, `raise_card(root, runs_dir, run_id, question)`, `answer_card(...)`, and `verify_cards(...)`; CLI subcommands are `raise`, `answer`, and `verify`.
- `omp-plugin/scripts/hitl_queue.py`: exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `list_questions`, `pause`, and `resume`; CLI mirrors those operations.
- `omp-plugin/scripts/install.sh`: links `skills/gsd-poteto` into `$HOME/.agents/skills/gsd-poteto` and optionally installs `requirements.txt`.

## Contracts

- In `omp-plugin/scripts/gate_strictness.py`, `route()` rejects non-list input, non-dict rows, non-string paths, negative counts, and non-`int` counts including `bool`, `float`, and numeric strings. Scoring adds 50 per `high` file, 5 per `normal`, 0 per `low`, plus `min(30, churn // 25)`, capped at 100; bands are `high` at ≥50, `medium` at ≥20, else `low`. Any `refuse` classification sets `refused: true` and `depth: null`. Returned `depth` is a `copy.deepcopy` of `DEPTHS[band]`.
- `classify()` normalizes case, backslashes, and leading `./`, then checks refusal patterns (`.env`/`.dotenv` prefixes, `.env` suffix, key/certificate suffixes, `id_rsa`/`id_ed25519`/`id_ecdsa`/`id_dsa` stems) before high/low rules. Credential words refuse only non-code, non-doc files; the same words in code suffixes return `high`. Low requires a doc suffix or a `test_*`/`*_test` stem inside a `tests`/`test`/`testing` directory.
- `omp-plugin/scripts/graphify_lite.py` emits one `module` node per discovered `.py` file, sorted by `id`, with edges deduplicated and sorted by `(from, to, kind)`. Hidden paths and `__pycache__` are skipped. Files that fail `ast.parse` keep their node but contribute no edges. External targets get `path: null` and `external: true`; an external target colliding with an internal module id emits no edge.
- `omp-plugin/scripts/handoff_packet.py` copies item text from source lines, strips bullet/number/checkbox markers, skips table rows and headings, de-duplicates list sections preserving order, and takes `goal` from the first non-empty goal section. Unreadable sources and missing phase directories become structural blockers; missing `goal`/`completed`/`remaining`/`decisions`/`artifacts` append `missing section: <​name>` blockers. Exit is 0 when complete, 1 when incomplete, 2 for a missing/non-directory root or `--phase <​ 1`.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` under `skills/` and regular files under `agents/`, keyed as `skills/...` or `agents/...`. `build_diff()` compares by relative path and SHA-256, returning sorted `only_in_source`, `only_in_mirror`, and `changed` lists plus `counts`; `main()` always returns 0 for a completed diff.
- `omp-plugin/scripts/hitl_queue.py` derives keys as the first 16 hex chars of SHA-256 over scope, whitespace-normalized statement, and sorted option keys. `validate_question()` enforces exact option keys, 2–8 options, length limits, scope/option-key regexes, and `recommended` membership. `enqueue_batch()` validates all questions before appending any. `answer_question()` accepts only sources `human` and `substrate-precedent`; the same option replays idempotently, a different option returns findings. Malformed JSONL or unknown record kinds raise `HitlError`.
- `omp-plugin/scripts/hitl_cards.py` checks the run record for an existing card before enqueueing, and checks ownership and existing decisions before answering. `verify_cards()` compares record cards against queue questions/answers in both directions, including `statement`, `options`, `blocking`, and decision `option`/`source`/`answered_at`.
- `omp-plugin/scripts/install.sh` exits 1 when the destination exists and is not a symlink; otherwise it runs `ln -sfn`. Submodule and dependency failures print warnings to stderr and continue.

## Connections

- All Python files use only the standard library. `omp-plugin/scripts/graphify_lite.py` uses `ast` on file bytes; its CLI self-test uses `subprocess` and `tempfile`.
- `omp-plugin/scripts/hitl_cards.py` loads sibling modules `hitl_queue` and `run_record` by file path via `importlib.util`, and persists run state only through `run_record.load_run`/`save_run`.
- `omp-plugin/scripts/hitl_queue.py` inserts its own directory into `sys.path`, imports `fsio` for locking and JSONL append, loads `phase_graph` for `read_jsonl`/`append_jsonl`, and optionally imports `substrate_precedent` for precedent decisions and bus mirroring; absent or failing precedent lookups return an `off` mode.
- `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` and `*.md` files under numbered directories in `.planning/phases/`.
- `omp-plugin/scripts/install.sh` invokes `git submodule update --init --recursive` when `.gitmodules` and `git` are present, and invokes `python3 -m pip install --require-hashes` when `requirements.txt` exists.

## Review notes

- Changes to word/suffix/basename lists or segment rules in `omp-plugin/scripts/gate_strictness.py` shift files between `refuse`, `high`, `low`, and `normal`; check camelCase splitting in `_words()`, word-boundary cases, and the material-versus-code distinction.
- Changes to scoring weights, churn divisor/cap, or band thresholds in `route()` change which `DEPTHS` entry applies; check the single-high-file case.
- Changes to import resolution in `omp-plugin/scripts/graphify_lite.py` affect relative imports, submodule preference, and longest-prefix fallback; check `__init__.py` package anchoring and beyond-top-level underflow.
- Changes to heading classification order in `omp-plugin/scripts/handoff_packet.py` change section routing; check `_classify()` priority and that `artifacts` lists only successfully read sources.
- Changes to subtree resolution in `omp-plugin/scripts/harness_drift.py` affect bare `skills`/`agents` roots versus plugin roots; check key normalization.
- Changes to locking, append order, or precedent mirroring in `omp-plugin/scripts/hitl_queue.py` and `omp-plugin/scripts/hitl_cards.py` affect dedupe, crash-window adoption, and orphan detection; check that refused answers happen before queue mutation.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/gate_strictness.py`
- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_cards.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
