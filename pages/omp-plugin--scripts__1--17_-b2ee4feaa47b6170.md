<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/17)","sourcesHash":"bd6fd6cb48cc4c7cf3a820016eec8fe84e0f11d175038d09a290bf3c14a9dc5a","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py"]} -->
# omp-plugin/scripts (1/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python CLI scripts for verification gates, evidence checks, advisor packets, and Substrate live-session hooks under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; its CLI offers `run [--records-dir PATH]` and `--self-test`, and `run_drills` writes `records_dir/drills.json`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`; `main` builds a packet from `--briefing-file` or briefing flags plus optional `--verdict-file`.
- `omp-plugin/scripts/agent_live.py` exports `handle`, `listen`, `stop`, `others`, `render`, `queued_directives`, `undelivered`, `mark_read`, `state_root`, `task_id`, `due`, `stamp_beat`, and `main`; host hooks invoke it as `agent_live.py <​surface> start|turn|tool|listen|stop|end [--format text]` with a JSON envelope on stdin.
- `omp-plugin/scripts/agent_live_install.py` exports `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, and `main`; its CLI accepts `--write` or `--remove` and optional surface names.
- `omp-plugin/scripts/agentic_verify.py` exports `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main`; its CLI offers `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, `digest`, and `--self-test`.
- `omp-plugin/scripts/ai_spec_check.py` exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main`; its CLI accepts `--repo`, `--spec`, `--eval-review`, and `--self-test`.
- `omp-plugin/scripts/bench_claim_check.py` exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, and `main`; its CLI requires `--claims` and `--root` unless `--self-test` is given.
- `omp-plugin/scripts/blast_radius_scan.py` exports `scan_tree`, `read_changed`, and `main`; its CLI requires `--root` and `--changed` unless `--self-test` is given.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py` raises `DrillError` when a sibling file, registry, or free run id is unavailable; `drills_ok` returns true only for exactly three cases with `blocked`, `resumed`/`done`, and `escalated_hitl` outcomes as coded.
- `omp-plugin/scripts/advisor_packet.py` rejects unknown briefing or verdict keys and empty required strings; missing or empty evidence drops any verdict to `null`, records `advisor/evidence-missing`, and exits 1, while malformed input exits 2 with no packet on stdout.
- `omp-plugin/scripts/agent_live.py` catches exceptions in `main`, reports one line on stderr, and returns 0; invalid surface or event also returns 0 after printing usage to stderr.
- `omp-plugin/scripts/agent_live_install.py` raises `InstallError` for non-object hooks, non-array hook groups, invalid JSON, symlink targets, foreign extension files, and missing template placeholders; usage errors return 2 and per-surface failures return 1.
- `omp-plugin/scripts/agentic_verify.py` rejects unknown claim keys, duplicate claim ids, invalid digests, absolute or `..` changed paths, self-verification, and wrong verifier kinds; exits are 0, 1, 2, 3 for `blocked_hitl`, and 5 when fatal claims lack passing evidence on the current digest.
- `omp-plugin/scripts/ai_spec_check.py` returns exit 1 for a missing or unreadable spec, 2 for an unreadable supplied eval review, and adds `evidence_path` only when the matched claim status is `implemented-and-evidenced`.
- `omp-plugin/scripts/bench_claim_check.py` marks claims `unproven` when evidence is absent, missing, or resolves outside `--root`; exits are 0 when all are evidenced, 1 when any are unproven, and 2 for usage or malformed input.
- `omp-plugin/scripts/blast_radius_scan.py` records `changed_absent`, `dangling_ref`, `empty_changed`, and `unreadable_file` findings; exits are 0 with no findings, 1 with findings, and 2 for usage errors.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by path and reads the registry at `workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/agent_live.py` and `omp-plugin/scripts/agentic_verify.py` import sibling `fsio`; `omp-plugin/scripts/agent_live.py` also imports `duet_steer` and drives the substrate CLI through `Steer`.
- `omp-plugin/scripts/agent_live_install.py` imports `fsio`, writes hook entries for `.claude/settings.json` and `.codex/hooks.json`, and expands the sibling extension template under `extensions/substrate-live.ts`.
- The remaining scripts shown use only the standard library and filesystem inputs; `omp-plugin/scripts/agentic_verify.py` stores state under `.gsd/_verify` with a sibling lock file.

## Review notes

- Check deterministic output: sorted JSON keys, preserved list order where coded, and no timestamps except fields explicitly set from `now` or `_now()`.
- Check identity-sensitive loading in `omp-plugin/scripts/adversarial_drills.py`, since `_load_sibling` reuses an already-loaded module for the same resolved path before loading fresh.
- Check locking and single-delivery bookkeeping in `omp-plugin/scripts/agent_live.py`, especially `.delivered` updates, `.others` writes, beat stamps, and the `stop` path.
- Check digest and containment logic in `omp-plugin/scripts/agentic_verify.py`, `omp-plugin/scripts/bench_claim_check.py`, and `omp-plugin/scripts/blast_radius_scan.py` when path handling, suffix candidates, or reference extraction change.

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
