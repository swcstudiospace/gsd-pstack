<!-- openwiki:v1 {"module":"rust/gsd/src (6/7)","sourcesHash":"09a813772c7ad0308ee4f1deae84d6c4dacfe184c0d8f4fbf41ab0758f592d6c","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/work_digest.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (6/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` implements the `work-digest`, `workbook-select`, `workbook-sync`, and `workflow-forensics` subcommands together with the shared suite-routing table.

## Interface

- `rust/gsd/src/work_digest.rs`, `rust/gsd/src/workbook_sync.rs`, and `rust/gsd/src/workflow_forensics.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`; their callers are not in the given sources.
- `rust/gsd/src/workbook_select.rs` exports the same `run`, plus `pub(crate) fn select(text: &​str) -> Selection` and `pub(crate) struct Selection` with fields `entry`, `mode`, `scores`, and `candidates`. The only internal caller shown is `route` in `rust/gsd/src/workbook_sync.rs`.
- `rust/gsd/src/workbook_table.rs` exports nothing public; it provides `pub(crate) struct Entry`, `pub(crate) const ENTRIES`, and `pub(crate) const PRIORITY`, consumed by `read`, `entry`, and `run` in `rust/gsd/src/workbook_select.rs`.

## Contracts

- `rust/gsd/src/work_digest.rs`: writes nothing and prints sorted JSON with keys `by_day`, `changed_files`, `completed`, `findings`, and `source`. Exit `0` only for a non-empty range; `1` for an empty range or unavailable `git log`; `2` for usage errors or a malformed events file. Events are deduplicated by first-seen `sha`, files are deduplicated and stripped of leading `./`, and dates must be `YYYY-MM-DD`-shaped strings or epoch seconds converted to a UTC day in years `1..=9999`. `--self-test` is refused with exit `2`.
- `rust/gsd/src/workbook_select.rs`: `THRESHOLD` is `2`. An entry name present anywhere in the text wins (`explicit`); below threshold the result is `fallback`; a tie at or above threshold yields `entry: None` and mode `ambiguous`. Only the first 4,096 characters feed cue patterns (a cut word is dropped whole), while name patterns search the whole text. `--shape`, `--explain`, and positional task text are mutually exclusive; `--log` is always rejected with exit `2`.
- `rust/gsd/src/workbook_sync.rs`: `--root` and `--phase` are required; phase must be 1–6 ASCII digits. It rewrites only the trailing `` … `` block in the phase's `CONTEXT.md`, writing atomically and preserving mode, and returns `written: false` if bytes already match. Exit `0` written/unchanged, `1` missing phase directory, `2` usage error or refused path, `3` when `degraded` is true (unknown workbook, unreadable/malformed registry, or no registry playbook leg). Symlinked planning, phase, or `CONTEXT.md` paths are refused, and `CONTEXT.md` over 8 MiB is refused.
- `rust/gsd/src/workflow_forensics.rs`: only reads. It emits `{anomalies, diagnosis: []}` with anomalies sorted by `(code, path, detail)`; exit `0` for none, `1` when any are listed, `2` for usage errors or a malformed events file. A gap wider than 2^32 missing sequence numbers aborts with exit `1` instead of enumerating.

## Connections

All four commands depend on `crate::args` for parsing/printing and exit codes. `rust/gsd/src/work_digest.rs` also uses `crate::argparse`, `crate::files`, `crate::process::capture` (60-second `git log` timeout), `crate::pyjson`, `crate::pyread`, `crate::pytext`, and `crate::pytime`. `rust/gsd/src/workbook_select.rs` uses the `regex` bytes API over `rust/gsd/src/workbook_table.rs`. `rust/gsd/src/workbook_sync.rs` uses `crate::files`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::roadmap`, and reads `registry/tools.json` and `docs/workbook-routing.md` under `files::plugin_dir()`. `rust/gsd/src/workflow_forensics.rs` uses `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, and `regex`.

## Review notes

- In `rust/gsd/src/workbook_table.rs`, check that `ENTRIES.len() == PRIORITY.len()`, every `PRIORITY` name exists in `ENTRIES`, patterns stay ASCII without `_`, and pattern order/weights are unchanged, since scoring in `rust/gsd/src/workbook_select.rs` indexes compiled patterns positionally.
- In `rust/gsd/src/work_digest.rs`, re-check date boundary behaviour (leap days, year `0`/`10000`, float rounding at microsecond and `time_t` edges) and sha deduplication.
- In `rust/gsd/src/workbook_sync.rs`, verify `find_block`/`apply_block` idempotence with trailing whitespace and stray markers, symlink refusals in `locate`, and that degraded choices still write a block with exit `3`.
- In `rust/gsd/src/workflow_forensics.rs`, verify `Seq` arithmetic on negative and very large integers, `phase_of` handling of trailing newlines, and the `too_wide` cutoff.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/work_digest.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
