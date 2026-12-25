<!-- openwiki:v1 {"module":".github","sourcesHash":"38ecd2db6782d0ea646fb23c0bd2b0bf9cff63eecfb0333fdefc0ba0db742542","sourceSha":"4d11c72aa1828691732af835f0c9fd5de5fe2180","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase configures automated dependency updates and GitHub Actions workflows for building, testing, reviewing, and publishing.

## Interface

`.github/dependabot.yml` declares version 2 updates on a weekly schedule for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.

`.github/workflows/bazel.yml` exports workflow `Bazel` with job `bazel`, triggered by `pull_request`, `push` to `main`, and `workflow_dispatch`.

`.github/workflows/ci.yml` exports workflow `CI` with jobs `foundation` and `floor-py311`, triggered by `pull_request`, `push` to `main`, and `workflow_dispatch`.

`.github/workflows/kernel.yml` exports workflow `Kernel` with jobs `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`, triggered by `pull_request` and `push` to `main`; `changes` exposes output `kernel`.

`.github/workflows/muse-review.yml` exports workflow `Muse Review` with job `muse-review`, triggered by `pull_request_target` for `opened`, `synchronize`, and `reopened`, and by `workflow_dispatch` with inputs `pr_number`, `head_ref`, `head_sha`, and `head_author`; its first step exposes outputs `number`, `ref`, `sha`, and `author`.

`.github/workflows/openwiki.yml` exports workflow `OpenWiki` with jobs `build` and `publish`, triggered by `push` to `main` and `workflow_dispatch` with input `max_pages`; `build` exposes output `publishable`.

`.github/workflows/submodule-bump.yml` exports workflow `Submodule bump` with job `bump`, triggered by schedule `0 6 * * 1` and `workflow_dispatch`.

## Contracts

Top-level `permissions` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, `.github/workflows/kernel.yml`, and `.github/workflows/openwiki.yml` set `contents: read`; `.github/workflows/muse-review.yml` sets top-level `contents: read`, `checks: read`, and `pull-requests: read`, with its job setting `contents: write`, `checks: write`, and `pull-requests: write`; `.github/workflows/openwiki.yml` sets `build` to `contents: read` and `publish` to `contents: write`; `.github/workflows/submodule-bump.yml` sets top-level `contents: read`.

`.github/workflows/bazel.yml` fails the job if `bazel mod deps --lockfile_mode=update` leaves `MODULE.bazel.lock` changed in `git status --porcelain`.

`.github/workflows/ci.yml` fails when a listed required doc is missing, empty, or lacks a leading `#`, when `.gitmodules` values differ from the checked `gsd-core`/`next`, `plugins`/`main`, and `superpowers`/`main` entries, and when neither installer script exists; `floor-py311` uses Python `3.11` while `foundation` uses Python `3.12`, and both run `python3 -m unittest discover -s tests`.

`.github/workflows/kernel.yml` sets `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `git diff` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and `.github/workflows/kernel.yml` differs; `kernel-gate` runs with `if: always()` and accepts only `success` results, or `skipped` results when `kernel` is `false`.

`.github/workflows/muse-review.yml` exits nonzero when PR coordinates remain empty, when `isCrossRepository` is not `false`, or when a dispatched `head_sha` or `head_ref` differs from the API values; it also exits nonzero when the Muse manifest SHA differs from `MUSE_SHA256`, when the reviewer checkout HEAD differs from `REVIEWER_REF` or is dirty, and when supplied Qwen credentials are not JSON objects with object-valued `settings` and `credentials`.

`.github/workflows/openwiki.yml` runs `build` only when `github.ref == 'refs/heads/main'`, sets `publishable=true` only for generator exit status `0` or `1`, and runs `publish` only when that output is `true`; `publish` contains no checkout step in the given source.

`.github/workflows/submodule-bump.yml` exits without committing when `git diff --quiet` shows no change.

## Connections

These files depend on GitHub Actions expressions including `vars.CI_RUNNER`, `vars.CI_REVIEW_RUNNER`, `vars.ULTRATHINK_OPENROUTER_MODEL`, and secrets including `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `QWEN_AUTH_JSON`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, and `MUSE_PANEL_SECRET`.

They invoke pinned external actions including `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`, `bazel-contrib/setup-bazel`, `oven-sh/setup-bun`, and `actions/create-github-app-token`, and pinned external sources including `swcstudiospace/ultrathink` at `REVIEWER_REF` in `.github/workflows/muse-review.yml` and at SHA `cadc01fe66a4639ad4e84a52a565c769e1e61757` in `.github/workflows/openwiki.yml`.

They read repository paths including `requirements.txt`, `requirements-ci.txt`, `MODULE.bazel.lock`, `.gitmodules`, `.github/ci-tools/package.json`, `.github/ci-tools/package-lock.json`, `rust`, `rattle`, `tests`, `omp-plugin/scripts`, and `core_app`.

## Review notes

Check trigger, `concurrency`, `permissions`, and timeout changes against the job that receives them, especially job-level writes in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`.

Check every pinned action SHA, `REVIEWER_REF`, `MUSE_VERSION`/`MUSE_SHA256`, `BAZELISK_VERSION`/`BAZELISK_SHA256`, `QWEN_VERSION`/`QWEN_INTEGRITY`, and `OMP_VERSION`/`OMP_SHA256` for simultaneous version and digest updates.

Check path lists in `.github/workflows/kernel.yml` and `.github/workflows/ci.yml`, the `kernel-gate` result handling, and the `publishable` propagation in `.github/workflows/openwiki.yml` whenever inputs, jobs, or called scripts change.

Check that steps handling PR head code in `.github/workflows/muse-review.yml` still resolve coordinates before checkout, check out into `pr-tree`, and verify the reviewer checkout before `bun install --frozen-lockfile` and the driver run.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
