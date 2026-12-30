//! Rust port of the Core run engine: the decision rules (`kernel`), the run records (`store`),
//! secret redaction (`redact`) and Python-compatible output (`pyfmt`). See `rust/README.md`.

pub mod kernel;
pub mod pyfmt;
pub mod redact;
pub mod store;
