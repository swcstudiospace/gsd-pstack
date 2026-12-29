<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"1fb91e5f12bc3ffe6af3c16c399daeab688012ce34ce8a896ae613ac18aa5859","sourceSha":"61a904c9bea2de2529853046436dd7ebd2d40ecd","sources":["rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

`rust/gsd/src/verification_map_check.rs` implements the `gsd verification-map-check` command, which scans a tree of `SKILL.md` files and reports whether each has a trigger, an evidence rule, and a done check.

## Interface

- The only exported name in the source shown is `run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown in this file.
- `run` parses arguments through `args::parse` against a private `SPEC`: `--root` is the only value option, there are no flags or operands, and `--self-test` is marked `python_only`.
- On `Parsed::Help` it returns `args::help(HELP)`; on a parse error it returns `args::usage_error(COMMAND, message, argument)` with `COMMAND = "gsd verification-map-check"`.
- When several `--root` values are supplied, `run` takes the last one (it searches the parsed values in reverse).
- Successful runs print JSON built by `value` and encoded with `pyjson::dumps`: an `entries` array of objects with `has_done_check`, `has_evidence_rule`, `has_trigger`, and `skill`, plus a `gaps` array listing, per incomplete skill, `missing` names drawn from `trigger`, `evidence_rule`, and `done_check` in that fixed order.

## Contracts

- `report` rejects a missing or empty `--root`, a root that is not a directory, and a tree with no `SKILL.md` entries, all as `Stop::Unusable`, which `run` reports via `args::warn` and exits with `args::USAGE`. Errors from walking the tree or stat-ing paths become `Stop::Failed` ("cannot look at …"), exiting with `args::FAILED`.
- A file is a candidate when `files::is_file` holds and its name, lossy-decoded and lowercased, equals `skill.md`, so the name match is case-insensitive.
- Candidates are sorted by their decoded relative path; entries are then stably sorted by decoded skill name, so two files in one directory keep filename order. A root-level file takes its skill name from the root directory's own name; otherwise the parent directory path is used.
- A file that cannot be read or is not valid UTF-8 is treated as empty text (after `universal_newlines`), so it yields gaps rather than an error.
- Presence tests are substring checks over the lowercased full text: trigger uses `has_description` or any of the 6 `TRIGGER_PHRASES`; evidence uses `has_evidence_label`, a heading containing `evidence`, or any of the 7 `EVIDENCE_PHRASES`; done uses any of the 10 `DONE_PHRASES` or a heading containing `done`, `completion`, `prove`, or `proof`. `observable end state` appears in both the evidence and done phrase lists.
- `has_description` requires the first line to strip to `---`, scans until the closing `---`, and lets the first `description:` line decide; the value counts only if, after stripping spaces and surrounding `'`/`"` characters, it is non-empty.
- `headings` accepts 1–6 `#` characters at a line start followed by whitespace; because the scan advances line by line from the heading text, a bare `#` line makes the next non-empty line the heading text, as the `headings_cross_bare_marks` test pins down.
- `has_evidence_label` requires `evidence` (matched case-insensitively by `after`, including the `İ`/`ı` for `i` and `ſ` for `s` cases) at an effective line start, allowing intervening whitespace and `**`, followed by `:` or `-`.
- `run` returns the print result when every entry is complete; if printing succeeded but any entry has gaps, it returns `args::FAILED` instead.

## Connections

- `crate::args` for parsing, help, usage errors, printing, warning, and the `USAGE`/`FAILED` codes.
- `crate::files` (`walk`, `is_file`, `is_dir`, `name`, `parent`, and `pure` for path normalisation) for tree traversal.
- `crate::pyjson` (`Value`, `dumps`) for the output shape and `crate::pytext` (`lines`, `is_space`, `strip`, `decode`, `universal_newlines`) for Python-compatible text handling; skill names and phrase literals are carried as `Vec<​u32>` code points.
- Standard library only otherwise: `std::fs`, `std::path`, `std::process::ExitCode`, and Unix `OsStrExt` for byte-level paths.

## Review notes

- Changes to `after` affect both `description` detection and evidence labels, including non-ASCII case folding; check the `labels_start_a_line` and `the_first_description_decides` tests still capture intended line-start and first-line-wins behaviour.
- Adding or removing phrases changes results silently; watch for phrases that satisfy two categories at once or that appear in unrelated prose, since matching is plain substring containment over the whole file.
- Heading and label parsing are hand-rolled approximations of the original patterns; re-check bare `#` lines, 7+ hashes, and `**`-wrapped labels when touching them.
- Sorting depends on `pytext::decode` of raw path bytes and on the stable second sort by skill name; changes can reorder duplicate-directory entries or root-level skills.
- Read failures are deliberately indistinguishable from empty files in the output, and walk/stat failures abort the whole run; preserve that split when changing error handling.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/verification_map_check.rs`
