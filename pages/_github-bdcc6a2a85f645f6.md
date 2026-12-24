<!-- openwiki:v1 {"module":".github","sourcesHash":"e185a0e9cd589292db6f29b593eecb9e2212aab08f463f078adb9cc6fa707319","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":[".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase defines the GitHub Actions workflows that build, test, review, document, and maintain the repository.

## Interface

- `.github/workflows/bazel.yml` exposes workflow `Bazel` on `pull_request`, pushes to `main`, and `workflow_dispatch`; its `bazel` job is skipped for pull requests whose head repository differs from `github.repository`.
- `.github/workflows/ci.yml` exposes workflow `CI` on `pull_request`, pushes to `main`, and `workflow_dispatch`; it has one `foundation` job.
- `.github/workflows/kernel.yml` exposes workflow `Kernel` on path-filtered `pull_request` and `main` pushes for `rattle/**`, `rust/**`, `omp-plugin/scripts/runner.py`, `omp-plugin/registry/tools.json`, `tests/test_kernel_parity.py`, and itself; it has `rust`, `proofs`, and `kernel-parity` jobs, with `kernel-parity` requiring `proofs`.
- `.github/workflows/muse-review.yml` exposes workflow `Muse Review` on `pull_request_target` for `opened`, `synchronize`, and `reopened`, and on `workflow_dispatch` with `pr_number` required and `head_ref`, `head_sha`, and `head_author` optional; it has one `muse-review` job.
- `.github/workflows/openwiki.yml` exposes workflow `OpenWiki` on pushes to `main` and `workflow_dispatch` with optional `max_pages` defaulting to `"30"`; its `build` job runs only when `github.ref == 'refs/heads/main'` and outputs `publishable`, and `publish` requires `build`.
- `.github/workflows/submodule-bump.yml` exposes workflow `Submodule bump` on cron `0 6 * * 1` and `workflow_dispatch`; it has one `bump` job.

## Contracts

- In `.github/workflows/bazel.yml`, `bazel mod deps --lockfile_mode=update` is followed by a check that exits `1` when `git status --porcelain -- MODULE.bazel.lock` is non-empty; `bazel build //... --config=ci` and `bazel test //... --config=ci` then run, and the lockfile artifact upload uses `if: always()` with `if-no-files-found: ignore`.
- In `.github/workflows/ci.yml`, steps exit `1` when `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md` is missing, empty, or lacks a leading `#`; when `.gitmodules` is missing or its `gsd-core`, `plugins`, and `superpowers` path/branch values differ from the literals in the step; when no listed installer script exists; and when relative Markdown links in `README.md`, `.planning/ROADMAP.md`, or `.planning/STATE.md` are absolute or point to missing paths. It also runs `ruff check`, `bash -n` on found installers, `validate-plugins.sh`, `py_compile` over a fixed script list, many `--self-test` invocations, `tool_registry.py`, `run_record.py scan`, `python3 -m unittest discover -s tests`, the Node TypeScript self-test, and `quality_gate.py` subcommands.
- In `.github/workflows/kernel.yml`, the `rust` job runs `cargo fmt --check`, `cargo clippy --locked --all-targets -- -D warnings`, `cargo test --locked`, and `cargo build --locked --release`, then runs `tests.test_kernel_parity` with `GSD_RUN=rust/target/release/gsd-run`. The `proofs` job verifies the downloaded Bazelisk with `sha256sum -c -`, exits `1` when the selected Rattle compiler is not executable, runs `rattle/toolchain/test.sh`, builds `//cli:gsd_kernel_cli`, and uploads it for three days; `kernel-parity` downloads that artifact and reruns `tests.test_kernel_parity` with `GSD_KERNEL` set.
- In `.github/workflows/muse-review.yml`, the resolve step exits `1` when PR number, ref, SHA, or author remains empty, when `isCrossRepository` is not `"false"`, or when a dispatched `head_sha` differs from the API-reported head SHA. Later steps require `.muse-reviewer` not to be a symlink, its `HEAD` to equal `REVIEWER_REF`, and its status to be empty; the Muse install step exits `1` when the manifest lacks a Linux x86 artifact with URL and SHA-256 or when that SHA-256 differs from `MUSE_SHA256`, and the Qwen install exits `1` on integrity mismatch. When `MUSE_AUTH_JSON` is present, a failing `muse usage` preflight exits `1`; when `QWEN_AUTH_JSON` is present, invalid JSON or non-object `settings`/`credentials` exits `1`.
- In `.github/workflows/openwiki.yml`, the `build` job exits `1` when `MUSE_AUTH_JSON` is empty, when `muse usage` fails, or when querying the `openwiki` branch returns a code other than `0` or `2`; it sets `publishable=true` only when the generator status is `0` or `1`, always removes the credentials file, and uploads the artifact only when not cancelled and `publishable` is `'true'`. The `publish` job replaces `index.md` and `pages`, exits `0` when the staged diff is empty, otherwise commits and pushes `openwiki`.
- In `.github/workflows/submodule-bump.yml`, the job mints an App token with `permission-contents: write` and `permission-pull-requests: write`, updates only `gsd-core` and `plugins` with `--remote`, exits `0` when `git diff --quiet` succeeds, otherwise creates branch `chore/submodule-bump-<​date>`, commits `gsd-core` and `plugins`, pushes, and opens a PR.

## Connections

- All six files read repository variables for runner selection: `vars.CI_RUNNER` in `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, `.github/workflows/kernel.yml`, and `.github/workflows/submodule-bump.yml`, and `vars.CI_REVIEW_RUNNER` in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`, each with an `ubuntu-*` fallback except `proofs` in `.github/workflows/kernel.yml`, which uses `[self-hosted, ci-pool]`.
- `.github/workflows/ci.yml` depends on `requirements.txt`, `tests/`, `omp-plugin/scripts/`, and Node `22`; `.github/workflows/bazel.yml` depends on Bazel/Bazelisk and `MODULE.bazel.lock`; `.github/workflows/kernel.yml` depends on `rust/`, `rattle/`, and `tests/test_kernel_parity.py`.
- `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` download a Muse binary from `lookaside.facebook.com`, use `MUSE_AUTH_JSON`, and fetch code from `swcstudiospace/ultrathink`: `.github/workflows/muse-review.yml` checks out `REVIEWER_REF` and runs `.muse-reviewer/src/ship/muse-ci.ts`, while `.github/workflows/openwiki.yml` fetches commit `cadc01fe66a4639ad4e84a52a565c769e1e61757` and runs `src/wiki/cli.ts`. `.github/workflows/muse-review.yml` also installs Bun `1.4.0`, Python `3.10`, Node `22.x`, Qwen `0.28.6` from npm, and OMP `19.4.11` from GitHub releases.
- Secrets referenced across the files include `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `QWEN_AUTH_JSON`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, and `MUSE_PANEL_SECRET`.

## Review notes

- Check trigger, path-filter, concurrency, timeout, and permission changes together, especially the job-level write permissions in `.github/workflows/muse-review.yml`, the `contents: write` job in `.github/workflows/openwiki.yml`, and the App-token permissions in `.github/workflows/submodule-bump.yml`.
- Check pinned action SHAs, tool versions, and hashes as pairs: Muse `MUSE_VERSION`/`MUSE_SHA256` appear in both `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`, and `REVIEWER_REF`, Qwen integrity, OMP SHA-256, and Bazelisk SHA-256 are separate pins.
- When script lists change in `.github/workflows/ci.yml`, compare the `py_compile` list against the `--self-test` list; the shown lists are not identical, for example `integration_gate.py`, `dispatch_trace.py`, `dispatch_events.py`, `dispatch_runtree.py`, and `phase_graph.py` have self-tests without corresponding entries in the shown `py_compile` invocation.
- When artifact names, paths, or job dependencies change, verify the producer/consumer pairs in `.github/workflows/kernel.yml` (`gsd-kernel`) and `.github/workflows/openwiki.yml` (`openwiki`, `publishable`) still match.

<!-- openwiki:generated -->

## Files

- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
