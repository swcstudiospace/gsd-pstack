//! `workbook-select`: the suite entry that a task text routes to, scored as `suite_route.py` scores it.
//! The selection log (`--log`) stays with the script.

use std::process::ExitCode;

use regex::bytes::{RegexBuilder, RegexSet, RegexSetBuilder};

use crate::args;
use crate::pytext::{is_space, is_word};
use crate::workbook_table::{ENTRIES, Entry, PRIORITY};

const COMMAND: &str = "gsd workbook-select";

const HELP: &str = "usage: gsd workbook-select (TASK... | --shape KEY | --explain TEXT) [--json]

Which suite entry a task text routes to. Exit code 0 for a confident match, 1 for the fallback.
The selection log (--log) is written by suite_route.py.";

/// The score below which the answer is `fallback`.
const THRESHOLD: u32 = 2;
/// How much of a text the cues see. Entry names count wherever they stand.
const MAX_CUE_CHARS: usize = 4096;
/// What an entry's own name in the text adds.
const NAMED: u32 = 5;

const SPEC: args::Spec = args::Spec {
    values: &["--shape", "--explain", "--log"],
    flags: &["--json"],
    python_only: &["--self-test"],
    operand: Some("task"),
};

/// The character that stands for `c` while the cues are matched: one ASCII byte that the patterns,
/// which are ASCII, treat as Python's `re` with `IGNORECASE` treats `c`.
fn stand_in(c: char) -> u8 {
    match c {
        // Python's ignore-case matching takes these four for ASCII letters.
        '\u{130}' | '\u{131}' => b'i',
        '\u{17f}' => b's',
        '\u{212a}' => b'k',
        ' ' | '\n' => c as u8,
        // Any other space is one for `\s` and none for a literal blank.
        c if is_space(c) => b'\t',
        c if c.is_ascii() => c as u8,
        // A letter or a number of another script: part of a word, and of no pattern.
        c if is_word(c) => b'_',
        _ => 1,
    }
}

/// How many characters of the text the cues see: a word that the bound cuts is left out whole.
fn cue_head(chars: &[char]) -> usize {
    match chars.get(MAX_CUE_CHARS) {
        None => chars.len(),
        Some(' ' | '\n') => MAX_CUE_CHARS,
        Some(_) => chars[..MAX_CUE_CHARS]
            .iter()
            .rposition(|&c| c == ' ' || c == '\n')
            .unwrap_or(0),
    }
}

/// A pattern of the script as this engine reads it. The script writes a chain of cues as atomic
/// lookaheads, so that a long line can't make it backtrack; this engine can't backtrack at all, and
/// takes the plain chain.
fn plain(pattern: &str) -> String {
    let mut plain = pattern.replace("(?=(", "");
    for group in 1..=9 {
        plain = plain.replace(&format!("))\\{group}"), "");
    }
    plain
}

fn cue_set(patterns: &[String]) -> RegexSet {
    RegexSetBuilder::new(patterns)
        .unicode(false)
        .case_insensitive(true)
        .multi_line(true)
        .size_limit(64 << 20)
        .build()
        .expect("the patterns are fixed and tested")
}

/// The pattern for an entry's own name, spelled as the script's `re.escape` spells it.
fn name_pattern(name: &str) -> String {
    format!(r"\b{}\b", name.replace('-', r"\-"))
}

/// One entry as a text scores it.
struct Scored {
    entry: &'static Entry,
    score: u32,
    /// The first three cues that the text has, in the script's spelling.
    cues: Vec<&'static str>,
}

struct Routed {
    /// Every entry but `fallback`, best first, ties in priority order.
    scored: Vec<Scored>,
    /// The entry whose own name stands first in the text.
    named: Option<&'static str>,
}

fn entry(name: &str) -> &'static Entry {
    ENTRIES
        .iter()
        .find(|entry| entry.name == name)
        .expect("every name is an entry")
}

fn read(text: &str) -> Routed {
    let chars: Vec<char> = text.chars().collect();
    // One byte a character, so that a place in `seen` is a place in the text.
    let seen: Vec<u8> = chars.iter().map(|&c| stand_in(c)).collect();
    let ranked: Vec<&'static Entry> = PRIORITY
        .iter()
        .filter(|&&name| name != "fallback")
        .map(|&name| entry(name))
        .collect();
    let patterns: Vec<String> = ranked
        .iter()
        .flat_map(|entry| entry.patterns.iter().map(|&(pattern, _)| plain(pattern)))
        .collect();
    let hits = cue_set(&patterns).matches(&seen[..cue_head(&chars)]);
    let names: Vec<String> = ranked
        .iter()
        .map(|entry| name_pattern(entry.name))
        .collect();
    let present = cue_set(&names).matches(&seen);
    let named = present
        .iter()
        .map(|at| {
            let found = RegexBuilder::new(&names[at])
                .unicode(false)
                .case_insensitive(true)
                .build()
                .expect("the names are fixed and tested")
                .find(&seen)
                .expect("the set found it");
            (found.start(), at)
        })
        .min()
        .map(|(_, at)| ranked[at].name);
    let mut next = 0;
    let mut scored: Vec<Scored> = ranked
        .iter()
        .enumerate()
        .map(|(at, &entry)| {
            // A cue spelled as the name's own pattern is that pattern to Python, which keeps one
            // compiled object for the two, so it too is looked for in the whole text.
            let bare = name_pattern(entry.name);
            let mut score = if present.matched(at) { NAMED } else { 0 };
            let mut cues = Vec::new();
            for &(pattern, weight) in entry.patterns {
                let found = if pattern == bare {
                    present.matched(at)
                } else {
                    hits.matched(next)
                };
                if found {
                    score += weight;
                    if cues.len() < 3 {
                        cues.push(pattern);
                    }
                }
                next += 1;
            }
            Scored { entry, score, cues }
        })
        .collect();
    // A stable sort, so that a tie keeps the priority order.
    scored.sort_by_key(|scored| std::cmp::Reverse(scored.score));
    Routed { scored, named }
}

/// `json.dumps` of one of this command's strings, none of which holds a control character.
fn quoted(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\""))
}

/// What `route_with_selection` says of a task text.
pub(crate) struct Selection {
    /// `None` where entries tie, and `fallback` where none is confident.
    pub(crate) entry: Option<&'static str>,
    pub(crate) mode: &'static str,
    pub(crate) rationale: String,
    /// The three best entries with their scores.
    pub(crate) scores: Vec<(&'static str, u32)>,
    pub(crate) candidates: Vec<&'static str>,
}

pub(crate) fn select(text: &str) -> Selection {
    let Routed { scored, named } = read(text);
    let best = &scored[0];
    let mut candidates: Vec<&'static str> = Vec::new();
    let (picked, mode, rationale) = if let Some(name) = named {
        (
            Some(name),
            "explicit",
            format!("explicit-name-wins: bare entry name '{name}' present in task text"),
        )
    } else if best.score < THRESHOLD {
        (
            Some("fallback"),
            "fallback",
            format!(
                "fallback: top score {} for '{}' is below confidence threshold {THRESHOLD}",
                best.score, best.entry.name
            ),
        )
    } else {
        let tied: Vec<&'static str> = scored
            .iter()
            .filter(|scored| scored.score == best.score)
            .map(|scored| scored.entry.name)
            .collect();
        if tied.len() > 1 {
            let rationale = format!(
                "ambiguous: tied top score {} for {} at or above threshold {THRESHOLD}; no entry auto-picked",
                best.score,
                tied.join(", ")
            );
            candidates = tied;
            (None, "ambiguous", rationale)
        } else {
            let second = &scored[1];
            let mut rationale = format!(
                "autonomous winner '{}' score {} margin {} over runner-up '{}' ({})",
                best.entry.name,
                best.score,
                best.score - second.score,
                second.entry.name,
                second.score
            );
            if !best.cues.is_empty() {
                rationale.push_str(" via cues: ");
                rationale.push_str(&best.cues.join(", "));
            }
            (Some(best.entry.name), "autonomous", rationale)
        }
    };
    let scores = scored[..3]
        .iter()
        .map(|scored| (scored.entry.name, scored.score))
        .collect();
    Selection {
        entry: picked,
        mode,
        rationale,
        scores,
        candidates,
    }
}

/// One pattern of an entry that a text hits, as `suite_route.entry_hits` yields it: the pattern,
/// its weight and the text it matched.
pub(crate) struct EntryHit {
    pub(crate) pattern: &'static str,
    pub(crate) weight: u32,
    pub(crate) group: String,
}

/// `suite_route.entry_hits`: the entry's patterns that a text hits, in table order. The bare name
/// pattern looks at the whole text; the rest see only the cue head.
pub(crate) fn entry_hits(text: &str, name: &str) -> Vec<EntryHit> {
    let entry = entry(name);
    let chars: Vec<char> = text.chars().collect();
    let seen: Vec<u8> = chars.iter().map(|&c| stand_in(c)).collect();
    let head = cue_head(&chars);
    let bare = name_pattern(name);
    let mut hits = Vec::new();
    for &(pattern, weight) in entry.patterns {
        let target = if pattern == bare {
            &seen[..]
        } else {
            &seen[..head]
        };
        let found = RegexBuilder::new(&plain(pattern))
            .unicode(false)
            .case_insensitive(true)
            .multi_line(pattern.starts_with('^'))
            .size_limit(64 << 20)
            .build()
            .ok()
            .and_then(|regex| regex.find(target));
        if let Some(found) = found {
            hits.push(EntryHit {
                pattern,
                weight,
                group: chars[found.start()..found.end()].iter().collect(),
            });
        }
    }
    hits
}

/// `suite_route.cue_head`: the part of a text that cue patterns see.
pub(crate) fn cue_head_text(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    chars[..cue_head(&chars)].iter().collect()
}

/// The selection that `--explain` prints, and whether it names an entry.
fn selection(text: &str) -> (String, bool) {
    let found = select(text);
    let scores: Vec<String> = found
        .scores
        .iter()
        .map(|&(entry, score)| format!("{{\"entry\": {}, \"score\": {score}}}", quoted(entry)))
        .collect();
    let candidates: Vec<String> = found.candidates.iter().map(|name| quoted(name)).collect();
    let line = format!(
        "{{\"entry\": {}, \"mode\": {}, \"rationale\": {}, \"scores\": [{}], \"candidates\": [{}]}}",
        found.entry.map_or_else(|| "null".to_owned(), quoted),
        quoted(found.mode),
        quoted(&found.rationale),
        scores.join(", "),
        candidates.join(", ")
    );
    (line, found.entry.is_some_and(|name| name != "fallback"))
}

/// An argument as the script reads it: each byte that isn't UTF-8 becomes `?`.
fn text_of(argument: &[u8]) -> String {
    let mut text = String::new();
    for chunk in argument.utf8_chunks() {
        text.push_str(chunk.valid());
        text.extend(chunk.invalid().iter().map(|_| '?'));
    }
    text
}

fn shown(line: &str, matched: bool) -> ExitCode {
    let printed = args::print(line);
    if printed != ExitCode::SUCCESS || matched {
        printed
    } else {
        ExitCode::from(args::FAILED)
    }
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let known = |option: &str, value: &[u8]| {
        option != "--shape" || ENTRIES.iter().any(|entry| entry.name.as_bytes() == value)
    };
    let given = match args::parse_words(arguments, &SPEC, known) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |name: &str| {
        given
            .iter()
            .rev()
            .find(|(option, _)| *option == name)
            .map(|&(_, value)| value)
    };
    let words: Vec<String> = given
        .iter()
        .filter(|(option, _)| *option == "task")
        .map(|&(_, word)| text_of(word))
        .collect();
    let task = words.join(" ");
    let shape = last("--shape");
    let explain = last("--explain").map(text_of);
    let clash = if explain.is_some() && !words.is_empty() {
        Some("--explain and positional task text are mutually exclusive")
    } else if explain.is_some() && shape.is_some() {
        Some("--explain and --shape are mutually exclusive")
    } else if shape.is_some() && !words.is_empty() {
        Some("--shape and positional task text are mutually exclusive")
    } else if shape.is_none() && explain.is_none() && task.chars().all(is_space) {
        Some("task text, --shape KEY, or --explain TEXT is required")
    } else {
        None
    };
    if let Some(message) = clash {
        args::warn(&format!("{COMMAND}: error: {message}"));
        return ExitCode::from(args::USAGE);
    }
    if last("--log").is_some() {
        args::warn(&format!(
            "{COMMAND}: error: the selection log is written by suite_route.py: --log"
        ));
        return ExitCode::from(args::USAGE);
    }
    if let Some(text) = explain {
        let (line, matched) = selection(&text);
        return shown(&line, matched);
    }
    let (picked, score) = match shape {
        Some(shape) => (entry(&String::from_utf8_lossy(shape)), None),
        None => {
            let best = &read(&task).scored[0];
            if best.score < THRESHOLD {
                (entry("fallback"), Some(best.score))
            } else {
                (best.entry, Some(best.score))
            }
        }
    };
    let matched = picked.name != "fallback";
    let line = if last("--json").is_some() {
        format!(
            "{{\"entry\": {}, \"workbook\": {}, \"done_check\": {}, \"score\": {}, \"matched\": {matched}}}",
            quoted(picked.name),
            quoted(picked.workbook),
            quoted(picked.done_check),
            score.map_or_else(|| "null".to_owned(), |score| score.to_string())
        )
    } else {
        format!(
            "entry={}\nworkbook={}\ndone_check={}",
            picked.name, picked.workbook, picked.done_check
        )
    };
    shown(&line, matched)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_table_is_one_the_matching_can_trust() {
        assert_eq!(ENTRIES.len(), PRIORITY.len());
        for name in PRIORITY {
            assert_eq!(entry(name).name, *name);
        }
        for entry in ENTRIES {
            for text in [entry.name, entry.workbook, entry.done_check] {
                assert!(!text.chars().any(char::is_control), "{text}");
            }
            for &(pattern, _) in entry.patterns {
                // `stand_in` gives these two to characters that no pattern may name.
                assert!(pattern.is_ascii() && !pattern.contains('_'), "{pattern}");
                assert!(!plain(pattern).contains("(?="), "{pattern}");
            }
        }
    }

    #[test]
    fn a_chain_of_lookaheads_is_the_plain_chain() {
        assert_eq!(
            plain(r"^(?=(.*?watch))\1(?=(.*?\b(?:ci|prs?)\b))\2.*?(?:green|status)"),
            r"^.*?watch.*?\b(?:ci|prs?)\b.*?(?:green|status)"
        );
    }

    #[test]
    fn letters_and_spaces_of_other_scripts() {
        let seen: Vec<u8> = "\u{130}\u{131}\u{17f}\u{212a} \n\t\u{a0}\u{1c}é½\u{301}\u{2019}"
            .chars()
            .map(stand_in)
            .collect();
        assert_eq!(seen, b"iisk \n\t\t\t__\x01\x01");
    }

    #[test]
    fn a_cue_that_is_the_name_is_looked_for_everywhere() {
        let score = |text: &str| {
            let routed = read(text);
            routed
                .scored
                .iter()
                .find(|scored| scored.entry.name == "investigate")
                .map(|scored| scored.score)
        };
        let far = format!("{} investigate", "a".repeat(MAX_CUE_CHARS));
        assert_eq!(score(&far), score("investigate"));
    }

    #[test]
    fn a_cut_word_is_out_of_the_cues() {
        let chars: Vec<char> = format!("{} debugger", "a".repeat(MAX_CUE_CHARS - 6))
            .chars()
            .collect();
        assert_eq!(cue_head(&chars), MAX_CUE_CHARS - 6);
    }
}
