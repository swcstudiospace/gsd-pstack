<!-- openwiki:v1 {"module":"rust/gsd/src (6/6)","sourcesHash":"623222291ebfe228fb3ec035704b1ac3bf07eb360d169069d2ab6a5fdf422217","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/workflow_stack.rs"]} -->
# rust/gsd/src (6/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the `gsd workflow-stack` command in `rust/gsd/src/workflow_stack.rs`, which validates, lists, and plans workflow stacks and maintains a per-stack circuit breaker.

## Interface

The only exported name is `run(arguments: &[&[u8]]) -> ExitCode` in `rust/gsd/src/workflow_stack.rs`. No caller is shown in this file. `run` parses arguments with the file's static `PARSER`, prints JSON reports to stdout via `args::print`, and returns exit codes.

Subcommands defined by `PARSER`:

- `validate [--stacks DIR] [--registry PATH]`
- `list [--stacks DIR] [--registry PATH]`
- `plan --stack ID [--stacks DIR] [--registry PATH]`
- `check --stack ID [--now TS] [--stacks DIR] [--registry PATH] [--state-dir DIR]`
- `record --stack ID --results FILE [--now TS] [--stacks DIR] [--registry PATH] [--state-dir DIR]`
- `state --stack ID [--state-dir DIR]`

All subcommands also accept a top-level `--repo ROOT`. An empty option value is treated as no value. `state` prints the stored breaker state without the `schema_version` key, with `stack` overwritten by the requested id.

## Contracts

`validate` collects errors per stack file and still returns a report object with `count`, `errors`, `ok`, and `stacks` (valid ids sorted by id), exiting 1 if any errors exist, else 0. `list`, `plan`, `check`, and `record` abort with a `Failed::Stack` error (a JSON `error` object on stderr) if the stack set has any errors. Unknown stack ids are a `Stack` error.

Stack validation in `stack_errors` enforces:

- Only keys in `TOP_KEYS` are allowed; all eight are required.
- `schema_version` must be integer 1.
- `id` must be kebab-case, at most 64 code points, and equal to the file name minus the `.json` suffix.
- `title` (≤200), `goal` (≤500), and `when` (≤300) must be non-empty strings with no leading or trailing whitespace (per `strip_points` comparison).
- `steps` must have 1..=12 entries. Each step is an object with only `tool`, `role`, optional `lanes`; `role` is a non-empty string of at most 40 code points. Every named tool must exist in the registry, must not also appear in another step or lane, and must have a non-empty playbooks list, artefacts list, or non-whitespace `ww_task` (i.e. a "verification leg"). Every playbook path must `resolve` to a file under the repo.
- `lanes` must hold 1..=9 tool names, each subject to the same checks, plus the additional rule that the tool must own at least one playbook path containing `/playbooks/`.
- `breaker` must be an object with only `failure_threshold` (integer 1..20) and `cooldown_seconds` (integer 0..604800); both are validated only when present as fields, but missing keys fail `int_within`.
- `resources` must be a list of at most 20 objects with only `kind` and `path`. `kind` must be one of `KINDS`. `path` must satisfy `is_safe_rel` (relative, no empty, `.`, or `..` components, no backslash, unchanged by `strip_points`), must match the kind's prefix/suffix/marker rules in `kind_matches`, must not duplicate an earlier resource path, and must resolve to a file under the repo.

A path "resolves" only when it is a safe relative path, encodable without NUL bytes, and its `files::resolve`d target both stays under `repo` and is a file.

Breaker state (`state_errors`) must be a JSON object with exactly the keys in `STATE_KEYS`, `schema_version` 1, `stack` equal to the requested id, `state` in {closed, open, half_open}, non-negative integers for `consecutive_failures`, `trips`, `closes`, `opened_at`/`last_run_at` null or strictly parseable timestamps, `last_outcome` null, `pass`, or `fail`, and a non-null `opened_at` whenever `state` is `open`. If no state file exists, `load_breaker` returns `initial_state`: closed, all counters 0, all timestamps and outcome null.

Time parsing is strict: exactly 20 code points matching `YYYY-MM-DDTHH:MM:SSZ`, ASCII digit range checks per field, year non-zero, day within `month_length`. `parse_time` errors are split into `Shape` (bad shape) and `Date` (shape ok, date invalid); a trailing newline passes the shape check but then fails as `Date`. `after` fails with `Failed::Broken` if `opened_at + cooldown` exceeds `LAST_SECOND` (253402300799).

`check` returns exit 3 with `allowed: false` and a `retry_at` when the breaker is open and `now` is before `opened_at + cooldown`; half_open, closed, and open-but-expired states return 0 with `probe: true` only for half_open (including open-but-expired, reported as `state: "half_open"`).

`record` validates the results file first: it must be a JSON object with at most keys `stack` and `steps`, `stack` equal to the id if present, `steps` a non-empty list no longer than the stack's step count, each step having `index` equal to its 1-based position, `tool` equal to the plan's tool order, boolean `ok`, optional `evidence` ≤500 code points, and optional `run_id` of 1..100 code points. A `false` result anywhere but the last step, or all-`true` results covering fewer steps than the stack has, is an error. If the breaker is not admitting runs, `record` writes nothing, prints `admitted: false`, and exits 3. Otherwise `applied` mutates state: a pass closes the breaker and zeroes `consecutive_failures`, incrementing `closes` only on a probe; a failure increments `consecutive_failures` and opens the breaker (incrementing `trips` and setting `opened_at` to now) when probing or when failures reach the threshold. Overflowing counters past `MAX_DIGITS` (4300) digits make `one_more` return `Failed::Broken`. The new state is re-validated with `state_errors` before being written.

Only `record` writes files: it creates parent directories, acquires an exclusive `File::lock` on `breaker.lock` next to the state file, then writes the state via `files::atomic_write` with mode `0o644`. The state file itself is opened with `NO_FOLLOW` (via `locked`'s lock file open options, `0o400000` or `0o100000` on aarch64) and `breaker_path` separately refuses symlink state files and any folder that resolves outside the state directory. Other commands only read.

`Failed` has three variants: `Stack` (exit code from `args::FAILED`, message printed as JSON on stderr), `Usage` (exit code from `args::USAGE`, JSON on stderr), and `Broken` (message printed as plain text via `args::warn`, exit from `args::FAILED`). The numeric values of `args::FAILED` and `args::USAGE` are not shown in this file.

Strings are held as `Text = Vec<​u32>` (Unicode code points), so lone surrogates from JSON or paths are preserved through decoding, quoting, and re-encoding.

## Connections

This file depends on sibling modules, all in `rust/gsd/src/`: `argparse` (`Parser`, `Argument`, `Given`, `Stop`) for CLI parsing; `args` for help, usage errors, printing, and warning output; `files` for path joining, resolution, directory/file checks, sorted name listing, directory creation, and atomic writes; `pyint::Int` for arbitrary-precision integers; `pyjson` (`loads`, `dumps_indented`, `dumps_line`, `explain`, `LoadError`, `Loaded`) for JSON I/O; `pyread` for reading JSON files, quoting, OS error formatting, and UTF-8 decoding; `pytext` (`decode`, `encode`, `digit`, `is_decimal`, `strip_points`) for byte↔code-point conversion; `pytime` (`civil`, `days`, `month_length`) for calendar math; `superpowers::load` for the skill overlay used in `plan`; and `tool_registry` (`load`, `Tool`, `Refusal`, `field`, `integer`, `is_kebab`, `list`, `text`) for the tool registry. Standard-library dependencies include `std::fs` (notably exclusive file locking via `File::lock`), Unix-specific `OsStrExt`/`OpenOptionsExt`, and `SystemTime` for the default `--now`.

## Review notes

- `record` is the only mutating path; any change to locking (`locked`), `breaker_path`'s symlink and containment checks, or the `NO_FOLLOW` flag affects whether writes can be redirected outside the state directory.
- `check` and `record` both go through `plan`, so a change to `plan`'s threshold/cooldown extraction (defaults 1 and 0 when absent or unparseable) silently changes breaker behaviour for both.
- `parse_time` has non-obvious cases already tested in the file's `tests` module: years below 1000 are formatted without zero padding by `format_time` and then fail `state_errors` on re-read, which `record` relies on as a pre-write guard; leap dates, hour 24, and second 60 must stay rejected.
- Validation is order-sensitive in places: duplicate tool detection in `Check` records step indices, resources record first occurrence indices, and `stack_files` sorts via `files::sorted_names` while `load_stacks` separately rejects duplicate ids across files.
- `unknown_keys` and the various `field(...)` checks distinguish missing keys from wrong-typed values; changes there alter which error messages are emitted for malformed stacks, results, and breaker states.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workflow_stack.rs`
