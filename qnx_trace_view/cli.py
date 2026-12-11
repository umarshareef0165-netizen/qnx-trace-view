"""Command-line entry point: ``python -m qnx_trace_view FILE --format slog2``."""

from __future__ import annotations

import argparse
import sys

from .parser import ParseError, parse_file
from .report import render_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qnx-trace-view",
        description="Parse QNX 8.0 slog2 logs or trace events and render "
                    "a summary + timeline view.")
    p.add_argument("file", help="input file (slog2 text or JSONL trace)")
    p.add_argument("--format", choices=["slog2", "trace"], default="slog2",
                   help="input format (default: slog2)")
    p.add_argument("--buckets", type=int, default=24,
                   help="timeline buckets (default: 24)")
    p.add_argument("--year", type=int, default=2026,
                   help="year assumed for slog2 dates, which carry no year "
                        "(default: 2026)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        events = parse_file(args.file, args.format, year=args.year)
    except FileNotFoundError:
        print(f"error: file not found: {args.file}", file=sys.stderr)
        return 2
    except ParseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not events:
        print("no events found in input", file=sys.stderr)
        return 1
    print(render_report(events, f"{args.file} [{args.format}]",
                        buckets=args.buckets))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
