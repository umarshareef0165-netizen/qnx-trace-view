# Demo Video Script — qnx-trace-view + qrtlint

**Format:** screen capture only, captioned (no voiceover, no face).
**Length target: 2 minutes 30 seconds (hard limit: under 3:00).**
**Tool:** any screen recorder (e.g. OBS). Record the terminal at a
readable font size; add the captions below as on-screen text (or
YouTube captions) — do not rely on audio. End card shows the repo URL.

**Measured numbers used in this script** (all verified on the host,
Dec 11, 2026): buggy sample **9 findings — HIGH 2, MEDIUM 6, LOW 1**,
exit code 1; fixed sample **0 findings**, exit code 0; **47/47 tests**
pass. **QEMU numbers (boot log, `uname -a`, buggy-vs-fixed
`missed=N` counts) are TBD until measured on the laptop** — the shots
that need them are marked below, with a fallback if they are not ready
(see "If the QEMU shots are not ready").

---

## Shot list (total 2:30)

### 0:00–0:12 — The problem (12 s)
- **Screen:** terminal, `target/rt_demo_buggy.c` open in an editor,
  the four thread priorities (50 / 30 / 20 / 10) visible.
- **Caption:** "Real-time bugs on QNX are found after the deadline is
  missed. This tool finds them before you boot."
- **Action:** highlight the plain `pthread_mutex_init` line (line 147)
  and the `ChannelCreate(0)` line (line 150).

### 0:12–0:45 — The analyser catches it (33 s)
- **Screen:** terminal.
- **Action:** type and run:
  `python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_buggy.c`
- **Caption:** "qrtlint — static real-time analysis for QNX 8.0.
  No QNX install needed. Python standard library only."
- **Screen:** the real output appears — pause on it long enough to read:
  `findings: 9   HIGH: 2   MEDIUM: 6   LOW: 1`
- **Caption:** "9 findings. Two HIGH — RT-01 and RT-02: a priority
  inversion, hiding in plain sight."
- **Action:** scroll slowly through the findings so RT-01 (line 147)
  and RT-02 (line 69) are both visible. Show the exit code: `echo $?`
  → `1`.

### 0:45–1:05 — The report (20 s)
- **Screen:** terminal, then browser.
- **Action:** run:
  `python3 -m qnx_trace_view.qrtlint analyze target/ --format html --output report.html`
  then open `report.html` in the browser.
- **Caption:** "Same findings as JSON, Markdown, or a self-contained
  HTML report. Heuristic findings are labelled — never presented as
  certainties."

### 1:05–1:30 — The fix (25 s)
- **Screen:** side-by-side diff of the buggy and fixed files
  (or the fixed file with the key lines highlighted).
- **Caption:** "The fix: priority inheritance on the mutex,
  a fixed-priority channel, a bounded MsgSend, and no
  malloc/printf in the real-time thread."
- **Action:** highlight, one by one: line 160
  `pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT);`,
  line 164 `ChannelCreate(_NTO_CHF_FIXED_PRIORITY);`, line 54
  `TimerTimeout(...)` before `MsgSend()`.

### 1:30–1:50 — The fixed sample is clean (20 s)
- **Screen:** terminal.
- **Action:** run:
  `python3 -m qnx_trace_view.qrtlint analyze target/rt_demo_fixed.c`
- **Screen:** the real output:
  `findings: 0   HIGH: 0   MEDIUM: 0   LOW: 0` /
  `no real-time issues found`
- **Caption:** "9 findings → 0 findings. The same check that caught
  the bug now certifies the repair."
- **Action:** `echo $?` → `0`. Then run the test suite:
  `python3 -m unittest discover -s tests`
  → `Ran 47 tests — OK`.

### 1:50–2:15 — It really runs on QNX 8.0 (25 s) ⚠️ TBD footage
- **Screen:** terminal — QEMU serial console, then SSH session.
- **Action:** show the boot (from `scripts/qemu-verify.sh`), then:
  `ssh -p 2222 root@localhost uname -a`
- **Caption:** "QNX 8.0, booted under QEMU. The same two programs,
  cross-compiled with qcc, run on the target."
- **Screen:** the target output for both binaries —
  `done: missed=N counter=M` for buggy vs fixed.
- **Caption:** "Buggy vs fixed, measured on the target. [TBD — real
  numbers go here once measured; do not use any other project's
  numbers.]"

### 2:15–2:30 — Scaffold + close (15 s)
- **Screen:** terminal.
- **Action:** run:
  `python3 -m qnx_trace_view.qrtlint scaffold rt_demo_fixed`
  then show the generated `rt_demo_fixed.build` (mkifs buildfile)
  and `make` building the `.ifs`.
- **Caption:** "And it scaffolds the boot image too."
- **End card (5 s, static):** project name, "qnx-trace-view — see the
  bug before you boot", repo URL, "QNX Global Hackathon — Developer
  Tooling & Host Tools".

---

## Recording notes

- Record in one terminal session if possible; the commands above run
  in order with no edits. Keep the font large (16 pt+) — the video is
  judged on a small player.
- **Captions, not voiceover:** add the caption text as burnt-in text
  or a YouTube caption track. Nothing in the video depends on audio.
- Before uploading, verify: total length **under 3:00**, video is
  **public** on YouTube, and every number on screen matches the
  measured values above (buggy 9 / fixed 0 / 47 tests).
- **If the QEMU shots are not ready:** record the 1:50–2:15 segment
  last. If the QEMU footage cannot be captured in time, cut that
  segment and close at 1:50 with the end card — the video still works
  from the analyser + report shots, and the QEMU evidence stays in the
  repo (`evidence/`) instead of the video. Never fake QEMU footage
  with a host terminal recording.

## Checklist before upload

- [ ] Length < 3:00 (target 2:30)
- [ ] Buggy output shows exactly 9 findings (HIGH 2, MEDIUM 6, LOW 1)
- [ ] Fixed output shows exactly 0 findings
- [ ] Test run shows 47 tests, OK
- [ ] QEMU segment shows real QEMU output (or is cut — never faked)
- [ ] End card shows the public repo URL
- [ ] Video is public on YouTube (not unlisted)
