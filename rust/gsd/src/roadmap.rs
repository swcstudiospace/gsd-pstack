//! The lines of `.planning/ROADMAP.md` and `STATE.md` and the names of the phase directories, read as
//! the patterns that the planning scripts share read them.

use std::path::{Path, PathBuf};

use crate::files::{self, join};
use crate::pyjson::Value;
use crate::pytext::{digit, is_decimal, is_space, is_word};

/// The most digits Python's `int` reads from a string.
const MOST_DIGITS: usize = 4300;

/// A phase number of any size: its count of digits, then the digits without leading zeros, so that
/// numbers order as integers do.
pub(crate) type Number = (usize, String);

/// `int(digits)`, or `None` where Python refuses that many.
pub(crate) fn number(digits: &str) -> Option<Number> {
    if digits.chars().count() > MOST_DIGITS {
        return None;
    }
    let written: String = digits
        .chars()
        .map(|c| char::from(b'0' + u8::try_from(digit(c)).unwrap_or(0)))
        .collect();
    let written = match written.trim_start_matches('0') {
        "" => "0",
        rest => rest,
    };
    Some((written.len(), written.to_owned()))
}

pub(crate) fn printed(phase: &Number) -> Value {
    phase
        .1
        .parse()
        .map_or_else(|_| Value::Digits(phase.1.clone()), Value::Int)
}

/// The digits that `text` starts with, and what follows them.
fn digit_run(text: &str) -> Option<(&str, &str)> {
    let end = text.find(|c| !is_decimal(c)).unwrap_or(text.len());
    (end > 0).then(|| text.split_at(end))
}

/// `Phase\s+(\d+)\b` at the start of `text`: the digits.
pub(crate) fn phase(text: &str) -> Option<&str> {
    let rest = text.strip_prefix("Phase")?;
    if !rest.starts_with(is_space) {
        return None;
    }
    let (digits, after) = digit_run(rest.trim_start_matches(is_space))?;
    (!after.starts_with(is_word)).then_some(digits)
}

/// `(#{1,6})\s+` at the start of `text`: how deep, and what follows the white space.
pub(crate) fn heading(text: &str) -> Option<(usize, &str)> {
    let rest = text.trim_start_matches('#');
    let depth = text.len() - rest.len();
    ((1..=6).contains(&depth) && rest.starts_with(is_space))
        .then(|| (depth, rest.trim_start_matches(is_space)))
}

/// The digits of a phase heading, which may be set in by three characters of white space.
pub(crate) fn heading_phase(line: &str) -> Option<&str> {
    let marks = line.trim_start_matches(is_space);
    let set_in = line[..line.len() - marks.len()].chars().count();
    (set_in <= 3)
        .then(|| heading(marks))
        .flatten()
        .and_then(|(_, title)| phase(title))
}

/// What follows a list marker.
pub(crate) fn item(line: &str) -> Option<&str> {
    line.trim_start_matches(is_space)
        .strip_prefix(['-', '*', '+'])
}

/// A checkbox at the start of `text`: whether it is checked, and what follows it.
pub(crate) fn checkbox(text: &str) -> Option<(bool, &str)> {
    let mut rest = text.strip_prefix('[')?.chars();
    let checked = match rest.next()? {
        ' ' => false,
        'x' | 'X' => true,
        _ => return None,
    };
    let rest = rest.as_str().strip_prefix(']')?;
    Some((checked, rest.trim_start_matches(is_space)))
}

/// The digits of the phase a roadmap line names, as a heading or as a list item.
pub(crate) fn named_phase(line: &str) -> Option<&str> {
    heading_phase(line).or_else(|| {
        let listed = item(line)?.trim_start_matches(is_space);
        phase(checkbox(listed).map_or(listed, |(_, rest)| rest))
    })
}

/// `^(\d+)(?:[-_].*)?$`: the digits a phase directory's name starts with. `.` takes no line end, and
/// `$` also stands before a last one.
pub(crate) fn directory_digits(name: &[u32]) -> Option<String> {
    // A surrogate is no digit and no line end, so the replacement character stands for it.
    let name: String = name
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect();
    let name = name.strip_suffix('\n').unwrap_or(&name);
    let (digits, rest) = digit_run(name)?;
    (rest.is_empty() || (rest.starts_with(['-', '_']) && !rest.contains('\n')))
        .then(|| digits.to_owned())
}

/// The planning directory of a repository root, which may be that directory itself.
pub(crate) fn planning(root: &Path) -> PathBuf {
    if files::name(root) == b".planning" {
        root.to_path_buf()
    } else {
        join(root, b".planning")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_phases_as_the_pattern_does() {
        for (line, digits) in [
            ("## Phase 007: a", Some("007")),
            ("   - [X] Phase 10", Some("10")),
            ("* Phase\u{a0}\u{663}.", Some("\u{663}")),
            ("+[ ]Phase 2b", None),
            ("    # Phase 4", None),
            ("- [x]Phase 5_", None),
            ("- [y] Phase 6", None),
            ("####### Phase 8", None),
        ] {
            assert_eq!(named_phase(line), digits, "{line:?}");
        }
        assert_eq!(number("\u{660}07"), Some((1, "7".to_owned())));
    }

    #[test]
    fn reads_the_number_of_a_directory() {
        let digits =
            |name: &str| directory_digits(&name.chars().map(u32::from).collect::<Vec<_>>());
        assert_eq!(digits("12-x\n"), Some("12".to_owned()));
        assert_eq!(digits("12-x\ny"), None);
        assert_eq!(digits("12x"), None);
    }
}
