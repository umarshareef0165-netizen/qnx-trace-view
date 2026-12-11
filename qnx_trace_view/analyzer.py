"""qrtlint — static real-time analysis of C source targeting QNX 8.0.

Reads C files (or a directory of them) and flags real-time pitfalls
before the code ever boots. Line-based, standard library only.

Method: comments and string/character literals are blanked (line numbers
are preserved), the file is split into functions, and each check in
``checks.py`` is applied. Checks marked ``heuristic`` in ``checks.py``
are pattern matches — they are labelled as such in every report.

What the analyser does NOT do: it is not a C parser. Preprocessor
macros, function pointers, and code hidden behind ``#ifdef`` are not
followed. A clean report means "no pattern found", not "proven correct".
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .checks import CHECKS

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class Finding:
    """One flagged issue."""

    check_id: str
    file: str
    line: int
    message: str
    code: str = ""          # the source line (cleaned) where it was found
    function: str = ""      # enclosing function, if known

    @property
    def severity(self) -> str:
        return CHECKS[self.check_id].severity

    @property
    def heuristic(self) -> bool:
        return CHECKS[self.check_id].heuristic

    @property
    def title(self) -> str:
        return CHECKS[self.check_id].title

    def to_dict(self) -> dict:
        return {
            "check": self.check_id,
            "title": self.title,
            "severity": self.severity,
            "heuristic": self.heuristic,
            "file": self.file,
            "line": self.line,
            "function": self.function,
            "message": self.message,
            "code": self.code,
            "concept": CHECKS[self.check_id].concept,
            "fix": CHECKS[self.check_id].fix,
        }

    def _concept_line(self) -> str:
        return CHECKS[self.check_id].concept

    def _fix_block(self) -> str:
        return CHECKS[self.check_id].fix


# ---------------------------------------------------------------------------
# Source cleaning: blank comments and literals, keep line numbers
# ---------------------------------------------------------------------------


def clean_lines(text: str) -> list[str]:
    """Return the file's lines with comments and string/char literals
    blanked out (replaced by spaces, except newlines). Line numbers and
    column positions are preserved, so findings still point at the right
    place in the original file."""
    out: list[str] = []
    in_block = False
    for raw in text.splitlines():
        buf: list[str] = []
        i = 0
        in_str: str | None = None  # '"' or "'"
        while i < len(raw):
            ch = raw[i]
            nxt = raw[i + 1] if i + 1 < len(raw) else ""
            if in_block:
                if ch == "*" and nxt == "/":
                    buf.extend("  ")
                    i += 2
                    in_block = False
                else:
                    buf.append(" " if ch != "\t" else "\t")
                    i += 1
            elif in_str is not None:
                if ch == "\\" and i + 1 < len(raw):
                    buf.extend("  ")
                    i += 2
                elif ch == in_str:
                    buf.append(ch)
                    in_str = None
                    i += 1
                else:
                    buf.append(" " if ch != "\t" else "\t")
                    i += 1
            elif ch == "/" and nxt == "*":
                buf.extend("  ")
                i += 2
                in_block = True
            elif ch == "/" and nxt == "/":
                buf.append(" " * (len(raw) - i))
                break
            elif ch in "\"'":
                buf.append(ch)
                in_str = ch
                i += 1
            else:
                buf.append(ch)
                i += 1
        out.append("".join(buf))
    return out


# ---------------------------------------------------------------------------
# Function splitting (brace matching on cleaned lines)
# ---------------------------------------------------------------------------

_FUNC_RE = re.compile(
    r"^\s*(?:static\s+|inline\s+)?"
    r"(?:[A-Za-z_][\w\s\*]*?)\b([A-Za-z_]\w*)\s*\([^;]*\)\s*(\{)?\s*$"
)

_CONTROL = {"if", "for", "while", "switch", "else", "do", "return",
            "sizeof", "catch"}


@dataclass
class Function:
    name: str
    start: int  # 1-based line of the opening brace line
    end: int    # 1-based line of the closing brace
    lines: list[str]  # cleaned lines, indexed by (lineno - start)


def split_functions(cleaned: list[str]) -> list[Function]:
    """Split cleaned lines into top-level function definitions."""
    funcs: list[Function] = []
    i = 0
    n = len(cleaned)
    while i < n:
        line = cleaned[i]
        m = _FUNC_RE.match(line)
        if m and m.group(1) not in _CONTROL:
            # Opening brace may be on this line (K&R) or the next
            # non-empty line (Allman).
            brace_idx = i
            if not m.group(2):
                j = i + 1
                while j < n and not cleaned[j].strip():
                    j += 1
                if j >= n or cleaned[j].strip() != "{":
                    i += 1
                    continue
                brace_idx = j
            depth = 0
            seen_open = False
            j = brace_idx
            while j < n:
                depth += cleaned[j].count("{") - cleaned[j].count("}")
                if "{" in cleaned[j]:
                    seen_open = True
                if seen_open and depth == 0:
                    break
                j += 1
            if depth == 0:
                funcs.append(Function(
                    name=m.group(1), start=i + 1, end=j + 1,
                    lines=cleaned[i:j + 1]))
                i = j + 1
                continue
        i += 1
    return funcs


def _brace_block(lines: list[str], start_idx: int) -> int:
    """Index just past the block opened at ``start_idx`` (the line holding
    the opening brace), or ``len(lines)`` if it never closes."""
    depth = 0
    for j in range(start_idx, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if depth == 0:
            return j + 1
    return len(lines)


# ---------------------------------------------------------------------------
# Thread / scheduling model (parsed from the cleaned source)
# ---------------------------------------------------------------------------

_NONDETERMINISTIC = ("malloc", "calloc", "realloc", "printf", "fprintf")
_BLOCKING_CALLS = (
    "pthread_cond_wait", "pthread_cond_timedwait", "MsgReceive",
    "MsgReceivev", "MsgReceivePulse", "sem_wait", "sem_timedwait",
    "mq_receive", "mq_timedreceive", "sleep", "usleep", "nanosleep",
    "delay", "ClockPeriod", "pthread_mutex_lock", "pthread_mutex_trylock",
    "read", "select", "poll", "interrupt_wait", "InterruptWait",
    "pthread_join", "sched_yield",
)

# ``pthread_create(&tid, &attr, func, &arg)``
_CREATE_RE = re.compile(
    r"pthread_create\s*\(\s*&\s*(\w+)\s*,\s*&\s*(\w+)\s*,\s*"
    r"(\w+)\s*,")
# ``pthread_attr_setschedparam(&attr, &sp)`` / ``pthread_attr_setschedpolicy``
_ATTR_PARAM_RE = re.compile(
    r"pthread_attr_setschedparam\s*\(\s*&\s*(\w+)\s*,\s*&\s*(\w+)\s*\)")
_ATTR_POLICY_RE = re.compile(
    r"pthread_attr_setschedpolicy\s*\(\s*&\s*(\w+)\s*,\s*(\w+)\s*\)")
_ATTR_INHERIT_RE = re.compile(
    r"pthread_attr_setinheritsched\s*\(\s*&\s*(\w+)\s*,\s*"
    r"(PTHREAD_EXPLICIT_SCHED|PTHREAD_INHERIT_SCHED)\s*\)")
# ``pthread_setschedparam(tid, SCHED_FIFO, &sp)``
_SETSCHED_RE = re.compile(
    r"pthread_setschedparam\s*\(\s*(\w+)\s*,\s*(\w+)\s*,\s*&\s*(\w+)\s*\)")


@dataclass
class ThreadInfo:
    func: str
    priority: int | None = None
    policy: str | None = None


def _parse_thread_model(cleaned: list[str]) -> dict[str, ThreadInfo]:
    """Map thread-function name -> known priority/policy.

    Single ordered pass: ``sched_param`` variables are often reused
    (``sp.sched_priority = 50; … pthread_create(…)`` five times with
    the same ``sp``), so each ``pthread_create`` snapshots the *current*
    values for its attr variable.

    Only attributes explicitly applied with PTHREAD_EXPLICIT_SCHED are
    trusted: with PTHREAD_INHERIT_SCHED (the POSIX default) the attr's
    sched parameters are ignored by pthread_create().
    """
    sp_prio: dict[str, int] = {}
    attr_param: dict[str, str] = {}
    attr_policy: dict[str, str] = {}
    attr_explicit: dict[str, bool] = {}
    tid_func: dict[str, str] = {}
    threads: dict[str, ThreadInfo] = {}
    pending_sp: str | None = None  # var in a multi-line sched_param init
    for line in cleaned:
        decl = re.search(r"struct\s+sched_param\s+(\w+)\s*=\s*\{", line)
        if decl:
            pending_sp = decl.group(1)
            if "}" in line:
                pending_sp = None
        # ``sp.sched_priority = 50`` (also ``.sched_priority = 50`` in
        # a designated initialiser, single- or multi-line)
        for m in re.finditer(r"sched_priority\s*=\s*(-?\d+)", line):
            vm = re.search(r"(\w+)\s*\.\s*sched_priority\s*=", line)
            if vm:
                sp_prio[vm.group(1)] = int(m.group(1))
            elif pending_sp is not None:
                sp_prio[pending_sp] = int(m.group(1))
        if pending_sp is not None and "}" in line \
                and ".sched_priority" not in line:
            pending_sp = None
        m = _ATTR_PARAM_RE.search(line)
        if m:
            attr_param[m.group(1)] = m.group(2)
        m = _ATTR_POLICY_RE.search(line)
        if m:
            attr_policy[m.group(1)] = m.group(2)
        m = _ATTR_INHERIT_RE.search(line)
        if m:
            attr_explicit[m.group(1)] = m.group(2) == "PTHREAD_EXPLICIT_SCHED"
        m = _CREATE_RE.search(line)
        if m:
            tid, attr, func = m.group(1), m.group(2), m.group(3)
            tid_func[tid] = func
            info = ThreadInfo(func=func)
            if attr_explicit.get(attr):
                sp = attr_param.get(attr)
                if sp is not None and sp in sp_prio:
                    info.priority = sp_prio[sp]
                if attr in attr_policy:
                    info.policy = attr_policy[attr]
            threads[func] = info
        m = _SETSCHED_RE.search(line)
        if m:
            tid, policy, sp = m.group(1), m.group(2), m.group(3)
            func = tid_func.get(tid)
            if func is not None:
                info = threads.setdefault(func, ThreadInfo(func=func))
                info.policy = policy
                if sp in sp_prio:
                    info.priority = sp_prio[sp]
    return threads


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------

_MUTEX_INIT_RE = re.compile(
    r"pthread_mutex_init\s*\(\s*&\s*([\w.]+)\s*,\s*([^)]*)\)")
_MUTEXATTR_INIT_RE = re.compile(
    r"pthread_mutexattr_init\s*\(\s*&\s*(\w+)\s*\)")
_SETPROTO_RE = re.compile(
    r"pthread_mutexattr_setprotocol\s*\(\s*&\s*(\w+)\s*,\s*"
    r"(PTHREAD_PRIO_INHERIT|PTHREAD_PRIO_NONE|PTHREAD_PRIO_PROTECT)\s*\)")
_STATIC_MUTEX_RE = re.compile(
    r"\bPTHREAD_MUTEX_INITIALIZER\b")
_LOCK_RE = re.compile(
    r"pthread_mutex_(?:try)?lock\s*\(\s*&\s*([\w.]+)\s*\)")
_CHANNEL_RE = re.compile(r"ChannelCreate\s*\(([^)]*)\)")
_MSGSEND_RE = re.compile(r"\bMsgSend(?:v|nc)?\s*\(")
_TIMER_TIMEOUT_RE = re.compile(r"\bTimerTimeout\s*\(")
_LOOP_RE = re.compile(r"^\s*(?:for|while)\s*\(")
_SLEEP_RE = re.compile(r"\b(?:sleep|usleep)\s*\(")


def _findings_rt01(cleaned: list[str], path: str) -> list[Finding]:
    """Mutex created without priority inheritance."""
    proto: dict[str, str] = {}
    for line in cleaned:
        m = _SETPROTO_RE.search(line)
        if m:
            proto[m.group(1)] = m.group(2)
    out: list[Finding] = []
    for idx, line in enumerate(cleaned, start=1):
        if _STATIC_MUTEX_RE.search(line):
            out.append(Finding(
                "RT-01", path, idx,
                "Static PTHREAD_MUTEX_INITIALIZER uses default attributes "
                "(no priority inheritance).",
                code=line.strip()))
            continue
        m = _MUTEX_INIT_RE.search(line)
        if not m:
            continue
        mutex, attr_arg = m.group(1), m.group(2).strip()
        if attr_arg in ("NULL", "0", ""):
            out.append(Finding(
                "RT-01", path, idx,
                f"Mutex '{mutex}' initialised with NULL attributes — "
                "default protocol is PTHREAD_PRIO_NONE, so no priority "
                "inheritance.",
                code=line.strip()))
            continue
        attr = attr_arg.lstrip("&").strip()
        got = proto.get(attr)
        if got == "PTHREAD_PRIO_INHERIT":
            continue
        if got in ("PTHREAD_PRIO_NONE", "PTHREAD_PRIO_PROTECT"):
            out.append(Finding(
                "RT-01", path, idx,
                f"Mutex '{mutex}' uses protocol {got} on its attributes "
                "— not PTHREAD_PRIO_INHERIT.",
                code=line.strip()))
        else:
            out.append(Finding(
                "RT-01", path, idx,
                f"Mutex '{mutex}' initialised with attributes '{attr}' "
                "on which pthread_mutexattr_setprotocol() with "
                "PTHREAD_PRIO_INHERIT was never called.",
                code=line.strip()))
    return out


def _mutex_with_inheritance(cleaned: list[str]) -> set[str]:
    """Mutex variables whose attributes set PTHREAD_PRIO_INHERIT.

    Sharing such a mutex across priorities is the *designed* use of
    priority inheritance, so RT-02 must not fire for it.
    """
    proto: dict[str, str] = {}
    for line in cleaned:
        m = _SETPROTO_RE.search(line)
        if m:
            proto[m.group(1)] = m.group(2)
    out: set[str] = set()
    for line in cleaned:
        m = _MUTEX_INIT_RE.search(line)
        if m:
            attr = m.group(2).strip().lstrip("&").strip()
            if proto.get(attr) == "PTHREAD_PRIO_INHERIT":
                out.add(m.group(1))
    return out


def _findings_rt02(cleaned: list[str], path: str,
                   funcs: list[Function],
                   threads: dict[str, ThreadInfo]) -> list[Finding]:
    """Same mutex locked by threads at different priorities (heuristic).

    Skipped for mutexes with PTHREAD_PRIO_INHERIT — that is the
    designed fix for cross-priority sharing, not the bug.
    """
    safe = _mutex_with_inheritance(cleaned)
    mutex_users: dict[str, dict[str, int]] = {}  # mutex -> {func: priority}
    first_lock: dict[str, tuple[int, str]] = {}
    for fn in funcs:
        info = threads.get(fn.name)
        if info is None or info.priority is None:
            continue
        for off, line in enumerate(fn.lines):
            m = _LOCK_RE.search(line)
            if not m:
                continue
            mutex = m.group(1)
            if mutex in safe:
                continue
            mutex_users.setdefault(mutex, {})[fn.name] = info.priority
            if mutex not in first_lock:
                first_lock[mutex] = (fn.start + off, fn.name)
    out: list[Finding] = []
    for mutex, users in mutex_users.items():
        prios = sorted(set(users.values()))
        if len(prios) < 2:
            continue
        lineno, func = first_lock[mutex]
        who = ", ".join(f"{f} (prio {p})"
                        for f, p in sorted(users.items()))
        out.append(Finding(
            "RT-02", path, lineno,
            f"Mutex '{mutex}' is locked by threads at different "
            f"priorities ({who}) — priority inversion can happen here. "
            f"[heuristic: priorities come from pthread_create() "
            f"attributes]",
            code=cleaned[lineno - 1].strip(), function=func))
    return out


def _findings_rt03(cleaned: list[str], path: str) -> list[Finding]:
    """ChannelCreate without _NTO_CHF_FIXED_PRIORITY."""
    # variable -> value containing the flag?
    flag_vars: set[str] = set()
    for line in cleaned:
        m = re.search(r"(\w+)\s*=\s*[^;]*_NTO_CHF_FIXED_PRIORITY", line)
        if m:
            flag_vars.add(m.group(1))
    out: list[Finding] = []
    for idx, line in enumerate(cleaned, start=1):
        m = _CHANNEL_RE.search(line)
        if not m:
            continue
        arg = m.group(1).strip()
        if "_NTO_CHF_FIXED_PRIORITY" in arg:
            continue
        if arg in flag_vars:
            continue
        if re.fullmatch(r"[A-Za-z_]\w*", arg):
            out.append(Finding(
                "RT-03", path, idx,
                f"ChannelCreate() flags come from variable '{arg}' and "
                "this file never shows it set to "
                "_NTO_CHF_FIXED_PRIORITY. [heuristic: flag may be set "
                "elsewhere]",
                code=line.strip()))
        else:
            out.append(Finding(
                "RT-03", path, idx,
                "ChannelCreate() without _NTO_CHF_FIXED_PRIORITY — a "
                "sender can boost the receiver's priority.",
                code=line.strip()))
    return out


def _findings_rt04(cleaned: list[str], path: str,
                   funcs: list[Function]) -> list[Finding]:
    """MsgSend without TimerTimeout in the same function."""
    out: list[Finding] = []
    for fn in funcs:
        body = "\n".join(fn.lines)
        if not _MSGSEND_RE.search(body):
            continue
        if _TIMER_TIMEOUT_RE.search(body):
            continue
        for off, line in enumerate(fn.lines):
            if _MSGSEND_RE.search(line):
                out.append(Finding(
                    "RT-04", path, fn.start + off,
                    "MsgSend() with no TimerTimeout() in this function — "
                    "the wait is unbounded if the server never replies.",
                    code=line.strip(), function=fn.name))
    return out


def _findings_rt05(cleaned: list[str], path: str,
                   funcs: list[Function],
                   threads: dict[str, ThreadInfo]) -> list[Finding]:
    """SCHED_FIFO thread loop with no blocking call (heuristic)."""
    out: list[Finding] = []
    for fn in funcs:
        info = threads.get(fn.name)
        if info is None or info.policy != "SCHED_FIFO":
            continue
        # Loop ranges in this function; only the outermost loops count
        # (a bounded inner spin loop inside a blocking outer loop is
        # not a starvation loop).
        ranges: list[tuple[int, int]] = []
        for off, line in enumerate(fn.lines):
            if _LOOP_RE.match(line):
                ranges.append((off, _brace_block(fn.lines, off)))
        outer = [(s, e) for (s, e) in ranges
                 if not any(s2 < s and e <= e2
                            for (s2, e2) in ranges if (s2, e2) != (s, e))]
        for start, end in outer:
            line = fn.lines[start]
            body = "\n".join(fn.lines[start:end])
            blocked = any(
                re.search(rf"\b{re.escape(call)}\s*\(", body)
                for call in _BLOCKING_CALLS)
            if not blocked:
                out.append(Finding(
                    "RT-05", path, fn.start + start,
                    f"SCHED_FIFO thread '{fn.name}' has a loop with no "
                    "blocking call — it can starve every lower-priority "
                    "thread. [heuristic: the loop may call a function "
                    "that blocks internally]",
                    code=line.strip(), function=fn.name))
    return out


def _findings_rt06(cleaned: list[str], path: str,
                   funcs: list[Function],
                   threads: dict[str, ThreadInfo]) -> list[Finding]:
    """malloc/printf etc. in a thread with priority >= 20 (heuristic)."""
    out: list[Finding] = []
    for fn in funcs:
        info = threads.get(fn.name)
        if info is None or info.priority is None or info.priority < 20:
            continue
        for off, line in enumerate(fn.lines):
            for call in _NONDETERMINISTIC:
                if re.search(rf"\b{call}\s*\(", line):
                    out.append(Finding(
                        "RT-06", path, fn.start + off,
                        f"{call}() inside thread '{fn.name}' (priority "
                        f"{info.priority}) — non-deterministic calls "
                        "break deadline guarantees. [heuristic]",
                        code=line.strip(), function=fn.name))
                    break
    return out


def _findings_rt07(cleaned: list[str], path: str,
                   funcs: list[Function]) -> list[Finding]:
    """sleep()/usleep() used for periodic timing (heuristic)."""
    out: list[Finding] = []
    for fn in funcs:
        for off, line in enumerate(fn.lines):
            if not _LOOP_RE.match(line):
                continue
            end = _brace_block(fn.lines, off)
            for j in range(off, end):
                if _SLEEP_RE.search(fn.lines[j]):
                    out.append(Finding(
                        "RT-07", path, fn.start + j,
                        "sleep()/usleep() inside a loop — used for "
                        "periodic timing it drifts; use timer_create() "
                        "or ClockPeriod(). [heuristic]",
                        code=fn.lines[j].strip(), function=fn.name))
    return out


def _findings_rt08(cleaned: list[str], path: str) -> list[Finding]:
    """Priority value outside the QNX range 1-255."""
    out: list[Finding] = []
    for idx, line in enumerate(cleaned, start=1):
        if "SCHED_PRIO_LIMIT_" in line:
            continue  # deliberate out-of-range handling, skip
        for m in re.finditer(r"sched_priority\s*=\s*(-?\d+)", line):
            val = int(m.group(1))
            if val < 1 or val > 255:
                out.append(Finding(
                    "RT-08", path, idx,
                    f"Thread priority {val} is outside the QNX range "
                    "1-255.",
                    code=line.strip()))
    return out


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze_text(text: str, path: str) -> list[Finding]:
    """Analyse one C source file's text. ``path`` is used in findings."""
    cleaned = clean_lines(text)
    funcs = split_functions(cleaned)
    threads = _parse_thread_model(cleaned)
    findings: list[Finding] = []
    findings += _findings_rt01(cleaned, path)
    findings += _findings_rt02(cleaned, path, funcs, threads)
    findings += _findings_rt03(cleaned, path)
    findings += _findings_rt04(cleaned, path, funcs)
    findings += _findings_rt05(cleaned, path, funcs, threads)
    findings += _findings_rt06(cleaned, path, funcs, threads)
    findings += _findings_rt07(cleaned, path, funcs)
    findings += _findings_rt08(cleaned, path)
    findings.sort(key=lambda f: (f.file, f.line, f.check_id))
    return findings


def analyze_file(path: str) -> list[Finding]:
    """Analyse one C source file on disk."""
    with open(path, encoding="utf-8") as fh:
        return analyze_text(fh.read(), path)


def analyze_path(path: str) -> dict:
    """Analyse a file or a directory (recursive, ``.c``/``.h`` files).

    Returns ``{"files": [...], "findings": [...], "summary": {...}}``.
    """
    if os.path.isfile(path):
        files = [path]
    elif os.path.isdir(path):
        files = []
        for root, dirs, names in os.walk(path):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(names):
                if name.endswith((".c", ".h")):
                    files.append(os.path.join(root, name))
    else:
        raise FileNotFoundError(path)
    findings: list[Finding] = []
    for f in files:
        findings.extend(analyze_file(f))
    findings.sort(key=lambda f: (f.file, f.line, f.check_id))
    return {"files": files, "findings": findings,
            "summary": summarize_findings(findings)}


def summarize_findings(findings: list[Finding]) -> dict:
    """Counts by severity (HIGH/MEDIUM/LOW) plus the total."""
    by_sev = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for f in findings:
        by_sev[f.severity] += 1
    return {"total": len(findings), "by_severity": by_sev,
            "high": by_sev["HIGH"], "medium": by_sev["MEDIUM"],
            "low": by_sev["LOW"]}
