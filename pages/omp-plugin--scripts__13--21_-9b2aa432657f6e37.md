<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/21)","sourcesHash":"45483d50e33ebee8797cba31b4e8dcca1a7f0b9b266229f2cccd16abc26fa2dd","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/policy_gate.py","omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py"]} -->
# omp-plugin/scripts (13/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This collection provides policy, explanation, orchestration, merge, and reviewability checks for Core work orders and `/gsd-poteto` phase runs.

## Interface

- `omp-plugin/scripts/policy_gate.py` exports `PolicyError`, `validate_policy`, `load_policy`, `tier_for`, `evaluate`, `refuse`, and `record_allow`; its CLI is `evaluate --order FILE [--policy FILE] [--refusals-dir D]` or `--self-test`, with exits 0 allowed, 1 refused, 2 usage.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, `explain`, `dumps`, `self_test`, `build_parser`, and `main`; its CLI takes `--root R [--phase N] [--tool NAME] PROMPT...` or `--self-test`, with exits 0–3.
- `omp-plugin/scripts/poteto_flow.py` exports `FlowError`, `load_state`, `save_state`, `phase_key`, `discover_phases`, `sync_items`, `run`, `report_worker`, `status`, and `main`; its CLI provides `status`, `run`, and `report --phase KEY`, with exits 0, 1, 2, 3, and 5.
- `omp-plugin/scripts/pr_merge.py` exports `PRMergeError`, `PRClient`, `ProtectionGuard`, `branch_name`, `redact`, `validate_bypass`, `bypass_applies`, `evaluate`, `render_pr_body`, `load_state`, `save_state`, `append_audit`, `open_intents`, `recover_protection`, `clear_intent`, `ensure_pr`, and `merge_pr`; its CLI provides `branch`, `evaluate --input FILE`, `body --input FILE`, and `--self-test`, with exits 0, 1, and 2.
- `omp-plugin/scripts/pr_tidy_check.py` exports `is_generated`, `is_test`, `is_source`, `validate_pr`, `check_pr`, and `main`; its CLI takes `--input FILE [--max-files N] [--max-diff N]` or `--self-test`, with exits 0, 1, and 2.

## Contracts

`omp-plugin/scripts/policy_gate.py` rejects unknown order fields and non-object orders. It requires `risk_score` as a non-bool finite number in `[0, 1]`, `forecast_cost` as a required non-bool finite non-negative number within the selected tier cap, `tool` as a non-empty string, `flags` as a list of strings, and `approvals` as a list of non-blank strings counted after stripping and casefolding. Forbidden tools and flags are matched case-insensitively after stripping. `dry_run_attested` must be exactly `True` when the tier sets `dry_run_first`. `validate_policy` requires exactly `low`, `medium`, and `high` tiers, strictly increasing `max_score` ending at `1.0`, non-decreasing approvals and cost caps, and `dry_run_first` that does not relax as risk rises. Records are created under a directory opened component-by-component with `O_NOFOLLOW`; `..` components are rejected and the leaf uses `O_EXCL`.

`omp-plugin/scripts/poteto_explain.py` rejects NUL-containing, empty, or over-4000-character prompts, validates `--tool` against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership, and validates `--phase` against digits with an optional decimal part. It sets `sys.dont_write_bytecode`, calls `runner.dispatch(..., dry_run=True)`, always returns `would_write: []`, and returns exit 1 for parked or inconsistent results before checking degraded lifecycle exit 3.

`omp-plugin/scripts/poteto_flow.py` derives phase status from the phase graph overlay, requires verification state and evidence before completion, returns exit 5 for unverified phases, and uses `.gsd/_flow/run.lock` to reject concurrent runs as blocked. HITL answers are matched by question key and scope; an accepted gate risk is honoured only for a human answer and only when the current phase digest matches the digest recorded with the question.

`omp-plugin/scripts/pr_merge.py` blocks merge for invalid head SHA, conflicts, open HITL, missing required checks, checks not successful on the exact head SHA, Muse score below 5, stale Muse head, open Muse comments, or unarmed Muse records. A bypass must use the fixed type and Muse check, equal `branch:<​head_ref>`, include non-empty authorisation fields, and contain no unknown keys. Before relaxing protection it writes an intent; unrestored intents block later merges, and restore success is determined by comparing the post-restore snapshot with the pre-relax snapshot.

`omp-plugin/scripts/pr_tidy_check.py` rejects non-object fixtures, missing `title`/`body`/`files`, blank paths, non-integer or boolean counts, and negative counts. Blockers are file-count and diff-size ceilings, generated-only diffs, and source changes without test changes; blank title/body, missing TL;DR or test mentions, and empty diffs are warnings.

## Connections

`omp-plugin/scripts/policy_gate.py` uses only the standard library and writes JSON records, by default under `.gsd/_policy/refusals`.

`omp-plugin/scripts/poteto_explain.py` loads sibling `runner.py` by file location and reads `tool_registry` and `suite_route` from it; it optionally loads sibling `lifecycle_next.py` and calls only its `observe` and `select` attributes in the shown code.

`omp-plugin/scripts/poteto_flow.py` imports `fsio` and lazily loads sibling modules including `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, substrate modules, `issue_sync.py`, and `pr_merge.py`. It reads `.planning/ROADMAP.md` and persists flow state through `fsio.atomic_write`.

`omp-plugin/scripts/pr_merge.py` imports `core_contract` and `fsio`, receives forge and protection behaviour through injected `PRClient` and `ProtectionGuard` objects, and stores state and audit data under `.gsd/_pr`.

`omp-plugin/scripts/pr_tidy_check.py` reads a JSON fixture from disk and otherwise uses standard-library code; its self-test invokes the script through `subprocess`.

## Review notes

Check policy changes for type-coercion bypasses, especially bool-as-number, bare-string lists, huge integers, duplicate normalised approvers, and omitted `forecast_cost`. Check record-writing changes against symlinked intermediate components and pre-existing leaf files. For `omp-plugin/scripts/poteto_flow.py`, test resume paths after gated, held, landed, and partially saved states, plus lock contention and digest changes after HITL acceptance. For `omp-plugin/scripts/pr_merge.py`, test exact-SHA check matching, bypass scope, restore failure, and leftover protection intents. For `omp-plugin/scripts/poteto_explain.py`, verify exit-code precedence when findings and degraded lifecycle coincide. For `omp-plugin/scripts/pr_tidy_check.py`, verify path classification is lowercased before suffix and directory checks and that ceiling comparisons remain strict `>` tests.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/policy_gate.py`
- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
