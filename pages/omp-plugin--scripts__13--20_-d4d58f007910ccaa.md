<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/20)","sourcesHash":"34e01a7e025daacef3d2762946eac3e6634f744f21379138388674d104ba7912","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py","omp-plugin/scripts/progress_report.py","omp-plugin/scripts/provenance_graph.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py"]} -->
# omp-plugin/scripts (13/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python tools for PR merge policy, reviewability and preflight checks, progress and provenance reporting, pstack documentation consistency, repository quality gates, and a bounded milestone loop.

## Interface

- `omp-plugin/scripts/pr_merge.py`: exports `branch_name`, `evaluate`, `validate_bypass`, `bypass_applies`, `render_pr_body`, `redact`, `load_state`/`save_state`/`append_audit`, `open_intents`/`recover_protection`/`clear_intent`, `ensure_pr`, and `merge_pr`; its CLI exposes only `branch`, `evaluate`, and `body`, plus `--self-test`. Callers inject a `PRClient` protocol and a `ProtectionGuard` protocol.
- `omp-plugin/scripts/pr_tidy_check.py`: exports `is_generated`, `is_test`, `is_source`, `validate_pr`, and `check_pr`; CLI takes `--input`, `--max-files`, and `--max-diff`.
- `omp-plugin/scripts/preflight.py`: exports `parse_roadmap_phases`, `validate_env_names`, and `check_root`; CLI is `check` with `--root`, `--require-env`, `--require-clean`, `--gh-bin`, and `--skip-gh`.
- `omp-plugin/scripts/progress_report.py`: exports `parse_roadmap`, `parse_state_phase_headings`, `parse_state_blocker_bullets`, and `compute_report`; CLI takes `--root`.
- `omp-plugin/scripts/provenance_graph.py`: exports `chain`, `chain_for_ref`, and `loop_health`; CLI is `chain`, `chain-for-ref`, and `loop-health --stall-after`.
- `omp-plugin/scripts/pstack_docs_check.py`: exports `check_docs`; CLI takes `--root`. `omp-plugin/scripts/quality_gate.py` exports `tracked_files`, `check_yaml`, `check_secrets`, and `check_links`; CLI is `yaml`, `secrets`, or `links`. `omp-plugin/scripts/ralph_milestone.py` exports `plan_hash_for`, `resume_key_for`, `load_state`/`save_state`, `init_state`, `step_state`, `complete_state`, and `status_state`; CLI is `init`, `step`, `complete`, or `status`. All eight files also provide `--self-test` except where the shown `main` wires it in each file.

## Contracts

- `omp-plugin/scripts/pr_merge.py` uses exit codes 0, 1, and 2. `evaluate` emits named blockers for a non-40-hex `head_sha`, non-mergeable or `CONFLICTING`/`DIRTY` state, any open HITL entry, missing or empty `required_checks`, any invalid bypass, each required check absent or non-`success` on the exact head SHA, and Muse records that are missing, stale, below 5, unarmed, or with open comments. A bypass is valid only as a dict with exactly the shown keys, `type` `required-check-exclusion`, `check` equal to `Ultrathink Muse Review` and present in `required_checks`, `scope` equal to `branch:<​head_ref>`, and non-empty `authorised_by`, `recorded_at`, and `reason`. `merge_pr` refuses with `already_merged` or `protection_unrestored`, passes the snapshot head SHA to `client.merge`, and when a bypass applies writes a relax intent before `guard.relax`, restores in `finally`, deletes the intent only if the post-restore snapshot equals the pre-relax snapshot, and returns `restore_failed` if not. State must have `schema_version` 1 or `load_state` raises `PRMergeError`.
- `omp-plugin/scripts/pr_tidy_check.py` raises `ValueError` for a non-object fixture, missing keys, blank paths, or boolean, non-integer, or negative `added`/`deleted`. Blockers are `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`; other findings are warnings. CLI exits 1 only when blockers exist and 2 for usage or malformed input, with errors on stderr.
- `omp-plugin/scripts/preflight.py` returns checks for `roadmap`, `state`, `registry`, `credentials`, `pr_path`, and `worktree`, each as `id`/`ok`/`detail` with optional `remedy`. `check_root` raises `PreflightError` for a non-directory root or invalid env name; CLI maps that to exit 2, any failed check to 1, otherwise 0.
- `omp-plugin/scripts/progress_report.py` computes `completed`, `in_progress`, `next`, and sorted `blockers`. Missing `ROADMAP.md` or `STATE.md`, STATE blocker bullets, phase directories without roadmap entries, completed phases without directories, and fully summarized but unchecked phases all add blockers; CLI exits 1 if any exist, 2 for a missing root argument or non-directory root.
- `omp-plugin/scripts/provenance_graph.py` sets `end_to_end` only when no `problems` are recorded; problems name a failed bus hash chain, missing selection, transitions, or verdict provenance, and unresolvable artefact evidence. `chain_for_ref` matches only whole-token references in selection rationale, transition notes, and verdict evidence JSON. `loop_health` scores each tool as `round(100*completion - 50*failure - 25*stall, 3)` clamped to 0–100, omits tools with no runs, and returns a pooled `overall` only when runs exist.
- `omp-plugin/scripts/pstack_docs_check.py` returns findings sorted by `(id, path, detail)` with `counts.by_id`; findings cover missing trees or docs, count-claim mismatches, unknown or renamed slash commands, dangling links or anchors, unknown `subagent_type` or model references, and README inventory omissions. CLI exits 1 when findings exist and 2 for usage errors.
- `omp-plugin/scripts/quality_gate.py` lists tracked files via `git ls-files`, excluding top-level `gsd-core` and `plugins`. YAML violations cover unreadable files, non-mapping documents, missing workflow `name`/`on`/`jobs`, and tab indentation in minimal mode. Secret violations report only `file:line` and pattern name. Link violations report `absolute-link`, `outside-repo-link`, or `broken-link` after skipping external, fragment-only, and fenced content.
- `omp-plugin/scripts/ralph_milestone.py` stores state at `.gsd/ralph-milestone/state.json`. `init_state` rejects empty milestone, goal, unit list, or limits below 1, and fixes `plan_hash` as the first 12 hex chars of `sha256(milestone_id + goal)`. `step_state` and `complete_state` return exit 4 when all units are consumed, 3 with a `BLOCKED` payload on cap or stall, and raise `StateError` for missing, unreadable, or incomplete state, which the CLI maps to exit 2.

## Connections

- `omp-plugin/scripts/pr_merge.py` imports `core_contract` for `scrub` and `fsio` for atomic JSON writes and locking, both loaded after inserting its own directory into `sys.path`.
- `omp-plugin/scripts/preflight.py` lazily loads sibling `skill_chains.py` by file location and calls its `check(root)`; it also reads `omp-plugin/registry/tools.json` and optionally runs `git status --porcelain`.
- `omp-plugin/scripts/provenance_graph.py` imports sibling `lifecycle_events`, `run_graph`, and `runner`, and reads run records under `.gsd/*/runs/*.json`.
- `omp-plugin/scripts/quality_gate.py` imports `core_contract.SECRET_PATTERNS`, uses PyYAML when importable, and shells out only to `git`. `omp-plugin/scripts/ralph_milestone.py` depends on `fsio.atomic_write_json`. The other shown modules use only the standard library and filesystem reads outside their self-test fixtures.

## Review notes

- For `omp-plugin/scripts/pr_merge.py`, check exact-head binding in every check-run and Muse comparison, bypass scope validation, intent persistence before relaxation, restore comparison, audit writes on refusal and failure, and redaction in `render_pr_body` and error paths.
- For `omp-plugin/scripts/pr_tidy_check.py`, `omp-plugin/scripts/progress_report.py`, and `omp-plugin/scripts/pstack_docs_check.py`, check case handling, sorting and determinism of output, and that classification or parsing changes update counts and self-test fixtures.
- For `omp-plugin/scripts/preflight.py`, check that new checks remain read-only, keep the `ok`/`detail`/`remedy` shape, and preserve exit-code mapping.
- For `omp-plugin/scripts/provenance_graph.py`, check whole-token reference matching, stall timestamp selection from transitions and bus events, and the pooled-score inputs.
- For `omp-plugin/scripts/quality_gate.py`, check fence and blockquote handling in `_blank_fences`, placeholder exclusions in secret scanning, submodule exclusion, and that violations never include secret values.
- For `omp-plugin/scripts/ralph_milestone.py`, check pointer, iteration, stall reset on `complete_state`, `resume_key` derivation, and the 0/3/4/2 exit mapping.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
- `omp-plugin/scripts/progress_report.py`
- `omp-plugin/scripts/provenance_graph.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
