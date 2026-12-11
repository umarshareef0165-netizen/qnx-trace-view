# target/ — original QNX 8.0 sample programs

Two variants of the same four-thread real-time demo, written from
scratch for this project (textbook priority-inversion pattern — not
copied from any other entrant's code):

- **`rt_demo_buggy.c`** — deliberately buggy. qrtlint must flag:
  RT-01 (plain mutex), RT-02 (same mutex at prio 50 and 30), RT-03
  (`ChannelCreate(0)`), RT-04 (`MsgSend` with no `TimerTimeout`),
  RT-05 (SCHED_FIFO busy loop), RT-06 (`malloc`/`printf` in a prio-50
  thread), RT-07 (`sleep()` for periodic timing).
- **`rt_demo_fixed.c`** — every issue repaired. qrtlint must report
  **0 findings** on this file.

## Cross-compile (needs QNX SDP 8.0)

    source ~/qnx800/qnxsdp-env.sh
    qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 rt_demo_buggy.c -o rt_demo_buggy -lm
    qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 rt_demo_fixed.c -o rt_demo_fixed -lm

## Run on QNX 8.0 (QEMU)

Copy the binary to the booted target (SSH on port 2222, see the
project README) and run it. It prints `done: missed=N counter=M`
after ~2 seconds. The buggy build is expected to miss more deadlines
than the fixed build — report the numbers actually measured; do not
quote any other project's numbers as ours.

## Host syntax check (no QNX install needed)

The samples include QNX-only headers, so host `gcc` needs the
test-only stubs in `tests/stubs/` (they declare the QNX Neutrino
APIs used here — they are NOT QNX headers and must never be shipped
as part of the submission):

    gcc -fsyntax-only -I tests/stubs target/rt_demo_buggy.c target/rt_demo_fixed.c
