<!-- openwiki:v1 {"module":".github","sourcesHash":"14b3bad550425309da9082d861136125f897f03489fab8a43bac60bb6260b8c8","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase defines the repository's GitHub automation for dependency updates, continuous integration, kernel verification, automated pull-request review, wiki publishing, and scheduled submodule bumps.

## Interface

- `.github/dependabot.yml` configures weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` exports the `Bazel` workflow, triggered by `pull_request`, `push` to `main`, and `workflow_dispatch`, with one `bazel` job.
- `.github/workflows/ci.yml` exports the `CI` workflow on the same triggers as `.github/workflows/bazel.yml`, with `foundation` and `floor-py311` jobs.
- `.github/workflows/kernel.yml` exports the `Kernel` workflow on `pull_request` and `push` to `main`, with `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate` jobs.
- `.github/workflows/muse-review.yml` exports the `Muse Review` workflow on `pull_request_target` for `opened`, `synchronize`, and `reopened`, and on `workflow_dispatch` with `pr_number`, `head_ref`, `head_sha`, and `head_author` inputs, with one `muse-review` job.
- `.github/workflows/openwiki.yml` exports the `OpenWiki` workflow on `push` to `main` and `workflow_dispatch` with a `max_pages` input, with `build` and `publish` jobs.
- `.github/workflows/submodule-bump.yml` exports the `Submodule bump` workflow on the `0 6 * * 1` schedule and `workflow_dispatch`, with one `bump` job.

## Contracts

- Top-level `permissions` are `contents: read` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, `.github/workflows/kernel.yml`, and `.github/workflows/submodule-bump.yml`; `.github/workflows/muse-review.yml` adds job-level `contents: write`, `checks: write`, and `pull-requests: write` for `muse-review`, and `.github/workflows/openwiki.yml` grants `contents: write` only to `publish`.
- `.github/workflows/bazel.yml` exits `1` when `MODULE.bazel.lock` differs after `bazel mod deps --lockfile_mode=update`, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`; its job is skipped for pull requests whose head repository differs from `github.repository`.
- `.github/workflows/ci.yml` fails on missing or empty `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md`, on a first line not matching `^#`, on a missing `.gitmodules`, on unexpected submodule `path` or `branch` values for `gsd-core`, `plugins`, and `superpowers`, and when neither `omp-plugin/scripts/install.sh` nor `install.sh` exists; it also enforces per-module coverage floors listed in its `FLOORS` block.
- `.github/workflows/kernel.yml` sets `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, or `.github/workflows/kernel.yml` changed; `kernel-gate` accepts only `success` results, or `skipped` when `kernel=false`.
- `.github/workflows/muse-review.yml` exits `1` when pull-request coordinates remain empty, when `isCrossRepository` is not `false`, or when a dispatched `head_sha` or `head_ref` does not match the values returned for that pull request.
- `.github/workflows/openwiki.yml` runs `build` only when `github.ref == 'refs/heads/main'`, sets `publishable=true` only for generator exit statuses `0` or `1`, and runs `publish` only when that output is `true` and the run was not cancelled.

## Connections

- Workflows consume pinned GitHub Actions including `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`, `actions/create-github-app-token`, `bazel-contrib/setup-bazel`, and `oven-sh/setup-bun`.
- `.github/workflows/ci.yml` and `.github/workflows/kernel.yml` invoke code under `omp-plugin/scripts/`, `core_app/`, `tests/`, `rust/`, and `rattle/`, and install from `requirements.txt` and `requirements-ci.txt`.
- `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` fetch external sources from `swcstudiospace/ultrathink`, download a Muse binary whose manifest SHA256 is compared against a pinned value, and read secrets including `MUSE_AUTH_JSON`; `.github/workflows/muse-review.yml` also reads `MUSE_OAUTH_TOKEN`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `QWEN_AUTH_JSON`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, and `MUSE_PANEL_SECRET`.
- Runner selection uses `vars.CI_RUNNER` or `vars.CI_REVIEW_RUNNER` with `ubuntu-latest` or `ubuntu-24.04` fallbacks, except `proofs` in `.github/workflows/kernel.yml`, which runs on `ubuntu-24.04`.

## Review notes

- Check any change to triggers, `permissions`, or concurrency expressions in each workflow, especially the `pull_request_target` entry and job-level write grants in `.github/workflows/muse-review.yml` and the branch guard in `.github/workflows/openwiki.yml`.
- Check that pinned action SHAs, `REVIEWER_REF` in `.github/workflows/muse-review.yml`, the generator SHA in `.github/workflows/openwiki.yml`, and the `MUSE_VERSION` and `MUSE_SHA256` values shared by `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` are updated consistently.
- Check changes to the coverage `FLOORS` list, submodule expectations, and checked paths in `.github/workflows/ci.yml` and `.github/workflows/kernel.yml` against the scripts, tests, and directories they invoke.
- Check credential handling: `persist-credentials: false` on checkouts that set it, the app-token step in `.github/workflows/submodule-bump.yml`, and the separation between the read-only `build` job and the write-only `publish` job in `.github/workflows/openwiki.yml`.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
