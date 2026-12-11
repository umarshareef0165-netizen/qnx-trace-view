# Codelab: Find a Priority Inversion Before You Boot

**Find a real-time bug in QNX 8.0 C code with `qrtlint` — before the code ever
runs on a target.**

- **Time:** ~45 minutes for the host-only parts (Steps 1–4). Add ~90 minutes
  for the QNX steps (Steps 5–7) — most of that is the one-time SDP 8.0
  download.
- **What you need:** Python 3.10+ and `git`. Steps 1–4 need **no QNX install
  at all** — the analyser runs on the host, standard library only.
  Steps 5–7 need QNX SDP 8.0 (free, QNX Everywhere) on a Linux host
  (Ubuntu 22.04 in WSL2 works) plus QEMU.
- **What you will do:** run the static analyser on a deliberately buggy
  QNX program, read each finding, apply the fix, prove the fixed program
  is clean, then boot it on QNX 8.0 under QEMU and measure the difference.

> **Honest numbers in this codelab.** Every number quoted as *measured*
> was produced on the host on Dec 11, 2026 (Python 3.12.3) and is
> reproducible with the commands below. Every number that needs a QNX
> target is marked **TBD** until it is measured on QEMU — this codelab
> never quotes another project's timings as ours. The one external
> measurement cited (trace-lens) is labelled as theirs.

---

## Step 0 — What a priority inversion is (60 seconds)

Four threads share one mutex. The high-priority thread (prio 50) waits on
the mutex while a low-priority thread (prio 10) holds it — and a
medium-priority thread (prio 20) keeps the CPU busy, so the low-priority
holder never gets to run and release the mutex. The high-priority thread
misses its deadline even though nothing is "wrong" with its own code.
That is a **priority inversion**, the classic QNX failure mode — and it is
invisible until the deadline is missed at runtime. This codelab finds it
in the source, before booting.

## Step 1 — Get the tool

```bash
git clone <PUBLIC-REPO-URL>        # TBD: repo URL goes here once published
cd qnx-trace-view
python3 --version                  # needs 3.10+ (developed on 3.12.3)
python3 -m qnx_trace_view.qrtlint --version
# → qrtlint 0.2.0
```

No dependencies to install: Python standard library only. Confirm the
test suite passes — this is the ground truth for everything below:

```bash
python3 -m unittest discover -s tests
# Measured Dec 11, 2026: Ran 47 tests in 0.196s — OK
```

## Step 2 — Run the analyser on the buggy sample

The sample is `target/rt_demo_buggy.c` (199 lines): four threads at
priorities 50 / 30 / 20 / 10, a 5 ms period for the high-priority worker,
one shared mutex, one QNX channel, one `MsgSend()` — written from scratch
for this project (textbook pattern, not copied from any other entrant).

```bash
python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_buggy.c
echo $?   # → 1  (HIGH findings present)
```

Measured output (Dec 11, 2026 — your output should match exactly):

```
qrtlint — target/rt_demo_buggy.c
findings: 9   HIGH: 2   MEDIUM: 6   LOW: 1

HIGH RT-02 target/rt_demo_buggy.c:69 in high_worker() [heuristic]
    Mutex 'g_shared.lock' is locked by threads at different priorities
    (high_worker (prio 50), low_holder (prio 10), mid_logger (prio 30))
    — priority inversion can happen here.
MEDIUM RT-06 target/rt_demo_buggy.c:71 in high_worker() [heuristic]
    malloc() inside thread 'high_worker' (priority 50)
    — non-deterministic calls break deadline guarantees.
MEDIUM RT-06 target/rt_demo_buggy.c:74 in high_worker() [heuristic]
    printf() inside thread 'high_worker' (priority 50)
    — non-deterministic calls break deadline guarantees.
MEDIUM RT-04 target/rt_demo_buggy.c:80 in high_worker()
    MsgSend() with no TimerTimeout() in this function
    — the wait is unbounded if the server never replies.
MEDIUM RT-06 target/rt_demo_buggy.c:100 in mid_logger() [heuristic]
    printf() inside thread 'mid_logger' (priority 30)
    — non-deterministic calls break deadline guarantees.
LOW RT-07 target/rt_demo_buggy.c:102 in mid_logger() [heuristic]
    sleep()/usleep() inside a loop — used for periodic timing it drifts;
    use timer_create() or ClockPeriod().
MEDIUM RT-05 target/rt_demo_buggy.c:113 in cpu_burner() [heuristic]
    SCHED_FIFO thread 'cpu_burner' has a loop with no blocking call
    — it can starve every lower-priority thread.
HIGH RT-01 target/rt_demo_buggy.c:147
    Mutex 'g_shared.lock' initialised with attributes 'mattr' on which
    pthread_mutexattr_setprotocol() with PTHREAD_PRIO_INHERIT was never called.
MEDIUM RT-03 target/rt_demo_buggy.c:150
    ChannelCreate() without _NTO_CHF_FIXED_PRIORITY
    — a sender can boost the receiver's priority.
```

Exit code **1** means HIGH findings are present; **0** means none;
**2** means bad input or a missing path. Read the findings in severity
order — RT-01 and RT-02 are the inversion itself; the rest are the
supporting hazards that make it worse.

### What each check means

| Check | Severity | The QNX idea in one line |
|---|---|---|
| RT-01 | HIGH | A mutex without `PTHREAD_PRIO_INHERIT` lets a low-priority holder block a high-priority waiter. |
| RT-02 | HIGH *(heuristic)* | The same mutex locked at different priorities is where inversion happens. Skipped automatically once the mutex has priority inheritance — that is the designed fix. |
| RT-03 | MEDIUM | A channel without `_NTO_CHF_FIXED_PRIORITY` lets a sender boost the receiver's priority across processes. |
| RT-04 | MEDIUM | `MsgSend()` with no `TimerTimeout()` waits forever if the server never replies. |
| RT-05 | MEDIUM *(heuristic)* | A `SCHED_FIFO` thread runs until it blocks; a loop that never blocks starves everything below it. |
| RT-06 | MEDIUM *(heuristic)* | `malloc()`/`printf()` can block for an unbounded time (heap lock, I/O) — not in a real-time thread at priority ≥ 20. |
| RT-07 | LOW *(heuristic)* | `sleep()`/`usleep()` drift with load; periodic work belongs on kernel timers. |
| RT-08 | LOW | QNX priorities are 1–255; unprivileged threads are limited to 1–63 by default, above 63 needs the `PROCMGR_AID_PRIORITY` ability. (Verified against the official QNX docs — the old ">63 needs root" wording is not used.) |

**Heuristic** means "pattern match — verify it by hand". Heuristic
findings are labelled `[heuristic]` in every report and are never
presented as certainties. RT-01, RT-03, RT-04 and RT-08 are exact
(deterministic) checks. One more rule the analyser enforces: thread
priorities are only trusted when the attributes are applied with
`PTHREAD_EXPLICIT_SCHED` — with the default `PTHREAD_INHERIT_SCHED`,
`pthread_create()` ignores the attribute's scheduling parameters.

### Reports: JSON, Markdown, HTML

```bash
python3 -m qnx_trace_view.qrtlint analyze target/ --format json --output report.json
python3 -m qnx_trace_view.qrtlint analyze target/ --format markdown --output report.md
python3 -m qnx_trace_view.qrtlint analyze target/ --format html --output report.html
# HTML is self-contained (no external resources) — open it in any browser.
# --min-severity HIGH shows only HIGH findings.
```

## Step 3 — Fix each finding

Open `target/rt_demo_fixed.c` (215 lines) next to the buggy file — it is
the same program with every finding repaired. The fixes, one by one:

| Finding | Fix in the fixed sample |
|---|---|
| RT-01 (HIGH) | `pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT);` before `pthread_mutex_init()` (line 160). The holder now inherits the waiter's priority, so the medium thread can no longer wedge it. |
| RT-02 (HIGH) | Restructured: the shared mutex is only locked by one priority level (see the header comment, line 7). With RT-01 applied, `qrtlint` also stops flagging RT-02 — that is the designed behaviour, not a missed detection. |
| RT-03 | `g_chid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);` (line 164). |
| RT-04 | `TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND, NULL, 500000000, NULL);` armed before every `MsgSend()` (line 54) — the wait is bounded at 500 ms. |
| RT-05 | The mid-priority thread is `SCHED_RR` and blocks in `nanosleep()` every iteration, so it cannot starve anyone (lines 121, 128). |
| RT-06 | No `malloc()`/`printf()` inside any thread at priority ≥ 20 — buffers are pre-allocated, logging goes through the low-priority path (header comment, line 12). |
| RT-07 | `nanosleep()` on an absolute deadline instead of `sleep()` (lines 96, 115, 146). |

For context (not our measurement): the same `PTHREAD_PRIO_INHERIT` fix
is proven at runtime in the public trace-lens codelab, where the worst
block fell from 249.1 ms (plain mutex) to 24.3 ms (inheritance mutex).
**Those are their numbers, not ours** — Step 7 measures our own.

## Step 4 — Prove the fixed sample is clean

```bash
python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_fixed.c
echo $?   # → 0
```

Measured output (Dec 11, 2026):

```
qrtlint — target/rt_demo_fixed.c
findings: 0   HIGH: 0   MEDIUM: 0   LOW: 0
no real-time issues found
```

**9 findings → 0 findings, exit 1 → exit 0.** That is the whole point of
the tool: the same check that caught the bug now certifies the repair.
You can also check the syntax on the host without any QNX install
(the samples use QNX-only headers, so the test-only stubs in
`tests/stubs/` stand in for them — they are test scaffolding, never
shipped as part of the submission):

```bash
gcc -fsyntax-only -I tests/stubs target/rt_demo_buggy.c target/rt_demo_fixed.c
# → no output = both files parse cleanly
```

## Step 5 — Scaffold a bootable image (needs QNX SDP 8.0)

> ⚠️ **Laptop step.** Everything above runs on any machine with Python.
> From here you need QNX SDP 8.0 installed and the environment sourced
> (free QNX Everywhere licence: create a myQNX account at
> https://qnx.com/getqnx, request the licence, then **accept AND deploy**
> it in the License Manager — accepting alone is not enough. Install SDP
> 8.0 into `~/qnx800`, skipping the 20 GB Quick Start QEMU package.)

Generate the image scaffolding for the fixed program:

```bash
source ~/qnx800/qnxsdp-env.sh
which qcc mkqnximage traceprinter   # three paths under ~/qnx800/host/...
python3 -m qnx_trace_view.qrtlint scaffold rt_demo_fixed
# → writes qnxbuild/rt_demo_fixed/ (already committed as an example)
```

What it generates:

- **`rt_demo_fixed.build`** — a `mkifs` buildfile modelled on the
  official QNX "From the Board Up" buildfile: `startup-x86 -D 8250`,
  `procnto-smp-instr`, `[+script] init` that runs `rt_demo_fixed` and
  prints its output on the serial console.
- **`Makefile`** — `qcc -Vgcc_ntox86_64` cross-compile + `mkifs` +
  a `make boot` QEMU target.
- **`README.md`** — the exact build/boot commands.

Build the image:

```bash
cd qnxbuild/rt_demo_fixed
make            # cross-compiles rt_demo_fixed, then mkifs → rt_demo_fixed.ifs
make boot       # boots the .ifs under QEMU, serial console on stdio
```

**TBD — measured on the laptop, not yet done:** whether the
hand-written `.ifs` boots cleanly on the first try. It is a stretch
goal with a 1-hour debugging cut-off; the `mkqnximage` stock image in
Step 6 is the verified evidence path. If the `.ifs` does not boot in
that hour, cut it — the `.build` file stays in the repo as the scaffold
output.

## Step 6 — Boot QNX 8.0 under QEMU and prove it is alive

Build the stock QEMU image and boot it (user-mode networking, host
port 2222 → guest SSH 22):

```bash
source ~/qnx800/qnxsdp-env.sh
mkdir -p ~/qnxvm && cd ~/qnxvm
mkqnximage --type=qemu --arch=x86_64 --ssh-ident=$HOME/.ssh/id_ed25519.pub --build
# The stock image cannot accept SSH without sshd-auth: append the
# procmgr_symlink lines to local/snippets/ifs_env.custom and the
# bin/sshd-auth line to local/snippets/system_files.custom, then
# mkqnximage --build again. (See scripts/qemu-verify.sh — it does this.)
qemu-system-x86_64 -smp 2 --cpu max -m 1G \
  -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
  -netdev user,id=net0,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0 -pidfile output/qemu.pid \
  -nographic -kernel output/ifs.bin -serial mon:stdio \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0
ssh -p 2222 root@localhost uname -a
```

**TBD — measured on the laptop, not yet done:** the full boot log
(saved to `evidence/qemu-boot.log`) and the `uname -a` output. Expected
shape (from the proven codelab pattern, to be confirmed by the real
run): `QNX noname 8.0.0 2026/06/05-16:26:03EDT x86pc x86_64`, boot in
under ~20 s. **Note:** QEMU without KVM emulates in software, so do
not treat timings as real-time measurements — use them only to compare
runs on the same setup.

Or run the whole thing as one script (it does the checks, the build,
the boot, the SSH test and the log capture — see the file for the exact
steps it performs):

```bash
bash scripts/qemu-verify.sh
# → evidence/qemu-boot.log, evidence/rt-demo-run.log, evidence/slog2-capture.log
```

## Step 7 — Run buggy vs fixed on the target and measure

Cross-compile both samples, copy them to the booted target, run each,
and save the output:

```bash
source ~/qnx800/qnxsdp-env.sh
bash scripts/build-qnx.sh        # qcc both samples → target binaries
scp -P 2222 target/rt_demo_buggy root@localhost:/tmp/
scp -P 2222 target/rt_demo_fixed root@localhost:/tmp/
ssh -p 2222 root@localhost '/tmp/rt_demo_buggy; /tmp/rt_demo_fixed'
# Each prints: done: missed=N counter=M   (after ~2 seconds)
```

**TBD — measured on the laptop, not yet done:** the actual
`missed=N counter=M` numbers for the buggy and fixed builds. The buggy
build is expected to miss more deadlines than the fixed build — but
this codelab reports the numbers actually measured, whatever they are.
Do not quote the trace-lens 249.1 ms / 24.3 ms figures as ours; they
are a different project's measurement of a different program.

## Step 8 — Capture a real log and analyse it with the trace viewer

On the target, capture a real `slog2` log and copy it to the host:

```bash
# ON the QNX target:
sh capture-slog2.sh /tmp/slog2-capture.log
# ON the host:
scp -P 2222 root@localhost:/tmp/slog2-capture.log evidence/slog2-capture.log
python3 -m qnx_trace_view evidence/slog2-capture.log --format slog2
```

**TBD — measured on the laptop, not yet done:** the real capture's
event/error counts and timeline. For comparison, the format-accurate
sample log shipped in the repo (`samples/slog2-sample.log`, labelled
as a sample, not a capture) gives: 30 events, 3 errors
(SHUTDOWN/CRITICAL/ERROR), time range 2026-11-08 02:15:23–02:15:40.
The sample is for development and testing only — the submission's
evidence is the real capture in `evidence/`.

Trace files work the same way (`--format trace` for JSONL,
the tool's normalized form of `traceparser` output).

---

## What you have proven

| Claim | Evidence | Status |
|---|---|---|
| The analyser finds a priority inversion statically | Step 2: 9 findings on the buggy sample (HIGH 2) | ✅ measured on host |
| The same check certifies the repair | Step 4: 0 findings on the fixed sample | ✅ measured on host |
| The tool needs no QNX install to run | Steps 1–4, stdlib only, 47/47 tests | ✅ measured on host |
| The scaffold produces a real `mkifs` buildfile | `qnxbuild/rt_demo_fixed/` committed | ✅ generated on host |
| QNX 8.0 boots under QEMU; `uname -a` confirms it | `evidence/qemu-boot.log` | ⏳ TBD — laptop step |
| Buggy vs fixed deadline misses, measured on target | `evidence/rt-demo-run.log` | ⏳ TBD — laptop step |
| A real `slog2` capture analysed by the tool | `evidence/slog2-capture.log` | ⏳ TBD — laptop step |

## Troubleshooting

- **`qcc: command not found`** — the SDP environment is not sourced in
  this shell: `source ~/qnx800/qnxsdp-env.sh` in every new terminal.
- **Software Center shows no SDP 8.0 download** — the licence was
  accepted but not **deployed** in the myQNX License Manager. Deploy it.
- **SSH to the QEMU guest refuses the connection** — the stock image
  needs the `sshd-auth` snippets (Step 6 / `scripts/qemu-verify.sh`);
  also confirm the guest actually reached the login prompt in the
  serial console before retrying.
- **`qrtlint` reports a finding you disagree with** — check whether it
  is labelled `[heuristic]`. Heuristic findings are pattern matches to
  verify by hand; the deterministic checks (RT-01, RT-03, RT-04, RT-08)
  are exact. If a deterministic check is wrong, that is a bug — file it
  with the source snippet.
- **The hand-written `.ifs` will not boot** — 1-hour cut-off, then use
  the `mkqnximage` stock image (Step 6). The `.build` file is still
  valid evidence of the scaffold.
- **QEMU timings look noisy** — expected without KVM. Compare buggy vs
  fixed on the same setup, same day; never compare against another
  machine's numbers.

## Sources

- QNX Global Hackathon rules (eligibility, categories, evidence,
  prizes): https://qnx.devpost.com/rules
- QNX Everywhere free licence / getting started:
  https://qnx.software/en/developers/get-started/getting-started-guide
- Proven QEMU workflow this codelab follows (licence accept+deploy,
  `mkqnximage --type=qemu`, SSH 2222, `qcc -Vgcc_ntox86_64`):
  https://masboyalexandria.github.io/qnx-trace-lens/codelab.html
- Official "From the Board Up" `mkifs` buildfile pattern:
  https://qnx.software/en/blog/2026/qnxe-ftbu-2
- QNX priority range 1–255 / `PROCMGR_AID_PRIORITY`: official QNX 8.0
  documentation (encoded in check RT-08).

*Written Dec 11, 2026 for the QNX Global Hackathon (Devpost), category
Developer Tooling & Host Tools. Host-side numbers verified by running
the commands above; QNX-side numbers are marked TBD until measured.*
