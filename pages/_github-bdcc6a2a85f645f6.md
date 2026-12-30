<!-- openwiki:v1 {"module":".github","sourcesHash":"1fa7e8ae3bfb459fdb6df835c938f96e4dae10e3bb81bfb2ade341528e27a7c1","sourceSha":"b9d4113dc7cd1addc693afd721e9afb50a3a80b8","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory configures automated dependency updates and the GitHub Actions workflows that build, test, review, publish, and maintain the repository.

## Interface

`.github/dependabot.yml` defines weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.

`.github/workflows/bazel.yml` exposes workflow `Bazel` with job `bazel`, triggered by `pull_request`, `push` to `main`, and `workflow_dispatch`. `.github/workflows/ci.yml` exposes workflow `CI` with jobs `foundation` and `floor-py311` on the same triggers. `.github/workflows/kernel.yml` exposes workflow `Kernel` with jobs `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`, triggered by `pull_request` and `push` to `main`. `.github/workflows/muse-review.yml` exposes workflow `Muse Review` with job `muse-review`, triggered by `pull_request_target` for `opened`, `synchronize`, and `reopened`, plus `workflow_dispatch` requiring `pr_number`. `.github/workflows/openwiki.yml` exposes workflow `OpenWiki` with jobs `build` and `publish`, triggered by `push` to `main` and `workflow_dispatch` with optional `max_pages` defaulting to `"30"`. `.github/workflows/submodule-bump.yml` exposes workflow `Submodule bump` with job `bump`, triggered by cron `0 6 * * 1` and `workflow_dispatch`.

GitHub invokes these workflows; no in-repository code calls them directly in the given source.

## Contracts

Most workflows set top-level `permissions: contents: read`. `.github/workflows/muse-review.yml` also grants top-level `checks: read` and `pull-requests: read`, while its job grants `contents: write`, `checks: write`, and `pull-requests: write`. `.github/workflows/openwiki.yml` keeps `build` at `contents: read` and grants only `publish` `contents: write`. `.github/workflows/submodule-bump.yml` mints an App token limited to `permission-contents: write` and `permission-pull-requests: write`.

`.github/workflows/bazel.yml` fails if `bazel mod deps --lockfile_mode=update` leaves `MODULE.bazel.lock` dirty, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`. Its job is skipped for pull requests from other repositories.

`.github/workflows/ci.yml` fails on missing or empty `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md`, on a first line not starting with `#`, on missing `.gitmodules`, on mismatched submodule path or branch values, on shell syntax errors, and when no installer script exists. It enforces per-module coverage floors listed inline and an overall floor read from configuration. `floor-py311` runs the unit tests on Python `3.11`; `foundation` uses Python `3.12`.

`.github/workflows/kernel.yml` sets `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, or `.github/workflows/kernel.yml` differ. `kernel-gate` passes only when every needed job result is `success`, or `skipped` with `kernel=false`; any other combination exits `1`.

`.github/workflows/muse-review.yml` exits `1` when PR coordinates remain empty, when `gh pr view` cannot resolve them, when `isCrossRepository` is not `"false"`, or when a dispatched `head_sha` or `head_ref` does not match the PR head. It verifies the reviewer checkout is not a symlink, its `HEAD` equals `REVIEWER_REF`, and its worktree is clean. It aborts when a downloaded Muse or Omp artifact hash does not match its pinned value, and when Qwen credential JSON lacks object-valued `settings` and `credentials`.

`.github/workflows/openwiki.yml` runs `build` only on `refs/heads/main`, exits `1` without `MUSE_AUTH_JSON` or on Muse preflight failure, and sets `publishable=true` only for generator exit codes `0` or `1`. `publish` runs only when that output is `"true"`.

## Connections

These files depend on GitHub variables `vars.CI_RUNNER`, `vars.CI_REVIEW_RUNNER`, and `vars.ULTRATHINK_OPENROUTER_MODEL`; secrets including `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `MUSE_BOT_APP_ID`, and `MUSE_BOT_PRIVATE_KEY`; pinned external actions; `swcstudiospace/ultrathink` at pinned refs in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`; scripts under `omp-plugin/scripts/`; packages `core_app`, `tests/`, `rust/`, and `rattle/`; and files `requirements.txt`, `requirements-ci.txt`, `.github/ci-tools/package.json`, and `.github/ci-tools/package-lock.json`.

## Review notes

Check any change to triggers, `concurrency` groups, `cancel-in-progress`, and timeouts against every job that must report a result. Check permission changes per job, especially write grants in `.github/workflows/muse-review.yml`, `.github/workflows/openwiki.yml`, and the App token in `.github/workflows/submodule-bump.yml`. Verify pinned action SHAs, `REVIEWER_REF`, `MUSE_SHA256`, Bazelisk, Qwen, and Omp hashes are updated together with their versions. Recheck path lists in `.github/workflows/kernel.yml`, coverage floors in `.github/workflows/ci.yml`, submodule assertions, and artifact names and paths passed between jobs.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
