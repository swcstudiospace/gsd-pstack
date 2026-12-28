<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/17)","sourcesHash":"1ccbbc06df58ec1fd002d693fc2095df35ea70fd00a4bac68d815ffe582cbfef","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py"]} -->
# omp-plugin/scripts (3/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides shared contract, Cursor hand-off, SDK scanning, dispatch event-log, and idempotent-dispatch utilities for the `omp-plugin/scripts` tools.

## Interface

- `omp-plugin/scripts/core_contract.py` exports `SCHEMA_VERSION`, `EXIT_OK`/`EXIT_FINDINGS`/`EXIT_USAGE`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, `MODULE_EXITS`, `SECRET_PATTERNS`, `ContractError`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, and a CLI with `table`, `envelope`, and `scan` subcommands plus `--self-test`.
- `omp-plugin/scripts/cursor_brief.py` exports `clean_lines`, `is_injection`, `neutralise`, `redact`, `parse_plan`, `candidate_path`, `extract_paths`, `render_brief`, `find_phase_dir`, `select_plan`, `read_plan`, `classify_paths`, `detect_cursor_surface`, `build`, and `main` with `--root`, `--phase`, `--plan`, and `--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py` exports `scan_source`, `scan_sources`, `collect_root`, and `main` with `--root`, `--input`, and `--self-test`.
- `omp-plugin/scripts/dispatch_events.py` exports `Emitter`, `emit`, `log_path`, `read_log`, `list_runs`, `latest_run_id`, `reduce_events`, `load_model`, `self_test`, and `main` with `show` and `emit` subcommands plus `--self-test`.
- `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key`, `index_path`, `load_index`, `save_index`, `dispatch_once`, `exercise`, and `main` with `dispatch` and `exercise` subcommands plus `--self-test`.
- Within the shown sources, only each file’s `if __name__ == "__main__"` block and its self-tests invoke its own `main`; no other external callers are shown.

## Contracts

- `omp-plugin/scripts/core_contract.py:validate_envelope` requires a dict with `schema_version`, `command`, `outcome`, and `exit_code`; it rejects boolean or mismatched `schema_version`, empty `command`, outcomes outside `OUTCOMES`, negative or boolean `exit_code`, exit code `0` paired with a non-`ok` outcome, codes not matching `MODULE_EXITS` for known commands, and non-`ok` outcomes whose `error_class` does not equal `OUTCOME_CLASS[outcome]`. `envelope` raises `ContractError` on reserved-field collisions or any validation finding; `module_outcome`, `failure_class_for_outcome`, and `route_for_failure` raise `ContractError` for unknown modules, codes, outcomes, or failure classes. `route_for_failure` returns a new dict built by spreading the table entry.
- `omp-plugin/scripts/core_contract.py:find_secrets` raises `ContractError` for non-string text or a non-string/empty canary, and appends only `kind`, `offset`, `length`, and a 12-character SHA-256 prefix per hit, sorted by offset then kind. `scan_paths` emits `not a readable file` or `unreadable: ...` strings for missing or unreadable paths instead of raising. `redact` and `scrub` delegate to `_mask_until_stable`, which repeats substitution up to 10 passes and returns the fixed `_WITHHELD` string when the text never stabilises or when a canary replacement still contains the canary.
- `omp-plugin/scripts/cursor_brief.py:build` returns exit `1` when no phase directory or PLAN exists and `2` on `Refused`; `select_plan` raises `Refused` for empty or NUL-containing `--plan`, paths resolving outside the phase directory, non-`.md` targets, and symlinked components checked by `_no_symlinks`. `read_plan` opens with `O_NOFOLLOW` where available and raises `Refused` when the plan exceeds `MAX_PLAN_BYTES`. `parse_plan` skips fenced blocks, caps goal lines at `MAX_GOAL_LINES`, and clips extracted text to `MAX_TEXT`.
- `omp-plugin/scripts/cursor_sdk_scan.py:scan_source` returns no findings unless the path suffix is in `ALLOWED_SUFFIXES` and `_has_sdk_import` finds an `@​cursor/sdk` import whose match start is not blanked in the masked text. `scan_sources` raises `ValueError` for non-dict sources or non-string `path`/`text`; `main` catches `OSError` and `ValueError` and returns `2`.
- `omp-plugin/scripts/dispatch_events.py:Emitter.emit` catches every exception and returns `False`; `_emit` returns `False` for invalid run ids, unknown event types, invalid allowlisted fields from `_build_fields`, oversize encoded lines, lock timeout, non-regular or multiply-linked log files, and logs that would exceed `MAX_LOG_BYTES`. `read_log` never raises and reports problems in its returned `error` field. `reduce_events` deduplicates by `event_id`, keeping the lexicographically smallest canonical form, and derives `state` from read errors, unsupported versions, gaps, invalid lines, orphan units, and pending or running units at `run.finished`.
- `omp-plugin/scripts/dispatch_once.py:dispatch_once` records an index entry only when the dispatch result contains `work_order`; when a stored entry’s run lookup raises `RunnerError`, `KeyError`, `TypeError`, or `AttributeError`, it falls through to a fresh `runner.dispatch`. `load_index` returns an empty index for missing, malformed, or wrongly shaped index data.

## Connections

- `omp-plugin/scripts/cursor_brief.py` inserts its own directory into `sys.path` and imports `core_contract` and `fsio`; it calls `core_contract.scrub`, reads `core_contract.SECRET_PATTERNS` for the private-key pattern, and writes through `fsio.atomic_write`.
- `omp-plugin/scripts/dispatch_events.py` inserts its own directory into `sys.path`, imports `core_contract`, and builds its local `_SECRETS` tuple from `core_contract.SECRET_PATTERNS` excluding `bearer_token`, plus additional locally compiled patterns. It optionally imports `fcntl` and continues without it when unavailable.
- `omp-plugin/scripts/dispatch_once.py` inserts its own directory into `sys.path` and imports `fsio`, `runner`, and `tool_registry`; it calls `runner.assert_state_path`, `runner.find_run`, `runner.dispatch`, `runner._work_order`, `runner._now`, `runner.transition`, `runner._fixture_registry`, `runner.run_cli`, `tool_registry.tools_by_name`, and `tool_registry.load_registry`. The internals of `fsio`, `runner`, and `tool_registry` are not in the shown sources.
- `omp-plugin/scripts/core_contract.py` and `omp-plugin/scripts/cursor_sdk_scan.py` import only the standard library in the shown sources. `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/cursor_sdk_scan.py` invoke themselves via `subprocess` in their self-tests; `omp-plugin/scripts/dispatch_events.py` spawns subprocesses in `self_test` to exercise concurrent emitters.

## Review notes

- When `MODULE_EXITS`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, or `OUTCOME_CLASS` change in `omp-plugin/scripts/core_contract.py`, check that `validate_envelope` pairing rules, `module_envelope`’s derived `error_class`, and the CLI `envelope` return value still agree, and that `find_secrets`, `redact`, `scan_paths` output, and `_self_test` fixtures contain no matched secret text.
- When patterns in `SECRET_PATTERNS` or `_mask_until_stable` change, check the private-key alternation, the repeated-pass loop, the canary self-replacement guard, and the fixed `_WITHHELD` fallback in `omp-plugin/scripts/core_contract.py`.
- When `omp-plugin/scripts/cursor_brief.py` parsing or path handling changes, check the order in `build` (redact before neutralise), `_no_symlinks` and `_contained` checks in `find_phase_dir`, `select_plan`, and the output-directory check, fence skipping in `parse_plan`, status values from `classify_paths` (`exists`, `missing`, `outside-root`), and the exit `3` path when `detect_cursor_surface` finds neither `.cursor/` nor the SDK scan file.
- When `omp-plugin/scripts/cursor_sdk_scan.py` rules change, check `_mask_code` offset and newline preservation, `_has_sdk_import` against masked text, identifier and spread handling in `_auth_missing`, string-value inspection in `_cloud_without_workspace`, and try/catch ranges versus chained `.catch(` in the stream rule.
- When `omp-plugin/scripts/dispatch_events.py` changes, check `_build_fields` allowlisting, `_valid_workbooks` and `_valid_steps` rejection of any invalid entry, sequence assignment under `_lock` in `_emit`, `_tail_state` handling of a truncated final line, and permutation and duplication handling in `reduce_events`.
- When `omp-plugin/scripts/dispatch_once.py` changes, check `dispatch_key` canonicalisation, `load_index` filtering of entries without a string `run_id`, the stale-entry fall-through in `dispatch_once`, and that indexing still occurs only for results containing `work_order`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
