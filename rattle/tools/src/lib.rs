// SPDX-License-Identifier: AGPL-3.0-or-later

//! The `/gsd-poteto` subcommands that are ported to Rattle. Each module behaves like the Python script
//! it replaces in what it reads, what it prints and how it exits.

pub mod cli;
pub mod files;
pub mod harness_drift;
pub mod json;
pub mod sha256;
pub mod text;
