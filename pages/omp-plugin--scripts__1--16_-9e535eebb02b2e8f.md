<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/16)","sourcesHash":"054010ca0e02805d95c447af674090e2136dc16f0c4bb5bb8535053fa87793c3","sourceSha":"de8fe85382f44fefb2612db7146428a863580522","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py","omp-plugin/scripts/budget_schedule.py"]} -->
# omp-plugin/scripts (1/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory contains standalone Python scripts for verification gates, evidence checks, run-record drills, advisor packets, agent steering hooks, and scheduling decisions under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; CLI is `run [--records-dir PATH]` or `--self-test`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`; input is `--briefing-file` or briefing flags, with optional `--verdict-file`, `--repo`, and `--out`.
- `omp-plugin/scripts/agent_live.py` exports `state_root`, `task_id`, `due`, `stamp_beat`, `clean`, `render`, `undelivered`, `handle`, and `main`; CLI is `<​surface> start|turn|tool|end [--format text]`, reading a JSON envelope from stdin.
- `omp-plugin/scripts/agent_live_install.py` exports `InstallError`, `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, and `main`; CLI is `[--write|--remove] [claude-code|codex|omp]...`.
- `omp-plugin/scripts/agentic_verify.py` exports `VerifyError`, `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main`; CLI subcommands are `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, and `digest`.
- `omp-plugin/scripts/ai_spec_check.py` exports `REQUIRED_SECTIONS`, `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main`; CLI takes `--repo`, `--spec`, and optional `--eval-review`.
- `omp-plugin/scripts/bench_claim_check.py` exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, and `main`; CLI requires `--claims` and `--root`.
- `omp-plugin/scripts/blast_radius_scan.py` exports `scan_tree`, `read_changed`, and `main`; CLI requires `--root` and `--changed`.
- `omp-plugin/scripts/budget_schedule.py` exports `decide`, `record_deferral`, `schedule`, `self_test`, and `main`; CLI takes `--request` plus `--coefficients` or `--history`, with optional `--deferrals`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py` raises `DrillError` when a sibling file, registry JSON, the `ralph-exec` entry, workbooks, or a free run id in suffixes 1–99 is unavailable; `run_drills` writes `records_dir/drills.json` and returns the same payload. `drills_ok` requires exactly three cases with `blocked is True`, `resumed is True`, `final_state == "done"`, and `status == "escalated_hitl"`.
- `omp-plugin/scripts/advisor_packet.py` rejects unknown briefing or verdict keys and invalid required fields with `ValueError`. Missing or empty evidence refs set `verdict` to `None`, append an `advisor/evidence-missing` finding, and make `main` return 1; malformed input returns 2.
- `omp-plugin/scripts/agent_live.py` returns 0 for usage errors, non-object envelopes, missing session ids, and exceptions caught in `main`. `tool` handling is throttled by a 60-second beat file; delivered directive ids are persisted under a locked file before `render` output is returned.
- `omp-plugin/scripts/agent_live_install.py` returns 2 for invalid flags or surfaces and 1 if any surface raises `InstallError` or `OSError`. Without `--write` or `--remove`, JSON hosts only report the planned change; `merge` removes hooks matching any checkout's `agent_live.py` for the same surface and event.
- `omp-plugin/scripts/agentic_verify.py` validates phase and milestone keys, claim fields, budgets, artifact refs, and digests before writing state. `record_evidence` rejects verifier identity equal to executor identity, mismatched verifier kind, and phases not in `verifying`; `gate` sets `complete` only when every fatal claim has passing evidence on the current digest, otherwise `verification_failed` or `blocked_hitl`.
- `omp-plugin/scripts/ai_spec_check.py` returns exit 1 with an absent-spec report when the spec is missing or unreadable, and exit 2 when an existing eval review cannot be read. A claim receives `evidence_path` only in the `implemented-and-evidenced` branch.
- `omp-plugin/scripts/bench_claim_check.py` marks a claim `unproven` when evidence is absent, missing, or resolves outside `--root`; `main` returns 1 for any unproven claim and 2 for usage or malformed input.
- `omp-plugin/scripts/blast_radius_scan.py` emits findings for `changed_absent`, `dangling_ref`, `empty_changed`, and `unreadable_file`; `main` returns 1 when findings exist and 2 for missing or unreadable required inputs. Changed files themselves are depth 0 and are excluded from `affected`.
- `omp-plugin/scripts/budget_schedule.py` returns `scheduled` when forecast is less than or equal to budget and `deferred` otherwise; `schedule` appends a deferral record only for deferred decisions when a deferrals path is supplied. `main` returns 0 for either decision and 2 when request or model inputs are missing.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by path, reusing an already-loaded module for the same resolved file when it exposes the required callables.
- `omp-plugin/scripts/agent_live.py` imports sibling `fsio` and `duet_steer`, constructs `Steer.bound(...)`, and stores state under `SUBSTRATE_STEER_STATE` or `~/.local/state/substrate/live/<​surface>`.
- `omp-plugin/scripts/agent_live_install.py` imports sibling `fsio`, writes hooks into `~/.claude/settings.json` and `~/.codex/hooks.json`, and writes the OMP extension to `~/.omp/agent/extensions/substrate-live.ts` from `extensions/substrate-live.ts`.
- `omp-plugin/scripts/agentic_verify.py` imports sibling `fsio`, stores state at `<​repo>/.gsd/_verify/<​phase_key>.json`, and computes digests from `.planning/phases/<​phase_key>/CONTEXT.md`, `PLAN*` files, and changed files.
- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports sibling `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- The remaining scripts use repository-relative file inputs: registry JSON via `workbook_verifier.DEFAULT_REGISTRY` in `omp-plugin/scripts/adversarial_drills.py`, evidence refs under `--repo` in `omp-plugin/scripts/advisor_packet.py`, spec and review paths under `--repo` in `omp-plugin/scripts/ai_spec_check.py`, evidence under `--root` in `omp-plugin/scripts/bench_claim_check.py`, and the scanned tree under `--root` in `omp-plugin/scripts/blast_radius_scan.py`.

## Review notes

- Check sibling loading and class identity in `omp-plugin/scripts/adversarial_drills.py`, especially `VerdictError` reuse and duplicate-run suffix handling.
- Check any change to digest inputs in `omp-plugin/scripts/agentic_verify.py`, because evidence is filtered by current `phase_digest` in both `gate` and `get_status`.
- Check lock scope in `omp-plugin/scripts/agentic_verify.py` and `omp-plugin/scripts/agent_live.py`: wrapped state transitions are documented in code as non-reentrant, and the delivered-ids lock file is not unlinked on `end`.
- Check path containment in `omp-plugin/scripts/bench_claim_check.py`, `omp-plugin/scripts/ai_spec_check.py`, and `omp-plugin/scripts/blast_radius_scan.py`, including absolute paths, `..` segments, and longest-suffix text matches.
- Check exit-code changes against callers: several scripts distinguish findings from usage errors, while `omp-plugin/scripts/agent_live.py` catches exceptions in `main` and still returns 0.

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
