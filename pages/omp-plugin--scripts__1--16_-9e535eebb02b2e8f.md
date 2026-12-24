<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/16)","sourcesHash":"8955a2639fdb80084e8d9a69667d5dd34ef814ea9e3c5647f7b1984eb4303a8d","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py","omp-plugin/scripts/budget_schedule.py"]} -->
# omp-plugin/scripts (1/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a collection of standalone, stdlib-oriented Python scripts in `omp-plugin/scripts` for verification gates, run-record drills, evidence checking, and agent-session wiring.

## Interface

- `omp-plugin/scripts/adversarial_drills.py`: exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, `main`; CLI is `run [--records-dir PATH]` or `--self-test`.
- `omp-plugin/scripts/advisor_packet.py`: exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, `main`; CLI takes `--briefing-file` or briefing flags, optional `--verdict-file`, `--repo`, `--out`, `--self-test`.
- `omp-plugin/scripts/agent_live.py`: exports `state_root`, `task_id`, `due`, `stamp_beat`, `clean`, `render`, `undelivered`, `handle`, `main`; CLI is `<​surface> start|turn|tool|end [--format text]`, reading a JSON envelope from stdin.
- `omp-plugin/scripts/agent_live_install.py`: exports `InstallError`, `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, `main`; CLI is `[--write|--remove] [claude-code|codex|omp]...`.
- `omp-plugin/scripts/agentic_verify.py`: exports `VerifyError`, `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, `main`; CLI subcommands are `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, `digest`, plus `--self-test`.
- `omp-plugin/scripts/ai_spec_check.py`: exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, `main`; CLI takes `--repo`, `--spec`, `--eval-review`, `--self-test`.
- `omp-plugin/scripts/bench_claim_check.py`: exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, `main`; CLI requires `--claims` and `--root`, plus `--self-test`.
- `omp-plugin/scripts/blast_radius_scan.py`: exports `scan_tree`, `read_changed`, `main`; CLI requires `--root` and `--changed`, plus `--self-test`.
- `omp-plugin/scripts/budget_schedule.py`: exports `decide`, `record_deferral`, `schedule`, `self_test`, `main`; CLI takes `--request` with `--coefficients` or `--history`, optional `--deferrals`, plus `--self-test`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py`: `_load_sibling` raises `DrillError` if a sibling file is missing or unloadable; `drills_ok` returns true only for exactly three results with `blocked is True`, `resumed is True`, `final_state == "done"`, and `status == "escalated_hitl"` with iteration evidence. `run_drills` writes `records_dir/drills.json` with sorted keys.
- `omp-plugin/scripts/advisor_packet.py`: `validate_briefing` and `validate_verdict` raise `ValueError` on non-objects, unknown keys, or empty required strings; `assemble_packet` drops a supplied verdict to `None` and adds `advisor/evidence-missing` when refs are empty or unresolved. `main` returns 2 on `OSError`/`ValueError`, 1 if findings exist, else 0.
- `omp-plugin/scripts/agent_live.py`: `main` returns 0 on invalid arguments and on exceptions caught around handling; `handle` returns `None` without a non-empty string `session_id`, and skips `tool` events before `TOOL_INTERVAL_S` has elapsed since the beat file's mtime.
- `omp-plugin/scripts/agent_live_install.py`: `merge` raises `InstallError` if `hooks` or a hook group is not the expected type; `replace_file` raises `InstallError` for symlinks; without `--write` or `--remove`, JSON hosts only report what would change. `main` returns 2 for unknown flags/surfaces, 1 if any surface fails.
- `omp-plugin/scripts/agentic_verify.py`: `validate_claims` collects findings for unknown keys, missing fields, duplicate ids, invalid enums, and self/unknown `depends_on`; `record_evidence` returns findings when the phase is not `verifying`, the claim is unknown, or `verifier_identity` equals `executor_identity`. `gate` only sets `complete` when every fatal claim has a `pass` record on the current `compute_digest`; non-fatal misses go to `partial`.
- `omp-plugin/scripts/ai_spec_check.py`: `build_report` returns exit 1 with `spec_present: False` and no claims when the spec is missing/unreadable, exit 2 when an existing eval review cannot be read; `evidence_path` is set only for `implemented-and-evidenced` claims resolved under the repo.
- `omp-plugin/scripts/bench_claim_check.py`: `_evidenced` requires the resolved path to stay under the resolved root and be a file; claims without a resolvable path are `unproven`. `main` returns 2 for missing inputs or zero claims, 1 for any `unproven`, else 0.
- `omp-plugin/scripts/blast_radius_scan.py`: `scan_tree` records `changed_absent`, `empty_changed`, `unreadable_file`, and `dangling_ref` findings, computes shortest-path `depth`/`via` by BFS over reverse references, and `main` returns 1 if findings exist, 2 for missing root/changed file.
- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when `forecast <​= budget_seconds`, otherwise `deferred` with forecast, budget, and overage in `reason`; `schedule` appends to the deferral log only for deferred decisions when a path is given.

## Connections

- All files import from the Python standard library; `omp-plugin/scripts/budget_schedule.py` additionally inserts its own directory into `sys.path` and imports `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/adversarial_drills.py` loads `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by path via `_load_sibling`, reuses already-loaded modules matching the same resolved file, reads the registry at `workbook_verifier.DEFAULT_REGISTRY`, and writes run records only through the loaded `run_record` functions.
- `omp-plugin/scripts/agent_live.py` imports `NAME_RE`, `SURFACE_RE`, `BridgeError`, `Steer`, `repo_slug` from `duet_steer`, reads `SUBSTRATE_STEER_STATE`, and writes beat/delivered files under `state_root(surface)`.
- `omp-plugin/scripts/agent_live_install.py` resolves `agent_live.py` and `../extensions/substrate-live.ts` relative to its own file, and reads/writes files under `Path.home()` for `.claude/settings.json`, `.codex/hooks.json`, and `.omp/agent/extensions/substrate-live.ts`.
- `omp-plugin/scripts/agentic_verify.py` reads phase context/plans under `<​repo>/.planning/phases/<​phase_key>` and writes state to `<​repo>/.gsd/_verify/<​phase_key>.json` via a same-directory temp file and `os.replace`.
- `omp-plugin/scripts/ai_spec_check.py`, `omp-plugin/scripts/bench_claim_check.py`, and `omp-plugin/scripts/blast_radius_scan.py` read files under a caller-supplied repo/root and, outside self-test temp directories, write nothing; their self-tests invoke the script itself via `subprocess`.

## Review notes

- Check exit-code changes per file, since meanings differ: 1 is findings in most checkers, blocked in `omp-plugin/scripts/adversarial_drills.py`, and failure in `omp-plugin/scripts/agent_live_install.py`, while `omp-plugin/scripts/agent_live.py` always returns 0 from `main`.
- In `omp-plugin/scripts/adversarial_drills.py`, verify any change to `_running_record` suffix/reuse logic, `del record` handling, and the copy of `completed["verdicts"]` before `transition(..., "done")`, since `drills_ok` and `self_test` assert persisted states and verdict counts.
- In `omp-plugin/scripts/advisor_packet.py` and `omp-plugin/scripts/bench_claim_check.py`, verify path resolution still rejects or drops refs outside the repo/root and that sorted/deduplicated missing-ref output is preserved.
- In `omp-plugin/scripts/agentic_verify.py`, verify `compute_digest` inputs, attempt counting in `record_evidence`, idempotent-pass detection, and that `gate` ignores evidence whose `phase_digest` or `verifier_identity` does not match the current state.
- In `omp-plugin/scripts/agent_live.py`, verify delivered-id persistence, beat-file cleanup on `end`, and control-character/length handling in `clean`; in `omp-plugin/scripts/agent_live_install.py`, verify `is_ours` matching, backup creation in `replace_file`, and idempotence on a second run.
- In `omp-plugin/scripts/blast_radius_scan.py`, verify suffix-matching in `_text_edges`, candidate ordering in `_resolve_relative`/`_module_candidates`, and BFS `via` selection when multiple shortest chains exist.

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
