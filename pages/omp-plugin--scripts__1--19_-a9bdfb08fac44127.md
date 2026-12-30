<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/19)","sourcesHash":"bd6fd6cb48cc4c7cf3a820016eec8fe84e0f11d175038d09a290bf3c14a9dc5a","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py"]} -->
# omp-plugin/scripts (1/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains standalone Python scripts in `omp-plugin/scripts` that implement verification gates, evidence checks, and agent-session hooks, each runnable as a command-line tool with a built-in self-test.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; its CLI provides `run --records-dir PATH` and `--self-test`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, and `assemble_packet`; `main` accepts briefing files, verdict files, or individual briefing flags.
- `omp-plugin/scripts/agent_live.py` exports `handle`, `listen`, `stop`, `others`, `render`, `queued_directives`, `undelivered`, `mark_read`, and `main`; `main` takes `<​surface> start|turn|tool|listen|stop|end` with an optional `--format text`.
- `omp-plugin/scripts/agent_live_install.py` exports `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, and `main`; `main` accepts `--write` or `--remove` with optional surface names.
- `omp-plugin/scripts/agentic_verify.py` exports `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, and `get_status`; its CLI provides `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, and `digest` subcommands.
- `omp-plugin/scripts/ai_spec_check.py` exports `section_report`, `claim_texts`, `parse_eval_review`, and `build_report`; `main` accepts `--repo`, `--spec`, and `--eval-review`.
- `omp-plugin/scripts/bench_claim_check.py` exports `parse_claims_text`, `parse_claims_json`, `load_claims`, and `check_claims`; `main` requires `--root` and `--claims`.
- `omp-plugin/scripts/blast_radius_scan.py` exports `scan_tree` and `read_changed`; `main` requires `--root` and `--changed`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py`: `run_drills` writes `drills.json` with sorted keys and no timestamps of its own; `drills_ok` returns true only when the failing-workbook case is blocked with a non-empty error, the killed-run case resumed and reached `done`, and the stalled-loop case reached `escalated_hitl` with iteration evidence. Missing sibling files or an unreadable registry raise `DrillError`.
- `omp-plugin/scripts/advisor_packet.py`: `validate_briefing` and `validate_verdict` reject unknown keys and empty required strings. `assemble_packet` drops a supplied verdict to `null` and records an `advisor/evidence-missing` finding when any evidence ref does not resolve or the list is empty; `main` exits 1 in that case, 2 on malformed input, and 0 otherwise.
- `omp-plugin/scripts/agent_live.py`: `main` catches all exceptions from `handle` and returns 0; usage errors also return 0. `handle` returns without acting when `session_id` is missing or empty, and `stop` is skipped when `stop_hook_active` is set.
- `omp-plugin/scripts/agent_live_install.py`: `merge` raises `InstallError` when `hooks` or a hook group has the wrong type; `replace_file` raises `InstallError` for symlinks. `install_omp` raises `InstallError` when the target exists without its marker or the template lacks its placeholder. Without `--write` or `--remove`, no files are written.
- `omp-plugin/scripts/agentic_verify.py`: `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, and `gate` return `(exit_code, payload)` pairs using codes 0, 1, 2, 3, and 5. `record_evidence` refuses a verifier identity equal to the stored executor identity, requires status `verifying`, and escalates non-pass classifications to `blocked_hitl` except transient failures below budget, which set `retry`. `gate` counts only evidence whose `phase_digest` equals the current digest and whose verifier differs from the executor; fatal claims without a passing record block completion, non-fatal ones are listed as `partial`. Mutating transitions except `init_phase` run under an exclusive file lock via the `_serialized` decorator.
- `omp-plugin/scripts/ai_spec_check.py`: `build_report` returns exit 1 and an all-absent report when the spec file is missing or unreadable, and exit 2 when an existing eval review cannot be read. A claim is `implemented-and-evidenced` only when its matched review row is covered and a path token from that row's finding cell resolves to an existing file under the repo; `evidence_path` is set only in that case.
- `omp-plugin/scripts/bench_claim_check.py`: `check_claims` marks a claim `evidenced` only when its evidence path resolves to an existing file under the resolved root; missing, absent, or out-of-root paths are `unproven`. `main` exits 2 for missing inputs, malformed JSON, or a claims file with no claims.
- `omp-plugin/scripts/blast_radius_scan.py`: `scan_tree` records `changed_absent`, `dangling_ref`, `empty_changed`, and `unreadable_file` findings; `main` exits 1 when findings exist and 2 for usage errors. Files containing a NUL byte in their first 8192 bytes are graph nodes with no extracted references.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` from its own directory by path via `_load_sibling`, reusing an already-loaded module for the same file when it exposes the required callables, and reads the registry at `workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/agent_live.py` and `omp-plugin/scripts/agent_live_install.py` insert their own directory into `sys.path` and import sibling modules `fsio` and, for the former, `duet_steer`. `omp-plugin/scripts/agentic_verify.py` also imports `fsio`.
- The remaining scripts import only the standard library. File access is concentrated in `run_record`-mediated run records, `.gsd/_verify/<​phase_key>.json` state files, hook configuration under the user's home directory, and the various input and output JSON files named on each command line.

## Review notes

- Check changes to exit codes and payload shapes together, since `main` functions and callers branch on both.
- Check that any new evidence or verdict path is still gated on file existence and, where the code requires it, on staying under a root.
- Check lock usage around read-modify-write sequences in `omp-plugin/scripts/agentic_verify.py` and `omp-plugin/scripts/agent_live.py`, and that new state fields are added to the required-key checks in `load_state`.
- Check that sibling loading in `omp-plugin/scripts/adversarial_drills.py` still matches modules by resolved file path before loading a fresh copy.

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
