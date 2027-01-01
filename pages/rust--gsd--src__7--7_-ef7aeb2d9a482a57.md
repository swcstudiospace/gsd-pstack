<!-- openwiki:v1 {"module":"rust/gsd/src (7/7)","sourcesHash":"c36fc19c7cb44496d39453ca901591800a50e99d9a8bccc91211ba8d00be1056","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/workflow_stack.rs"]} -->
# rust/gsd/src (7/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the `gsd workflow-stack` command in `rust/gsd/src/workflow_stack.rs`, validating workflow-stack definitions, planning their steps, and maintaining per-stack circuit-breaker state.

## Interface

The only exported name shown is `run(arguments: &[&[u8]]) -> ExitCode` in `rust/gsd/src/workflow_stack.rs`; no caller is shown in this source. `PARSER` defines top-level `--repo` and `--self-test`, plus subcommands `validate`, `list`, `plan`, `check`, `record`, and `state`, with `--stack` required for the last four and `--results` required for `record`. Successful handling prints the report as indented JSON via `pyjson::dumps_indented`; `Failed::Stack` and `Failed::Usage` print a one-line `{"error": ...}` JSON object, while `Failed::Broken` prints a plain warning. `--self-test` is always a usage error, and omitting the subcommand prints help and returns usage status.

## Contracts

Stack files must be JSON objects using only `TOP_KEYS`, with all top keys present, `schema_version` equal to 1, and `id` kebab-case, at most 64 long, and equal to the file stem. `title`, `goal`, and `when` must be trimmed non-empty strings within 200, 500, and 300 length units; `steps` must contain 1–12 objects with only `tool`, `role`, and optional `lanes`, no duplicate tool across steps or lanes, and roles at most 40. Tools must exist in the registry, lanes must contain 1–9 known tools whose playbooks resolve under the repo, and non-lane tools must declare a playbook, artefact, or non-empty `ww_task`. `resources` allows at most 20 entries, each with a known `kind` and a repo-relative path without `.`, `..`, empty parts, or backslashes, matching its kind pattern, non-duplicate, and resolving to a file under the repo. `breaker.failure_threshold` must be 1–20 and `cooldown_seconds` 0–604800.

Breaker state must use only `STATE_KEYS`, have `schema_version` 1, matching `stack`, `state` in `closed`/`open`/`half_open`, non-negative counters, timestamps null or strictly valid `YYYY-MM-DDTHH:MM:SSZ`, `last_outcome` null/`pass`/`fail`, and `opened_at` present when open. `admission` allows closed runs as non-probes, half-open runs as probes, and open runs only once `now >= opened_at + cooldown`, otherwise denying with `retry_at`. `results` in `record` must match the planned tool order with sequential 1-based `index`, boolean `ok`, optional bounded `evidence`/`run_id`, failure only as the last step, and completeness when all steps pass. Passing closes the breaker and resets failures; failing increments failures and opens it on a probe or at threshold. Exit codes are 0 for success, 1 for invalid or unknown data, 2 for usage errors, and 3 when the breaker denies admission.

## Connections

This file depends on `crate::argparse`, `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::pytime`, `crate::superpowers`, and `crate::tool_registry`, plus `std` filesystem, process, time, and Unix OS-string support. Default paths are `omp-plugin/stacks`, `omp-plugin/registry/tools.json`, and `.gsd/workflow-stacks` under the repo; breaker files live at `<​state-dir>/<​stack-id>/breaker.json` with a sibling `breaker.lock`. `plan` merges registry tool data and `superpowers::load` overlay skills into its report.

## Review notes

Check changes to key lists, numeric limits, duplicate detection, and sorted-by-id output, since `validate` reports errors with code 1 while `list`, `plan`, `check`, and `record` fail on any stack-set error. Verify `Text` as `Vec<​u32>` handling, strict time parsing, `LAST_SECOND` and `MAX_DIGITS` bounds, and threshold/cooldown fallbacks in `plan`. In `record`, confirm the lock is held across load, admission, state transition, revalidation, and `files::atomic_write`, and that `breaker_path` still enforces kebab ids, containment under the resolved state directory, and rejection of a symlinked `breaker.json`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workflow_stack.rs`
