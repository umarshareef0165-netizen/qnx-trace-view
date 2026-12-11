"""qrtlint CLI: ``python -m qnx_trace_view.qrtlint <command> ...``.

Commands:
  analyze <path> [--format text|json|markdown|html] [--output FILE]
      Analyse a C file or a directory of C files for real-time pitfalls
      (checks RT-01..RT-08). Exit code: 0 = no HIGH findings, 1 = HIGH
      findings present, 2 = bad input / missing path.
  scaffold <name> [--dir DIR]
      Generate a mkifs buildfile + Makefile for a QNX 8.0 program.
      Default DIR is ``qnxbuild/<name>``.
"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .analyzer import analyze_path
from .report import (render_lint_html, render_lint_json,
                     render_lint_markdown, render_lint_text)
from .scaffold import generate_scaffold


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qrtlint",
        description="Static real-time analysis of C source targeting "
                    "QNX 8.0 (checks RT-01..RT-08).")
    p.add_argument("--version", action="version",
                   version=f"qrtlint {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser(
        "analyze",
        help="analyse a C file or a directory of C files")
    a.add_argument("path", help="C source file or directory")
    a.add_argument("--format", choices=["text", "json", "markdown", "html"],
                   default="text", help="report format (default: text)")
    a.add_argument("--output", help="write the report to FILE "
                   "(default: stdout)")
    a.add_argument("--min-severity", choices=["HIGH", "MEDIUM", "LOW"],
                   default="LOW", help="only show findings at or above "
                   "this severity (default: LOW)")

    s = sub.add_parser(
        "scaffold",
        help="generate a mkifs buildfile + Makefile for a QNX 8.0 program")
    s.add_argument("name", help="program name (letters/digits/_/-)")
    s.add_argument("--dir", default=None,
                   help="output directory (default: qnxbuild/<name>)")
    return p


def _cmd_analyze(args: argparse.Namespace) -> int:
    try:
        result = analyze_path(args.path)
    except FileNotFoundError:
        print(f"error: no such file or directory: {args.path}",
              file=sys.stderr)
        return 2
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    min_rank = order[args.min_severity]
    findings = [f for f in result["findings"]
                if order[f.severity] <= min_rank]
    source = args.path
    if args.format == "json":
        text = render_lint_json(findings, source)
    elif args.format == "markdown":
        text = render_lint_markdown(findings, source)
    elif args.format == "html":
        text = render_lint_html(findings, source)
    else:
        text = render_lint_text(findings, source)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"wrote {args.output} "
              f"({len(findings)} findings)")
    else:
        print(text)
    return 1 if result["summary"]["high"] else 0


def _cmd_scaffold(args: argparse.Namespace) -> int:
    out_dir = args.dir or os.path.join("qnxbuild", args.name)
    try:
        files = generate_scaffold(args.name, out_dir)
    except (ValueError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for kind, path in files.items():
        print(f"wrote {path}")
    print("Next: source ~/qnx800/qnxsdp-env.sh && cd "
          f"{out_dir} && make")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "analyze":
        return _cmd_analyze(args)
    if args.command == "scaffold":
        return _cmd_scaffold(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
