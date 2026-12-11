"""Summaries and an ASCII timeline view over parsed QNX events."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from .parser import LogEvent


def summarize(events: list[LogEvent]) -> dict:
    """Aggregate counts and ranges over ``events`` (never mutates them)."""
    by_severity: Counter[str] = Counter()
    by_program: Counter[str] = Counter()
    by_pid: Counter[int] = Counter()
    wall: list[datetime] = []
    mono: list[int] = []
    for ev in events:
        by_severity[ev.severity_name] += 1
        by_program[ev.program] += 1
        by_pid[ev.pid] += 1
        if ev.timestamp is not None:
            wall.append(ev.timestamp)
        if ev.ts_ns is not None:
            mono.append(ev.ts_ns)
    errors = sum(n for k, n in by_severity.items()
                 if k in ("SHUTDOWN", "CRITICAL", "ERROR"))
    return {
        "total": len(events),
        "by_severity": dict(by_severity),
        "by_program": dict(by_program),
        "by_pid": dict(by_pid),
        "errors": errors,
        "wall_start": min(wall) if wall else None,
        "wall_end": max(wall) if wall else None,
        "mono_start_ns": min(mono) if mono else None,
        "mono_end_ns": max(mono) if mono else None,
    }


def _event_time_seconds(ev: LogEvent) -> float | None:
    if ev.ts_ns is not None:
        return ev.ts_ns / 1e9
    if ev.timestamp is not None:
        return ev.timestamp.timestamp()
    return None


def timeline(events: list[LogEvent], buckets: int = 24, width: int = 40) -> str:
    """ASCII histogram of event rate over the covered time span.

    Returns ``"(no timestamps in input)"`` when nothing carries a time.
    """
    timed = [(t, ev) for ev in events
             if (t := _event_time_seconds(ev)) is not None]
    if not timed:
        return "(no timestamps in input)"
    times = [t for t, _ in timed]
    start, end = min(times), max(times)
    span = end - start
    counts = [0] * buckets
    err_counts = [0] * buckets
    for t, ev in timed:
        idx = buckets - 1 if span == 0 else min(
            buckets - 1, int((t - start) / span * buckets))
        counts[idx] += 1
        if ev.severity_name in ("SHUTDOWN", "CRITICAL", "ERROR"):
            err_counts[idx] += 1
    peak = max(counts) or 1
    lines = []
    for i, n in enumerate(counts):
        bar_len = round(n / peak * width)
        bar = "#" * bar_len
        err = f"  ({err_counts[i]} err)" if err_counts[i] else ""
        t0 = start + span * i / buckets
        label = _fmt_time(t0, events)
        lines.append(f"{label} |{bar:<{width}}| {n}{err}")
    return "\n".join(lines)


def _fmt_time(t: float, events: list[LogEvent]) -> str:
    if any(ev.ts_ns is not None for ev in events):
        return f"+{t:8.3f}s"
    return datetime.fromtimestamp(t).strftime("%H:%M:%S")


def render_report(events: list[LogEvent], source: str,
                  buckets: int = 24) -> str:
    """Full human-readable report: summary, top programs, timeline."""
    s = summarize(events)
    out = [f"qnx-trace-view — {source}",
           f"events: {s['total']}   errors (SHUTDOWN/CRITICAL/ERROR): {s['errors']}"]
    if s["wall_start"] is not None:
        out.append(f"time range: {s['wall_start']} .. {s['wall_end']}")
    if s["mono_start_ns"] is not None:
        dur = (s["mono_end_ns"] - s["mono_start_ns"]) / 1e9
        out.append(f"monotonic range: +0.000s .. +{dur:.3f}s "
                   f"({s['mono_end_ns'] - s['mono_start_ns']:,} ns)")
    out.append("")
    out.append("by severity:")
    for name, n in sorted(s["by_severity"].items(),
                          key=lambda kv: -kv[1]):
        out.append(f"  {name:<9} {n}")
    out.append("")
    out.append("top programs / classes:")
    for name, n in sorted(s["by_program"].items(),
                          key=lambda kv: -kv[1])[:10]:
        out.append(f"  {name:<16} {n}")
    out.append("")
    out.append("timeline (events per bucket):")
    out.append(timeline(events, buckets=buckets))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# qrtlint reports (JSON / Markdown / self-contained HTML)
# ---------------------------------------------------------------------------

def render_lint_text(findings, source: str) -> str:
    """Compact human-readable lint report (one line per finding)."""
    from .analyzer import summarize_findings  # local import: no cycle
    s = summarize_findings(findings)
    out = [f"qrtlint — {source}",
           f"findings: {s['total']}   HIGH: {s['high']}   "
           f"MEDIUM: {s['medium']}   LOW: {s['low']}"]
    if not findings:
        out.append("no real-time issues found")
        return "\n".join(out)
    out.append("")
    for f in findings:
        heur = " [heuristic]" if f.heuristic else ""
        fn = f" in {f.function}()" if f.function else ""
        out.append(f"{f.severity} {f.check_id} {f.file}:{f.line}{fn}"
                   f"{heur}")
        out.append(f"    {f.message}")
        if f.code:
            out.append(f"    > {f.code}")
    return "\n".join(out)


def render_lint_json(findings, source: str) -> str:
    """Machine-readable lint report (JSON)."""
    import json

    from .analyzer import summarize_findings
    doc = {
        "tool": "qrtlint",
        "source": source,
        "summary": summarize_findings(findings),
        "findings": [f.to_dict() for f in findings],
    }
    return json.dumps(doc, indent=2)


def render_lint_markdown(findings, source: str) -> str:
    """Markdown lint report (for the repo / submission)."""
    from .analyzer import summarize_findings
    s = summarize_findings(findings)
    out = [f"# qrtlint report — {source}",
           "",
           f"**Findings:** {s['total']} — HIGH {s['high']}, "
           f"MEDIUM {s['medium']}, LOW {s['low']}",
           "",
           "Heuristic findings are pattern matches: verify them by hand "
           "before acting on them.",
           ""]
    if not findings:
        out.append("No real-time issues found.")
        return "\n".join(out)
    for f in findings:
        heur = " *(heuristic)*" if f.heuristic else ""
        fn = f" in `{f.function}()`" if f.function else ""
        out.append(f"## {f.severity} {f.check_id} — {f.title}{heur}")
        out.append("")
        out.append(f"- **Location:** `{f.file}:{f.line}`{fn}")
        out.append(f"- **Issue:** {f.message}")
        out.append(f"- **QNX concept:** {f._concept_line()}")
        if f.code:
            out.append(f"- **Code:** `{f.code}`")
        out.append(f"- **Fix:** {f._fix_block()}")
        out.append("")
    return "\n".join(out)


def render_lint_html(findings, source: str) -> str:
    """Self-contained HTML lint report (inline CSS, no external resources)."""
    import html as _html

    from .analyzer import summarize_findings
    s = summarize_findings(findings)
    rows = []
    for f in findings:
        heur = (" <span class='heur'>heuristic</span>"
                if f.heuristic else "")
        fn = f" in <code>{_html.escape(f.function)}()</code>" \
            if f.function else ""
        code = (f"<pre>{_html.escape(f.code)}</pre>" if f.code else "")
        rows.append(
            f"<tr><td class='sev-{f.severity.lower()}'>{f.severity}</td>"
            f"<td><b>{f.check_id}</b> — {_html.escape(f.title)}{heur}"
            f"<br><span class='loc'>{_html.escape(f.file)}:"
            f"{f.line}</span>{fn}"
            f"<br>{_html.escape(f.message)}{code}"
            f"<br><span class='fix'>Fix: "
            f"{_html.escape(f._fix_block())}</span></td></tr>")
    body = ("\n".join(rows) if rows
            else "<tr><td colspan='2'>No real-time issues found.</td></tr>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>qrtlint report — {_html.escape(source)}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2em; color: #222; }}
table {{ border-collapse: collapse; width: 100%; }}
td {{ border: 1px solid #ccc; padding: 0.6em; vertical-align: top; }}
.sev-high {{ color: #b00020; font-weight: bold; }}
.sev-medium {{ color: #8a6d00; font-weight: bold; }}
.sev-low {{ color: #555; font-weight: bold; }}
.heur {{ color: #555; font-style: italic; }}
.loc {{ color: #555; }} pre {{ background: #f4f4f4; padding: 0.4em;
  overflow-x: auto; }} .fix {{ color: #14532d; }}
</style></head><body>
<h1>qrtlint report — {_html.escape(source)}</h1>
<p>Findings: {s['total']} — HIGH {s['high']}, MEDIUM {s['medium']},
LOW {s['low']}. Heuristic findings are pattern matches: verify them by
hand before acting on them.</p>
<table>{body}</table>
<p>Generated by qrtlint (qnx-trace-view) — static real-time analysis of
C source targeting QNX 8.0.</p>
</body></html>"""
