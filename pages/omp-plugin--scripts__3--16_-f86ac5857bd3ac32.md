<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"a26a123dd6d4059298012bcb378d944ef3e5562bf673e0c25062378054b75e99","sourceSha":"bb6d33e8ed700d010fa011b3ac651a7d6bd28164","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic, stdlib-only command-line tooling for Cursor hand-offs, `@​cursor/sdk` source scanning, and fan-out dispatch event logging, deduplication, and run-tree display.

## Interface

- `omp-plugin/scripts/cursor_brief.py`: CLI `--root`, `--phase`, `--plan`, `--self-test`; `build(root, phase, explicit_plan)`, `parse_plan(lines)`, `extract_paths(spans)`, `render_brief(...)`, and `main()`. Result JSON goes to stdout for exits `0`/`3`; errors go to stderr as JSON.
- `omp-plugin/scripts/cursor_sdk_scan.py`: CLI `--root`, `--input`, `--self-test`; `scan_source(path, text)`, `scan_sources(sources)`, `collect_root(root)`, and `main()`. Emits one sorted JSON report with `findings` and `counts.by_id` on stdout.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit(type, **fields)` and module-level `emit(repo, run_id, type, **fields)`, `read_log(repo, run_id)`, `list_runs(repo, limit)`, `latest_run_id(repo)`, `reduce_events(run_id, events, ...)`, `load_model(repo, run_id)`, plus CLI subcommands `show` and `emit`.
- `omp-plugin/scripts/dispatch_once.py`: `dispatch_key(prompt, explicit)`, `load_index(repo)`, `save_index(repo, index)`, `dispatch_once(repo, registry, prompt, explicit)`, `exercise(repo, registry)`, and CLI subcommands `dispatch` and `exercise`.
- `omp-plugin/scripts/dispatch_runtree.py`: `build_tree(model)`, `initial_ui(model)`, `handle_key(ui, key)`, `view_state(model)`, `render_tui(model, ...)`, `render_html(model)`, `render_json(model)`, and CLI formats `tui`, `html`, and `json` with `--interactive` and `--watch` options.

## Contracts

- `omp-plugin/scripts/cursor_brief.py` selects the first sorted `*PLAN*.md` or an explicit `--plan` inside the phase directory; refuses symlinked path components, non-`.md` plans, traversal outside the phase directory, and plans over `MAX_PLAN_BYTES`. It drops lines matching `INJECTION_RE`, redacts secret-shaped tokens, puts copied plan text in code fences, checks extracted paths only for containment and existence, writes atomically under `.gsd/cursor-brief/`, and exits `0`, `1`, `2`, or `3` as defined in its module docstring.
- `omp-plugin/scripts/cursor_sdk_scan.py` only scans `.ts`, `.js`, and `.mjs` sources and only reports findings in files with an in-code `@​cursor/sdk` import, using `_mask_code` to blank strings and comments while preserving offsets. It reports `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`; findings do not change exit `0`, while input errors exit `2`.
- `omp-plugin/scripts/dispatch_events.py` builds events from allowlisted fields, validates run, unit, workbook, detail, and error shapes, scrubs and clips `error.summary`, caps line and log sizes, assigns `seq` under an exclusive `flock` when available, and treats `emit` as never raising: any failure returns `False` and writes nothing. `reduce_events` deduplicates by `event_id`, sorts by `seq`, reports gaps, and derives `state` as `empty`, `live`, `complete`, `partial`, or `error`.
- `omp-plugin/scripts/dispatch_once.py` keys idempotency by SHA-256 of canonical `{prompt, tool}` JSON, stores the mapping in `.gsd/_dispatch/idempotency.json`, returns the existing run without calling `runner.dispatch` again when the record still resolves, and falls through to a fresh dispatch when the entry is stale.
- `omp-plugin/scripts/dispatch_runtree.py` treats the reducer model as untrusted data, neutralises control and Unicode format characters, clips and escapes values for TUI and HTML output, renders HTML with no script, and exits `0`, `1`, or `2` by view state and usage validity.

## Connections

- `omp-plugin/scripts/cursor_brief.py` detects a Cursor surface via `.cursor/` or `omp-plugin/scripts/cursor_sdk_scan.py`; otherwise it still writes the brief and exits `3`.
- `omp-plugin/scripts/dispatch_events.py` imports `core_contract.SECRET_PATTERNS`, extends it with local redaction patterns, and uses `fcntl` only when importable.
- `omp-plugin/scripts/dispatch_once.py` depends on sibling modules `runner` and `tool_registry`, including `runner.assert_state_path`, `runner.find_run`, `runner.dispatch`, and `runner._work_order`.
- `omp-plugin/scripts/dispatch_runtree.py` loads sibling `dispatch_events` through `_load_sibling`, calls its `load_model` and `latest_run_id`, and uses sibling `fsio.atomic_write` for `--out`.

## Review notes

- Check exit-code changes, stderr-versus-stdout routing, and `--self-test` expectations together, since each script encodes its CLI contract in both `main()` and its embedded fixtures.
- Check any change to path handling in `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py` for symlink, containment, regular-file, and size-cap enforcement on both read and write paths.
- Check redaction, neutralisation, and clipping changes against secret-shaped, control-character, Unicode-format, absolute-path, and oversized inputs; several paths scrub before clipping or after relativising.
- Check `omp-plugin/scripts/cursor_sdk_scan.py` rule changes against masked code, identifier-resolved options objects, top-level spreads, template literals, and files without an SDK import.
- Check `omp-plugin/scripts/dispatch_once.py` for stale-index fallthrough and for whether a result without `work_order` remains unindexed.
- Check `omp-plugin/scripts/dispatch_runtree.py` rendering against hostile model values, large runs over `LARGE_THRESHOLD`, misaligned `steps`, partial and error states, and keyboard state transitions in `handle_key`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
