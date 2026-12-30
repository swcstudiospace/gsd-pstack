<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/18)","sourcesHash":"6a9d991c9ee2a5074601ede6f607fe953597727e3a799a37bae9c46ea3efb404","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py"]} -->
# omp-plugin/scripts (11/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the executable tooling for `/gsd-poteto`: explaining a selection, driving phases to completion, gating PR merges, checking PR reviewability, and verifying a workspace is ready to run.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: CLI `--root R [--phase N] [--tool NAME] [--require-lifecycle] [--self-test] PROMPT...`; exported `explain()`, `workbook_decision()`, `selection_view()`, `lifecycle_decision()`, `validate_name()`, `validate_phase()`, `validate_prompt()`, `dumps()`, `build_parser()`, `main()`. Prints one JSON object with `selection`, `workbook`, `lifecycle`, `would_write`, `notes`, `problems`.
- `omp-plugin/scripts/poteto_flow.py`: CLI subcommands `status`, `run`, `report --phase KEY`, plus `--self-test`. Exported `run()`, `status()`, `report_worker()`, `discover_phases()`, `load_state()`, `save_state()`, `phase_key()`, `sync_items()`, `main()`. `run()` accepts an injectable `work` callable plus injected Linear/Notion/PR/guard objects via `context`.
- `omp-plugin/scripts/pr_merge.py`: CLI `branch`, `evaluate --input FILE`, `body --input FILE`, `--self-test`. Exported `branch_name()`, `evaluate()`, `validate_bypass()`, `bypass_applies()`, `render_pr_body()`, `ensure_pr()`, `merge_pr()`, `recover_protection()`, `clear_intent()`, `open_intents()`, `load_state()`, `save_state()`, `redact()`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI `--input FILE [--max-files N] [--max-diff N] [--self-test]`. Exported `check_pr()`, `validate_pr()`, `is_generated()`, `is_test()`, `is_source()`.
- `omp-plugin/scripts/preflight.py`: CLI `check [--root R] [--require-env NAME...] [--require-clean] [--gh-bin PATH] [--skip-gh]`, `--self-test`. Exported `check_root()`, `parse_roadmap_phases()`, `validate_env_names()`, `main()`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py`: sets `sys.dont_write_bytecode = True`, hard-codes `would_write: []`, and calls `runner.dispatch(..., dry_run=True)`. `--tool` must match `^[a-z0-9][a-z0-9_-]{0,40}$` and exist in the registry; `--phase` must match `^[0-9]{1,3}(\.[0-9]{1,3})?$`; prompt must be non-empty, NUL-free, ≤4000 chars. Exit 0 clean, 1 parked-for-HITL or inconsistent, 2 usage, 3 degraded lifecycle. A missing `lifecycle_next.py` yields `lifecycle: null` and does not itself force exit 3; a load failure other than `ImportError` or `lifecycle_next lacks observe/select` produces a different note and does force exit 3 via `notes != [LIFECYCLE_UNAVAILABLE_NOTE]`.
- `omp-plugin/scripts/poteto_flow.py`: exit codes 0/1/2/3/5. `run()` runs preflight first and returns exit 1 without driving phases on failure; takes `.gsd/_flow/run.lock` non-blocking, returning exit 3 on `LockBusy`. A phase lands only via `agentic_verify.gate()` succeeding for the current digest, or via a human `accept` whose recorded `blocked_digest` still matches; a changed digest re-blocks. No verification state holds the phase `verification_failed` with exit 5. State is `.gsd/_flow/run.json`, with phase status overlaid from the phase graph in `_overlay()`.
- `omp-plugin/scripts/pr_merge.py`: `branch_name()` validates keys against `^[a-z0-9][a-z0-9._-]{0,60}$` and caps the result at 100 chars. `evaluate()` blocks on invalid 40-hex head SHA, conflicts, open HITL, missing/empty `required_checks`, non-green checks on the exact head SHA, and — unless a valid bypass applies — missing/stale Muse record, score ≠5, open comments, or not armed. A bypass is valid only for check `Ultrathink Muse Review`, scoped exactly `branch:<​head_ref>`, with non-empty `authorised_by`/`recorded_at`/`reason`. `merge_pr()` persists a protection intent before relaxing, restores in `finally`, and refuses while any intent is unrestored. Exit 0/1/2.
- `omp-plugin/scripts/pr_tidy_check.py`: blockers are `too_many_files` (default 20), `diff_too_large` (default 400 lines), `generated_only_diff`, `missing_test_change`; all other findings are warnings. Exit 0 with warnings allowed, 1 on any blocker, 2 on usage error or malformed fixture. Booleans are rejected where integers are required; negative counts are malformed. Path classification lowercases first.
- `omp-plugin/scripts/preflight.py`: `check_root()` raises `PreflightError` (exit 2) if root is not a directory or an env name fails `^[A-Za-z_][A-Za-z0-9_]*$`; otherwise returns exit 0 only if roadmap, state, registry, credentials, `pr_path`, and worktree checks all pass, else exit 1 with per-check `remedy` text.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads `runner` as a sibling by path and re-exports its `tool_registry` and `suite_route`; optionally loads `lifecycle_next` the same way and calls only its `observe`/`select`.
- `omp-plugin/scripts/poteto_flow.py` lazily loads siblings `core_contract`, `preflight`, `phase_loop`, `agentic_verify`, `hitl_queue`, `phase_graph`, `issue_sync`, `pr_merge`, and seven `substrate_*` modules by path, and imports `fsio` directly for locking and atomic writes.
- `omp-plugin/scripts/pr_merge.py` imports `core_contract` and `fsio`; the forge client and protection guard are injected `Protocol`s (`PRClient`, `ProtectionGuard`), so it performs no network calls itself.
- `omp-plugin/scripts/preflight.py` lazily loads `skill_chains.py` and delegates manifest validation to its `check(root)`.
- `omp-plugin/scripts/pr_tidy_check.py` uses only the standard library and, outside its self-test's subprocess CLI invocations, reads only the input fixture.

## Review notes

- In `omp-plugin/scripts/poteto_explain.py`, check that any new output field stays deterministic (sorted keys via `dumps()`) and that exit-code precedence in `explain()` — problems before degraded — is preserved.
- In `omp-plugin/scripts/poteto_flow.py`, check digest binding: `_phase_digest()` returning `None` must hold rather than re-block or land, and graph overlay in `_overlay()` must remain the authority over `run.json` status. Verify scrubbing happens before truncation in `_pr_question()` so a cut secret cannot evade redaction.
- In `omp-plugin/scripts/pr_merge.py`, check that `evaluate()` compares check runs and the Muse record against the exact `head_sha` passed to `client.merge()`, that a bypass never skips non-Muse checks, and that intents are removed only after `_same_protection()` confirms restoration.
- In `omp-plugin/scripts/pr_tidy_check.py` and `omp-plugin/scripts/preflight.py`, check boundary behaviour: ceilings are strict `>` comparisons, classification is case-insensitive, and every new check fails closed with a named finding rather than passing silently.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
