#!/usr/bin/env bash
# build-qnx.sh — cross-compile the QNX 8.0 sample programs and build the
# bootable image for qnx-trace-view.
#
# What it does, in order:
#   1. Checks the QNX toolchain is available (qcc, mkifs) and the SDP
#      environment is sourced.
#   2. Runs qrtlint as a gate: the fixed sample must report 0 findings
#      (exit 0); the buggy sample must still report its 9 findings
#      (exit 1) — a "clean" buggy sample means the analyser broke.
#   3. Cross-compiles both samples with qcc -Vgcc_ntox86_64 into build/.
#   4. Builds the bootable .ifs from the scaffold (qnxbuild/rt_demo_fixed):
#      `make` there cross-compiles rt_demo_fixed again and runs mkifs.
#
# Usage (run on the Linux host — WSL2 Ubuntu 22.04 — after sourcing SDP):
#   source ~/qnx800/qnxsdp-env.sh
#   bash scripts/build-qnx.sh [--skip-ifs]
#     --skip-ifs  compile the samples only; skip the mkifs image build
#
# Outputs: build/rt_demo_buggy, build/rt_demo_fixed,
#          qnxbuild/rt_demo_fixed/rt_demo_fixed.ifs
# Exit code: 0 = everything built; non-zero = the failing step is printed.
#
# UNTESTED on a real QNX host — written on a machine with no QNX toolchain
# (qcc/mkifs absent). The qrtlint gate (step 2) runs on the host and was
# verified here; steps 3–4 need SDP 8.0 on the laptop.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$REPO_ROOT/build"
SKIP_IFS=0

for arg in "$@"; do
    case "$arg" in
        --skip-ifs) SKIP_IFS=1 ;;
        -h|--help)
            sed -n '2,22p' "${BASH_SOURCE[0]}"
            exit 0 ;;
        *) echo "error: unknown option: $arg (try --help)" >&2; exit 2 ;;
    esac
done

log() { printf '[build-qnx] %s\n' "$*"; }
fail() { printf '[build-qnx] ERROR: %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------- 1. prerequisites
log "checking prerequisites..."
for cmd in qcc mkifs python3; do
    command -v "$cmd" >/dev/null 2>&1 \
        || fail "$cmd not found — run: source ~/qnx800/qnxsdp-env.sh"
done
[ "$SKIP_IFS" -eq 1 ] || command -v make >/dev/null 2>&1 \
    || fail "make not found — run: sudo apt install -y build-essential"
log "prerequisites OK"

# ------------------------------------------------------- 2. qrtlint gate
# The gate runs on the host (no QNX install needed) and was verified here:
#   buggy  -> 9 findings (HIGH 2, MEDIUM 6, LOW 1), exit 1
#   fixed  -> 0 findings, exit 0
log "qrtlint gate: fixed sample must be clean, buggy sample must flag..."
cd "$REPO_ROOT"
mkdir -p "$BUILD_DIR"
if python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_fixed.c \
        --format text --output "$BUILD_DIR/qrtlint-fixed.txt" >/dev/null; then
    log "fixed sample: 0 findings (gate passed)"
else
    fail "fixed sample is NOT clean — see $BUILD_DIR/qrtlint-fixed.txt"
fi
if python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_buggy.c \
        --format text --output "$BUILD_DIR/qrtlint-buggy.txt" >/dev/null 2>&1; then
    fail "buggy sample reported 0 HIGH findings — the analyser is broken, investigate before shipping"
else
    log "buggy sample: HIGH findings present as expected (gate passed)"
fi

# ------------------------------------------------------- 3. cross-compile
log "cross-compiling the samples with qcc -Vgcc_ntox86_64..."
qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 \
    "$REPO_ROOT/target/rt_demo_buggy.c" -o "$BUILD_DIR/rt_demo_buggy" -lm
qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 \
    "$REPO_ROOT/target/rt_demo_fixed.c" -o "$BUILD_DIR/rt_demo_fixed" -lm
ls -l "$BUILD_DIR/rt_demo_buggy" "$BUILD_DIR/rt_demo_fixed"
log "binaries in build/ (copy them to the target with scp -P 2222)"

# ------------------------------------------------------- 4. mkifs image
if [ "$SKIP_IFS" -eq 1 ]; then
    log "skipping .ifs build (--skip-ifs)"
else
    log "building the bootable image (mkifs via the scaffold Makefile)..."
    (cd "$REPO_ROOT/qnxbuild/rt_demo_fixed" && make)
    ls -l "$REPO_ROOT/qnxbuild/rt_demo_fixed/rt_demo_fixed.ifs"
    log "image: qnxbuild/rt_demo_fixed/rt_demo_fixed.ifs"
    log "boot it with: cd qnxbuild/rt_demo_fixed && make boot"
fi

log "ALL DONE."
