<!-- openwiki:v1 {"module":".github","sourcesHash":"836e68dfa4c988c705ff938fcccdd85beff6817cca191dbd42e5459442a0a66b","sourceSha":"01dd8fa0d3f550f4366417349c0a3f0e13ad96b1","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase configures automated dependency updates and the GitHub Actions workflows that build, test, review, document, and maintain the repository.

## Interface

- `.github/dependabot.yml` declares `version: 2` and weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` exports the `Bazel` workflow, triggered by `pull_request`, pushes to `main`, and `workflow_dispatch`, with one job named `bazel`.
- `.github/workflows/ci.yml` exports the `CI` workflow on the same triggers as `.github/workflows/bazel.yml`, with jobs `foundation` and `floor-py311`.
- `.github/workflows/kernel.yml` exports the `Kernel` workflow, triggered by `pull_request` and pushes to `main`, with jobs `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate`.
- `.github/workflows/muse-review.yml` exports the `Muse Review` workflow, triggered by `pull_request_target` for `opened`, `synchronize`, and `reopened`, plus `workflow_dispatch` with inputs `pr_number`, `head_ref`, `head_sha`, and `head_author`, with one job named `muse-review`.
- `.github/workflows/openwiki.yml` exports the `OpenWiki` workflow, triggered by pushes to `main` and `workflow_dispatch` with input `max_pages`, with jobs `build` and `publish`.
- `.github/workflows/submodule-bump.yml` exports the `Submodule bump` workflow, triggered by a weekly cron schedule and `workflow_dispatch`, with one job named `bump`.

## Contracts

- `.github/workflows/bazel.yml` and `.github/workflows/ci.yml` set top-level `permissions: contents: read`; `.github/workflows/kernel.yml` also sets `contents: read` at top level.
- `.github/workflows/bazel.yml` runs `bazel mod deps --lockfile_mode=update`, exits 1 if `git status --porcelain -- MODULE.bazel.lock` is non-empty, then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`; its upload step has `if: always()` and `if-no-files-found: ignore` for `MODULE.bazel.lock`.
- `.github/workflows/bazel.yml` restricts its only job with `if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository`.
- `.github/workflows/ci.yml` job `foundation` exits 1 when any of `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md` is missing, empty, or lacks a leading `#`; exits 1 when `.gitmodules` is missing; compares six `.gitmodules` values against `gsd-core`/`next`, `plugins`/`main`, and `superpowers`/`main`; exits 1 when neither `omp-plugin/scripts/install.sh` nor `install.sh` exists; runs self-test scripts only when a file matches `--self-test`; and enforces per-module coverage floors listed for `core_app/app.py`, `core_app/checkpoint.py`, `core_app/stream.py`, and seven paths under `omp-plugin/scripts/`.
- `.github/workflows/ci.yml` job `floor-py311` installs from `requirements.txt` and `requirements-ci.txt` and runs `python3 -m unittest discover -s tests` without the coverage steps present in `foundation`.
- `.github/workflows/kernel.yml` job `changes` outputs `kernel=true` when the base SHA is not an ancestor of `HEAD`; otherwise it sets `kernel` from `git diff --quiet` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and `.github/workflows/kernel.yml`, exits with other non-zero statuses, and `rust` and `proofs` run only when that output is `'true'`.
- `.github/workflows/kernel.yml` job `proofs` additionally requires `github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository`; job `kernel-parity` needs `proofs`; job `kernel-gate` has `if: always()`, needs all four prior jobs, and exits 1 unless every entry in `join(needs.*.result, ' ')` matches `success:*` or `skipped:false`.
- `.github/workflows/muse-review.yml` keeps top-level permissions at `contents: read`, `checks: read`, and `pull-requests: read`, while its sole job grants `contents: write`, `checks: write`, and `pull-requests: write`; its first step exits 1 when PR number, ref, SHA, or author remain empty, when `isCrossRepository` is not `"false"`, or, for dispatched runs, when the supplied SHA or ref differ from the API-returned head values.
- `.github/workflows/muse-review.yml` checks out the PR head into `pr-tree` with `persist-credentials: false`, verifies `.muse-reviewer` is not a symlink, that `git -C .muse-reviewer rev-parse HEAD` equals `REVIEWER_REF`, and that its status is empty, and aborts its Muse and Qwen install steps on hash or integrity mismatch.
- `.github/workflows/openwiki.yml` job `build` runs only when `github.ref == 'refs/heads/main'`, has `permissions: contents: read`, and sets output `publishable` only when the generator exit status is 0 or 1; job `publish` needs `build`, requires `needs.build.outputs.publishable == 'true'`, holds `contents: write`, performs no checkout step, replaces `index.md` and `pages`, exits 0 when the staged diff is empty, and otherwise commits and pushes branch `openwiki`.
- `.github/workflows/submodule-bump.yml` sets top-level `permissions: contents: read`, mints an app token limited to `permission-contents: write` and `permission-pull-requests: write`, updates only `gsd-core` and `plugins` with `git submodule update --remote`, and exits 0 without committing or opening a PR when `git diff --quiet` succeeds.

## Connections

- `.github/workflows/bazel.yml` depends on `actions/checkout`, `bazel-contrib/setup-bazel`, `actions/upload-artifact`, and the repository variable `vars.CI_RUNNER`.
- `.github/workflows/ci.yml` depends on `actions/checkout`, `actions/setup-python`, `actions/setup-node`, `requirements.txt`, `requirements-ci.txt`, `pyproject.toml`, `.github/ci-tools/package.json`, `.github/ci-tools/package-lock.json`, scripts under `omp-plugin/scripts/`, code under `core_app`, and `tests`.
- `.github/workflows/kernel.yml` depends on `cargo`, Bazelisk fetched from a GitHub release URL with a checked SHA-256, `rattle/toolchain/fetch-rattle.sh`, `rattle/toolchain/use-release-rattle.sh`, `rattle/toolchain/test.sh`, artifacts named `gsd-kernel`, and tests `tests.test_kernel_parity` and `tests.test_rattle_parity`.
- `.github/workflows/muse-review.yml` depends on a second checkout of `swcstudiospace/ultrathink` at `REVIEWER_REF`, Bun, Python, Node, a Muse binary fetched via a lookaside manifest URL, npm package `@​qwen-code/qwen-code`, a release binary from `github.com/can1357/oh-my-pi`, and the secrets and variables referenced in its step `env` blocks.
- `.github/workflows/openwiki.yml` depends on a pinned commit fetched from `[link removed]`, Bun, the same Muse manifest URL pattern as `.github/workflows/muse-review.yml`, and the `openwiki` branch on origin.
- `.github/workflows/submodule-bump.yml` depends on `actions/create-github-app-token`, `actions/checkout`, `.gitmodules`, and the `gh` CLI.

## Review notes

- Check trigger, `permissions`, `concurrency`, and job-level `if` changes in every workflow together, since `.github/workflows/kernel.yml` job `kernel-gate`, `.github/workflows/muse-review.yml`, and `.github/workflows/openwiki.yml` job `publish` derive their gating from those expressions and from upstream job outputs.
- Check any change to action references, `REVIEWER_REF` in `.github/workflows/muse-review.yml`, the generator commit in `.github/workflows/openwiki.yml`, and the version-plus-hash pairs for Bazelisk, Muse, Qwen, and Omp, because the workflows compare fetched artifacts or checkouts against those exact values.
- Check the path list in `.github/workflows/kernel.yml` job `changes` against the jobs it gates, and check artifact names and paths where `upload-artifact` in one job pairs with `download-artifact` in another.
- Check the hardcoded lists in `.github/workflows/ci.yml`: required documents, `.gitmodules` expectations, installer script candidates, self-test discovery, and coverage floors, since each is compared literally in shell steps.
- Check secret and token usage in `.github/workflows/muse-review.yml`, `.github/workflows/openwiki.yml`, and `.github/workflows/submodule-bump.yml` against the step and job `permissions` and `env` blocks shown, including which steps run before or after credentials are materialized.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
