"""qnx-trace-view: parse QNX 8.0 slog2 logs and trace events on the host.

Parsers accept the real text formats produced on a QNX 8.0 target:

* slog2 text (``slog2info`` output), one event per line::

      Nov 08 02:15:23.123  3  12345  678  io-pkt: link up on wm0

  Fields: ``Mon DD HH:MM:SS.mmm  <severity 0-7>  <pid>  <tid>  <program>: <message>``
  Severity follows the slog2/QNX codes: 0=SHUTDOWN, 1=CRITICAL, 2=ERROR,
  3=WARNING, 4=NOTICE, 5=INFO, 6=DEBUG1, 7=DEBUG2.

* trace events as JSON Lines, one event per line (the tool's normalized
  form of ``traceparser`` output — see ``samples/trace-sample.jsonl``)::

      {"ts_ns": 123456789, "class": "KERNEL", "event": "THRUNNING",
       "pid": 4, "tid": 1, "data": {"cpu": 0}}

  ``ts_ns`` is nanoseconds since boot (monotonic QNX clock).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

SEVERITY_NAMES = {
    0: "SHUTDOWN",
    1: "CRITICAL",
    2: "ERROR",
    3: "WARNING",
    4: "NOTICE",
    5: "INFO",
    6: "DEBUG1",
    7: "DEBUG2",
}

# slog2info text line:
#   Nov 08 02:15:23.123  3  12345  678  io-pkt: link up on wm0
_SLOG2_RE = re.compile(
    r"^(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+"
    r"(?P<time>\d{2}:\d{2}:\d{2}\.\d{3})\s+"
    r"(?P<sev>\d)\s+(?P<pid>\d+)\s+(?P<tid>\d+)\s+"
    r"(?P<program>[^:]+):\s?(?P<message>.*)$"
)

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


@dataclass
class LogEvent:
    """One parsed event, from either input format."""
    timestamp: datetime | None          # slog2 wall time (None for trace events)
    ts_ns: int | None                   # trace monotonic ns (None for slog2)
    severity: int | None                # 0-7 for slog2, None for trace events
    pid: int
    tid: int
    program: str                        # program name, or trace event class
    message: str
    raw: str = field(repr=False, default="")

    @property
    def severity_name(self) -> str:
        if self.severity is None:
            return "TRACE"
        return SEVERITY_NAMES.get(self.severity, f"SEV{self.severity}")

    @property
    def sort_key(self):
        if self.ts_ns is not None:
            return (1, self.ts_ns)
        if self.timestamp is not None:
            return (0, self.timestamp.timestamp())
        return (2, 0)


class ParseError(ValueError):
    """Raised when a line cannot be parsed in the requested format."""


def parse_slog2_line(line: str, year: int = 2026) -> LogEvent:
    """Parse one ``slog2info`` text line into a :class:`LogEvent`."""
    m = _SLOG2_RE.match(line.strip())
    if not m:
        raise ParseError(f"not a slog2 line: {line.strip()!r}")
    sev = int(m.group("sev"))
    if sev not in SEVERITY_NAMES:
        raise ParseError(f"invalid slog2 severity {sev} (want 0-7): "
                         f"{line.strip()!r}")
    month = _MONTHS[m.group("mon")]
    day = int(m.group("day"))
    hh, mm, rest = m.group("time").split(":")
    ss, ms = rest.split(".")
    ts = datetime(year, month, day, int(hh), int(mm), int(ss),
                  int(ms) * 1000)
    return LogEvent(
        timestamp=ts,
        ts_ns=None,
        severity=int(m.group("sev")),
        pid=int(m.group("pid")),
        tid=int(m.group("tid")),
        program=m.group("program").strip(),
        message=m.group("message"),
        raw=line.rstrip("\n"),
    )


def parse_trace_line(line: str) -> LogEvent:
    """Parse one JSON-Lines trace event into a :class:`LogEvent`."""
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ParseError(f"not a JSON trace line: {line.strip()!r}") from exc
    for key in ("ts_ns", "class", "event", "pid", "tid"):
        if key not in obj:
            raise ParseError(f"trace line missing {key!r}: {line.strip()!r}")
    data = obj.get("data") or {}
    detail = ", ".join(f"{k}={v}" for k, v in data.items())
    message = obj["event"] + (f" [{detail}]" if detail else "")
    return LogEvent(
        timestamp=None,
        ts_ns=int(obj["ts_ns"]),
        severity=None,
        pid=int(obj["pid"]),
        tid=int(obj["tid"]),
        program=str(obj["class"]),
        message=message,
        raw=line.rstrip("\n"),
    )


def parse_file(path: str, fmt: str, year: int = 2026) -> list[LogEvent]:
    """Parse a whole file. ``fmt`` is ``"slog2"`` or ``"trace"``.

    Blank lines and ``#`` comments are skipped. Any other unparseable
    line raises :class:`ParseError` naming the line number.
    """
    parse = parse_slog2_line if fmt == "slog2" else parse_trace_line
    if fmt not in ("slog2", "trace"):
        raise ValueError(f"unknown format {fmt!r} (want 'slog2' or 'trace')")
    events: list[LogEvent] = []
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            try:
                if fmt == "slog2":
                    events.append(parse_slog2_line(stripped, year=year))
                else:
                    events.append(parse_trace_line(stripped))
            except ParseError as exc:
                raise ParseError(f"{path}:{lineno}: {exc}") from exc
    return events
