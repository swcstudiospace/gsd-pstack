// SPDX-License-Identifier: AGPL-3.0-or-later

//! File names as Python sees them: UTF-8, where each byte that isn't part of a valid sequence becomes
//! the surrogate `U+DC00 + byte` (`errors="surrogateescape"`). Comparing two decoded names orders them
//! as Python orders the two strings.

/// The lowercase hexadecimal digit of a value below 16.
pub fn hex(nibble: u8) -> u8 {
    if nibble < 10 {
        b'0' + nibble
    } else {
        b'a' + (nibble - 10)
    }
}

/// The code points of `bytes`.
pub fn decode(bytes: &[u8]) -> Vec<u32> {
    let mut points = Vec::new();
    let mut rest = bytes;
    while !rest.is_empty() {
        let valid = match core::str::from_utf8(rest) {
            Ok(text) => text.len(),
            Err(error) => error.valid_up_to(),
        };
        let (head, tail) = rest.split_at(valid);
        if let Ok(text) = core::str::from_utf8(head) {
            for character in text.chars() {
                points.push(character as u32);
            }
        }
        match tail.split_first() {
            Some((&byte, after)) => {
                points.push(0xDC00 + byte as u32);
                rest = after;
            }
            None => rest = tail,
        }
    }
    points
}
