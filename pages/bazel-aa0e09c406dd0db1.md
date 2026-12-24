<!-- openwiki:v1 {"module":"bazel","sourcesHash":"6fe42e7c0e3fbec37e213508b9cab307ef1d1801d2739bccd62e218300b60bcc","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["bazel/smoke_test.sh"]} -->
# bazel

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides a minimal shell smoke test that reports when it has executed.

## Interface

`bazel/smoke_test.sh` exports no functions or variables. It is a Bash script with a `#!/usr/bin/env bash` shebang and no arguments are read from the given source. No caller is shown in the given source; the script reads the `TEST_SRCDIR` environment variable and writes either an error message to stderr or a success line to stdout.

## Contracts

`bazel/smoke_test.sh` runs with `set -euo pipefail`. If `TEST_SRCDIR` is unset or empty, it writes `TEST_SRCDIR is unset: this script must run under bazel test` to stderr and exits with status 1. Otherwise it writes `bazel smoke ok on $(uname -s)/$(uname -m)` to stdout, substituting the operating system name and machine architecture reported by `uname`. No other validation is performed in the given source.

## Connections

`bazel/smoke_test.sh` depends on Bash, the `TEST_SRCDIR` environment variable supplied by its execution environment, and the external `uname` utility for both `uname -s` and `uname -m`. It reads no files and invokes no other project code in the given source.

## Review notes

When changing `bazel/smoke_test.sh`, check that the `TEST_SRCDIR` guard keeps the unset and empty cases failing with exit status 1 and the message on stderr rather than stdout. Check that `set -euo pipefail` remains in place, since removing it changes failure behaviour for errors and unset variables elsewhere in the script. Check that any change to the success line is intentional, as downstream log or test consumers may match the `bazel smoke ok on <​os>/<​arch>` format, which is not verified within the given source.

<!-- openwiki:generated -->

## Files

- `bazel/smoke_test.sh`
