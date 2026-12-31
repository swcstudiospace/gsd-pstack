<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/21)","sourcesHash":"785136cb0a785e85a61442bae9f95829b0d6d4c92cafcb1603303530ed5c2ff9","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/audit_log.py"]} -->
# omp-plugin/scripts (1/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module is a collection of standalone Python scripts in `omp-plugin/scripts/` that implement verification gates, run-record drills, advisor packet assembly, audit logging, and host-hook integration for coding agents.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; its CLI is `run [--records-dir PATH]` or `--self-test`. It composes sibling primitives rather than defining its own record or verdict logic.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`, called via `--briefing-file`, briefing flags, `--verdict-file`, `--repo`, and `--out`.
- `omp-plugin/scripts/agent_live.py` exports no `__all__`; its entry points are `handle` and `main`, invoked by host hooks as `agent_live.py <​surface> start|turn|tool|listen|stop|end [--format text]` with a JSON envelope on stdin.
- `omp-plugin/scripts/agent_live_install.py` provides `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, `InstallError`, and `main`, with `--write` or `--remove` for `claude-code`, `codex`, and `omp`.
- `omp-plugin/scripts/agentic_verify.py` provides `VerifyError`, `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main` with `init|begin|verify|record|gate|resume|state|digest` subcommands.
- `omp-plugin/scripts/ai_spec_check.py` provides `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main` via `--repo`, `--spec`, `--eval-review`, and `--self-test`.
- `omp-plugin/scripts/audit_log.py` provides `AuditError`, `log_path`, `head_path`, `read_entries`, `append_entry`, `verify_log`, `export_role`, `views_disjoint`, and `main` with `append|export|verify` subcommands.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py`: `run_drills` writes `records_dir/drills.json` with sorted keys and returns the same payload; `drills_ok` is true only when the failing-workbook case is blocked with a non-empty error, the killed-run case resumes and ends `done`, and the stalled-loop case reports `escalated_hitl` with iteration evidence. Unknown or duplicate run state advances to the next `-N` suffix or raises `DrillError` after 99 attempts.
- `omp-plugin/scripts/advisor_packet.py`: `validate_briefing` and `validate_verdict` reject unknown keys and require non-empty fields; `assemble_packet` drops any verdict to `null` and records `advisor/evidence-missing` when evidence refs are missing or the list is empty. Exit codes are 0 for complete, 1 for findings, and 2 for malformed input with an error object on stderr.
- `omp-plugin/scripts/agent_live.py`: `main` always returns 0; invalid surface/event prints usage to stderr and returns 0. It caps stdin at `MAX_ENVELOPE_BYTES`, throttles `tool` events to `TOOL_INTERVAL_S`, de-duplicates delivered directives via a locked `.delivered` file, and `mark_read` is bounded by `MARK_READ_BUDGET_S`.
- `omp-plugin/scripts/agent_live_install.py`: without `--write` it reports intent only; `replace_file` refuses symlinks, preserves mode, and keeps a `BACKUP_SUFFIX` copy; `merge` is idempotent and raises `InstallError` for non-object hooks. Exit 2 on usage errors, 1 if any surface fails.
- `omp-plugin/scripts/agentic_verify.py`: state moves only `not_started -> in_progress -> verifying -> complete`, with `blocked_hitl` and `verification_failed` as side states; `resume` returns side states to `verifying`. `record_evidence` refuses self-assertion by the executor, enforces verifier-kind match, and escalates non-transient failures to one batched HITL question. `gate` requires a passing record whose `phase_digest` equals the current digest for every fatal claim; non-fatal gaps yield `partial`. Exit codes are 0, 1, 2, 3, and 5.
- `omp-plugin/scripts/ai_spec_check.py`: a section counts as present only when a matching heading has a non-empty body; claims are `CLM-N` in document order. `implemented-and-evidenced` is emitted only with a resolvable `evidence_path` from the matched row's Finding cell. Exit 1 for missing spec, 2 for an unreadable supplied eval review, 0 otherwise.
- `omp-plugin/scripts/audit_log.py`: entries are chained by `prev_digest` from `GENESIS` and HMAC-signed; `verify_log` checks the whole chain against a signed `head.json` anchor and returns verified false for absent, truncated, corrupt, or mismatched logs unless `allow_empty` is set. `export_role` projects disjoint field sets beyond `seq`/`run_id` and raises `ValueError` for unknown roles.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads siblings by path at import: `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` from the same directory, reusing already-loaded modules to preserve class identity, and reads the registry via `workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/agent_live.py` imports `fsio` and `duet_steer` (`Steer`, `BridgeError`, `NAME_RE`, `SURFACE_RE`, `private_dirs`, `repo_slug`) and delegates all server calls to the `Steer` object; it never reads the surface token file.
- `omp-plugin/scripts/agent_live_install.py` imports `fsio`, writes host hook files under the user's home (`.claude/settings.json`, `.codex/hooks.json`, `.omp/agent/extensions/substrate-live.ts`), and substitutes the absolute path of `agent_live.py` into the extension template.
- `omp-plugin/scripts/agentic_verify.py` imports `fsio` for locking and atomic writes, reads `.planning/phases/<​phase>/CONTEXT.md` and `PLAN*` files via `compute_digest`, and stores state at `.gsd/_verify/<​phase>.json`.
- `omp-plugin/scripts/audit_log.py` loads `record_signing.py` as a sibling, stores the log at `.gsd/_audit/audit.jsonl` with `head.json` beside it, and performs all reads and writes through an anchored directory fd with `O_NOFOLLOW`.
- `omp-plugin/scripts/advisor_packet.py` and `omp-plugin/scripts/ai_spec_check.py` depend only on the standard library and files under the supplied `--repo`; both produce deterministic sorted-key JSON with no timestamps.

## Review notes

- When changing `omp-plugin/scripts/adversarial_drills.py`, check that sibling loading still raises `DrillError` on missing files and that `drills.json` remains byte-identical across two fresh runs with the same injected `now`.
- When changing `omp-plugin/scripts/advisor_packet.py`, confirm dangling or empty evidence still drops the verdict and returns exit 1 rather than emitting a partial approval.
- When changing `omp-plugin/scripts/agent_live.py`, confirm `main` still never returns non-zero, that delivered de-duplication survives concurrent hooks, and that `others` failure does not suppress already-rendered directives.
- When changing `omp-plugin/scripts/agent_live_install.py`, verify dry-run writes nothing, `--remove` on a missing file is a no-op report, and a non-owned OMP extension file is refused.
- When changing `omp-plugin/scripts/agentic_verify.py`, verify `gate` after `resume` re-evaluates against the current digest, that locked transitions never call another locked step, and that `_serialized` wrappers keep their `(repo, phase_key, ...)` arity.
- When changing `omp-plugin/scripts/ai_spec_check.py`, check `_match_row` priority (exact, head-segment, longest substring) and that `evidence_path` appears only on `implemented-and-evidenced` claims.
- When changing `omp-plugin/scripts/audit_log.py`, verify appends still recompute the full chain before extending, that a tail ahead of the anchor is repaired only when every later entry verifies, and that symlinked `.gsd`, `_audit`, log, or anchor paths raise `AuditError` before mutation.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/adversarial_drills.py`
- `omp-plugin/scripts/advisor_packet.py`
- `omp-plugin/scripts/agent_live.py`
- `omp-plugin/scripts/agent_live_install.py`
- `omp-plugin/scripts/agentic_verify.py`
- `omp-plugin/scripts/ai_spec_check.py`
- `omp-plugin/scripts/audit_log.py`
