//! Rust port of the Core run engine: the decision rules (`kernel`), the run records (`store`) and
//! Python-compatible output (`pyfmt`). See `rust/README.md`.

pub mod kernel;
pub mod pyfmt;
pub mod store;
