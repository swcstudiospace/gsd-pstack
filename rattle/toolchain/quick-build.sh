#!/usr/bin/env bash
# Builds `gsd` in seconds, with no proofs, for editing: `rattle build` against a standard library that an
# earlier Bazel build left behind. CI builds it with Bazel, which checks the proofs.
#   toolchain/quick-build.sh RATTLE STD_DIR OUTPUT
# STD_DIR is a bazel-bin/external/rattle+/library folder from the commit in toolchain/RATTLE_COMMIT.
set -euo pipefail
rattle="${1:?usage: toolchain/quick-build.sh RATTLE STD_DIR OUTPUT}"
std="$(realpath "${2:?usage: toolchain/quick-build.sh RATTLE STD_DIR OUTPUT}")"
output="$(realpath -m "${3:?usage: toolchain/quick-build.sh RATTLE STD_DIR OUTPUT}")"
cd "$(dirname "${BASH_SOURCE[0]}")/.."

all=core,alloc,os,access,global,heap,std
"$rattle" build \
	"core=$std/core/core.rti" \
	"alloc=$std/alloc/alloc.rti,core" \
	"os=$std/os/os.rti,core,alloc" \
	"access=$std/access/access.rti,core,alloc" \
	"global=$std/global/global.rti,core,alloc" \
	"heap=$std/heap/heap.rti,core,alloc,os,global,access" \
	"std=$std/std/std.rti,core,alloc,os,global,access,heap" \
	"gsd_tools=tools/src/lib.rs,$all" \
	"gsd=gsd/src/main.rs,gsd_tools,$all" \
	--library-crates "$all" --unproved --crate-name gsd --output "$output"
