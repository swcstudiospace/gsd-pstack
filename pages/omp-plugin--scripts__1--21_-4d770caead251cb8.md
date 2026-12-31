<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/21)","sourcesHash":"bd6fd6cb48cc4c7cf3a820016eec8fe84e0f11d175038d09a290bf3c14a9dc5a","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py"]} -->
# omp-plugin/scripts (1/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line tools for verification gates, evidence checking, and live agent-session bridging.

## Interface

- `omp-plugin/scripts/adversarial_drills.py`: exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; CLI is `run [--records-dir PATH]` or `--self-test`, writing `records_dir/drills.json` and returning a payload with three drill results.
- `omp-plugin/scripts/advisor_packet.py`: exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`; input comes from `--briefing-file`, `--verdict-file`, or briefing flags, with output to stdout or `--out`.
- `omp-plugin/scripts/agent_live.py`: called by host hooks as `agent_live.py <​surface> start|turn|tool|listen|stop|end [--format text]`; exports include `state_root`, `task_id`, `due`, `render`, `queued_directives`, `listen`, `others`, `stop`, `handle`, and `main`, reading a JSON envelope from stdin.
- `omp-plugin/scripts/agent_live_install.py`: exports `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, and `main`; CLI accepts `[--write|--remove] [claude-code|codex|omp]`.
- `omp-plugin/scripts/agentic_verify.py`: exports `VerifyError`, `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main`; CLI subcommands are `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, `digest`, plus `--self-test`.
- `omp-plugin/scripts/ai_spec_check.py`: exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main`; CLI uses `--repo`, `--spec`, `--eval-review`, and `--self-test`.
- `omp-plugin/scripts/bench_claim_check.py`: exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, and `main`; CLI requires `--claims` and `--root`, plus `--self-test`.
- `omp-plugin/scripts/blast_radius_scan.py`: exports `scan_tree`, `read_changed`, and `main`; CLI requires `--root` and `--changed`, plus `--self-test`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py` raises `DrillError` when a sibling file, registry entry, or free run id is missing; `drills_ok` returns true only for exactly three drills with the failing case blocked with an error, the killed case resumed and `done`, and the stalled case `escalated_hitl` with per-iteration evidence. Exit codes are 0, 1, or 2 for success, drill failure, and usage error.
- `omp-plugin/scripts/advisor_packet.py` rejects unknown briefing and verdict keys and requires non-empty `decision_point`, `recommendation`, and `next_local_step`. When evidence refs are missing or the list is empty, the verdict is set to `null`, an `advisor/evidence-missing` finding is added, and the process exits 1; malformed input exits 2 with an error on stderr.
- `omp-plugin/scripts/agent_live.py` catches exceptions in `main`, prints a single-line error to stderr, and returns 0. It ignores envelopes without a string `session_id`, throttles `tool` events via `due`, suppresses repeat delivery using a `.delivered` file, and truncates directive fields via `clean` and `MAX_BODY_CHARS`.
- `omp-plugin/scripts/agent_live_install.py` raises `InstallError` for non-object `hooks`, non-array hook groups, invalid existing JSON, non-object settings, a symbolic-link target in `replace_file`, or an existing `omp` file without its marker; `main` returns 2 for bad flags or surfaces and 1 if any surface fails.
- `omp-plugin/scripts/agentic_verify.py` enforces the state sequence `not_started -> in_progress -> verifying -> complete`, with `blocked_hitl` and `verification_failed` as side states. `record_evidence` refuses a verifier identity equal to the executor identity, mismatched `verifier_kind`, non-64-hex digests, and unsafe artifact paths; `gate` requires passing evidence whose `phase_digest` equals the current digest for fatal claims, returning exits 0, 1, 2, 3, or 5 by case.
- `omp-plugin/scripts/ai_spec_check.py` reports `implemented-and-evidenced` only when a matched row is covered and a path token from its Finding cell resolves to an existing file under the repo, and adds `evidence_path` only in that case. Missing or unreadable spec exits 1 with `spec_present: false`; an existing but unreadable eval review exits 2.
- `omp-plugin/scripts/bench_claim_check.py` marks a claim `unproven` when it has no evidence path, the path is missing, or the resolved path escapes `--root`. It exits 0 when all claims are evidenced, 1 when any are unproven, and 2 for missing inputs, malformed claims, or zero claims.
- `omp-plugin/scripts/blast_radius_scan.py` emits findings with codes `changed_absent`, `dangling_ref`, `empty_changed`, and `unreadable_file`, exiting 0 with no findings, 1 with findings, and 2 for usage errors.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by file path through `_load_sibling`, reusing an already-loaded module for the same file when its required callables are present, and reads the registry at `_workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/agent_live.py` inserts its own directory into `sys.path` and imports `fsio` and names from `duet_steer`; `omp-plugin/scripts/agent_live_install.py` imports `fsio` the same way and reads the extension template beside the plugin.
- `omp-plugin/scripts/agentic_verify.py` imports `fsio` for locking and atomic writes, storing state under `.gsd/_verify` and computing digests from `.planning/phases/<​phase_key>` plus changed files.
- The remaining scripts use the standard library for JSON, Markdown, and path parsing; `omp-plugin/scripts/ai_spec_check.py`, `omp-plugin/scripts/bench_claim_check.py`, and `omp-plugin/scripts/blast_radius_scan.py` invoke themselves via `subprocess` in their self-tests.

## Review notes

- Check any change to exit codes, sorted JSON output, and self-test fixtures, since callers distinguish success, findings, and usage errors by code.
- Check path handling in `omp-plugin/scripts/advisor_packet.py`, `omp-plugin/scripts/ai_spec_check.py`, `omp-plugin/scripts/bench_claim_check.py`, `omp-plugin/scripts/blast_radius_scan.py`, and `omp-plugin/scripts/agentic_verify.py`, where relative refs, repo containment, and digest recomputation decide outcomes.
- Check concurrency-sensitive code in `omp-plugin/scripts/agent_live.py` and `omp-plugin/scripts/agentic_verify.py` for lock use, atomic writes, and state transitions, and in `omp-plugin/scripts/agent_live_install.py` for merge idempotence and backup behaviour in `replace_file`.
- Check `_load_sibling` in `omp-plugin/scripts/adversarial_drills.py` when renaming sibling files or their required callables, because class identity for `VerdictError` depends on module reuse.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/adversarial_drills.py`
- `omp-plugin/scripts/advisor_packet.py`
- `omp-plugin/scripts/agent_live.py`
- `omp-plugin/scripts/agent_live_install.py`
- `omp-plugin/scripts/agentic_verify.py`
- `omp-plugin/scripts/ai_spec_check.py`
- `omp-plugin/scripts/bench_claim_check.py`
- `omp-plugin/scripts/blast_radius_scan.py`
