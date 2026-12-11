"""Check definitions for qrtlint — static real-time analysis of C source
targeting QNX 8.0.

Each check is grounded in a QNX concept. ``heuristic`` means the finding
is a pattern match that a human should verify — it is labelled as such in
every report, never presented as a certainty.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    """One qrtlint check."""

    id: str
    title: str
    severity: str  # "HIGH", "MEDIUM", or "LOW"
    heuristic: bool
    concept: str  # the QNX concept, in one line
    fix: str  # suggested fix (short, with a code hint where useful)


CHECKS: dict[str, Check] = {
    "RT-01": Check(
        id="RT-01",
        title="Mutex without priority inheritance",
        severity="HIGH",
        heuristic=False,
        concept="QNX priority inheritance (PTHREAD_PRIO_INHERIT) stops a "
                "low-priority thread holding a mutex from blocking a "
                "high-priority waiter. Without it, priority inversion "
                "follows.",
        fix="Set the protocol before pthread_mutex_init():\n"
            "    pthread_mutexattr_setprotocol(&attr, "
            "PTHREAD_PRIO_INHERIT);",
    ),
    "RT-02": Check(
        id="RT-02",
        title="Same mutex shared by threads at different priorities",
        severity="HIGH",
        heuristic=True,
        concept="A mutex locked by threads at different priorities is "
                "where priority inversion happens — the classic QNX "
                "failure mode.",
        fix="Give the shared mutex PTHREAD_PRIO_INHERIT (see RT-01), or "
            "restructure so the mutex is only touched at one priority.",
    ),
    "RT-03": Check(
        id="RT-03",
        title="ChannelCreate without _NTO_CHF_FIXED_PRIORITY",
        severity="MEDIUM",
        heuristic=False,
        concept="A QNX channel created without _NTO_CHF_FIXED_PRIORITY "
                "lets a sender boost the receiver's priority, which can "
                "silently invert priorities across processes.",
        fix="Pass the flag:\n"
            "    ChannelCreate(_NTO_CHF_FIXED_PRIORITY);",
    ),
    "RT-04": Check(
        id="RT-04",
        title="MsgSend without TimerTimeout (unbounded IPC wait)",
        severity="MEDIUM",
        heuristic=False,
        concept="MsgSend() blocks until the server replies. Without a "
                "TimerTimeout() the wait is unbounded — a stuck server "
                "freezes the sender's thread (and its deadline).",
        fix="Arm a timeout before the send, e.g.:\n"
            "    TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND, "
            "NULL, 500000000, NULL);\n"
            "    MsgSend(coid, &msg, sizeof(msg), &reply, sizeof(reply));",
    ),
    "RT-05": Check(
        id="RT-05",
        title="SCHED_FIFO thread loop with no blocking call (starvation risk)",
        severity="MEDIUM",
        heuristic=True,
        concept="A SCHED_FIFO thread runs until it blocks or is preempted "
                "by a higher-priority thread. A loop that never blocks "
                "starves everything at its priority and below.",
        fix="Block inside the loop (MsgReceive(), pthread_cond_wait(), "
            "nanosleep(), sem_wait(), …) or use SCHED_RR with a "
            "timeslice.",
    ),
    "RT-06": Check(
        id="RT-06",
        title="Non-deterministic call in a real-time thread (priority >= 20)",
        severity="MEDIUM",
        heuristic=True,
        concept="malloc()/printf() and friends can block for an unbounded "
                "time (heap lock, I/O). In a real-time thread that breaks "
                "deadline guarantees.",
        fix="Pre-allocate buffers before the thread starts and log via a "
            "lock-free ring or slog2 from a low-priority thread.",
    ),
    "RT-07": Check(
        id="RT-07",
        title="sleep()/usleep() used for periodic timing",
        severity="LOW",
        heuristic=True,
        concept="sleep()/usleep() drift with load and are not timers. "
                "Periodic real-time work belongs on kernel timers "
                "(timer_create()) or ClockPeriod().",
        fix="Use timer_create() with a periodic timer, or "
            "ClockPeriod() + nanosleep() on an absolute deadline.",
    ),
    "RT-08": Check(
        id="RT-08",
        title="Thread priority outside the QNX range 1-255",
        severity="LOW",
        heuristic=False,
        concept="QNX thread priorities run 1 (lowest) to 255 (highest); "
                "priority 0 is the idle thread and is not schedulable by "
                "users. (QNX docs: unprivileged threads are limited to "
                "1-63 by default; above 63 needs the PROCMGR_AID_PRIORITY "
                "ability.)",
        fix="Use a priority in 1-255, and keep unprivileged threads at "
            "1-63 unless the process has PROCMGR_AID_PRIORITY.",
    ),
}
