# QNX-side helpers (run on the QNX 8.0 target, not on the host)

## Capture a slog2 log

```sh
sh capture-slog2.sh /tmp/slog2-capture.log
```

Then copy `/tmp/slog2-capture.log` to the host and run:

```sh
python -m qnx_trace_view /tmp/slog2-capture.log --format slog2
```

## Capture a kernel trace (for the `trace` format)

```sh
tracelogger -s 5 -f /tmp/trace.kev
traceparser /tmp/trace.kev   # inspect / convert; JSONL conversion not yet built
```

A `traceparser` → JSONL converter is still to do — the `trace` format
currently accepts the normalized JSON Lines form documented in
`qnx_trace_view/parser.py` (see `samples/trace-sample.jsonl`).

## QEMU plan (not yet run)

1. Get QNX SDP 8.0 via QNX Everywhere (https://qnx.software) — free for
   non-commercial use.
2. Follow the QNX SDP 8.0 Quick Start Guide; boot the QEMU target.
3. Run the capture commands above on the target; analyze on the host.
4. Record the demo video against that real run.
