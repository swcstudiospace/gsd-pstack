<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/18)","sourcesHash":"bd6fd6cb48cc4c7cf3a820016eec8fe84e0f11d175038d09a290bf3c14a9dc5a","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py"]} -->
# omp-plugin/scripts (1/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone, mostly stdlib-only Python scripts for verification gates, evidence checking, run-record drills, and Substrate live-session hooks, each runnable as a CLI and via `--self-test`.

## Interface

- `omp-plugin/scripts/adversarial_drills.py`: exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, `main` via `__all__`; CLI `run [--records-dir PATH]` or `--self-test`. Called only from its `__main__` guard in the source shown.
- `omp-plugin/scripts/advisor_packet.py`: exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, `main`; CLI takes `--briefing-file` or `--decision-point`/`--evidence-ref`/`--open-option`/`--done-claim`, plus `--verdict-file`, `--repo`, `--out`, `--self-test`.
- `omp-plugin/scripts/agent_live.py`: exports `handle`, `main` and helpers such as `state_root`, `task_id`, `due`, `render`, `queued_directives`, `listen`, `others`, `stop`; CLI is `agent_live.py <​surface> start|turn|tool|listen|stop|end [--format text]`, with the host envelope (`session_id`, `cwd`, `hook_event_name`) read from stdin.
- `omp-plugin/scripts/agent_live_install.py`: exports `command`, `is_ours`, `merge`, `replace_file`, `install_json`, `install_omp`, `main`, `InstallError`; CLI `[--write|--remove] [claude-code|codex|omp]`.
- `omp-plugin/scripts/agentic_verify.py`: exports `VerifyError`, `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, `main`; CLI subcommands `init`, `begin`, `verify`, `record`, `gate`, `resume`, `state`, `digest`, plus `--self-test`.
- `omp-plugin/scripts/ai_spec_check.py`: exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, `main`; CLI `--repo`, `--spec`, `--eval-review`, `--self-test`.
- `omp-plugin/scripts/bench_claim_check.py`: exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, `main`; CLI `--claims`, `--root`, `--self-test`.
- `omp-plugin/scripts/blast_radius_scan.py`: exports `scan_tree`, `read_changed`, `main`; CLI `--root`, `--changed`, `--self-test`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py`: `run_drills` writes `records_dir/drills.json` with sorted keys and no timestamps of its own, forwards injected `now` only to `run_record`, and creates runs only under `records_dir/runs`. `drills_ok` requires exactly the three cases with `blocked is True` plus a non-empty error, `resumed is True` plus `final_state == "done"`, and `status == "escalated_hitl"` with iteration evidence. Exit codes are 0, 1, or 2 for success, drill failure, or usage error.
- `omp-plugin/scripts/advisor_packet.py`: `validate_briefing` requires a non-empty `decision_point` and a list of non-empty `evidence_refs`, rejects unknown keys, and defaults `open_options` to `[]` and `done_claim` to `""`. `assemble_packet` drops any verdict to `null` and records `advisor/evidence-missing` when refs are missing or the list is empty; `main` exits 1 when findings exist, 2 on `OSError`/`ValueError` with an error object on stderr.
- `omp-plugin/scripts/agent_live.py`: `main` catches all exceptions, reports one line on stderr, and always returns 0; stdout carries only rendered directives or the `stop` reply. `handle` returns silently without a non-empty string `session_id`, throttles `tool` via `due` at `TOOL_INTERVAL_S = 60`, skips `stop` when `stop_hook_active` is set, and bounds stdin to `MAX_ENVELOPE_BYTES` and directive bodies to `MAX_BODY_CHARS` with control characters replaced.
- `omp-plugin/scripts/agent_live_install.py`: without `--write` or `--remove`, `install_json` and `install_omp` only report what would change. `replace_file` refuses symlinks, backs up the previous file with `BACKUP_SUFFIX`, and preserves its mode; `install_json` raises `InstallError` on invalid JSON without changing anything, and `install_omp` refuses a file lacking `MARKER`.
- `omp-plugin/scripts/agentic_verify.py`: `init_phase` validates phase/milestone key patterns, executor identity, budget 1..10, and claims via `validate_claims`, and refuses to overwrite existing state. `record_evidence` requires status `verifying`, a known claim, a `verifier_kind` matching the claim, and a verifier identity different from `executor_identity`; `fail_transient` retries while `attempt <​ budget`, other non-pass classifications set `blocked_hitl` with one batched HITL question. `gate` counts only evidence whose `phase_digest` equals the current `compute_digest` and whose verifier is not the executor; fatal claims without a pass block completion with exit 5, non-fatal ones are listed as `partial`. Exit codes are 0, 1, 2, 3, and 5.
- `omp-plugin/scripts/ai_spec_check.py`: `build_report` returns exit 1 with `spec_present: false` and no claims when the spec is missing or unreadable, and exit 2 with only an `error` key when an existing eval review cannot be read. A claim gets `evidence_path` only in the `implemented-and-evidenced` case, resolved from the matched row's Finding cell to an existing file under the repo.
- `omp-plugin/scripts/bench_claim_check.py`: `check_claims` marks a claim `unproven` when it has no evidence path, the path does not resolve to a file, or it escapes `--root` after `resolve()`; `main` exits 0, 1, or 2 for all-evidenced, any-unproven, or usage/malformed input, and treats zero claims as a usage error.
- `omp-plugin/scripts/blast_radius_scan.py`: `scan_tree` skips binary files (NUL in the first 8192 bytes) for reference extraction while keeping them as nodes, records `unreadable_file` for non-UTF-8 or unreadable files, `changed_absent` for changed paths not in the tree, `dangling_ref` for unresolved quoted-relative or Python imports, and `empty_changed` for an empty changed list. Output is sorted and deterministic; exit is 1 when findings exist, 2 on usage errors.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by path via `_load_sibling`, reusing an already-loaded module for the same file when it exposes the required callables, and reads the registry at `_workbook_verifier.DEFAULT_REGISTRY`. It writes evidence bytes to a `tempfile.TemporaryDirectory` kept alive across all three drills.
- `omp-plugin/scripts/agent_live.py` and `omp-plugin/scripts/agent_live_install.py` prepend their own directory to `sys.path` and import sibling `fsio`; `omp-plugin/scripts/agent_live.py` also imports `NAME_RE`, `SURFACE_RE`, `BridgeError`, `Steer`, `private_dirs`, and `repo_slug` from `duet_steer`, and calls the substrate CLI only through `Steer`. The token file is never read in `omp-plugin/scripts/agent_live.py`; `Steer` is constructed with the surface's state root.
- `omp-plugin/scripts/agent_live_install.py` writes to `~/.claude/settings.json`, `~/.codex/hooks.json`, or `~/.omp/agent/extensions/substrate-live.ts`, substituting `PLACEHOLDER` in the sibling `extensions/substrate-live.ts` template with the resolved `agent_live.py` path.
- `omp-plugin/scripts/agentic_verify.py` imports sibling `fsio` for locking and atomic writes, stores state at `<​repo>/.gsd/_verify/<​phase_key>.json` with a sibling `.lock` file, and reads `.planning/phases/<​phase_key>/CONTEXT.md` and `PLAN*` files for `compute_digest`. Its default `--repo` is two directories above the script.
- `omp-plugin/scripts/advisor_packet.py`, `omp-plugin/scripts/ai_spec_check.py`, `omp-plugin/scripts/bench_claim_check.py`, and `omp-plugin/scripts/blast_radius_scan.py` depend only on the standard library, the filesystem under `--repo`/`--root`, and `subprocess` invocations of themselves in their self-tests. `omp-plugin/scripts/blast_radius_scan.py` skips `.git`, `node_modules`, `.venv`, `dist`, `build`, and similar directories in `SKIP_DIRS` while walking the tree.

## Review notes

- Check exit-code changes against each script's documented mapping, especially `omp-plugin/scripts/agentic_verify.py` (0/1/2/3/5) and the 0/1/2 split in `omp-plugin/scripts/advisor_packet.py`, `omp-plugin/scripts/ai_spec_check.py`, `omp-plugin/scripts/bench_claim_check.py`, and `omp-plugin/scripts/blast_radius_scan.py`.
- In `omp-plugin/scripts/agent_live.py`, verify any change to `remember`, `undelivered`, `mark_read`, or the `.delivered.lock` handling preserves at-most-once delivery and the check that `steer.usable(task)` still matches the session before recording or announcing.
- In `omp-plugin/scripts/agentic_verify.py`, verify `_serialized` wrappers still hold the flock for the whole read-modify-write and that wrapped functions do not call other wrapped functions, since the lock is not reentrant.
- In `omp-plugin/scripts/adversarial_drills.py`, verify `_load_sibling` still reuses a loaded module with matching `__file__` before loading fresh, so `VerdictError` identity matches callers, and that `_running_record` still goes through `create_run`/`transition`/`save_run` only.
- In `omp-plugin/scripts/agent_live_install.py`, verify `merge` and `is_ours` still match hooks from any checkout by script basename, surface, and event, and that `replace_file` backup and mode behaviour is unchanged.
- For the read-only checkers, verify output remains sorted and timestamp-free, and that evidence resolution in `omp-plugin/scripts/ai_spec_check.py` (`_resolve_evidence`) and `omp-plugin/scripts/bench_claim_check.py` (`_evidenced`) still requires an existing file under the repo/root.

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
