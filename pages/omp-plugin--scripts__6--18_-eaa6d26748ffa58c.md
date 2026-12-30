<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/18)","sourcesHash":"639d80cbf2d5ceaccaeb5e732100446849234b0a78a0530f8a35513251cb39aa","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (6/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the command-line dispatch, tracing, inventory, and Duet-bridge tooling that binds fan-out units to recorded runs and verifies the resulting evidence.

## Interface

- `omp-plugin/scripts/fanout_dispatch.py` exports `plan`, `dispatch`, `join`, `validate_assignment`, `resolve_binding`, `unit_workbooks`, and `KICKOFF_LINE1`, exposed as `plan|dispatch|join` subcommands and `--self-test`. It creates manifests, kickoffs, and assignment briefs under `.gsd/fanout-dispatch/<​fanout_id>/`.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `main`, exposed as `dispatch_trace.py [--repo] [--manifest] [--limit] [--out] [--no-color] {json,html,tui}` and `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, and `inventory`, exposed as `--root DIR` (repeatable, required) and `--self-test`; it prints `{documents, counts}` JSON.
- `omp-plugin/scripts/fsio.py` exports `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy`, imported by sibling scripts for state files.
- `omp-plugin/scripts/duet-poteto.sh` exposes `run|status|answer|log <​project>` for driving `/skill:gsd-poteto` through `omp`, delegating state queries to `poteto_flow.py` and `hitl_queue.py`.
- `omp-plugin/scripts/duet_steer.py` exposes the `Steer` class and CLI verbs `open|read|close|status|sessions|send|message|receipts|mark-read`, wrapping the Substrate `steer` CLI via `bun`.
- `omp-plugin/scripts/duet_ultrathink.py` exposes `plan|show <​project>`, `Runner`, `plan_with_runner`, and `plan_with_hook`, storing plans under `<​runs>/<​project>/ultrathink/`.

## Contracts

- `omp-plugin/scripts/fanout_dispatch.py` validates unit ids against `^[a-z0-9][a-z0-9_-]{0,40}$`, requires non-empty tasks and unique ids, and parks units on ambiguous/fallback selection, missing or non-`playbooks/` workbook legs, same-tool collision, or a `verify` list whose length differs from the workbook count. `plan` and `dispatch --dry-run` perform no writes; real `dispatch` pre-validates explicit tool names before any side effect, creates the fan-out directory with `exist_ok=False` (exit 3 if present), rewrites the manifest after each recorded unit, and on exception transitions recorded runs to `failed` and marks the manifest `aborted`. `join` validates the verdict with `runner.validate_verdict` before any transition, re-executes only the manifest's orchestrator-supplied `verify` predicates (all workbooks, in order, no short-circuit, 120s timeout, process-group kill), checks the dispatch-time digest and `[fanout_id, unit_id]` binding in the run record, and refuses terminal, mismatched, or predicate-less units without touching the record; `--accept-unverified` only applies to records carrying neither binding field. Exit codes: plan/dispatch 0 all bound, 1 any parked, 2 usage; join 0 all done, 1 any refused/no-result, 2 usage.
- `omp-plugin/scripts/dispatch_trace.py` judges only `bound` units; `parked` units are counted, not failed. Per fan-out it computes `distinct_subcommands`, `distinct_workbooks` (over singular and listed workbooks), `runs_recorded`, `kickoff_contract` (line 1 equals imported `KICKOFF_LINE1`), `workbook_verbatim` (one brief per workbook, workbook text verbatim, no other bound unit's workbook text in a brief, `workbook`/`workbooks` agreement), `steps_consistent`, and `unique_unit_ids`. Tool and run-id values must match allowlist regexes before any path is built, all reads are confined under the resolved repo root via `_confined`, a malformed manifest becomes a problem entry, and control characters are replaced in rendered cells. Exit codes: 0 no problems, 1 any problem, 2 usage.
- `omp-plugin/scripts/docs_ingest_inventory.py` walks only `.md/.markdown/.mdx/.txt/.rst` files, prunes hidden directories, does not follow symlinked directories, and deduplicates files reached via multiple roots by resolved path. A link is broken only when relative, without scheme, not `//`-prefixed or `#`-only, and its fragment/query-stripped, URL-decoded target does not exist relative to the document (leading `/` resolves against the document's root). Undecodable or unreadable files still appear with raw-bytes `sha256` (empty when unreadable) and empty headings/links. Exit codes: 0 clean, 1 unreadable or broken link, 2 no `--root`, missing root, or no documents.
- `omp-plugin/scripts/fsio.py` writes via an unpredictable `O_EXCL` temp file in the target directory, `fsync`s, sets the exact mode, then `os.replace`s; a symlink at the target is replaced, not followed. `atomic_write_json` also fsyncs the parent directory by default. `locked` opens its sidecar with `O_NOFOLLOW` and raises `LockBusy` only for non-blocking callers when the lock is held.
- `omp-plugin/scripts/duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$` and requires the folder to exist under `POTETO_ROOT`; free text reaches `omp` only via `<​runs>/<​project>/args.txt`. With `POTETO_READONLY=1`, `run` passes `--no-tools --tools=read,grep,glob --no-session`. Exit 2 is usage; otherwise the exit code is `omp`'s.
- `omp-plugin/scripts/duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, removes any inherited `SUBSTRATE_TOKEN` from the child environment, validates project/task/session/directive identifiers by regex, enforces body limits (4096 for `send`, 1024 for `message`), and stores session records owner-only under the steer state directory. Exit codes: 0 ok, 1 failed, 2 usage, 3 not set up or refused.
- `omp-plugin/scripts/duet_ultrathink.py` prefers `bin/ultrathink-duet` when present and otherwise falls back to `hooks/uplift.ts` via `bin/run-bun`; a request-keyed marker file lets a repeated `plan` collect an uncollected finished run within 24 hours, and a degraded plan (marked `## Planning degraded`) is reported as failure. Plans are written mode `0600` under mode `0700` directories. Exit codes: 0 planned, 1 failed/degraded/unfinished, 2 usage, 4 skipped.

## Connections

- `omp-plugin/scripts/fanout_dispatch.py` loads siblings `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains` by path, lazily loads `dispatch_events` for event emission (failures isolated), and reads the registry at `omp-plugin/registry/tools.json` by default.
- `omp-plugin/scripts/dispatch_trace.py` loads `fanout_dispatch` by path for `KICKOFF_LINE1` and `unit_workbooks`, lazily loads `dispatch_events` for per-unit event status and steps, and reads manifests, `.gsd/<​tool>/runs/<​run_id>.json` records, `.gsd/_dispatch/selections.jsonl`, kickoffs, assignments, and workbook files.
- `omp-plugin/scripts/duet_steer.py` shells out to `bun packages/cli/src/index.ts` in `SUBSTRATE_HOME` and derives the repo slug from `git remote get-url origin`.
- `omp-plugin/scripts/duet_ultrathink.py` invokes `claude-ultrathink/bin/ultrathink-duet` or its `hooks/uplift.ts`, passing the request through `args.txt` and stdin.
- `omp-plugin/scripts/duet-poteto.sh`, `omp-plugin/scripts/duet_steer.py`, `omp-plugin/scripts/duet_ultrathink.py`, `omp-plugin/scripts/fanout_dispatch.py`, and `omp-plugin/scripts/dispatch_trace.py` all resolve the repos root as three directories above the script, overridable via `POTETO_ROOT`.

## Review notes

- Check that any new manifest field is handled in both `omp-plugin/scripts/fanout_dispatch.py` (`unit_workbooks`, singular/list agreement) and `omp-plugin/scripts/dispatch_trace.py` (`_claimed`, `_brief_rels`, `steps_consistent`), including historical manifests carrying only singular keys.
- Check that `join` never executes verdict-supplied commands, that digest/binding mismatches refuse even with `--accept-unverified`, and that terminal `done` re-joins stay idempotent.
- Check that new file reads in `omp-plugin/scripts/dispatch_trace.py` go through `_confined` and allowlisted identifiers, and that new rendered values pass through `_cell`/escaping.
- Check that changes to `omp-plugin/scripts/fsio.py` preserve the `O_EXCL` temp, exact-mode, and no-follow-symlink behaviour, since several scripts share it.
- Check exit-code changes against each script's documented mapping, and run each script's `--self-test` after behavioural changes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
