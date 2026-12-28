// SPDX-License-Identifier: AGPL-3.0-or-later

//! Command lines and output, shared by the subcommands.

use std::io;

/// Exit codes that every subcommand shares.
pub const OK: i32 = 0;
pub const FAILED: i32 = 1;
pub const USAGE: i32 = 2;

pub const STDOUT: u32 = 1;
pub const STDERR: u32 = 2;

/// Writes all of `bytes` and then a newline. A closed pipe is reported by the result.
pub fn print(file: u32, bytes: &[u8]) -> bool {
    io::write_all(file, bytes).is_ok() && io::write_all(file, b"\n").is_ok()
}

/// Reports a command line that can't be used.
pub fn usage_error(command: &str, message: &str, argument: &[u8]) -> i32 {
    let mut line = Vec::new();
    line.extend_from_slice(b"gsd ");
    line.extend_from_slice(command.as_bytes());
    line.extend_from_slice(b": error: ");
    line.extend_from_slice(message.as_bytes());
    if !argument.is_empty() {
        line.extend_from_slice(b": ");
        line.extend_from_slice(argument);
    }
    print(STDERR, &line);
    USAGE
}

/// One argument of a command line.
pub enum Argument<'a> {
    /// `--name` or `--name=value`.
    Option { name: &'a [u8], value: Option<&'a [u8]> },
    Operand(&'a [u8]),
}

pub fn read(argument: &[u8]) -> Argument<'_> {
    if argument.len() < 2 || argument[0] != b'-' {
        return Argument::Operand(argument);
    }
    for (index, &byte) in argument.iter().enumerate() {
        if byte == b'=' {
            return Argument::Option { name: &argument[..index], value: Some(&argument[index + 1..]) };
        }
    }
    Argument::Option { name: argument, value: None }
}
