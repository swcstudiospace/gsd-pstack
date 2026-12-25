<!-- openwiki:v1 {"module":".github","sourcesHash":"2892a9132eb1abbe6cff3d12a809ee09746e03388881d2cddb65f3c577d66713","sourceSha":"942753960d0f360b5c1b2dd47bbca73b1366acef","sources":[".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase defines the GitHub Actions workflows that build, test, review, document, and maintain the repository.

## Interface

- `.github/workflows/bazel.yml` exports workflow `Bazel` with job `bazel`, triggered by `pull_request`, pushes to `main`, and `workflow_dispatch`.
- `.github/workflows/ci.yml` exports workflow `CI` with job `foundation`, triggered by `pull_request`, pushes to `main`, and `workflow_dispatch`.
- `.github/workflows/kernel.yml` exports workflow `Kernel` with jobs `rust`, `proofs`, and `kernel-parity`, triggered by `pull_request` and pushes to `main` when listed paths under `rattle/**`, `rust/**`, `omp-plugin/scripts/runner.py`, `omp-plugin/registry/tools.json`, `tests/test_kernel_parity.py`, or the workflow itself change.
- `.github/workflows/muse-review.yml` exports workflow `Muse Review` with job `muse-review`, triggered by `pull_request_target` for `opened`, `synchronize`, and `reopened`, and by `workflow_dispatch` with inputs `pr_number`, `head_ref`, `head_sha`, and `head_author`.
- `.github/workflows/openwiki.yml` exports workflow `OpenWiki` with jobs `build` and `publish`, triggered by pushes to `main` and `workflow_dispatch` with input `max_pages`.
- `.github/workflows/submodule-bump.yml` exports workflow `Submodule bump` with job `bump`, triggered on schedule `0 6 * * 1` and by `workflow_dispatch`.

## Contracts

- Top-level `permissions` are `contents: read` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, `.github/workflows/kernel.yml`, and `.github/workflows/submodule-bump.yml`; `.github/workflows/muse-review.yml` adds top-level `checks: read` and `pull-requests: read`; `.github/workflows/openwiki.yml` sets `contents: read`.
- Job-level write permissions occur only in `muse-review` in `.github/workflows/muse-review.yml` (`contents: write`, `checks: write`, `pull-requests: write`), `publish` in `.github/workflows/openwiki.yml` (`contents: write`), and the app-token step in `.github/workflows/submodule-bump.yml` requesting `contents: write` and `pull-requests: write` for the minted token.
- `.github/workflows/bazel.yml` runs `bazel mod deps --lockfile_mode=update` and exits `1` if `git status --porcelain -- MODULE.bazel.lock` is non-empty, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`; its artifact upload runs `if: always()` with `if-no-files-found: ignore`.
- `.github/workflows/ci.yml` steps use `set -euo pipefail` in several shell blocks and exit `1` on missing or empty required docs, missing leading `#`, missing `.gitmodules`, mismatched submodule `path`/`branch` values, missing installer scripts, and broken repo-relative Markdown links in checked files.
- `.github/workflows/kernel.yml` job `kernel-parity` declares `needs: proofs`; job `proofs` uploads artifact `gsd-kernel` with `retention-days: 3`; `rust` runs `cargo fmt --check`, `cargo clippy --locked --all-targets -- -D warnings`, `cargo test --locked`, and `cargo build --locked --release`.
- `.github/workflows/muse-review.yml` job `muse-review` runs only for `workflow_dispatch` or same-repository pull requests, resolves PR coordinates, exits `1` when coordinates remain empty, when `gh pr view` fails, when `isCrossRepository` is not `false`, or when a dispatched `head_sha` differs from the PR head; it checks out the PR head into `pr-tree` with `persist-credentials: false`, verifies `.muse-reviewer` is not a symlink, matches `REVIEWER_REF`, and has a clean status.
- `.github/workflows/openwiki.yml` job `build` runs only when `github.ref == 'refs/heads/main'`, sets output `publishable` only when the wiki CLI exit status is `0` or `1`, and `publish` runs only when not cancelled and `publishable == 'true'`; credential removal runs `if: always()`.
- Concurrency uses `cancel-in-progress: true` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, and `.github/workflows/muse-review.yml`, conditional cancellation in `.github/workflows/kernel.yml`, and `cancel-in-progress: false` in `.github/workflows/openwiki.yml` and `.github/workflows/submodule-bump.yml`.

## Connections

- Workflows depend on `actions/checkout`, `actions/upload-artifact`, `actions/download-artifact`, `actions/setup-node`, `actions/setup-python`, `oven-sh/setup-bun`, `bazel-contrib/setup-bazel`, and `actions/create-github-app-token` at the versions or SHAs written in each file.
- `.github/workflows/ci.yml` depends on `requirements.txt`, `ruff==0.17.8`, Node `22`, `tests` discovered by `python3 -m unittest discover -s tests`, and numerous `omp-plugin/scripts/*.py` and `omp-plugin/scripts/suite_route.ts` entry points invoked directly.
- `.github/workflows/kernel.yml` depends on `rust/`, `rattle/toolchain/fetch-rattle.sh`, `rattle/toolchain/use-release-rattle.sh`, `rattle/toolchain/test.sh`, a downloaded Bazelisk binary verified against `BAZELISK_SHA256`, and `tests.test_kernel_parity`.
- `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` depend on a pinned Muse binary version and `MUSE_SHA256`, checked against a downloaded manifest before installation, plus repository secrets and variables referenced in their `env` and `secrets` contexts.
- `.github/workflows/muse-review.yml` checks out `swcstudiospace/ultrathink` at `REVIEWER_REF` into `.muse-reviewer` and runs `.muse-reviewer/src/ship/muse-ci.ts` with Bun; `.github/workflows/openwiki.yml` fetches commit `cadc01fe66a4639ad4e84a52a565c769e1e61757` from `swcstudiospace/ultrathink` and runs `src/wiki/cli.ts`.
- `.github/workflows/submodule-bump.yml` depends on `.gitmodules` tracked branches for `gsd-core` and `plugins`, updates only those two submodules with `git submodule update --remote`, and opens a pull request with `gh pr create` when `git diff` is non-empty.

## Review notes

- Check any change to triggers, `paths` filters, branch conditions, job `if` conditions, and `needs` edges against the jobs that must gate a merge.
- Check permission changes at both top and job level, especially write grants in `.github/workflows/muse-review.yml`, the `publish` job in `.github/workflows/openwiki.yml`, and token minting in `.github/workflows/submodule-bump.yml`.
- Check pinned action SHAs, `REVIEWER_REF`, Muse `MUSE_VERSION`/`MUSE_SHA256` pairs in both files that install it, Bazelisk `BAZELISK_VERSION`/`BAZELISK_SHA256`, and Qwen/Omp version and integrity values in `.github/workflows/muse-review.yml` for consistency when bumped.
- Check secret and variable names added to `env` blocks, steps that write credential files and their file modes, and steps that remove credentials.
- Check changes to the long explicit script lists in `.github/workflows/ci.yml` for additions or removals that alter which `omp-plugin/scripts/*.py` files are compiled or self-tested.
- Check artifact names, paths, retention, and `if-no-files-found` behaviour where jobs hand files to later jobs.

<!-- openwiki:generated -->

## Files

- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
