#!/usr/bin/env bash
# Proves the kernel, builds its binary and runs its tests. Rattle's test script starts its test programs
# itself, so `bazel test --run_under` cannot put them under QEMU on a processor without AVX2; this does.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if grep -qw avx2 /proc/cpuinfo; then
	exec bazel test //...
fi
command -v qemu-x86_64 >/dev/null || { echo "qemu-x86_64 is needed on a processor without AVX2" >&2; exit 1; }
bazel build //...
package="$PWD/bazel-bin/kernel"
wrappers="$(mktemp -d)"
trap 'rm -rf -- "$wrappers"' EXIT
for harness in gsd_kernel_test_harness gsd_kernel_test_io_harness; do
	printf '#!/usr/bin/env bash\nexec qemu-x86_64 -cpu max %q "$@"\n' "$package/$harness" >"$wrappers/$harness"
	chmod +x "$wrappers/$harness"
done
bash "$package/gsd_kernel_test.sh.runfiles/rattle+/bazel/run_tests.sh" \
	"$wrappers/gsd_kernel_test_harness" "$wrappers/gsd_kernel_test_io_harness" "$package/gsd_kernel.tests.test-list"
