<!-- openwiki:v1 {"module":"omp-plugin/scripts (1/20)","sourcesHash":"bd6fd6cb48cc4c7cf3a820016eec8fe84e0f11d175038d09a290bf3c14a9dc5a","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/adversarial_drills.py","omp-plugin/scripts/advisor_packet.py","omp-plugin/scripts/agent_live.py","omp-plugin/scripts/agent_live_install.py","omp-plugin/scripts/agentic_verify.py","omp-plugin/scripts/ai_spec_check.py","omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py"]} -->
# omp-plugin/scripts (1/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory contains standalone Python scripts for verification gates, evidence and blast-radius checks, advisor packets, and live agent-session hooks.

## Interface

- `omp-plugin/scripts/adversarial_drills.py` exports `DrillError`, `VerdictError`, `run_drills`, `drills_ok`, `self_test`, and `main`; its CLI provides `run [--records-dir PATH]` and `--self-test`.
- `omp-plugin/scripts/advisor_packet.py` exports `validate_briefing`, `validate_verdict`, `ref_resolves`, `find_missing_refs`, `assemble_packet`, and `main`; its CLI accepts briefing/verdict files or briefing flags, `--repo`, and `--out`.
- `omp-plugin/scripts/agent_live.py` exports `handle` and `main` for the CLI form `<​surface> start|turn|tool|listen|stop|end [--format text]`, reading a JSON envelope from stdin.
- `omp-plugin/scripts/agent_live_install.py` exports `merge`, `install_json`, `install_omp`, `replace_file`, and `main` for `[--write|--remove] [claude-code|codex|omp]`.
- `omp-plugin/scripts/agentic_verify.py` exports `compute_digest`, `validate_claims`, `load_state`, `save_state`, `init_phase`, `begin`, `enter_verification`, `record_evidence`, `resume`, `gate`, `get_status`, and `main` with `init|begin|verify|record|gate|resume|state|digest` subcommands.
- `omp-plugin/scripts/ai_spec_check.py` exports `section_report`, `claim_texts`, `parse_eval_review`, `build_report`, and `main` with `--repo`, `--spec`, and `--eval-review`.
- `omp-plugin/scripts/bench_claim_check.py` exports `parse_claims_text`, `parse_claims_json`, `load_claims`, `check_claims`, and `main` with `--root` and `--claims`.
- `omp-plugin/scripts/blast_radius_scan.py` exports `scan_tree`, `read_changed`, and `main` with `--root` and `--changed`.

## Contracts

- `omp-plugin/scripts/adversarial_drills.py` raises `DrillError` when a sibling file, registry entry, or free run id is unavailable; `drills_ok` requires exactly three cases with the specified blocked, resumed/done, and escalated states.
- `omp-plugin/scripts/advisor_packet.py` rejects non-object briefings/verdicts, unknown keys, empty required strings, and non-string lists; missing or empty evidence sets `verdict` to `null` and adds an `advisor/evidence-missing` finding.
- `omp-plugin/scripts/agent_live.py` returns without output for missing/invalid session ids, throttles `tool` by mtime, suppresses re-blocking when `stop_hook_active` is set, and `main` returns 0 even after exceptions, reporting them on stderr.
- `omp-plugin/scripts/agent_live_install.py` raises `InstallError` for non-object hook structures, invalid JSON, symlinked targets, foreign OMP extensions, and missing template placeholders; dry-run is the default without `--write` or `--remove`.
- `omp-plugin/scripts/agentic_verify.py` validates phase/milestone/claim identifiers, claim keys, budgets, digests, and safe relative paths; `record_evidence` rejects self-asserted verifiers and mismatched verifier kinds, and `gate` only completes when every fatal claim has passing evidence on the current digest.
- `omp-plugin/scripts/ai_spec_check.py` returns exit 1 with an absent-spec report when the spec is missing or unreadable, and exit 2 when an existing eval review cannot be read; `evidence_path` is set only for covered claims with a resolvable file.
- `omp-plugin/scripts/bench_claim_check.py` and `omp-plugin/scripts/blast_radius_scan.py` are read-only outside their self-tests; both return exit 2 for missing inputs, and exit 1 when claims are unproven or scan findings exist.

## Connections

- `omp-plugin/scripts/adversarial_drills.py` loads sibling `run_record.py`, `workbook_verifier.py`, and `loop_wrapper.py` by path via `_load_sibling`, reusing already-loaded modules when file paths and required callables match; it reads the registry at `workbook_verifier.DEFAULT_REGISTRY`.
- `omp-plugin/scripts/agent_live.py` imports sibling `fsio` and `duet_steer`, and calls the substrate CLI through `Steer` methods including `on_session`, `call`, `run`, `open`, `close`, and `mark_read`.
- `omp-plugin/scripts/agent_live_install.py` imports sibling `fsio` and references sibling `agent_live.py` and `extensions/substrate-live.ts`.
- `omp-plugin/scripts/agentic_verify.py` imports sibling `fsio` for locking and atomic writes, storing state under `.gsd/_verify/` with a per-phase lock file.
- The remaining scripts use only the standard library plus filesystem inputs, `tempfile` fixtures, and `subprocess` invocations of themselves in self-tests.

## Review notes

- Check exit-code changes against callers: most scripts use 0/1/2, while `omp-plugin/scripts/agentic_verify.py` also uses 3 for blocked and 5 for verification failure, and `omp-plugin/scripts/agent_live.py` always exits 0 from `main`.
- Check deterministic output: sorted JSON keys, sorted findings/refs/affected lists, and preserved input order where specified.
- Check path handling: repo-relative resolution, rejection of absolute or `..` paths where enforced, and containment under the resolved root in `omp-plugin/scripts/bench_claim_check.py` and `omp-plugin/scripts/ai_spec_check.py`.
- Check concurrency and persistence: `fsio.locked` and `fsio.atomic_write` usage in `omp-plugin/scripts/agent_live.py`, `omp-plugin/scripts/agent_live_install.py`, and `omp-plugin/scripts/agentic_verify.py`, plus delivery de-duplication via `.delivered` files.
- Check that self-tests still cover both passing and failing fixtures, including dangling evidence, missing specs/claims, absent changed paths, and self-asserted evidence.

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
