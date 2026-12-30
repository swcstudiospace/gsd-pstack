//! `argparse` as CPython 3.12 runs it, for the parsers that have subcommands, choices or exclusive
//! groups. [`crate::args`] reads the flat parsers. Only what the ported scripts declare is here: flags,
//! options with one value, positionals that take one word, at most one or one and more, one exclusive
//! group per parser and nested subcommands. `-h` and `--help` are always there.

use regex::Regex;

use crate::args::split_attached;
use crate::pytext::{self, is_decimal};

/// How many words an argument takes.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Takes {
    Nothing,
    One,
    /// `nargs="?"`
    Optional,
    /// `nargs="+"`
    Many,
}

pub(crate) struct Argument {
    /// The long option with its dashes, or the name of a positional.
    name: &'static str,
    takes: Takes,
    required: bool,
    choices: &'static [&'static str],
    /// Whether the argument's `type` takes a word.
    accepts: fn(&[u8]) -> bool,
}

impl Argument {
    const fn new(name: &'static str, takes: Takes) -> Self {
        Self {
            name,
            takes,
            required: false,
            choices: &[],
            accepts: |_| true,
        }
    }

    /// `action="store_true"`
    pub(crate) const fn flag(name: &'static str) -> Self {
        Self::new(name, Takes::Nothing)
    }

    pub(crate) const fn option(name: &'static str) -> Self {
        Self::new(name, Takes::One)
    }

    pub(crate) const fn positional(name: &'static str, takes: Takes) -> Self {
        Self::new(name, takes)
    }

    pub(crate) const fn choices(mut self, choices: &'static [&'static str]) -> Self {
        self.choices = choices;
        self
    }

    /// `required=True`
    pub(crate) const fn required(mut self) -> Self {
        self.required = true;
        self
    }

    /// `type=`, as the test that its conversion doesn't raise.
    pub(crate) const fn typed(mut self, accepts: fn(&[u8]) -> bool) -> Self {
        self.accepts = accepts;
        self
    }

    fn is_option(&self) -> bool {
        self.name.starts_with('-')
    }
}

pub(crate) struct Parser {
    /// `allow_abbrev`, which a subcommand's parser doesn't take over from the one above it.
    pub(crate) abbreviates: bool,
    pub(crate) arguments: &'static [Argument],
    /// The names in the mutually exclusive group.
    pub(crate) exclusive: &'static [&'static str],
    pub(crate) one_required: bool,
    /// The subcommands, declared after every argument above. None is required.
    pub(crate) commands: &'static [(&'static str, Parser)],
}

/// Why a command line gives no values.
pub(crate) enum Stop<'a> {
    Help,
    /// A message about one argument, for exit code 2.
    Refused(&'static str, &'a [u8]),
}

/// What a command line gave, in order, so that the last value of an option wins.
#[derive(Default)]
pub(crate) struct Given<'a> {
    pub(crate) command: Option<&'static str>,
    values: Vec<(&'static str, &'a [u8])>,
}

impl<'a> Given<'a> {
    pub(crate) fn has(&self, name: &str) -> bool {
        self.values.iter().any(|(given, _)| *given == name)
    }

    pub(crate) fn last(&self, name: &str) -> Option<&'a [u8]> {
        self.all(name).last()
    }

    pub(crate) fn all(&self, name: &str) -> impl Iterator<Item = &'a [u8]> {
        self.values
            .iter()
            .filter(move |(given, _)| *given == name)
            .map(|&(_, value)| value)
    }
}

/// An option a word can name.
#[derive(Clone, Copy)]
enum Known {
    Help,
    Argument(&'static Argument),
}

impl Known {
    fn takes_one(self) -> bool {
        matches!(self, Self::Argument(argument) if argument.takes != Takes::Nothing)
    }
}

/// One reading of a word that starts with `-`.
#[derive(Clone, Copy)]
struct Option_<'a> {
    known: Option<Known>,
    /// Whether the option's name has one dash, so that more letters can follow it.
    short: bool,
    /// Whether the value was attached with `=`.
    equals: bool,
    attached: Option<&'a [u8]>,
}

impl<'a> Option_<'a> {
    fn new(known: Option<Known>, name: &[u8], equals: bool, attached: Option<&'a [u8]>) -> Self {
        Self {
            known,
            short: name.get(1) != Some(&b'-'),
            equals,
            attached,
        }
    }
}

#[derive(Clone, Copy)]
enum Positional {
    Argument(&'static Argument),
    Command,
}

impl Positional {
    fn pattern(self) -> &'static str {
        match self {
            Self::Command => "(-*A[-AO]*)",
            Self::Argument(argument) => match argument.takes {
                Takes::Optional => "(-*A?-*)",
                Takes::Many => "(-*A[A-]*)",
                Takes::One | Takes::Nothing => "(-*A-*)",
            },
        }
    }
}

impl Parser {
    pub(crate) fn parse<'a>(&'static self, arguments: &[&'a [u8]]) -> Result<Given<'a>, Stop<'a>> {
        let mut given = Given::default();
        match self.parse_known(arguments, &mut given)? {
            Some(extra) => Err(Stop::Refused("unrecognized argument", extra)),
            None => Ok(given),
        }
    }

    fn options(&'static self) -> impl Iterator<Item = (&'static str, Known)> {
        ["-h", "--help"]
            .into_iter()
            .map(|name| (name, Known::Help))
            .chain(
                self.arguments
                    .iter()
                    .filter(|argument| argument.is_option())
                    .map(|argument| (argument.name, Known::Argument(argument))),
            )
    }

    fn named(&'static self, word: &[u8]) -> Option<Known> {
        self.options()
            .find(|(name, _)| name.as_bytes() == word)
            .map(|(_, known)| known)
    }

    /// `_parse_optional`: every option that `word` can be, or nothing where it is a value.
    fn readings<'a>(&'static self, word: &'a [u8]) -> Vec<Option_<'a>> {
        if word.first() != Some(&b'-') {
            return Vec::new();
        }
        if let Some(known) = self.named(word) {
            return vec![Option_::new(Some(known), word, false, None)];
        }
        if word.len() == 1 {
            return Vec::new();
        }
        let (head, tail) = split_attached(word);
        if tail.is_some()
            && let Some(known) = self.named(head)
        {
            return vec![Option_::new(Some(known), head, true, tail)];
        }
        let long = word[1] == b'-';
        let mut found = Vec::new();
        for (name, known) in self.options() {
            let prefix = self.abbreviates && name.as_bytes().starts_with(head);
            if !long && name.as_bytes() == &word[..2] {
                found.push(Option_::new(
                    Some(known),
                    name.as_bytes(),
                    false,
                    Some(&word[2..]),
                ));
            } else if prefix {
                found.push(Option_::new(
                    Some(known),
                    name.as_bytes(),
                    tail.is_some(),
                    tail,
                ));
            }
        }
        if !found.is_empty() {
            return found;
        }
        if is_negative_number(word) || word.contains(&b' ') {
            return Vec::new();
        }
        vec![Option_::new(None, word, false, None)]
    }

    /// `parse_known_args`: fills `given` and returns the first word that nothing took.
    fn parse_known<'a>(
        &'static self,
        arguments: &[&'a [u8]],
        given: &mut Given<'a>,
    ) -> Result<Option<&'a [u8]>, Stop<'a>> {
        // `O` for an option, `A` for a value, `-` for the first `--`, after which all are values.
        let mut pattern = String::with_capacity(arguments.len());
        let mut readings: Vec<Vec<Option_<'a>>> = Vec::with_capacity(arguments.len());
        let mut literal = false;
        for &word in arguments {
            let found = if literal || word == b"--" {
                Vec::new()
            } else {
                self.readings(word)
            };
            pattern.push(match () {
                () if literal => 'A',
                () if word == b"--" => '-',
                () if found.is_empty() => 'A',
                () => 'O',
            });
            literal |= word == b"--";
            readings.push(found);
        }

        let mut positionals: Vec<Positional> = self
            .arguments
            .iter()
            .filter(|argument| !argument.is_option())
            .map(Positional::Argument)
            .collect();
        if !self.commands.is_empty() {
            positionals.push(Positional::Command);
        }
        let mut extra = None;
        let mut start = 0;
        while let Some(next) = (start..arguments.len()).find(|&at| !readings[at].is_empty()) {
            if start != next {
                let end = self.positionals(
                    arguments,
                    &pattern,
                    start,
                    &mut positionals,
                    given,
                    &mut extra,
                )?;
                let moved = end > start;
                start = end;
                if moved {
                    continue;
                }
            }
            if readings[start].is_empty() {
                extra = extra.or(arguments.get(start).copied());
                start = next;
            }
            start = self.option(
                arguments,
                &pattern,
                start,
                &readings[start],
                given,
                &mut extra,
            )?;
        }
        let stop = self.positionals(
            arguments,
            &pattern,
            start,
            &mut positionals,
            given,
            &mut extra,
        )?;
        extra = extra.or(arguments.get(stop).copied());

        let missing = positionals.iter().find_map(|positional| match positional {
            Positional::Argument(argument) if argument.takes != Takes::Optional => {
                Some(argument.name)
            }
            _ => None,
        });
        let missing = missing.or_else(|| {
            self.arguments
                .iter()
                .find(|argument| argument.required && !given.has(argument.name))
                .map(|argument| argument.name)
        });
        if let Some(name) = missing {
            return Err(Stop::Refused(
                "the following argument is required",
                name.as_bytes(),
            ));
        }
        if self.one_required && !self.exclusive.iter().any(|name| given.has(name)) {
            return Err(Stop::Refused(
                "one of a group is required",
                self.exclusive
                    .first()
                    .copied()
                    .unwrap_or_default()
                    .as_bytes(),
            ));
        }
        Ok(extra)
    }

    /// Records one value, with its choices and its exclusive group checked.
    fn take<'a>(
        &'static self,
        argument: &'static Argument,
        value: &'a [u8],
        given: &mut Given<'a>,
    ) -> Result<(), Stop<'a>> {
        if !(argument.accepts)(value) {
            return Err(Stop::Refused("invalid value", value));
        }
        if !argument.choices.is_empty()
            && !argument
                .choices
                .iter()
                .any(|choice| choice.as_bytes() == value)
        {
            return Err(Stop::Refused("invalid choice", value));
        }
        if self.exclusive.contains(&argument.name)
            && self
                .exclusive
                .iter()
                .any(|&other| other != argument.name && given.has(other))
        {
            return Err(Stop::Refused(
                "not allowed with another argument",
                argument.name.as_bytes(),
            ));
        }
        given.values.push((argument.name, value));
        Ok(())
    }

    /// `consume_optional`: takes the option at `at` and returns where to go on.
    fn option<'a>(
        &'static self,
        arguments: &[&'a [u8]],
        pattern: &str,
        at: usize,
        readings: &[Option_<'a>],
        given: &mut Given<'a>,
        extra: &mut Option<&'a [u8]>,
    ) -> Result<usize, Stop<'a>> {
        let word = arguments[at];
        let &[mut reading] = readings else {
            return Err(Stop::Refused("ambiguous option", word));
        };
        let mut taken: Vec<(Known, Option<&'a [u8]>)> = Vec::new();
        let stop = loop {
            let Some(known) = reading.known else {
                *extra = extra.or(Some(word));
                return Ok(at + 1);
            };
            let Some(attached) = reading.attached else {
                if !known.takes_one() {
                    taken.push((known, None));
                    break at + 1;
                }
                if pattern.as_bytes().get(at + 1) != Some(&b'A') {
                    return Err(Stop::Refused("expected one argument", word));
                }
                taken.push((known, Some(arguments[at + 1])));
                break at + 2;
            };
            if known.takes_one() {
                taken.push((known, Some(attached)));
                break at + 1;
            }
            // More letters after a one-letter flag are more one-letter options.
            let Some(&letter) = attached.first().filter(|_| reading.short) else {
                return Err(Stop::Refused("takes no value", word));
            };
            if reading.equals || letter == b'-' {
                return Err(Stop::Refused("takes no value", word));
            }
            taken.push((known, None));
            let Some(next) = self.named(&[b'-', letter]) else {
                *extra = extra.or(Some(word));
                break at + 1;
            };
            let rest = &attached[1..];
            reading.known = Some(next);
            reading.equals = rest.first() == Some(&b'=');
            reading.attached = match rest.strip_prefix(b"=") {
                Some(value) => Some(value),
                None => Some(rest).filter(|rest| !rest.is_empty()),
            };
        };
        for (known, value) in taken {
            match known {
                Known::Help => return Err(Stop::Help),
                Known::Argument(argument) => {
                    self.take(argument, value.unwrap_or_default(), given)?
                }
            }
        }
        Ok(stop)
    }

    /// `consume_positionals`: gives the values from `start` to as many positionals as they fill, and
    /// returns where those end.
    fn positionals<'a>(
        &'static self,
        arguments: &[&'a [u8]],
        pattern: &str,
        mut start: usize,
        positionals: &mut Vec<Positional>,
        given: &mut Given<'a>,
        extra: &mut Option<&'a [u8]>,
    ) -> Result<usize, Stop<'a>> {
        let counts = counts(positionals, &pattern[start..]);
        let filled: Vec<Positional> = positionals.drain(..counts.len()).collect();
        for (positional, count) in filled.into_iter().zip(counts) {
            let span = start..start + count;
            let mut words: Vec<&'a [u8]> = arguments[span.clone()].to_vec();
            // The first `--` among a positional's words is dropped. A subcommand keeps the ones that
            // aren't in front of its name, for its own parser.
            let dashes = match positional {
                Positional::Command => pattern.as_bytes().get(start) == Some(&b'-'),
                Positional::Argument(_) => pattern[span].contains('-'),
            };
            if dashes && let Some(at) = words.iter().position(|&word| word == b"--") {
                words.remove(at);
            }
            start += count;
            match positional {
                Positional::Argument(argument) => {
                    for word in words {
                        self.take(argument, word, given)?;
                    }
                }
                Positional::Command => {
                    let Some((&name, rest)) = words.split_first() else {
                        continue;
                    };
                    let Some((found, parser)) = self
                        .commands
                        .iter()
                        .find(|(command, _)| command.as_bytes() == name)
                    else {
                        return Err(Stop::Refused("invalid choice", name));
                    };
                    let left = parser.parse_known(rest, given)?;
                    *extra = extra.or(left);
                    given.command = Some(*found);
                }
            }
        }
        Ok(start)
    }
}

/// `_match_arguments_partial`: how many words each of the first positionals gets, for as many of them
/// as `pattern` can fill. An empty share right before an option waits for the words after it.
fn counts(positionals: &[Positional], pattern: &str) -> Vec<usize> {
    for filled in (1..=positionals.len()).rev() {
        let expression: String = std::iter::once("^")
            .chain(positionals[..filled].iter().map(|p| p.pattern()))
            .collect();
        // The expression is made of the fixed pieces above.
        let Ok(expression) = Regex::new(&expression) else {
            continue;
        };
        let Some(found) = expression.captures(pattern) else {
            continue;
        };
        let mut counts: Vec<usize> = found
            .iter()
            .skip(1)
            .map(|group| group.map_or(0, |group| group.len()))
            .collect();
        let end = found.get(0).map_or(0, |whole| whole.end());
        if pattern.as_bytes().get(end) == Some(&b'O') {
            while counts.last() == Some(&0) {
                counts.pop();
            }
        }
        return counts;
    }
    Vec::new()
}

/// `^-\d+$|^-\d*\.\d+$`, where `\d` is any decimal digit and `$` also stands before a last newline.
fn is_negative_number(word: &[u8]) -> bool {
    let points = pytext::decode(word);
    let points = points.strip_suffix(&[u32::from('\n')]).unwrap_or(&points);
    let Some((&dash, rest)) = points.split_first() else {
        return false;
    };
    let digits = |part: &[u32]| {
        part.iter()
            .all(|&point| char::from_u32(point).is_some_and(is_decimal))
    };
    dash == u32::from('-')
        && match rest.iter().position(|&point| point == u32::from('.')) {
            Some(dot) => digits(&rest[..dot]) && dot + 1 < rest.len() && digits(&rest[dot + 1..]),
            None => !rest.is_empty() && digits(rest),
        }
}

#[cfg(test)]
mod tests {
    use super::*;

    static PARSER: Parser = Parser {
        abbreviates: false,
        arguments: &[Argument::option("--repo"), Argument::flag("--json")],
        exclusive: &[],
        one_required: false,
        commands: &[
            (
                "add",
                Parser {
                    abbreviates: true,
                    arguments: &[
                        Argument::positional("text", Takes::Many),
                        Argument::option("--kind").choices(&["note", "seed"]),
                    ],
                    exclusive: &[],
                    one_required: false,
                    commands: &[],
                },
            ),
            (
                "promote",
                Parser {
                    abbreviates: true,
                    arguments: &[
                        Argument::positional("id", Takes::One),
                        Argument::positional("ref", Takes::Optional),
                        Argument::option("--promoted"),
                    ],
                    exclusive: &[],
                    one_required: false,
                    commands: &[],
                },
            ),
            (
                "close",
                Parser {
                    abbreviates: true,
                    arguments: &[
                        Argument::positional("id", Takes::One),
                        Argument::option("--built"),
                        Argument::option("--dropped"),
                    ],
                    exclusive: &["--built", "--dropped"],
                    one_required: true,
                    commands: &[],
                },
            ),
        ],
    };

    fn read(line: &str) -> String {
        let words: Vec<&[u8]> = line.split(' ').map(str::as_bytes).collect();
        match PARSER.parse(&words) {
            Ok(given) => std::iter::once(given.command.unwrap_or("-").to_owned())
                .chain(
                    given
                        .values
                        .iter()
                        .map(|(name, value)| format!("{name}={}", String::from_utf8_lossy(value))),
                )
                .collect::<Vec<_>>()
                .join(" "),
            Err(Stop::Help) => "help".to_owned(),
            Err(Stop::Refused(message, _)) => message.to_owned(),
        }
    }

    #[test]
    fn command_lines_as_argparse_reads_them() {
        for (line, read_as) in [
            ("--json", "- --json="),
            ("--repo r add a b", "add --repo=r text=a text=b"),
            ("add a --kind note", "add text=a --kind=note"),
            ("add --ki=seed a", "add --kind=seed text=a"),
            ("add -5 -x_y", "unrecognized argument"),
            ("add a --kind note b", "unrecognized argument"),
            ("add --kind bad -h", "invalid choice"),
            ("add -h --kind bad", "help"),
            ("add --nope -h", "help"),
            ("add", "the following argument is required"),
            ("add --json a", "unrecognized argument"),
            ("--jso add a", "unrecognized argument"),
            ("--repo add a", "invalid choice"),
            ("--repo", "expected one argument"),
            ("--json=1", "takes no value"),
            ("-hx", "help"),
            ("-h=x", "takes no value"),
            ("-h-x", "takes no value"),
            ("nope", "invalid choice"),
            ("add a -- -x", "add text=a text=-x"),
            ("add -- --kind", "add text=--kind"),
            ("promote S-1", "promote id=S-1"),
            ("promote S-1 r", "promote id=S-1 ref=r"),
            (
                "promote S-1 --promoted p r",
                "promote id=S-1 --promoted=p ref=r",
            ),
            ("promote --promoted p S-1", "promote --promoted=p id=S-1"),
            ("close S-1 --built 3", "close id=S-1 --built=3"),
            (
                "close S-1 --bu=3 --built 4",
                "close id=S-1 --built=3 --built=4",
            ),
            (
                "close S-1 --built 3 --dropped w",
                "not allowed with another argument",
            ),
            ("close S-1", "one of a group is required"),
            ("close --built 3", "the following argument is required"),
        ] {
            assert_eq!(read(line), read_as, "{line}");
        }
    }

    #[test]
    fn negative_numbers_as_argparse_matches_them() {
        for (word, number) in [
            ("-1", true),
            ("-.5", true),
            ("-1\n", true),
            ("-\u{663}", true),
            ("-1.", false),
            ("-", false),
            ("-1a", false),
        ] {
            assert_eq!(is_negative_number(word.as_bytes()), number, "{word:?}");
        }
    }
}
