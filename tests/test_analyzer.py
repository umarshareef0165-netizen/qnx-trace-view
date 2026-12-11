"""Tests for qrtlint — the static RT analyser (checks RT-01..RT-08),
its reports, and the scaffold generator."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from qnx_trace_view.analyzer import analyze_path, analyze_text
from qnx_trace_view.report import (render_lint_html, render_lint_json,
                                   render_lint_markdown, render_lint_text)
from qnx_trace_view.scaffold import generate_scaffold

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUGGY = os.path.join(ROOT, "target", "rt_demo_buggy.c")
FIXED = os.path.join(ROOT, "target", "rt_demo_fixed.c")


def ids(findings):
    return sorted(f.check_id for f in findings)


def by_check(findings, check_id):
    return [f for f in findings if f.check_id == check_id]


class TestAnalyzerOnSamples(unittest.TestCase):
    """The real sample programs: buggy must flag, fixed must be clean."""

    def test_buggy_flags_expected_checks(self):
        result = analyze_path(BUGGY)
        got = ids(result["findings"])
        for want in ("RT-01", "RT-02", "RT-03", "RT-04", "RT-05",
                     "RT-06", "RT-07"):
            self.assertIn(want, got, f"buggy sample must flag {want}")
        self.assertNotIn("RT-08", got)

    def test_buggy_counts(self):
        result = analyze_path(BUGGY)
        s = result["summary"]
        self.assertEqual(s["high"], 2)     # RT-01 + RT-02
        self.assertEqual(s["medium"], 6)   # RT-03, RT-04, RT-05, RT-06 x3
        self.assertEqual(s["low"], 1)      # RT-07
        self.assertEqual(s["total"], 9)

    def test_fixed_is_clean(self):
        result = analyze_path(FIXED)
        self.assertEqual(result["findings"], [],
                         "fixed sample must report 0 findings")
        self.assertEqual(result["summary"]["high"], 0)

    def test_buggy_rt01_points_at_mutex_init(self):
        f = by_check(analyze_path(BUGGY)["findings"], "RT-01")
        self.assertEqual(len(f), 1)
        self.assertIn("pthread_mutex_init", f[0].code)

    def test_buggy_rt02_names_both_priorities(self):
        f = by_check(analyze_path(BUGGY)["findings"], "RT-02")
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].heuristic)
        self.assertIn("50", f[0].message)
        self.assertIn("30", f[0].message)

    def test_buggy_rt06_flags_malloc_and_printf(self):
        f = by_check(analyze_path(BUGGY)["findings"], "RT-06")
        codes = " ".join(x.code for x in f)
        self.assertIn("malloc", codes)
        self.assertIn("printf", codes)
        self.assertEqual(len(f), 3)  # malloc + printf (high) + printf (mid)


class TestAnalyzerSnippets(unittest.TestCase):
    """Small inline snippets — one check at a time."""

    def test_rt01_null_attr(self):
        f = analyze_text(
            "pthread_mutex_init(&m, NULL);\n", "x.c")
        self.assertEqual(ids(f), ["RT-01"])

    def test_rt01_inherit_ok(self):
        src = ("pthread_mutexattr_t a;\n"
               "pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT);\n"
               "pthread_mutex_init(&m, &a);\n")
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_rt01_static_initializer(self):
        f = analyze_text(
            "pthread_mutex_t m = PTHREAD_MUTEX_INITIALIZER;\n", "x.c")
        self.assertEqual(ids(f), ["RT-01"])

    def test_rt02_skipped_when_inheritance_set(self):
        # Cross-priority sharing WITH PTHREAD_PRIO_INHERIT is the
        # designed fix, not the bug — RT-02 must stay silent.
        src = ("pthread_mutexattr_t a;\n"
               "pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT);\n"
               "pthread_mutex_t m;\n"
               "pthread_mutex_init(&m, &a);\n"
               "static void *hi(void *x) {\n"
               "    pthread_mutex_lock(&m);\n"
               "    pthread_mutex_unlock(&m);\n"
               "    return NULL;\n"
               "}\n"
               "static void *lo(void *x) {\n"
               "    pthread_mutex_lock(&m);\n"
               "    pthread_mutex_unlock(&m);\n"
               "    return NULL;\n"
               "}\n"
               "pthread_attr_t at;\n"
               "struct sched_param sp;\n"
               "pthread_attr_setinheritsched(&at, PTHREAD_EXPLICIT_SCHED);\n"
               "pthread_attr_setschedpolicy(&at, SCHED_FIFO);\n"
               "sp.sched_priority = 50;\n"
               "pthread_attr_setschedparam(&at, &sp);\n"
               "pthread_create(&t1, &at, hi, NULL);\n"
               "sp.sched_priority = 10;\n"
               "pthread_attr_setschedparam(&at, &sp);\n"
               "pthread_create(&t2, &at, lo, NULL);\n")
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_rt03_fixed_priority_ok(self):
        f = analyze_text(
            "int ch = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);\n", "x.c")
        self.assertEqual(f, [])

    def test_rt03_zero_flags(self):
        f = analyze_text("int ch = ChannelCreate(0);\n", "x.c")
        self.assertEqual(ids(f), ["RT-03"])

    def test_rt04_timeout_ok(self):
        src = ("static void *w(void *a) {\n"
               "    TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND,\n"
               "                 NULL, &t, NULL);\n"
               "    MsgSend(c, m, 1, r, 1);\n"
               "    return NULL;\n"
               "}\n")
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_rt04_no_timeout(self):
        src = ("static void *w(void *a) {\n"
               "    MsgSend(c, m, 1, r, 1);\n"
               "    return NULL;\n"
               "}\n")
        self.assertEqual(ids(analyze_text(src, "x.c")), ["RT-04"])

    def test_rt05_fifo_busy_loop(self):
        src = ("static void *w(void *a) {\n"
               "    while (1) { n++; }\n"
               "    return NULL;\n"
               "}\n"
               "pthread_attr_t at;\n"
               "struct sched_param sp;\n"
               "pthread_attr_setinheritsched(&at, PTHREAD_EXPLICIT_SCHED);\n"
               "pthread_attr_setschedpolicy(&at, SCHED_FIFO);\n"
               "sp.sched_priority = 20;\n"
               "pthread_attr_setschedparam(&at, &sp);\n"
               "pthread_create(&t, &at, w, NULL);\n")
        self.assertEqual(ids(analyze_text(src, "x.c")), ["RT-05"])

    def test_rt07_sleep_in_loop(self):
        src = ("static void *w(void *a) {\n"
               "    while (!stop) {\n"
               "        do_work();\n"
               "        sleep(1);\n"
               "    }\n"
               "    return NULL;\n"
               "}\n")
        self.assertEqual(ids(analyze_text(src, "x.c")), ["RT-07"])

    def test_rt08_out_of_range(self):
        src = ("struct sched_param sp;\n"
               "sp.sched_priority = 300;\n")
        self.assertEqual(ids(analyze_text(src, "x.c")), ["RT-08"])
        src2 = ("struct sched_param sp;\n"
                "sp.sched_priority = 0;\n")
        self.assertEqual(ids(analyze_text(src2, "x.c")), ["RT-08"])
        src3 = ("struct sched_param sp;\n"
                "sp.sched_priority = 255;\n")
        self.assertEqual(analyze_text(src3, "x.c"), [])

    def test_rt08_ignores_sched_prio_limit_macro(self):
        src = ("struct sched_param sp;\n"
               "sp.sched_priority = SCHED_PRIO_LIMIT_SATURATE(300);\n")
        # not a plain literal assignment — no finding
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_comment_and_string_do_not_trigger(self):
        src = ("// pthread_mutex_init(&m, NULL);\n"
               "/* ChannelCreate(0); */\n"
               "const char *s = \"MsgSend(c, m, 1, r, 1);\";\n")
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_inherit_sched_ignores_attr_priority(self):
        # PTHREAD_INHERIT_SCHED (the default) means the attr's sched
        # params do not apply — the analyser must not attribute a
        # priority to the thread, so RT-06 must not fire.
        src = ("static void *w(void *a) {\n"
               "    while (1) { printf(\"x\"); }\n"
               "    return NULL;\n"
               "}\n"
               "pthread_attr_t at;\n"
               "struct sched_param sp;\n"
               "pthread_attr_setinheritsched(&at, PTHREAD_INHERIT_SCHED);\n"
               "pthread_attr_setschedpolicy(&at, SCHED_FIFO);\n"
               "sp.sched_priority = 50;\n"
               "pthread_attr_setschedparam(&at, &sp);\n"
               "pthread_create(&t, &at, w, NULL);\n")
        # RT-05 also needs a known FIFO policy; without EXPLICIT_SCHED
        # the policy is not attributed either, so nothing fires.
        self.assertEqual(analyze_text(src, "x.c"), [])

    def test_missing_path_raises(self):
        with self.assertRaises(FileNotFoundError):
            analyze_path("/nonexistent/qnx.c")


class TestLintReports(unittest.TestCase):
    def test_text_json_markdown_html(self):
        findings = analyze_path(BUGGY)["findings"]
        text = render_lint_text(findings, BUGGY)
        self.assertIn("HIGH: 2", text)
        self.assertIn("RT-01", text)
        doc = json.loads(render_lint_json(findings, BUGGY))
        self.assertEqual(doc["summary"]["total"], 9)
        self.assertIn("RT-01",
                      {f["check"] for f in doc["findings"]})
        md = render_lint_markdown(findings, BUGGY)
        self.assertIn("## HIGH RT-01", md)
        self.assertIn("heuristic", md)
        html = render_lint_html(findings, BUGGY)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("RT-02", html)
        self.assertNotIn("http://", html)  # self-contained: no externals
        self.assertNotIn("https://", html)

    def test_empty_report(self):
        findings = analyze_path(FIXED)["findings"]
        self.assertIn("no real-time issues found",
                      render_lint_text(findings, FIXED))
        self.assertIn("No real-time issues found.",
                      render_lint_markdown(findings, FIXED))


class TestScaffold(unittest.TestCase):
    def test_generates_buildfile_and_makefile(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "qnxbuild", "rt_demo_fixed")
            files = generate_scaffold("rt_demo_fixed", out)
            build = open(files["buildfile"], encoding="utf-8").read()
            self.assertIn("startup-x86 -D 8250", build)
            self.assertIn("procnto-smp-instr", build)
            self.assertIn("[+script] init", build)
            self.assertIn("rt_demo_fixed", build)
            mk = open(files["makefile"], encoding="utf-8").read()
            self.assertIn("qcc -Vgcc_ntox86_64", mk)
            self.assertIn("mkifs", mk)
            self.assertIn("qemu-system-x86_64", mk)
            self.assertTrue(os.path.exists(files["readme"]))

    def test_refuses_overwrite_and_bad_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "qnxbuild", "rt_demo_fixed")
            generate_scaffold("rt_demo_fixed", out)
            with self.assertRaises(FileExistsError):
                generate_scaffold("rt_demo_fixed", out)
            with self.assertRaises(ValueError):
                generate_scaffold("bad name!", tmp)


class TestHostSyntaxCheck(unittest.TestCase):
    """The sample C programs must at least parse under host gcc with the
    test-only QNX stubs (proves they are real, syntactically valid C)."""

    def test_samples_syntax_check(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("gcc not installed on this host")
        stubs = os.path.join(HERE, "stubs")
        cmd = [gcc, "-fsyntax-only", "-Wall", "-Wextra",
               "-I", stubs, BUGGY, FIXED]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0,
                         f"gcc -fsyntax-only failed:\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
