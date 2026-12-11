# qnx-trace-view

A host-based developer tool that parses **QNX 8.0** `slog2` logs and kernel
trace events and renders a useful summary + ASCII timeline view — so you can
see at a glance when a real-time loop missed deadlines, which process is
shouting errors, and where the event bursts are.

Built for the **QNX Global Hackathon** (Devpost), category
**Developer Tooling & Host Tools**. Runs on Linux/macOS/Windows; no QNX
target hardware needed to use it — feed it a log captured on a QNX 8.0
target (or QEMU).

## Verified brief checklist (re-derived from the official pages, 2026-11-08)

Sources: https://qnx.devpost.com/ and https://qnx.devpost.com/rules
(read 2026-11-08; re-check on submission day — do not trust this file alone).

| Item | Official fact |
|---|---|
| Event | QNX Global Hackathon, Devpost, sponsor BlackBerry Ltd |
| Registration + submission period | **Nov 2, 2026 11:00 AM ET – Dec 15, 2026 2:00 PM ET** (= 11:00 AM PT) |
| Judging | Jan 15–29, 2027 (10:00 AM – 5:00 PM ET); winners ~Feb 4, 2027 2:00 PM ET |
| Prizes | **$50,000+ total.** Grand $10,000. Best of Developer Tooling & Host Tools **$4,000**, runner-up $2,000. (An earlier note mentioned $54,000 from the rules page — that figure was NOT found on the rules page on 2026-11-08; use $50,000+.) |
| Category (ours) | **4. Developer Tooling & Host Tools** — "tools that make building for QNX easier, on the host or the target" |
| Project rule | Must run on or target QNX 8.0 (QNX Everywhere). A host tool on Windows/macOS/Linux that builds, tests, analyzes, or otherwise supports software targeting QNX 8.0 qualifies. Project must be newly created Nov 2 – Dec 15, 2026 (or significantly updated in that window). |
| Eligibility | 18+; open to individuals/teams/orgs. NOT open to residents of countries under US sanctions (listed: Brazil, Russia, Crimea, Cuba, Iran, North Korea, others). **Pakistan is not on the excluded list.** |
| Required deliverables | 1) Public repo (GitHub/GitLab/Bitbucket) with an open-source license file detectable at the top of the repo page; must show the project genuinely builds for / runs on QNX 8.0, not merely that QNX is named in the README. 2) Text description of features/functionality. 3) Demo video **under 3 minutes**, public on YouTube, showing the project functioning. 4) Build & run instructions specifying the QNX version, the target (hardware or QEMU), and the toolchain used. 5) One category selected on the submission form. |
| Evidence of QNX use | Submission must explain how the project uses/supports QNX — e.g. for host tools, output/functionality specifically intended to build, analyze, test, deploy, debug, or manage software for QNX 8.0. Identify the relevant files/functions/output in the description. |
| Judging criteria | Technological Implementation, Design, Potential Impact, Innovation & AI Creativity |

### Checklist status (honest)

- [x] Registered solo on Devpost (done before this build; see project notes)
- [x] Working tool: parses real slog2 + trace input, renders summary/timeline
- [x] Tests pass (see below) — **47 tests, including the new analyser**
- [x] MIT license included (required: public repo + detectable OSS license)
- [x] **qrtlint static analyser (RT-01..RT-08)** — built Dec 11, 2026; buggy
      sample flags 9 findings (HIGH 2), fixed sample reports 0
- [x] **mkifs scaffold generator** — `qrtlint scaffold` writes a `.build`
      file + Makefile; committed example in `qnxbuild/rt_demo_fixed/`
- [x] **Codelab** — [`docs/codelab.md`](docs/codelab.md), "Find a priority
      inversion before you boot" (Best Codelab/Tutorial bonus shot, $3,500)
- [x] **Demo video script** — [`demo/video-script.md`](demo/video-script.md),
      2:30 screen-only, captioned; QEMU shots marked TBD until filmed
- [x] **QEMU + build scripts** — [`scripts/qemu-verify.sh`](scripts/qemu-verify.sh)
      (boot, SSH test, on-target runs, real capture) and
      [`scripts/build-qnx.sh`](scripts/build-qnx.sh) (qcc + mkifs, with a
      qrtlint gate). Both are documented and syntax-checked, but **untested
      on a real QNX host** — no toolchain exists on this machine.
- [ ] **QEMU run of QNX 8.0 with a real captured log** — not yet done; sample logs are realistic examples in the real `slog2info` format, NOT captured from a live target (labelled as such in the sample files). Needs Umar's Windows 11 laptop: myQNX licence (accept AND deploy) + WSL2 Ubuntu 22.04 + SDP 8.0 + QEMU — see `../BUILD-PROGRESS.md` for the exact his-only steps. Run `bash scripts/qemu-verify.sh` there; it writes `evidence/qemu-boot.log`, `evidence/rt-demo-run.log`, `evidence/slog2-capture.log`.
- [ ] **Public GitHub repo** — not yet created/pushed
- [ ] **Demo video (<3 min, public YouTube)** — not yet recorded; script ready in `demo/video-script.md`
- [ ] **Devpost submission** — not submitted; needs the above + Umar's approval

### Honest limits (read before judging or reusing)

- **No QNX toolchain on this machine.** `qcc`, `mkqnximage`, `traceprinter`
  and `qemu-system-x86_64` are all absent here (checked Dec 11, 2026); only
  host `gcc` is present. Everything host-side is verified (analyser,
  scaffold, tests); everything QNX-side is **TBD until measured on the
  laptop** — the QEMU boot log, `uname -a`, the buggy-vs-fixed
  `missed=N` numbers, and the real `slog2` capture. This README and
  `docs/codelab.md` mark every such number TBD; no other project's
  timings are quoted as ours.
- **Sample logs are not captures.** `samples/` files are format-accurate
  examples for development/testing, labelled as such. Evidence is
  `evidence/` — empty until `scripts/qemu-verify.sh` runs on the laptop.
- **Heuristic checks are labelled.** RT-02, RT-05, RT-06, RT-07 are
  pattern matches to verify by hand; the reports say so. The analyser
  never presents a guess as a certainty.

## What the tool does

```
python -m qnx_trace_view samples/slog2-sample.log --format slog2
python -m qnx_trace_view samples/trace-sample.jsonl --format trace
```

Output: total events, error count (SHUTDOWN/CRITICAL/ERROR), per-severity
and per-program counts, time range, and an ASCII timeline histogram of event
rate with error counts per bucket — e.g. it surfaces the `control-loop`
deadline misses and the `sensor-hub` IMU bus fault in the sample log.

### Input formats (real formats, documented in the code)

- **slog2** — text lines as produced by `slog2info` on a QNX 8.0 target:
  `Nov 08 02:15:23.123  3  12345  678  io-pkt: link up on wm0`
  (date, time, severity 0–7, pid, tid, program, message). Severity codes are
  the QNX slog2 codes: 0 SHUTDOWN, 1 CRITICAL, 2 ERROR, 3 WARNING, 4 NOTICE,
  5 INFO, 6 DEBUG1, 7 DEBUG2. slog2 dates carry no year; `--year` (default
  2026) is assumed.
- **trace** — JSON Lines, the tool's normalized form of `traceparser`
  output: `{"ts_ns": 1002000000, "class": "KERNEL", "event": "THRUNNING",
  "pid": 301, "tid": 1, "data": {"cpu": 0}}` (`ts_ns` = ns since boot).

Blank lines and `#` comments are skipped; any other unparseable line fails
with the file and line number — the tool never silently drops bad input.

## qrtlint — static real-time analysis (NEW in v0.2.0)

Finds real-time bugs in C source targeting QNX 8.0 **before it boots**.
No QNX install needed — it runs on the host, standard library only.

```
python -m qnx_trace_view.qrtlint analyze target/rt_demo_buggy.c
python -m qnx_trace_view.qrtlint analyze target/ --format json --output report.json
python -m qnx_trace_view.qrtlint analyze target/ --format html --output report.html
```

Exit code: 0 = no HIGH findings, 1 = HIGH findings present,
2 = bad input / missing path. Reports: text (default), JSON, Markdown,
self-contained HTML (no external resources).

| Check | What it flags | Severity |
|---|---|---|
| RT-01 | Mutex without priority inheritance (`PTHREAD_PRIO_INHERIT`) | HIGH |
| RT-02 | Same mutex locked by threads at different priorities *(heuristic; skipped when the mutex has priority inheritance — that is the designed fix)* | HIGH |
| RT-03 | `ChannelCreate()` without `_NTO_CHF_FIXED_PRIORITY` | MEDIUM |
| RT-04 | `MsgSend()` with no `TimerTimeout()` in the same function | MEDIUM |
| RT-05 | SCHED_FIFO thread loop with no blocking call *(heuristic)* | MEDIUM |
| RT-06 | `malloc`/`calloc`/`realloc`/`printf`/`fprintf` in a thread at priority ≥ 20 *(heuristic)* | MEDIUM |
| RT-07 | `sleep()`/`usleep()` used for periodic timing *(heuristic)* | LOW |
| RT-08 | Thread priority outside the QNX range 1–255 (verified from QNX docs: unprivileged threads are limited to 1–63 by default; above 63 needs the `PROCMGR_AID_PRIORITY` ability) | LOW |

Heuristic findings are labelled as such in every report — they are
pattern matches to verify by hand, never certainties. Thread
priorities are only trusted when the attributes are applied with
`PTHREAD_EXPLICIT_SCHED` (with `PTHREAD_INHERIT_SCHED`, the default,
the attr's scheduling parameters are ignored by `pthread_create()`).

Verified on the included samples (`target/`): the buggy program flags
**9 findings (HIGH 2, MEDIUM 6, LOW 1)**; the fixed program reports
**0 findings**. See `target/README.md` for the sample programs.

### Scaffold a QNX image

```
python -m qnx_trace_view.qrtlint scaffold rt_demo_fixed
```

Generates `qnxbuild/rt_demo_fixed/` with a `mkifs` buildfile
(`startup-x86`, `procnto-smp-instr`, `[+script] init` — modelled on
the official QNX "From the Board Up" buildfile), a `Makefile`
(`qcc -Vgcc_ntox86_64` + `mkifs` + QEMU boot target), and a README.
The buildfile is a minimal template — add device drivers as needed.

## Capture a real log on a QNX 8.0 target (or QEMU)

See [`qnx/`](qnx/) — `capture-slog2.sh` (slog2) and the trace commands.
Then run the tool on the captured file. The sample files under
[`samples/`](samples/) are realistic examples in the same formats, for
development and testing only.

## Build & run instructions

- **QNX version targeted:** QNX 8.0 (QNX SDP 8.0, QNX Everywhere, free for
  non-commercial use). The tool itself is a host tool; it does not run *on*
  QNX — it analyzes logs/traces *from* QNX 8.0.
- **Target:** QNX 8.0 on QEMU (or any supported hardware) for log capture;
  host is Linux/macOS/Windows.
- **Toolchain:** Python 3.10+ (developed/tested on 3.12.3), standard library
  only — no third-party dependencies.
- **Run:** `python -m qnx_trace_view <file> --format slog2|trace`
- **Tests:** `python -m unittest discover -s tests -v` (from this directory)

## What works now / what is still missing

**Works now:** slog2 + trace parsing with strict validation, summary counts,
ASCII timeline, CLI with exit codes (0 ok, 1 no events, 2 bad input/missing
file), **qrtlint static analyser (RT-01..RT-08) with JSON/Markdown/HTML
reports**, **mkifs scaffold generator**, original QNX C samples
(buggy: 9 findings; fixed: 0 findings), **codelab** (`docs/codelab.md`),
**demo video script** (`demo/video-script.md`), **QEMU + build scripts**
(`scripts/qemu-verify.sh`, `scripts/build-qnx.sh` — documented and
syntax-checked, untested on a real QNX host), 47 passing tests (see below).

**Still missing:** a real log captured from QNX 8.0 under QEMU (sample logs
are format-accurate examples, not live captures); a `traceparser` → JSONL
converter for raw `.kev` files; HTML timeline export; public GitHub repo;
demo video; Devpost submission.

## Submission checklist (Devpost — Developer Tooling & Host Tools)

Deadline **Tue Dec 15, 2026, 2:00 PM ET** (= 11:00 AM PT = Wed Dec 16,
12:00 AM PKT). Submit target **Mon Dec 14 evening PKT** (24 h buffer),
only on Umar's final GO.

| # | Item | Status |
|---|---|---|
| 1 | Public repo, MIT licence detectable in About | ⏳ repo not yet pushed |
| 2 | Build/run instructions (QNX 8.0, QEMU x86_64, `qcc -Vgcc_ntox86_64`) | ✅ this README + `docs/codelab.md` |
| 3 | Genuine QNX 8.0 evidence: sample C code + mkifs buildfile + QEMU run | ⏳ code + buildfile done; QEMU run TBD (laptop) |
| 4 | `evidence/qemu-boot.log` (boot log + `uname -a`) | ⏳ TBD — `scripts/qemu-verify.sh` |
| 5 | `evidence/rt-demo-run.log` (buggy vs fixed `missed=N` on target) | ⏳ TBD — `scripts/qemu-verify.sh` |
| 6 | `evidence/slog2-capture.log` (real capture, analysed by the tool) | ⏳ TBD — `scripts/qemu-verify.sh` |
| 7 | Demo video < 3 min, public YouTube | ⏳ script ready, not recorded |
| 8 | Text description (features, QNX connection, judging criteria) | ⏳ draft at submission time |
| 9 | Codelab URL for the Best Codelab/Tutorial bonus field | ✅ `docs/codelab.md` (link the published repo path) |
| 10 | Fresh-clone check: clone the public repo, run the quickstart | ⏳ after the repo exists |

## Tests

```
$ python -m unittest discover -s tests -v
Ran 47 tests in 0.196s — OK
```

(Measured Dec 11, 2026, Python 3.12.3. Test count verified by running the
command; see the run output in the project log. If the count differs on
your machine, the run — not this README — is the truth.)
