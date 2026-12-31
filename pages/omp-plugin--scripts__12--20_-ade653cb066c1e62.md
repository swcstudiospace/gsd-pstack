<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/20)","sourcesHash":"45483d50e33ebee8797cba31b4e8dcca1a7f0b9b266229f2cccd16abc26fa2dd","sourceSha":"e72af1b35d42c46f1bef724ca95ce71f3fdab841","sources":["omp-plugin/scripts/policy_gate.py","omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py"]} -->
# omp-plugin/scripts (12/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements policy gates, read-only explanation, phase orchestration, PR merge control, and PR reviewability checks for `/gsd-poteto` workflows.

## Interface

- `omp-plugin/scripts/policy_gate.py` exports `validate_policy`, `load_policy`, `tier_for`, `evaluate`, `refuse`, and `record_allow`. Its CLI provides `evaluate --order FILE [--policy FILE] [--refusals-dir D]` and `--self-test`, returning 0 when allowed, 1 when refused, and 2 for usage errors.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, and `explain`. Its CLI takes `--root`, optional `--phase`/`--tool`, a prompt, `--require-lifecycle`, or `--self-test`, and returns 0, 1, 2, or 3.
- `omp-plugin/scripts/poteto_flow.py` exports `load_state`, `save_state`, `discover_phases`, `sync_items`, `run`, `report_worker`, and `status`. Its CLI provides `run`, `status`, `report --phase KEY`, and `--self-test`, with exits 0, 1, 2, 3, and 5.
- `omp-plugin/scripts/pr_merge.py` exports `branch_name`, `validate_bypass`, `bypass_applies`, `evaluate`, `render_pr_body`, `load_state`, `save_state`, `open_intents`, `recover_protection`, `clear_intent`, `ensure_pr`, and `merge_pr`. Its CLI provides `branch`, `evaluate`, `body`, and `--self-test`, returning 0, 1, or 2.
- `omp-plugin/scripts/pr_tidy_check.py` exports `is_generated`, `is_test`, `is_source`, `validate_pr`, and `check_pr`. Its CLI takes `--input FILE`, optional `--max-files`/`--max-diff`, or `--self-test`, returning 0 without blockers, 1 with blockers, and 2 for usage or malformed input.

## Contracts

`policy_gate.py` rejects unknown order fields, non-object orders, invalid `risk_score`, empty or forbidden tools, non-list flags, forbidden flags, non-list or blank approvals, and missing, negative, non-finite, or over-cap `forecast_cost`. Approvals are deduplicated after stripping and casefolding; tier dry-run requires `dry_run_attested is True`. Policy tiers must be exactly low, medium, and high, with increasing score limits ending at 1.0, non-decreasing approvals and cost caps, and non-relaxing dry-run requirements. It writes allow and refusal records; an unwritable allow record returns exit 2, while refusal returns 1 even when its record write fails.

`poteto_explain.py` always sets `would_write` to `[]`, calls selection with `dry_run=True`, validates tool and phase syntax, rejects empty, NUL-containing, or over-4000-character prompts, and treats unavailable lifecycle data as degraded only under the conditions encoded in `explain`. Parked selections, selection/workbook disagreement, and inconsistent lifecycle state produce exit 1.

`poteto_flow.py` runs preflight before phase work, discovers only unchecked ROADMAP phases, holds one run lock, requires verification evidence before completion, returns 5 for unverified phases, pauses blocked phases at exit 3, and resumes from persisted state and the phase graph. Landed phases with pending merge or sync work are resumed rather than treated as fully finished.

`pr_merge.py` binds merge eligibility to a 40-hex head SHA, green required checks on that SHA, mergeability, closed HITL, and Muse review state. A bypass is accepted only for the Muse check, only for `branch:<​head_ref>`, and only when all required bypass fields are present. Protection relaxations are recorded as intents and must be restored or recovered before merging proceeds.

`pr_tidy_check.py` validates fixture shape and integer counts, separates blockers from warnings, and bases findings on file count, diff size, generated-file classification, source/test classification, title, and body markers.

## Connections

All five files use the Python standard library. `policy_gate.py` has no sibling imports. `poteto_explain.py` dynamically loads `runner` and optionally `lifecycle_next.py` from its own directory, using `runner.tool_registry` and `runner.suite_route`. `poteto_flow.py` imports `fsio` and dynamically loads sibling modules including `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and substrate modules. `pr_merge.py` imports `core_contract` and `fsio` and receives forge and protection-guard implementations through injected objects. `pr_tidy_check.py` invokes itself via `subprocess` only in its self-test.

## Review notes

Check that exit-code mappings remain aligned across library returns, CLI handling, and self-tests. For `policy_gate.py`, review normalization, strict type checks, tier selection, `floor_tier`, and record-write failure paths together. For `poteto_explain.py`, verify that new data sources remain read-only and that lifecycle degradation does not mask selection findings. For `poteto_flow.py`, trace status derivation through `_overlay`, `_run_phase`, HITL resume handling, verification digests, sync, and merge resumption. For `pr_merge.py`, check exact-head check runs, bypass scope, protection intent recovery, restore comparison, and audit/state writes. For `pr_tidy_check.py`, verify path classification order, case handling, count arithmetic, and blocker-versus-warning severity.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/policy_gate.py`
- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
