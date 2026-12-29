//! File names as Python sees them: UTF-8, where each byte that isn't part of a valid sequence becomes
//! the surrogate `U+DC00 + byte` (`errors="surrogateescape"`). Rust strings can't hold a surrogate, so a
//! decoded name is a list of code points, which also orders two names as Python orders them.

pub fn decode(bytes: &[u8]) -> Vec<u32> {
    let mut points = Vec::with_capacity(bytes.len());
    for chunk in bytes.utf8_chunks() {
        points.extend(chunk.valid().chars().map(u32::from));
        points.extend(chunk.invalid().iter().map(|&byte| 0xDC00 + u32::from(byte)));
    }
    points
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_undecodable_byte_is_one_surrogate() {
        assert_eq!(decode(b"a\xe2\x82A"), [0x61, 0xDCE2, 0xDC82, 0x41]);
        assert_eq!(decode(b"\xed\xa0\x80"), [0xDCED, 0xDCA0, 0xDC80]);
        assert_eq!(decode("é😀".as_bytes()), [0xE9, 0x1F600]);
    }
}
