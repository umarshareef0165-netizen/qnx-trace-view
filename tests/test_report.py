"""Tests for summary and timeline rendering."""

import os
import unittest

from qnx_trace_view.parser import parse_file
from qnx_trace_view.report import render_report, summarize, timeline

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class TestSummarize(unittest.TestCase):
    def setUp(self):
        self.slog2 = parse_file(
            os.path.join(ROOT, "samples", "slog2-sample.log"), "slog2")
        self.trace = parse_file(
            os.path.join(ROOT, "samples", "trace-sample.jsonl"), "trace")

    def test_slog2_summary(self):
        s = summarize(self.slog2)
        self.assertEqual(s["total"], 30)
        self.assertEqual(s["errors"], 3)
        self.assertEqual(s["by_severity"]["INFO"], 22)
        self.assertEqual(s["by_severity"]["WARNING"], 3)
        self.assertEqual(s["by_severity"]["ERROR"], 2)
        self.assertEqual(s["by_severity"]["CRITICAL"], 1)
        self.assertEqual(s["by_severity"]["NOTICE"], 2)
        self.assertEqual(s["by_program"]["control-loop"], 8)
        self.assertIsNotNone(s["wall_start"])
        self.assertIsNone(s["mono_start_ns"])

    def test_trace_summary(self):
        s = summarize(self.trace)
        self.assertEqual(s["total"], 14)
        self.assertEqual(s["errors"], 0)
        self.assertEqual(s["by_program"]["KERNEL"], 11)
        self.assertEqual(
            s["mono_end_ns"] - s["mono_start_ns"], 15_000_000)
        self.assertIsNone(s["wall_start"])

    def test_empty_summary(self):
        s = summarize([])
        self.assertEqual(s["total"], 0)
        self.assertEqual(s["errors"], 0)
        self.assertIsNone(s["wall_start"])
        self.assertIsNone(s["mono_start_ns"])


class TestTimeline(unittest.TestCase):
    def test_slog2_timeline_has_buckets(self):
        events = parse_file(
            os.path.join(ROOT, "samples", "slog2-sample.log"), "slog2")
        out = timeline(events, buckets=6)
        lines = out.splitlines()
        self.assertEqual(len(lines), 6)
        self.assertTrue(all("|" in line for line in lines))

    def test_trace_timeline_uses_relative_seconds(self):
        events = parse_file(
            os.path.join(ROOT, "samples", "trace-sample.jsonl"), "trace")
        out = timeline(events, buckets=4)
        self.assertIn("+", out)
        self.assertIn("s", out)

    def test_no_timestamps(self):
        self.assertEqual(timeline([]), "(no timestamps in input)")


class TestRenderReport(unittest.TestCase):
    def test_report_contains_key_sections(self):
        events = parse_file(
            os.path.join(ROOT, "samples", "slog2-sample.log"), "slog2")
        out = render_report(events, "slog2-sample.log [slog2]")
        for fragment in ("events: 30", "errors", "by severity:",
                         "top programs", "timeline", "control-loop"):
            self.assertIn(fragment, out)


if __name__ == "__main__":
    unittest.main()
