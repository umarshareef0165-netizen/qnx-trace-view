#!/bin/sh
# Capture a slog2 log on a QNX 8.0 target (hardware or QEMU) for analysis
# with qnx-trace-view on the host.
#
# Run ON the QNX target:
#   sh capture-slog2.sh /tmp/slog2-capture.log
# Then copy the file to the host and run:
#   python -m qnx_trace_view /tmp/slog2-capture.log --format slog2
#
# slog2info options: -w writes buffered logs to a file; -t shows timestamps.
# This script intentionally does NOT run on the host — it is a QNX-side helper.

OUT="${1:-/tmp/slog2-capture.log}"

if [ ! -x /usr/sbin/slog2info ]; then
    echo "error: slog2info not found — run this script on a QNX 8.0 target" >&2
    exit 1
fi

slog2info -w "$OUT"
echo "wrote $OUT"
