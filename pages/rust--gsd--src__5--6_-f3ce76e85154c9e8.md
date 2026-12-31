<!-- openwiki:v1 {"module":"rust/gsd/src (5/6)","sourcesHash":"7ea26363730620fc247b3ab17b18e22d351a667f1b82fe24b35c7d524b97aa13","sourceSha":"dcd504189aa462d39d876ab477490d38377f1f54","sources":["rust/gsd/src/tool_registry.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/work_digest.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements Rust ports of registry validation, skill and workbook routing, work digestion, workbook synchronisation, and planning-tree forensics.

Interface

Each command exposes `run(arguments: &[&[u8]]) -> ExitCode` in `rust/gsd/src/verification_map_check.rs` (`--root`), `rust/gsd/src/work_digest.rs` (`--events-file`, `--root`), `rust/gsd/src/workbook_select.rs` (task text, `--shape`, `--explain`, `--json`), `rust/gsd/src/workbook_sync.rs` (`--root`, `--phase`, optional `--workbook`, `--prompt`, `--registry`), and `rust/gsd/src/workflow_forensics.rs` (`--root`, `--events-file`). `rust/gsd/src/tool_registry.rs` exports `load(path)` returning `BTreeMap<​Text, Tool>` or `Refusal`, plus helpers `is_kebab`, `field`, `text`, `list`, and `integer` used by other ports. `rust/gsd/src/workbook_select.rs` also exports `select(text) -> Selection` with `entry`, `mode`, `scores`, and `candidates`, consumed by `rust/gsd/src/workbook_sync.rs`. `rust/gsd/src/workbook_table.rs` exports only data: `Entry`, `ENTRIES`, and tie-breaking `PRIORITY`.

Contracts

`rust/gsd/src/tool_registry.rs` validates the whole registry schema before returning any tool: required fields, enumerated `kind`/`coverage`/`entry_point.type`, non-empty strings, kebab-case names, positive integers, cue triples, unique tool names and `suite_entry` claims, unique playbooks, at least one verification leg, `coverage 'ww-task'` requiring `ww_task` and vice versa, `state_dir` exactly `.gsd/<​name>`, governed cue families with unique weights in `2..=5` and descriptions of at most 200 characters, every family allocated, and `entry_point.ref` not starting with `#`. A cue pattern that `pyregex::compiles` cannot classify, or JSON nested too deeply, yields `Refusal::Broken`; unreadable files, invalid UTF-8, invalid JSON, and validation failures yield `Refusal::Said` with accumulated messages. `rust/gsd/src/verification_map_check.rs` treats an unreadable or non-UTF-8 `SKILL.md` as empty, and reports exit 2 when `--root` is missing, not a directory, or contains no entries. `rust/gsd/src/work_digest.rs` deduplicates events by `sha`, rejects events missing `sha`/`subject` or with malformed dates or non-string `files`, strips leading `./` from file paths, and accepts dates as `YYYY-MM-DD`-shaped strings (optionally followed by `T` or space), integer epoch seconds, or float epoch seconds. `rust/gsd/src/workbook_select.rs` applies threshold 2: an explicitly named entry wins, a tied top score at or above threshold yields `entry: None` with mode `ambiguous`, and a top score below threshold yields `fallback`. `rust/gsd/src/workbook_sync.rs` refuses symlinked planning, phase, and `CONTEXT.md` paths, refuses a `CONTEXT.md` over 8 MiB, and returns exit 3 for a degraded choice of `none`. `rust/gsd/src/workflow_forensics.rs` always emits an empty `diagnosis` array, sorts anomalies by code, path, and detail, and fails rather than enumerating an event gap wider than 2^32.

Connections

All files depend on crate-internal modules: `args`/`argparse` for parsing, help, and exit codes (`USAGE`, `FAILED`); `pyjson` for parsing and serialising; `pytext`, `pyread`, `pyint`, `pytime`, and `pyregex` for Python-compatible text, integer, date, and pattern semantics; and `files` for path handling and atomic writes. `rust/gsd/src/workbook_sync.rs` additionally uses `roadmap::directory_digits`, `files::plugin_dir`, and reads `registry/tools.json` and `docs/workbook-routing.md` under the plugin directory. `rust/gsd/src/work_digest.rs` shells out to `git log --no-merges` with a 60-second capture timeout when no events file is given. `rust/gsd/src/workbook_table.rs` is pure static data with no dependencies.

Review notes

When `rust/gsd/src/workbook_table.rs` changes, check pattern spelling and order against `PRIORITY`, since scoring iterates patterns positionally and ties keep priority order. When `rust/gsd/src/workbook_select.rs` changes, verify the 4096-character cue window (a cut word is excluded whole), that name-pattern cues are searched in the full text while other cues are not, and the `stand_in` byte mapping for non-ASCII characters. When `rust/gsd/src/tool_registry.rs` changes, keep the `Rule` constants, `families` checks, and error message wording in step, and preserve the `Said`/`Broken` exit distinction. When `rust/gsd/src/workbook_sync.rs` changes, verify block replacement is idempotent, trailing-whitespace handling in `find_block`, symlink refusals, and that no file other than the phase `CONTEXT.md` is written. When `rust/gsd/src/work_digest.rs` or `rust/gsd/src/workflow_forensics.rs` changes, re-check boundary dates (leap days, year 0, year 10000, float rounding at the microsecond) and sequence arithmetic on integers too large for machine types.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/tool_registry.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/work_digest.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
