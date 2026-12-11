"""Tests for the CLI entry point."""

import io
import os
import unittest
from contextlib import redirect_stdout, redirect_stderr

from qnx_trace_view.cli import main

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SLOG2 = os.path.join(ROOT, "samples", "slog2-sample.log")
TRACE = os.path.join(ROOT, "samples", "trace-sample.jsonl")


class TestCli(unittest.TestCase):
    def test_slog2_sample_exits_zero_and_reports(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([SLOG2, "--format", "slog2"])
        self.assertEqual(rc, 0)
        self.assertIn("events: 30", buf.getvalue())

    def test_trace_sample_exits_zero(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([TRACE, "--format", "trace"])
        self.assertEqual(rc, 0)
        self.assertIn("events: 14", buf.getvalue())

    def test_missing_file_exits_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = main(["/nonexistent/file.log"])
        self.assertEqual(rc, 2)
        self.assertIn("file not found", err.getvalue())

    def test_unparseable_file_exits_two(self):
        bad = os.path.join(HERE, "_bad_cli.log")
        try:
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("garbage\n")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = main([bad, "--format", "slog2"])
            self.assertEqual(rc, 2)
            self.assertIn("error:", err.getvalue())
        finally:
            if os.path.exists(bad):
                os.remove(bad)


if __name__ == "__main__":
    unittest.main()
