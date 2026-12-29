//! `gsd <subcommand> [arguments]`: picks the ported subcommand and exits with its code.

use std::ffi::OsString;
use std::os::unix::ffi::OsStrExt;
use std::process::ExitCode;

use gsd::args;
use gsd::codebase_inventory;
use gsd::docs_ingest_inventory;
use gsd::harness_drift;

const HELP: &str = "usage: gsd <subcommand> [arguments]

subcommands:
  codebase-inventory     files, sizes and links below a directory
  docs-ingest-inventory  documents, their headings and broken links
  harness-drift          inventory drift between plugins/pstack and its harness mirror";

fn main() -> ExitCode {
    let given: Vec<OsString> = std::env::args_os().skip(1).collect();
    let arguments: Vec<&[u8]> = given.iter().map(|argument| argument.as_bytes()).collect();
    match arguments.split_first() {
        Some((&b"codebase-inventory", rest)) => codebase_inventory::run(rest),
        Some((&b"docs-ingest-inventory", rest)) => docs_ingest_inventory::run(rest),
        Some((&b"harness-drift", rest)) => harness_drift::run(rest),
        Some((&b"-h" | &b"--help", _)) => args::help(HELP),
        Some((&other, _)) => args::usage_error("gsd", "unknown subcommand", other),
        None => {
            args::warn(HELP);
            ExitCode::from(args::USAGE)
        }
    }
}
