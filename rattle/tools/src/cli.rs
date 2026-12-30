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

/// A name or argument as it may appear in a message: it can hold anything, and control bytes must not reach
/// the terminal.
pub fn printable(text: &[u8]) -> Vec<u8> {
    text.iter().map(|&byte| if byte < 0x20 || byte == 0x7F { b'?' } else { byte }).collect()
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
        line.extend_from_slice(&printable(argument));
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

/// Whether an argument after an option is that option's value, by `argparse`'s rule for a parser with no
/// numeric options and no abbreviations, whose option names are `options`: anything that doesn't start with
/// `-`, a lone `-`, and, unless it names an option, a negative number or text with a space. It names one as
/// the whole name, as `name=value`, or as a one-letter name with more attached.
pub fn is_value(argument: &[u8], options: &[&[u8]]) -> bool {
    let Some((&b'-', rest)) = argument.split_first() else {
        return true;
    };
    if rest.is_empty() {
        return true;
    }
    let mut name = argument;
    for (index, &byte) in argument.iter().enumerate() {
        if byte == b'=' {
            name = &argument[..index];
            break;
        }
    }
    let names = |option: &[u8]| option == name || (option.len() == 2 && argument.starts_with(option));
    if options.iter().any(|&option| names(option)) {
        return false;
    }
    is_number(rest) || argument.contains(&b' ')
}

/// `\d+` or `\d*\.\d+`.
fn is_number(text: &[u8]) -> bool {
    let digits = |part: &[u8]| part.iter().all(u8::is_ascii_digit);
    match text.iter().position(|&byte| byte == b'.') {
        Some(dot) => digits(&text[..dot]) && !text[dot + 1..].is_empty() && digits(&text[dot + 1..]),
        None => !text.is_empty() && digits(text),
    }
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
