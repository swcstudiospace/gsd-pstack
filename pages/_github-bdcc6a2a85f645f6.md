<!-- openwiki:v1 {"module":".github","sourcesHash":"f4daacd04680115e486915d94e423b557c006eda7a3942e53f5a1e0b8ca9deec","sourceSha":"8cf839c1156d9476189756e3c559657e5511ed9c","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase defines automated dependency updates and GitHub Actions workflows for building, testing, reviewing, and publishing.

## Interface

`.github/dependabot.yml` configures weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.

`.github/workflows/bazel.yml` exposes a `bazel` job triggered by pull requests, pushes to `main`, and manual dispatch. `.github/workflows/ci.yml` exposes `foundation` and `floor-py311` jobs on the same triggers. `.github/workflows/kernel.yml` exposes `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`; `changes` exports a `kernel` output used to gate later jobs. `.github/workflows/muse-review.yml` is triggered by `pull_request_target` events and manual dispatch with `pr_number`, `head_ref`, `head_sha`, and `head_author` inputs, and exports resolved PR coordinates from its `pr` step. `.github/workflows/openwiki.yml` is triggered by pushes to `main` and manual dispatch with a `max_pages` input defaulting to `30`; its `build` job exports `publishable`. `.github/workflows/submodule-bump.yml` runs on a Monday 06:00 UTC schedule and manual dispatch.

## Contracts

`.github/workflows/bazel.yml` fails when `MODULE.bazel.lock` differs after `bazel mod deps --lockfile_mode=update`, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`.

`.github/workflows/ci.yml` fails on missing or empty `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md`, on a missing leading `#`, on mismatched `.gitmodules` entries, and when no installer script is found. It runs `ruff`, script self-tests guarded by a `--self-test` grep, `python3 -m unittest discover -s tests`, TypeScript checks with strict `tsc`, and quality-gate subcommands. `floor-py311` repeats dependency installation and unit tests under Python 3.11.

`.github/workflows/kernel.yml` sets `kernel=true` when the base commit is not an ancestor of `HEAD` or when listed paths differ. `kernel-gate` succeeds only when each needed job result is `success`, or `skipped` while `kernel=false`.

`.github/workflows/muse-review.yml` exits before checkout resolution completes when PR coordinates remain empty or `isCrossRepository` is not `false`; on dispatched runs it also exits when supplied `head_sha` or `head_ref` differ from the API values. It verifies that the `.muse-reviewer` checkout is not a symlink, its `HEAD` equals `REVIEWER_REF`, and its status is empty. Muse and OMP installs compare downloaded artifacts against pinned SHA-256 values; the Qwen install compares an `npm pack` tarball against a pinned SHA-512 integrity string.

`.github/workflows/openwiki.yml` restricts `build` to `refs/heads/main`, treats generator exit codes 0 and 1 as publishable, and allows `publish` only when that output is `true`. `.github/workflows/submodule-bump.yml` exits without opening a pull request when `git diff --quiet` shows no submodule change.

## Connections

The workflows invoke repository paths including `omp-plugin/scripts/*.py`, `core_app`, `tests`, `rust`, `rattle`, `requirements.txt`, and `requirements-ci.txt`. They use pinned GitHub Actions for checkout, Python, Node, Bazel, Bun, artifact transfer, and GitHub App token creation.

`.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` fetch external reviewer or generator source from `swcstudiospace/ultrathink` at pinned commits and download a Muse binary through a manifest whose SHA-256 must match a pinned value. `.github/workflows/kernel.yml` downloads Bazelisk from a pinned release URL and verifies its SHA-256. `.github/workflows/submodule-bump.yml` reads submodule URLs and branch settings from `.gitmodules` and creates pull requests with `gh`.

## Review notes

Check trigger, `permissions`, `concurrency`, and runner expressions together, especially the job-level write grants in `.github/workflows/muse-review.yml` and the write-only `publish` job in `.github/workflows/openwiki.yml`. Check every pinned action, binary version, digest, and `REVIEWER_REF` change as a paired update. Verify that path lists in `.github/workflows/kernel.yml`, doc and submodule assertions in `.github/workflows/ci.yml`, and artifact names and paths still match the files and scripts they invoke.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
