<!-- openwiki:v1 {"module":"rust/gsd/src (5/5)","sourcesHash":"3786aee545da12051e4642902d7ea54b195625b86114aa6e78eaac78894944cc","sourceSha":"87b9765e0fc27d8acb59e6e0f875d4945c54a1f8","sources":["rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module reports anomalies in a `.planning/` tree and an optional JSON events file as stable-coded JSON, without providing a diagnosis.

## Interface

In `rust/gsd/src/workflow_forensics.rs`, the only exported name is `run(arguments: &[&[u8]]) -> ExitCode`, which implements the `gsd workflow-forensics` command.

It accepts `--root ROOT` and `--events-file FILE`, with the last occurrence of each option taking precedence. An empty `--events-file` value is treated as no events file, and `--root` defaults to `.`. `--self-test` is listed in the argument spec as Python-only. Help is handled through `args::Parsed::Help`.

Successful execution prints a JSON object with `anomalies`, an array of objects containing `code`, `detail`, and `path`, and `diagnosis`, which is always an empty array. Anomalies are sorted by code, then path, then detail.

## Contracts

The command returns exit code 0 when no anomalies are found and 1 when anomalies are listed. Usage errors and malformed events files use the usage exit path, documented in the help text as exit code 2. Internal failures classed as `Stop::Failed` use the failure exit path, documented in code comments as exit code 1.

A missing `.planning` directory produces one `stale_state` anomaly. Anomaly codes emitted are `stale_state`, `orphan_artifact`, `plan_without_summary`, and `event_gap`.

Phase directories are recognised by a leading decimal number optionally followed by `-` or `_`, with a single trailing newline also permitted in the name pattern. `STATE.md` phase mentions are collected from word-delimited `Phase N` occurrences and from `phases/N` followed by `-`, `_`, `/`, newline, or end. Referenced phase directories use a narrower rule requiring `phases/N-` or `phases/N_` and scanning to a name terminator.

Artifact grouping is by stem and kind among `SUMMARY`, `VALIDATION`, `VERIFICATION`, `UAT`, and `PLAN`, matched case-insensitively through the module's `upper` conversion. A `PLAN` with no same-stem `SUMMARY` yields `plan_without_summary`; a non-`PLAN` artifact with no same-stem `PLAN`, or any file matching none of the nine known suffixes, yields `orphan_artifact`. Only regular files are considered.

Events input must be a JSON list or an object with an `events` list. Each event must be an object carrying an integer `seq`, falling back to `id`. Event numbers are handled as arbitrary-size decimal strings. Duplicates produce `event_gap` anomalies, and each missing sequence number produces one `event_gap` anomaly, except that a gap wider than 4294967296 aborts with a failure rather than enumerating it.

Unreadable `ROADMAP.md` or `STATE.md` content is treated as empty text by `read`. By contrast, filesystem errors from directory or file checks abort as `Stop::Failed`. A missing or non-directory root, a missing events file, an unreadable events file payload, and invalid events structure abort as `Stop::Unusable`; excessively nested JSON aborts as `Stop::Failed`.

## Connections

`rust/gsd/src/workflow_forensics.rs` depends on `crate::args` for argument parsing, help, usage errors, warnings, printing, and exit codes; on `crate::files` for `is_dir`, `is_file`, `join`, `pure`, and `sorted_names`; on `crate::pyint` for phase-number parsing and large-number addition; on `crate::pyjson` for JSON values and serialisation; on `crate::pyread` for reading the events JSON; and on `crate::pytext` for character classification, newline normalisation, upper-casing, and byte decoding. It also uses `std` filesystem and path APIs and the `regex` crate for the `ROADMAP_PHASE` pattern.

## Review notes

Check changes to anomaly sort order, since `Anomaly` ordering derives from field order: code, path, detail. Check phase-name edge cases around trailing newlines and `-`/`_` separators, the differing `mentioned` and `referenced` extraction rules, and case handling in `stem_kind` where the stem is cut from the original name by the upper-cased suffix length.

Check event sequence arithmetic across zero, negative numbers, duplicate handling after sorting, and the exact `too_wide` boundary for all sign combinations. Existing tests cover `mentioned`/`referenced` extraction, `phase_of` name parsing, and `Seq` increment, ordering, and gap-width logic.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workflow_forensics.rs`
