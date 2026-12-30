//! Python's `int` where it can be of any size: read from text, added and written.

use crate::pyjson::Value;
use crate::pytext::{self, digit, is_decimal, is_space};

/// The most digits Python's `int` reads from a string or writes to one.
pub(crate) const MOST_DIGITS: usize = 4300;

/// A whole number that isn't negative: its count of digits, then the digits without leading zeros, so
/// that numbers order as integers do.
pub(crate) type Number = (usize, String);

fn written(digits: &str) -> Number {
    let written = match digits.trim_start_matches('0') {
        "" => "0",
        rest => rest,
    };
    (written.len(), written.to_owned())
}

/// `int(digits)` for decimal digits of any script, or `None` where Python refuses that many.
pub(crate) fn number(digits: &str) -> Option<Number> {
    if digits.chars().count() > MOST_DIGITS {
        return None;
    }
    let ascii: String = digits
        .chars()
        .map(|c| char::from(b'0' + u8::try_from(digit(c)).unwrap_or(0)))
        .collect();
    Some(written(&ascii))
}

/// `int(text)`: whether it is below zero, and how far from it. White space around it, a sign and
/// single `_` between digits are taken. `None` is Python's `ValueError`.
pub(crate) fn parse(text: &[u8]) -> Option<(bool, Number)> {
    let points = pytext::decode(text);
    let text: String = points
        .iter()
        .map(|&point| char::from_u32(point))
        .collect::<Option<String>>()?;
    // `int` takes ASCII white space as C does, which leaves out U+001C to U+001F.
    let text = text.trim_matches(|c: char| {
        if c.is_ascii() {
            matches!(c, '\t'..='\r' | ' ')
        } else {
            is_space(c)
        }
    });
    let (negative, digits) = match text.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, text.strip_prefix('+').unwrap_or(text)),
    };
    let grouped = digits
        .split('_')
        .all(|group| !group.is_empty() && group.chars().all(is_decimal));
    if !grouped {
        return None;
    }
    let number = number(&digits.replace('_', ""))?;
    Some((negative && number.1 != "0", number))
}

pub(crate) fn add(one: &Number, other: &Number) -> Number {
    let mut digits = Vec::with_capacity(one.0.max(other.0) + 1);
    let (mut one, mut other) = (one.1.bytes().rev(), other.1.bytes().rev());
    let mut carry = 0;
    loop {
        let (left, right) = (one.next(), other.next());
        if left.is_none() && right.is_none() && carry == 0 {
            break;
        }
        let sum = left.map_or(0, |d| d - b'0') + right.map_or(0, |d| d - b'0') + carry;
        digits.push(char::from(b'0' + sum % 10));
        carry = sum / 10;
    }
    written(&digits.iter().rev().collect::<String>())
}

pub(crate) fn printed(number: &Number) -> Value {
    number
        .1
        .parse()
        .map_or_else(|_| Value::Digits(number.1.clone()), Value::Int)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_and_adds_as_int_does() {
        for (text, read) in [
            (" 1_000\n", Some((false, "1000"))),
            ("-007", Some((true, "7"))),
            ("+\u{663}", Some((false, "3"))),
            ("-0", Some((false, "0"))),
            ("1__0", None),
            ("_1", None),
            ("1_", None),
            ("0x1", None),
            ("\u{a0}1\u{b}", Some((false, "1"))),
            ("\u{1c}1", None),
            ("- 1", None),
            ("", None),
        ] {
            let found = parse(text.as_bytes()).map(|(negative, number)| (negative, number.1));
            assert_eq!(found, read.map(|(n, d)| (n, d.to_owned())), "{text:?}");
        }
        let big = written("99999999999999999999");
        assert_eq!(add(&big, &written("1")).1, "100000000000000000000");
        assert_eq!(add(&written("0"), &written("0")).1, "0");
    }
}
