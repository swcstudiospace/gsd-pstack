//! Command lines read as Python's `argparse` reads them, and the messages and exit codes the ports share.

use std::io::{self, Write};
use std::process::ExitCode;

pub const FAILED: u8 = 1;
pub const USAGE: u8 = 2;

/// Writes `text` and a newline to standard output. A closed pipe fails the command.
pub fn print(text: &str) -> ExitCode {
    let mut out = io::stdout().lock();
    match writeln!(out, "{text}").and_then(|()| out.flush()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => ExitCode::from(FAILED),
    }
}

/// Writes bytes and a newline to standard output, for text that needn't be UTF-8.
pub fn print_bytes(bytes: &[u8]) -> ExitCode {
    let mut out = io::stdout().lock();
    match out
        .write_all(bytes)
        .and_then(|()| out.write_all(b"\n"))
        .and_then(|()| out.flush())
    {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => ExitCode::from(FAILED),
    }
}

pub fn help(text: &str) -> ExitCode {
    print(text)
}

/// Writes `text` and a newline to standard error. A write that fails changes nothing: there is nowhere
/// left to report it, and the command's own exit code still says what happened.
pub fn warn(text: &str) {
    let _ = writeln!(io::stderr().lock(), "{text}");
}

/// A name or argument as it may appear in a message: it can hold anything, and control bytes must not
/// reach the terminal.
pub fn printable(text: &[u8]) -> String {
    let safe: Vec<u8> = text
        .iter()
        .map(|&byte| if byte.is_ascii_control() { b'?' } else { byte })
        .collect();
    String::from_utf8_lossy(&safe).into_owned()
}

/// Reports a command line that can't be used.
pub fn usage_error(command: &str, message: &str, argument: &[u8]) -> ExitCode {
    warn(&format!(
        "{command}: error: {message}: {}",
        printable(argument)
    ));
    ExitCode::from(USAGE)
}

/// The long options of one subcommand, as its Python parser declares them. `-h` and `--help` are
/// always there.
pub struct Spec {
    /// Options that take a value.
    pub values: &'static [&'static str],
    /// Options that take none.
    pub flags: &'static [&'static str],
    /// Flags that only the Python script runs. The port doesn't know them, but they are still options
    /// and never another option's value.
    pub python_only: &'static [&'static str],
    /// The name of the one optional operand (`nargs="?"`), for the parsers that have one.
    pub operand: Option<&'static str>,
}

pub enum Parsed<'a> {
    Help,
    /// The values given, in order, so that the last one for an option wins.
    Values(Vec<(&'static str, &'a [u8])>),
}

/// A message about one argument.
pub type Unusable<'a> = (&'static str, &'a [u8]);

/// Reads the arguments as `argparse` does for a parser with `allow_abbrev=False` and at most one
/// optional operand, which is returned under its name.
pub fn parse<'a>(arguments: &[&'a [u8]], spec: &Spec) -> Result<Parsed<'a>, Unusable<'a>> {
    parse_checked(arguments, spec, |_, _| true)
}

/// The same for a parser with typed options: `takes` says whether the type takes a value. `argparse`
/// asks as it reads, so a value it refuses beats a later `--help`.
pub fn parse_checked<'a>(
    arguments: &[&'a [u8]],
    spec: &Spec,
    takes: impl Fn(&str, &[u8]) -> bool,
) -> Result<Parsed<'a>, Unusable<'a>> {
    read(arguments, spec, takes, false)
}

/// The same for a parser whose operand takes any number of words (`nargs="*"`). `argparse` gives it
/// the first run of words that no option breaks, and reports the words after that. The flags given
/// are returned too, each with an empty value.
pub fn parse_words<'a>(
    arguments: &[&'a [u8]],
    spec: &Spec,
    takes: impl Fn(&str, &[u8]) -> bool,
) -> Result<Parsed<'a>, Unusable<'a>> {
    read(arguments, spec, takes, true)
}

fn read<'a>(
    arguments: &[&'a [u8]],
    spec: &Spec,
    takes: impl Fn(&str, &[u8]) -> bool,
    many: bool,
) -> Result<Parsed<'a>, Unusable<'a>> {
    let options: Vec<&str> = ["-h", "--help"]
        .iter()
        .chain(spec.values)
        .chain(spec.flags)
        .chain(spec.python_only)
        .copied()
        .collect();
    let mut given = Vec::new();
    // As in `argparse`, what it doesn't know is reported at the end, so a later `--help` still wins.
    let mut unknown = None;
    let mut taken = false;
    let mut rest = arguments.iter().copied().peekable();
    while let Some(argument) = rest.next() {
        // After `--` everything is an operand. Only one can be taken.
        if argument == b"--" {
            match spec.operand {
                Some(name) if !taken && many => {
                    given.extend(rest.by_ref().map(|value| (name, value)));
                }
                Some(name) if !taken => {
                    given.extend(rest.next().map(|value| (name, value)));
                    unknown = unknown.or(rest.next());
                }
                _ => unknown = unknown.or(Some(argument)),
            }
            break;
        }
        // `-h` with more letters attached still asks for help.
        if argument.starts_with(b"-h") && argument.get(2) != Some(&b'=') {
            return Ok(Parsed::Help);
        }
        if let Some(operand) = spec
            .operand
            .filter(|_| !taken && is_value(argument, &options))
        {
            given.push((operand, argument));
            taken = true;
            if many {
                // The first `--` in a run is dropped, and everything after it belongs to the run.
                while let Some(next) =
                    rest.next_if(|next| *next == b"--".as_slice() || is_value(next, &options))
                {
                    if next == b"--" {
                        given.extend(rest.by_ref().map(|value| (operand, value)));
                        break;
                    }
                    given.push((operand, next));
                }
                continue;
            }
            // A `--` right after the operand goes with it.
            if rest.next_if_eq(&b"--".as_slice()).is_some() {
                unknown = unknown.or(rest.next());
                break;
            }
            continue;
        }
        let (name, attached) = split_attached(argument);
        if let Some(&option) = spec.values.iter().find(|option| option.as_bytes() == name) {
            let value = match attached {
                Some(value) => value,
                None => rest
                    .next_if(|next| is_value(next, &options))
                    .ok_or(("expected one argument", name))?,
            };
            if !takes(option, value) {
                return Err(("invalid value", value));
            }
            given.push((option, value));
            continue;
        }
        let is_flag = options.iter().any(|option| option.as_bytes() == name);
        if is_flag && attached.is_some() {
            return Err(("takes no value", name));
        }
        if name == b"--help" {
            return Ok(Parsed::Help);
        }
        match spec.flags.iter().find(|flag| flag.as_bytes() == name) {
            Some(&flag) if many => given.push((flag, b"".as_slice())),
            Some(_) => {}
            None => unknown = unknown.or(Some(argument)),
        }
    }
    match unknown {
        Some(argument) => Err(("unrecognized argument", argument)),
        None => Ok(Parsed::Values(given)),
    }
}

/// Whether an argument after an option is that option's value, by `argparse`'s rule for a parser with no
/// numeric options and no abbreviations, whose option names are `options`: anything that doesn't start
/// with `-`, a lone `-`, and, unless it names an option, a negative number or text with a space. It names
/// one as the whole name, as `name=value`, or as a one-letter name with more attached.
pub fn is_value(argument: &[u8], options: &[&str]) -> bool {
    let Some(rest) = argument.strip_prefix(b"-") else {
        return true;
    };
    if rest.is_empty() {
        return true;
    }
    let name = split_attached(argument).0;
    let names = |option: &str| {
        option.as_bytes() == name || (option.len() == 2 && argument.starts_with(option.as_bytes()))
    };
    !options.iter().any(|option| names(option)) && (is_number(rest) || argument.contains(&b' '))
}

/// `name=value` as its two parts, or the whole argument with no value.
pub fn split_attached(argument: &[u8]) -> (&[u8], Option<&[u8]>) {
    match argument.iter().position(|&byte| byte == b'=') {
        Some(at) => (&argument[..at], Some(&argument[at + 1..])),
        None => (argument, None),
    }
}

/// `\d+` or `\d*\.\d+`.
fn is_number(text: &[u8]) -> bool {
    let digits = |part: &[u8]| part.iter().all(u8::is_ascii_digit);
    match text.iter().position(|&byte| byte == b'.') {
        Some(dot) => {
            digits(&text[..dot]) && !text[dot + 1..].is_empty() && digits(&text[dot + 1..])
        }
        None => !text.is_empty() && digits(text),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const OPTIONS: &[&str] = &["-h", "--help", "--repo", "--json"];

    #[test]
    fn values_as_argparse_takes_them() {
        for value in ["a", "", "-", "-5", "-.5", "-a b", "--a b", "--json x"] {
            assert!(is_value(value.as_bytes(), OPTIONS), "{value:?}");
        }
        for option in ["-x", "--", "-5e3", "--json", "--json=a b", "-h x", "-hx y"] {
            assert!(!is_value(option.as_bytes(), OPTIONS), "{option:?}");
        }
    }

    #[test]
    fn one_operand_wherever_argparse_takes_it() {
        const SPEC: Spec = Spec {
            values: &["--root"],
            flags: &[],
            python_only: &[],
            operand: Some("file"),
        };
        let read = |line: &str| {
            let arguments: Vec<&[u8]> = line.split(' ').map(str::as_bytes).collect();
            match parse(&arguments, &SPEC) {
                Ok(Parsed::Values(given)) => given
                    .iter()
                    .map(|(name, value)| format!("{name}={}", String::from_utf8_lossy(value)))
                    .collect::<Vec<_>>()
                    .join(" "),
                Ok(Parsed::Help) => "help".to_owned(),
                Err((message, _)) => message.to_owned(),
            }
        };
        for (line, taken) in [
            ("a", "file=a"),
            ("--root r a", "--root=r file=a"),
            ("a --root r", "file=a --root=r"),
            ("-5", "file=-5"),
            ("-", "file=-"),
            ("-- -x", "file=-x"),
            ("a --", "file=a"),
            ("--", ""),
            ("a b", "unrecognized argument"),
            ("a -- b", "unrecognized argument"),
            ("-- a b", "unrecognized argument"),
            ("a --root r --", "unrecognized argument"),
            ("--root -- a", "expected one argument"),
        ] {
            assert_eq!(read(line), taken, "{line}");
        }
    }

    #[test]
    fn a_run_of_words_as_argparse_takes_it() {
        const SPEC: Spec = Spec {
            values: &["--root"],
            flags: &["--json"],
            python_only: &[],
            operand: Some("word"),
        };
        let read = |line: &str| {
            let arguments: Vec<&[u8]> = line.split(' ').map(str::as_bytes).collect();
            match parse_words(&arguments, &SPEC, |_, _| true) {
                Ok(Parsed::Values(given)) => given
                    .iter()
                    .filter(|(name, _)| *name == "word")
                    .map(|(_, value)| String::from_utf8_lossy(value))
                    .collect::<Vec<_>>()
                    .join(" "),
                Ok(Parsed::Help) => "help".to_owned(),
                Err((message, _)) => message.to_owned(),
            }
        };
        for (line, taken) in [
            ("a b c", "a b c"),
            ("--json a b", "a b"),
            ("a b --json", "a b"),
            ("--root r a b --json", "a b"),
            ("a --json b", "unrecognized argument"),
            ("a -- b --json", "a b --json"),
            ("-- -- a", "-- a"),
            ("-- a -- b", "a -- b"),
            ("a --json -- b", "unrecognized argument"),
            ("a -x", "unrecognized argument"),
        ] {
            assert_eq!(read(line), taken, "{line}");
        }
    }

    #[test]
    fn control_bytes_never_reach_a_message() {
        assert_eq!(printable(b"a\x1b[31m\n\x7f"), "a?[31m??");
    }
}
