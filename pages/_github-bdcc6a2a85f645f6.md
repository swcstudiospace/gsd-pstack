<!-- openwiki:v1 {"module":".github","sourcesHash":"740a831182ca3c313864cebbccdbb6fe5903af2393fe68fe9fdf83cd9762d5f6","sourceSha":"369803edb04fe68b22febd0d3164bc3de6f24b38","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase configures GitHub dependency updates and the GitHub Actions workflows that build, test, review, document, and maintain the repository.

## Interface

`.github/dependabot.yml` declares version 2 updates on a weekly schedule for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.

`.github/workflows/bazel.yml` defines workflow `Bazel` with job `bazel` on `pull_request`, `push` to `main`, and `workflow_dispatch`. `.github/workflows/ci.yml` defines `CI` with jobs `foundation` and `floor-py311` on the same three triggers. `.github/workflows/kernel.yml` defines `Kernel` on `pull_request` and `push` to `main`, with jobs `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`; `changes` exports output `kernel`.

`.github/workflows/muse-review.yml` defines `Muse Review` on `pull_request_target` types `opened`, `synchronize`, and `reopened`, plus `workflow_dispatch` inputs `pr_number`, `head_ref`, `head_sha`, and `head_author`; its step `pr` exports `number`, `ref`, `sha`, and `author`. `.github/workflows/openwiki.yml` defines `OpenWiki` on `push` to `main` and `workflow_dispatch` input `max_pages`, with jobs `build` and `publish`; `build` exports `publishable`. `.github/workflows/submodule-bump.yml` defines `Submodule bump` on schedule `0 6 * * 1` and `workflow_dispatch`, with job `bump` and step `app` producing a token.

## Contracts

Top-level permissions are `contents: read` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, and `.github/workflows/kernel.yml`; `.github/workflows/muse-review.yml` adds top-level `checks: read` and `pull-requests: read` but grants its `muse-review` job `contents: write`, `checks: write`, and `pull-requests: write`; `.github/workflows/openwiki.yml` keeps `build` at `contents: read` and grants only `publish` `contents: write`.

`.github/workflows/bazel.yml` fails if `bazel mod deps --lockfile_mode=update` leaves `MODULE.bazel.lock` dirty, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`. `.github/workflows/ci.yml` fails if required docs are missing, empty, or lack a leading `#`, if `.gitmodules` entries differ from `gsd-core`/`next`, `plugins`/`main`, and `superpowers`/`main`, if no installer script passes `bash -n`, or if coverage reports fall below the per-module floors listed in its `FLOORS` block.

`.github/workflows/kernel.yml` sets `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `git diff` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and itself returns 1, and propagates other diff statuses as failures; `kernel-gate` runs with `if: always()` and accepts only `success` results, or `skipped` when `kernel` is `false`.

`.github/workflows/muse-review.yml` exits before checkout when PR coordinates remain empty, when `isCrossRepository` is not `false`, or when dispatched `head_sha`/`head_ref` differ from the API values; it also exits when the manifest SHA differs from `MUSE_SHA256`, when the reviewer checkout HEAD differs from `REVIEWER_REF` or is dirty, when the Qwen tarball integrity differs from `QWEN_INTEGRITY`, or when the Omp SHA-256 check fails. `.github/workflows/openwiki.yml` runs `build` only when `github.ref == 'refs/heads/main'`, marks output `publishable=true` only for generator status 0 or 1, and runs `publish` only when that output is `true`.

## Connections

The workflows invoke pinned `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`, `bazel-contrib/setup-bazel`, `oven-sh/setup-bun`, and `actions/create-github-app-token`, mostly by full SHA, with `actions/setup-node@​v7` in `.github/workflows/ci.yml` shown by tag. They execute `omp-plugin/scripts/*.py`, `core_app`, `tests`, `requirements.txt`, `requirements-ci.txt`, `.github/ci-tools/package.json`, Rust commands under `rust`, Rattle scripts under `rattle/toolchain`, and Node tests under `omp-plugin/providers/muse-app`.

`.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` download a Muse binary using `MUSE_VERSION` `1.4.18-R8587.1` and the same `MUSE_SHA256`, and check out or clone `swcstudiospace/ultrathink` at pinned references `REVIEWER_REF` and `cadc01fe66a4639ad4e84a52a565c769e1e61757` respectively.

## Review notes

Check trigger, `concurrency`, `permissions`, and timeout changes in every workflow, because several jobs rely on `github.event_name`, `github.ref`, and `github.sha` expressions for grouping and cancellation. Check that pinned action SHAs, `REVIEWER_REF`, `MUSE_VERSION`/`MUSE_SHA256`, `BAZELISK_VERSION`/`BAZELISK_SHA256`, `QWEN_VERSION`/`QWEN_INTEGRITY`, and `OMP_VERSION`/`OMP_SHA256` are changed consistently where the same values appear in multiple files.

Check any edit to `.github/workflows/kernel.yml` against the `kernel-gate` result handling and the path list in `changes`, and any edit to `.github/workflows/ci.yml` against its coverage `FLOORS` values and its Python 3.11 and 3.12 jobs. Check secret use, checkout paths such as `pr-tree` and `.muse-reviewer`, and the separation between `.github/workflows/openwiki.yml` `build` and `publish` when permissions or artifact paths change.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
