# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [5.0.0] - 2026-12-14

### Added

- Checkpointing: PR creation captures a snapshot of all projects registered
  in the checkpoint config under one global checkpoint, with per-project
  manifests; rollback is all-or-none (phase 19, PR #53).
- Substrate adapters for the Solana devnet, Databend/BendSQL, TimescaleDB,
  GreptimeDB, DragonflyDB, Hindsight, LightRAG, and Anda/KIP legs — real
  interfaces with local/simulated legs now, and live legs only when the
  environment credentials are present (never a fake pass) (phase 19,
  PR #53). No live leg is claimed: no such credentials existed on the
  dev host or CI, so every leg is simulated/unavailable as designed.
- Pinned Tornado app (Tornado is a pinned dependency via `pyproject.toml`
  and `requirements.txt`; CI installs it).
- Core Tornado app, fully configured (phase 18, PR #52): health/version
  endpoints, config, and graceful shutdown, hosting Core subcommand
  dispatch.
- Checkpoint hardening landed with phase 19 (PR #53): 401
  unauthenticated capture/rollback rejection, roots confinement,
  project existence/overlap validation, and symlink/mode/empty-dir
  snapshot fidelity.

### Changed

- Display name rebranded to "Core" (user-facing only; repository paths, the
  `/gsd-poteto` command, and `omp-plugin` paths are unchanged) (phase 17,
  PR #51).
- License clarified as AGPL-3.0-only; copyright holder is Spectrum Web Co
  (@swcstudiospace) (phase 17, PR #51).
- Installer now also installs the pinned Python dependencies
  (`pyproject.toml` / `requirements.txt`), including Tornado (phase 17,
  PR #51).

## [1.0.0] - 2026-12-10

### Added

- Initial submodule wiring (`7a9ddc0`): `gsd-core` and `plugins`
  submodules plus the `/gsd-poteto` Omp plugin.
- Poteto waves 2-4 glue, SKILL instructions, omp adapter, validator,
  schemas, and robustness docs (`ccdb9a1`, PR #1), reviewed via Muse.
