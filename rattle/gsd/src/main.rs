// SPDX-License-Identifier: AGPL-3.0-or-later

//! `gsd <subcommand> [arguments]`: picks the ported subcommand and exits with its code.

use gsd_tools::cli;
use gsd_tools::harness_drift;

const HELP: &str = "usage: gsd <subcommand> [arguments]

subcommands:
  harness-drift   inventory drift between plugins/pstack and its harness mirror";

fn dispatch(arguments: &[&[u8]]) -> i32 {
    match arguments.split_first() {
        Some((&b"harness-drift", rest)) => harness_drift::run(rest),
        Some((&b"-h", _)) | Some((&b"--help", _)) => {
            cli::print(cli::STDOUT, HELP.as_bytes());
            cli::OK
        }
        Some((&other, _)) => cli::usage_error("", "unknown subcommand", other),
        None => {
            cli::print(cli::STDERR, HELP.as_bytes());
            cli::USAGE
        }
    }
}

fn main() {
    let mut given = std::env::args();
    let _program = given.next_bytes();
    let mut arguments: Vec<&[u8]> = Vec::new();
    while let Some(argument) = given.next_bytes() {
        arguments.push(argument);
    }
    std::process::exit(dispatch(&arguments));
}
