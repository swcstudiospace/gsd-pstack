<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/16)","sourcesHash":"deaea3529c8d2bae397bb3ca240a2779986d66e0c655e5ceefe0faa763c44be1","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py","omp-plugin/scripts/budget_schedule.py"]} -->
# omp-plugin/scripts (1/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory holds standalone Python CLI tools for verification gates, evidence checking, run-record drills, and agent-session bridging.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; it is invoked as `run [--records-dir PATH]` or `--self-test`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, and `assemble_packet`; briefing input comes from `--briefing-file` or decision-point flags, with optional `--verdict-file`, `--repo`, and `--out`.
- `omp-plugin/scripts/agentic_verify.py` exposes `compute_digest`, `validate_claims`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main` with `init|begin|verify|record|gate|resume|state|digest` subcommands.
- `omp-plugin/scripts/ai_spec_check.py` exposes `section_report`, `claim_texts`, `parse_eval_review`, and `build_report`; `omp-plugin/scripts/bench_claim_check.py` exposes `parse_claims_text`, `parse_claims_json`, `load_claims`, and `check_claims`; `omp-plugin/scripts/blast_radius_scan.py` exposes `scan_tree` and `read_changed`. All three print JSON reports.
- `omp-plugin/scripts/budget_schedule.py` exports `decide`, `record_deferral`, and `schedule`, driven from `--request` plus `--history` or `--coefficients`.
- `omp-plugin/scripts/agent_live.py` is called by host hooks as `<​surface> start|turn|tool|end [--format text]` reading a JSON envelope on stdin; `omp-plugin/scripts/agent_live_install.py` installs or removes those hooks via `[--write|--remove] [claude-code] [codex] [omp]`.

## Contracts

- `omp-plugin/scripts/advisor_packet.py` rejects unknown briefing and verdict keys and requires non-empty `decision_point`, non-empty string evidence refs, and typed optional fields; if refs are missing or empty, `assemble_packet` drops the verdict to `null` and adds an `advisor/evidence-missing` finding.
- `omp-plugin/scripts/agentic_verify.py` only moves `not_started -> in_progress -> verifying -> complete`; `record_evidence` refuses a verifier identity equal to `executor_identity`, mismatched verifier kinds, invalid digests or artifact refs, and phases not in `verifying`. `gate` counts only passing records whose `phase_digest` equals the recomputed digest and whose verifier differs from the executor; fatal claims without one set `verification_failed`, non-fatal claims become `partial`.
- `omp-plugin/scripts/ai_spec_check.py` sets `implemented-and-evidenced` only for a `COVERED` row with a Finding-cell path token resolving to a file under the repo, and adds `evidence_path` only in that case.
- `omp-plugin/scripts/bench_claim_check.py` marks a claim `unproven` when it has no evidence path, the file is missing, or the resolved path escapes `--root`.
- `omp-plugin/scripts/adversarial_drills.py` reports success only when `drills_ok` sees a blocked failing workbook with an error, a resumed run with `final_state == "done"`, and a stalled loop with `status == "escalated_hitl"`, positive evidence lines, and iteration indexes present.
- `omp-plugin/scripts/agent_live.py` catches all exceptions in `main`, prints errors only to stderr, and returns `0`; `tool` events are throttled by the `.beat` file mtime against `TOOL_INTERVAL_S`.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by file path via `_load_sibling`, reusing an already-loaded module for the same resolved path when it provides the required callables, and reads the registry through `workbook_verifier.DEFAULT_REGISTRY` and `discover_workbooks`.
- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/agent_live.py` imports `fsio` and `duet_steer` (`Steer`, `BridgeError`, `NAME_RE`, `SURFACE_RE`, `repo_slug`); `omp-plugin/scripts/agent_live_install.py` imports `fsio` for atomic writes and reads the OMP extension template beside the scripts tree. The remaining tools use only the standard library on the paths shown.

## Review notes

- Check exit-code changes per tool: most return `2` for usage or malformed input, `1` for findings or failed checks, and `0` for success, while `omp-plugin/scripts/agentic_verify.py` also returns `3` for `blocked_hitl` and `5` for verification failure, and `omp-plugin/scripts/agent_live.py` returns `0` even on errors.
- Check deterministic output: several tools sort JSON keys and sort findings, refs, or affected paths; any new timestamp, unsorted list, or path-dependent field breaks that.
- Check path handling in `ref_resolves`, `_evidenced`, `_resolve_evidence`, `_safe_rel`, and the blast-radius resolvers, especially absolute paths, `..` segments, and suffix matching.
- In `omp-plugin/scripts/agent_live.py`, preserve the locked, atomic update of the `.delivered` file and the session re-check inside the lock; in `omp-plugin/scripts/agent_live_install.py`, preserve `is_ours` matching so hooks from a moved checkout are replaced rather than duplicated.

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
- `omp-plugin/scripts/budget_schedule.py`
