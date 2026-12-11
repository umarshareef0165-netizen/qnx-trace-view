"""Tests for the slog2 and trace-event parsers."""

import os
import unittest

from qnx_trace_view.parser import (
    ParseError,
    parse_file,
    parse_slog2_line,
    parse_trace_line,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class TestSlog2Line(unittest.TestCase):
    def test_valid_line_fields(self):
        ev = parse_slog2_line(
            "Nov 08 02:15:26.003  3  301  1  control-loop: "
            "cycle 3, period 1.180 ms, deadline missed by 0.180 ms")
        self.assertEqual(ev.severity, 3)
        self.assertEqual(ev.severity_name, "WARNING")
        self.assertEqual(ev.pid, 301)
        self.assertEqual(ev.tid, 1)
        self.assertEqual(ev.program, "control-loop")
        self.assertIn("deadline missed", ev.message)
        self.assertEqual(ev.timestamp.year, 2026)
        self.assertEqual(ev.timestamp.month, 11)
        self.assertEqual(ev.timestamp.day, 8)
        self.assertIsNone(ev.ts_ns)

    def test_severity_names(self):
        self.assertEqual(parse_slog2_line(
            "Nov 08 02:15:32.000  1  201  3  sensor-hub: bus fault"
        ).severity_name, "CRITICAL")
        self.assertEqual(parse_slog2_line(
            "Nov 08 02:15:23.101  5  4  1  procnto: booting"
        ).severity_name, "INFO")

    def test_bad_line_raises(self):
        with self.assertRaises(ParseError):
            parse_slog2_line("this is not a slog2 line at all")
        with self.assertRaises(ParseError):
            parse_slog2_line("Nov 08 02:15:23.101  9  4  1  procnto: bad sev")

    def test_sample_file_parses(self):
        events = parse_file(
            os.path.join(ROOT, "samples", "slog2-sample.log"), "slog2")
        self.assertEqual(len(events), 30)
        programs = {ev.program for ev in events}
        self.assertEqual(
            programs,
            {"procnto", "slogger2", "io-pkt", "devb-ahci",
             "sensor-hub", "control-loop", "watchdog"})
        errors = [ev for ev in events
                  if ev.severity_name in ("SHUTDOWN", "CRITICAL", "ERROR")]
        self.assertEqual(len(errors), 3)
        self.assertEqual(events[0].timestamp.hour, 2)
        self.assertLess(events[0].timestamp, events[-1].timestamp)


class TestTraceLine(unittest.TestCase):
    def test_valid_line_fields(self):
        ev = parse_trace_line(
            '{"ts_ns": 1002000000, "class": "INTERRUPT", '
            '"event": "INTENTRY", "pid": 0, "tid": 0, '
            '"data": {"irq": 42, "handler": "lidar0"}}')
        self.assertEqual(ev.ts_ns, 1002000000)
        self.assertEqual(ev.program, "INTERRUPT")
        self.assertEqual(ev.message, "INTENTRY [irq=42, handler=lidar0]")
        self.assertEqual(ev.pid, 0)
        self.assertIsNone(ev.timestamp)
        self.assertIsNone(ev.severity)
        self.assertEqual(ev.severity_name, "TRACE")

    def test_bad_json_raises(self):
        with self.assertRaises(ParseError):
            parse_trace_line("{not json")

    def test_missing_key_raises(self):
        with self.assertRaises(ParseError):
            parse_trace_line(
                '{"ts_ns": 1, "class": "KERNEL", "event": "X", "pid": 1}')

    def test_sample_file_parses(self):
        events = parse_file(
            os.path.join(ROOT, "samples", "trace-sample.jsonl"), "trace")
        self.assertEqual(len(events), 14)
        classes = {ev.program for ev in events}
        self.assertEqual(classes, {"KERNEL", "INTERRUPT", "PROCESS"})
        self.assertEqual(events[0].ts_ns, 1000000000)
        self.assertEqual(events[-1].ts_ns, 1015000000)


class TestParseFileErrors(unittest.TestCase):
    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            parse_file(os.path.join(ROOT, "samples", "slog2-sample.log"),
                       "nope")

    def test_bad_line_reports_line_number(self):
        bad = os.path.join(HERE, "_bad.log")
        try:
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("Nov 08 02:15:23.101  5  4  1  procnto: ok\n")
                fh.write("garbage line\n")
            with self.assertRaises(ParseError) as ctx:
                parse_file(bad, "slog2")
            self.assertIn(":2:", str(ctx.exception))
        finally:
            if os.path.exists(bad):
                os.remove(bad)


if __name__ == "__main__":
    unittest.main()
