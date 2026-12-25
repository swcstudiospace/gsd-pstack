<!-- openwiki:v1 {"module":".github","sourcesHash":"54441667ed5e2cbcdee595943d4a3cb06c600a19faf9627bcfe08204f05b0b1c","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module defines dependency updates and GitHub Actions automation for building, testing, proving, reviewing, and publishing this repository.

## Interface

- `.github/dependabot.yml` declares `version: 2` and weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` exports workflow `Bazel` with job `bazel`, triggered by `pull_request`, `push` to `main`, and `workflow_dispatch`.
- `.github/workflows/ci.yml` exports workflow `CI` with jobs `foundation` and `floor-py311`, on the same triggers as `Bazel`.
- `.github/workflows/kernel.yml` exports workflow `Kernel` with jobs `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`, triggered by `pull_request` and `push` to `main`. `changes` outputs `kernel`; `kernel-gate` always runs and aggregates the other jobs.
- `.github/workflows/muse-review.yml` exports workflow `Muse Review` with job `muse-review`, triggered by `pull_request_target` for `opened`, `synchronize`, and `reopened`, and by `workflow_dispatch` with inputs `pr_number`, `head_ref`, `head_sha`, and `head_author`.
- `.github/workflows/openwiki.yml` exports workflow `OpenWiki` with jobs `build` and `publish`, triggered by `push` to `main` and `workflow_dispatch` with input `max_pages`. `build` outputs `publishable`; `publish` needs `build`.
- `.github/workflows/submodule-bump.yml` exports workflow `Submodule bump` with job `bump`, triggered weekly by cron `0 6 * * 1` and by `workflow_dispatch`.

## Contracts

- All workflows shown set top-level `permissions: contents: read`, except `.github/workflows/muse-review.yml`, which also sets `checks: read` and `pull-requests: read` at top level and grants its job `contents: write`, `checks: write`, and `pull-requests: write`, and `.github/workflows/openwiki.yml`, whose `publish` job sets `contents: write`.
- In `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, and `.github/workflows/kernel.yml`, the concurrency group uses `github.ref` for `pull_request` and `github.sha` otherwise, with `cancel-in-progress` only for `pull_request`.
- `.github/workflows/bazel.yml` runs `bazel mod deps --lockfile_mode=update`, then exits 1 if `git status --porcelain -- MODULE.bazel.lock` is non-empty; it then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`, and uploads `MODULE.bazel.lock` with `if: always()` and `if-no-files-found: ignore`.
- `.github/workflows/ci.yml` job `foundation` exits 1 when `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md` is missing, empty, or lacks a leading `#`; when `.gitmodules` is missing or its `gsd-core`, `plugins`, and `superpowers` path/branch values differ from those in the workflow; or when neither `omp-plugin/scripts/install.sh` nor `install.sh` exists. It also runs lint, shell-syntax, compile, self-test, validation, registry, unit-test, TypeScript, and quality-gate steps shown in the file. Job `floor-py311` repeats dependency installation and `python3 -m unittest discover -s tests` with Python `3.11`, while `foundation` uses Python `3.12`.
- `.github/workflows/kernel.yml` job `changes` sets `kernel=true` when the base SHA is not an ancestor of `HEAD`, or when `git diff` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and `.github/workflows/kernel.yml` reports differences; other non-zero diff statuses exit with that status. Jobs `rust` and `proofs` run only when `kernel` is `true`; `proofs` additionally requires a non-`pull_request` event or a same-repository pull request head. `kernel-gate` accepts each needed result only as `success` with any `kernel` value or `skipped` with `kernel=false`, otherwise it exits 1.
- `.github/workflows/muse-review.yml` first step exits 1 when PR number, ref, SHA, or author remains empty after event, input, and `gh pr view` resolution; when `isCrossRepository` is not `false`; or, for dispatched runs, when the supplied SHA or ref differs from the PR head values returned by the API. Later steps exit 1 when the reviewer checkout is a symlink, its `HEAD` differs from `REVIEWER_REF`, or its status is non-empty; when the Muse manifest has no Linux x86 artifact with URL and SHA-256, or that SHA-256 differs from `MUSE_SHA256`; when Qwen or Omp hashes differ from their pinned values; when enrolled Muse credentials fail `muse usage`; or when `QWEN_AUTH_JSON` is not valid JSON with object-valued `settings` and `credentials`.
- `.github/workflows/openwiki.yml` job `build` runs only when `github.ref == 'refs/heads/main'`. It sets `publishable=true` only when the wiki CLI status is 0 or 1, and exits with that status. Job `publish` runs only when not cancelled and `publishable` is `true`; it replaces `index.md` and `pages`, exits 0 when the staged diff is empty, otherwise commits and pushes branch `openwiki`.
- `.github/workflows/submodule-bump.yml` exits 0 without changes when `git diff --quiet` succeeds after updating submodules; otherwise it creates a dated branch, commits `gsd-core` and `plugins`, pushes, and opens a pull request with `gh pr create`.

## Connections

- Workflows consume repository paths including `MODULE.bazel.lock`, `requirements.txt`, `requirements-ci.txt`, `tests`, `omp-plugin/scripts`, `omp-plugin/providers/muse-app`, `core_app`, `.planning`, `.gitmodules`, `rust`, `rattle`, and `.github/ci-tools/package.json` with `.github/ci-tools/package-lock.json`.
- Runners are selected by `vars.CI_RUNNER` with fallback `ubuntu-latest` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, `.github/workflows/kernel.yml`, and `.github/workflows/submodule-bump.yml`; `.github/workflows/kernel.yml` job `proofs` uses `ubuntu-24.04` directly. `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` use `vars.CI_REVIEW_RUNNER`, falling back to `ubuntu-24.04` and `ubuntu-latest` respectively.
- External actions are referenced by full commit SHA with version comments, including `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`, `bazel-contrib/setup-bazel`, `oven-sh/setup-bun`, and `actions/create-github-app-token`.
- `.github/workflows/muse-review.yml` checks out `swcstudiospace/ultrathink` at `REVIEWER_REF` `f7433ec14ed6e6fde9feb40fe6fd718f85df7e79` into `.muse-reviewer` and runs `.muse-reviewer/src/ship/muse-ci.ts`. `.github/workflows/openwiki.yml` fetches `swcstudiospace/ultrathink` commit `cadc01fe66a4639ad4e84a52a565c769e1e61757` and runs `src/wiki/cli.ts` from that checkout.
- Secrets and variables referenced include `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `QWEN_AUTH_JSON`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, `MUSE_PANEL_SECRET`, and `ULTRATHINK_OPENROUTER_MODEL`.

## Review notes

- Check that paired pins change together: `MUSE_VERSION` with `MUSE_SHA256` in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`; `BAZELISK_VERSION` with `BAZELISK_SHA256`, `QWEN_VERSION` with `QWEN_INTEGRITY`, and `OMP_VERSION` with `OMP_SHA256` where they appear; and the OpenWiki generator SHA in both the file header and its clone step.
- Check any change to `permissions`, especially job-level grants in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`, and to which steps receive each `secrets.*` value.
- Check trigger and concurrency changes against job gating: `pull_request_target` in `.github/workflows/muse-review.yml`, `github.ref == 'refs/heads/main'` in `.github/workflows/openwiki.yml`, and the `changes` outputs and `needs` lists in `.github/workflows/kernel.yml`.
- Check that artifact names and paths still match between producers and consumers: `MODULE.bazel.lock` in `.github/workflows/bazel.yml`, `gsd-kernel` between `proofs` and `kernel-parity` in `.github/workflows/kernel.yml`, and `openwiki` between `build` and `publish` in `.github/workflows/openwiki.yml`.
- Check duplicated expectations across files: `.gitmodules` branch values asserted in `.github/workflows/ci.yml` versus the `gsd-core` and `plugins` updates in `.github/workflows/submodule-bump.yml`, and the Python and Node versions repeated across jobs in `.github/workflows/ci.yml`.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
