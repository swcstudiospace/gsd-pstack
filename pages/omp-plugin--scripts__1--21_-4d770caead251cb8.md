<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/21)","sourcesHash":"214c6cd263ec2f01b5595c023368bdb5bc17e3e0ec89370431211a6e7c925e75","sourceSha":"a17aa30c2c13183ca80cc4ef4cfbefe4f8aad48d","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/audit_log.py"]} -->
# omp-plugin/scripts (1/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line tools for run-record drills, advisor packets, live agent-session hooks, verification gates, spec/eval checks, and audit logging.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; its CLI is `run [--records-dir PATH]` or `--self-test`, and `run_drills` is called by both `main` and `self_test`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`; `main` builds packets from `--briefing-file`, `--verdict-file`, or briefing flags, and `_self_test` exercises `assemble_packet` and the CLI via subprocess.
- `omp-plugin/scripts/agent_live.py` exports `handle` and `main` plus helpers such as `state_root`, `task_id`, `render`, `queued_directives`, `remember`, `undelivered`, `mark_read`, `listen`, `others`, and `stop`; `main` dispatches `<​surface> start|turn|tool|listen|stop|end` with an optional `--format text`.
- `omp-plugin/scripts/agent_live_install.py` exports `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, and `main`; `main` applies `--write` or `--remove` for `claude-code`, `codex`, and `omp`.
- `omp-plugin/scripts/agentic_verify.py` exports `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main`; `main` maps the `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, and `digest` subcommands onto those functions.
- `omp-plugin/scripts/ai_spec_check.py` exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main`; `main` calls `build_report` and prints its JSON report.
- `omp-plugin/scripts/audit_log.py` exports `AuditError`, `log_path`, `head_path`, `read_entries`, `append_entry`, `verify_log`, `export_role`, `views_disjoint`, and `main`; `main` maps `append`, `export`, and `verify` subcommands onto them.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py` raises `DrillError` when a sibling file is missing or unloadable, when the registry is unreadable or lacks the `ralph-exec` entry, when discovered workbooks are empty or disagree, or when no free run id exists in suffixes 1–99; `drills_ok` returns true only for exactly three results meeting the per-case field checks, and `run_drills` writes `records_dir/drills.json` with sorted keys and no timestamps of its own.
- `omp-plugin/scripts/advisor_packet.py` rejects unknown briefing or verdict keys and malformed fields with `ValueError`; `assemble_packet` drops a supplied verdict to `null` and records an `advisor/evidence-missing` finding when any evidence ref is missing or the list is empty, and `main` returns 2 with a stderr error object for `OSError`/`ValueError`, 1 when findings exist, and 0 otherwise.
- `omp-plugin/scripts/agent_live.py` returns 0 from `main` even on invalid arguments or exceptions, emits hook JSON or plain text through `emit`, requires a non-empty string `session_id` in `handle`, suppresses `tool` events inside `TOOL_INTERVAL_S`, and suppresses repeat `stop` handling when `stop_hook_active` is set.
- `omp-plugin/scripts/agent_live_install.py` raises `InstallError` when `hooks` is not an object, a hook group is not an array, a target JSON file is invalid or not an object, a write target is a symlink, or the OMP extension lacks its placeholder or is not this extension; dry-run is the default, `--write` and `--remove` are mutually exclusive in effect, and unknown flags or surfaces return 2.
- `omp-plugin/scripts/agentic_verify.py` validates phase and milestone keys, claim shapes, budgets, and changed-file paths; `begin` requires `not_started`, `enter_verification` requires `in_progress`, `record_evidence` requires `verifying` and refuses a verifier identity equal to `executor_identity`, `resume` requires `blocked_hitl` or `verification_failed`, and `gate` returns exit 5 when fatal claims lack passing evidence on the current digest, 3 when `blocked_hitl`, and 0 when complete.
- `omp-plugin/scripts/ai_spec_check.py` returns exit 1 with an absent-spec report when the spec is missing or unreadable, exit 2 with an error object when an existing eval review cannot be read, and otherwise reports claims as `unchecked`, `missing`, `implemented-unproven`, or `implemented-and-evidenced`, with `evidence_path` present only in the last case.
- `omp-plugin/scripts/audit_log.py` raises `AuditError` on corrupt log lines, symlinked audit paths, unverifiable existing chains, missing or mismatched head anchors, or truncated logs; `verify_log` reports an absent log as unverified unless `allow_empty` is set, and an external `expected_seq`/`expected_digest` pin overrides `allow_empty`; `export_role` raises `ValueError` for unknown roles.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` from its own directory at import time, reusing an already-loaded module for the same file when it provides the required callables, and reads the registry at `_workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/advisor_packet.py` depends only on the standard library and the filesystem under `--repo` for evidence resolution.
- `omp-plugin/scripts/agent_live.py` inserts its own directory into `sys.path`, imports `fsio` and `duet_steer` (`Steer`, `BridgeError`, `NAME_RE`, `SURFACE_RE`, `private_dirs`, `repo_slug`), reads the host envelope from stdin, and stores state under `SUBSTRATE_STEER_STATE` or `~/.local/state/substrate/live/<​surface>`.
- `omp-plugin/scripts/agent_live_install.py` imports `fsio`, reads the sibling `agent_live.py` path and the parent `extensions/substrate-live.ts` template, and writes under the user's home (`.claude/settings.json`, `.codex/hooks.json`, `.omp/agent/extensions/substrate-live.ts`).
- `omp-plugin/scripts/agentic_verify.py` imports `fsio` for locking and atomic writes, stores state at `<​repo>/.gsd/_verify/<​phase_key>.json` with a sibling `.lock`, and computes digests from `.planning/phases/<​phase_key>/CONTEXT.md` and `PLAN*` files.
- `omp-plugin/scripts/ai_spec_check.py` depends only on the standard library and files under `--repo`.
- `omp-plugin/scripts/audit_log.py` loads the sibling `record_signing.py` at import time, stores data at `<​root>/.gsd/_audit/audit.jsonl` and `head.json`, and uses `fcntl` flock through an anchored directory file descriptor.

## Review notes

- Check sibling-loading changes in `omp-plugin/scripts/adversarial_drills.py` and `omp-plugin/scripts/audit_log.py` for class-identity and missing-file behaviour, since both load neighbouring modules by path at import time.
- Check exit-code changes per file separately: `agent_live.py` always exits 0, `advisor_packet.py` and `audit_log.py` distinguish refusal from usage, and `agentic_verify.py` uses 0/1/2/3/5 for distinct gate outcomes.
- Check output discipline in `agent_live.py`: hook stdout carries only directives or the stop reply, diagnostics go to stderr, and `remember`/`mark_read` ordering determines at-most-once delivery.
- Check deterministic-output changes in `advisor_packet.py`, `adversarial_drills.py`, and `ai_spec_check.py`: sorted keys, preserved list order, and no timestamps.
- Check state-transition edits in `agentic_verify.py` against every caller of `_serialized`, since wrapped steps must not call other wrapped steps or `init_phase` under the same flock.
- Check symlink, locking, and atomic-write paths in `audit_log.py` and `agent_live_install.py` together with `fsio`, since both refuse or replace files based on those primitives.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/adversarial_drills.py`
- `omp-plugin/scripts/advisor_packet.py`
- `omp-plugin/scripts/agent_live.py`
- `omp-plugin/scripts/agent_live_install.py`
- `omp-plugin/scripts/agentic_verify.py`
- `omp-plugin/scripts/ai_spec_check.py`
- `omp-plugin/scripts/audit_log.py`
