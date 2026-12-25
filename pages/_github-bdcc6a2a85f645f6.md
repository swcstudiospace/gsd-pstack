<!-- openwiki:v1 {"module":".github","sourcesHash":"36cb5bfd79f40f7541dc1141acf8e1497fd4efa7c27feb68bea5c871d0c63311","sourceSha":"9b5d54517638c9c89113af15b22ce2d338cff96f","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module defines the repository's GitHub automation for continuous integration, Bazel and kernel checks, automated review, wiki publishing, submodule updates and dependency updates.

## Interface

- `.github/dependabot.yml` declares `version: 2` and weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools` and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` exposes workflow `Bazel` on `pull_request`, pushes to `main` and `workflow_dispatch`, with job `bazel`.
- `.github/workflows/ci.yml` exposes workflow `CI` on the same triggers, with jobs `foundation` and `floor-py311`.
- `.github/workflows/kernel.yml` exposes workflow `Kernel` on `pull_request` and pushes to `main`, with jobs `changes`, `rust`, `proofs`, `kernel-parity` and `kernel-gate`; `changes` outputs `kernel`, consumed by the `if` conditions of `rust` and `proofs` and by `kernel-gate`.
- `.github/workflows/muse-review.yml` exposes workflow `Muse Review` on `pull_request_target` for `opened`, `synchronize` and `reopened`, and on `workflow_dispatch` with inputs `pr_number`, `head_ref`, `head_sha` and `head_author`, with job `muse-review` and step outputs `number`, `ref`, `sha` and `author`.
- `.github/workflows/openwiki.yml` exposes workflow `OpenWiki` on pushes to `main` and `workflow_dispatch` with input `max_pages`, with jobs `build` and `publish`; `build` outputs `publishable`, consumed by `publish` and by the artifact-upload step.
- `.github/workflows/submodule-bump.yml` exposes workflow `Submodule bump` on schedule `0 6 * * 1` and `workflow_dispatch`, with job `bump`.

## Contracts

- Top-level `permissions` are `contents: read` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml` and `.github/workflows/kernel.yml`; `.github/workflows/muse-review.yml` adds job-level `contents: write`, `checks: write` and `pull-requests: write` for `muse-review`; `.github/workflows/openwiki.yml` gives `contents: write` only to `publish`.
- `.github/workflows/bazel.yml` runs `bazel mod deps --lockfile_mode=update` and exits 1 when `git status --porcelain -- MODULE.bazel.lock` is non-empty; the artifact-upload step uses `if: always()` with `if-no-files-found: ignore`.
- `.github/workflows/ci.yml` exits 1 when `.planning/ROADMAP.md`, `.planning/STATE.md` or `README.md` is missing, empty or lacks a leading `#`, when `.gitmodules` is missing, when the checked submodule paths and branches differ from `gsd-core`/`next`, `plugins`/`main` and `superpowers`/`main`, and when neither `omp-plugin/scripts/install.sh` nor `install.sh` exists.
- `.github/workflows/kernel.yml` sets `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `git diff` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt` and `.github/workflows/kernel.yml` returns 1, propagates other diff exit codes, and `kernel-gate` accepts only `success` results or `skipped` results with `kernel=false`.
- `.github/workflows/muse-review.yml` exits 1 in its first step when PR coordinates remain empty, when `isCrossRepository` is not `false`, or, for dispatched runs, when the supplied SHA or ref differs from the PR head returned by `gh pr view`; later steps require `.muse-reviewer` to be a non-symlink whose `HEAD` equals `REVIEWER_REF` with an empty `git status --porcelain`, require the downloaded Muse manifest SHA256 to equal `MUSE_SHA256`, and require the Qwen tarball hash to equal `QWEN_INTEGRITY`.
- `.github/workflows/openwiki.yml` runs `build` only when `github.ref` is `refs/heads/main`, sets `publishable=true` only for generator exit codes 0 or 1, and `publish` replaces `index.md` and `pages` in the wiki checkout before committing.
- `.github/workflows/submodule-bump.yml` exits 0 without creating a branch when `git diff --quiet` succeeds after updating `gsd-core` and `plugins`.

## Connections

- Workflows check out with pinned `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`, `actions/create-github-app-token`, `bazel-contrib/setup-bazel` and `oven-sh/setup-bun` references.
- `.github/workflows/ci.yml` invokes `requirements.txt`, `requirements-ci.txt`, `.github/ci-tools/package.json`, `.github/ci-tools/package-lock.json`, and scripts under `omp-plugin/scripts`, plus `tests` via `python3 -m unittest discover -s tests`.
- `.github/workflows/kernel.yml` depends on `rust` Cargo commands, `tests.test_kernel_parity`, `rattle/toolchain/fetch-rattle.sh`, `rattle/toolchain/use-release-rattle.sh`, `rattle/toolchain/test.sh` and a downloaded Bazelisk binary verified against `BAZELISK_SHA256`.
- `.github/workflows/muse-review.yml` checks out `swcstudiospace/ultrathink` at `REVIEWER_REF` into `.muse-reviewer`, checks out the PR head into `pr-tree`, and runs `.muse-reviewer/src/ship/muse-ci.ts` with Bun; it reads secrets including `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `QWEN_AUTH_JSON`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY` and `MUSE_PANEL_SECRET`, and variables `CI_REVIEW_RUNNER` and `ULTRATHINK_OPENROUTER_MODEL`.
- `.github/workflows/openwiki.yml` clones `swcstudiospace/ultrathink` at commit `cadc01fe66a4639ad4e84a52a565c769e1e61757` and runs its `src/wiki/cli.ts`.
- `.github/workflows/bazel.yml`, `.github/workflows/ci.yml` and `.github/workflows/kernel.yml` select runners via `vars.CI_RUNNER` with fallback `ubuntu-latest`; `.github/workflows/kernel.yml` pins `proofs` to `ubuntu-24.04`.

## Review notes

- Check that any new or widened `permissions`, secret, or variable use is scoped to the job that consumes it, especially in `.github/workflows/muse-review.yml` and the `publish` job of `.github/workflows/openwiki.yml`.
- Check that trigger changes preserve the gating in code: the same-repository condition in `.github/workflows/bazel.yml`, the fork rejection in `.github/workflows/muse-review.yml`, and the `refs/heads/main` condition in `.github/workflows/openwiki.yml`.
- Check pinned values that appear in more than one file stay consistent: `MUSE_VERSION` and `MUSE_SHA256` in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`, and the `actions/checkout` SHA across workflows.
- Check that `.github/dependabot.yml` directories still match the locations of the GitHub Actions, pip, npm and Cargo manifests, and that `.github/ci-tools/package-lock.json` changes accompany `.github/ci-tools/package.json` changes.
- Check that changes to paths listed in the `changes` job of `.github/workflows/kernel.yml` also update `kernel-gate` expectations, and that artifact names `gsd-kernel`, `openwiki` and `MODULE.bazel.lock` still match their download or upload counterparts.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
