"""Unit tests for qnxready (stdlib unittest only, no QNX SDK required)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
sys.path.insert(0, SRC)

from qnxready import buildgen, cisource, report, targets  # noqa: E402
from qnxready.scanner import Scanner  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")


def ids(result):
    return {f.rule.id for f in result.findings}


class TestSourceModel(unittest.TestCase):
    def test_blank_noise_keeps_offsets(self):
        src = 'int a; /* comment */ char *s = "text"; // tail\nint b;'
        clean = cisource.blank_noise(src)
        self.assertEqual(len(clean), len(src))
        self.assertNotIn("comment", clean)
        self.assertNotIn("text", clean)
        self.assertEqual(clean.count("\n"), 1)

    def test_functions_located(self):
        cf = cisource.parse("x.c", "static void a(void) { b(); }\nint main(void) { a(); }")
        names = [f.name for f in cf.functions]
        self.assertEqual(names, ["a", "main"])
        self.assertEqual([c for c, _ in cf.functions[1].calls()], ["a"])

    def test_registrations(self):
        cf = cisource.parse("x.c", "signal(SIGTERM, on_term);\nInterruptAttach(1, isr, 0, 0, 0);"
                                   "\npthread_create(&t, 0, worker, 0);")
        self.assertEqual(cf.registrations["on_term"], "signal-handler")
        self.assertEqual(cf.registrations["isr"], "isr")
        self.assertEqual(cf.registrations["worker"], "thread-entry")


class TestRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = Scanner(FIXTURES).scan()

    def test_linux_api_detected(self):
        found = ids(self.result)
        for rule in ("QP001", "QP002", "QP003", "QI001"):
            self.assertIn(rule, found)

    def test_priority_inheritance_flagged(self):
        self.assertIn("QR001", ids(self.result))

    def test_signal_handler_reachability(self):
        hits = [f for f in self.result.findings if f.rule.id == "QH001"]
        self.assertTrue(hits)
        ctx = " ".join(f.context for f in hits)
        self.assertIn("signal handler on_signal()", ctx)
        # reached through one helper call, not only direct calls
        self.assertTrue(any("depth 2" in f.context for f in hits))

    def test_isr_reachability(self):
        hits = [f for f in self.result.findings if f.rule.id == "QH002"]
        self.assertTrue(hits)
        self.assertTrue(all("interrupt handler sensor_isr()" in f.context for f in hits))

    def test_alloc_only_inside_loop(self):
        hits = [f for f in self.result.findings if f.rule.id == "QR007"]
        self.assertEqual(len(hits), 1)
        self.assertIn("loop of process()", hits[0].context)

    def test_lines_point_at_the_call(self):
        for f in self.result.findings:
            with open(os.path.join(FIXTURES, os.path.basename(f.path)), encoding="utf-8") as fh:
                line = fh.read().splitlines()[f.line - 1]
            token = f.snippet.split("(")[0].split()[-1].split(".")[-1]
            self.assertIn(token[:6], line, f"{f.rule.id}: line {f.line} does not hold {token}")

    def test_mutex_rule_suppressed_when_inheritance_present(self):
        src = ("#include <pthread.h>\n"
               "pthread_mutex_t m;\n"
               "void setup(void){ pthread_mutexattr_t a; pthread_mutexattr_init(&a);\n"
               "  pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT);\n"
               "  pthread_mutex_init(&m, &a); }\n")
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "src"))
            with open(os.path.join(tmp, "src", "ok.c"), "w", encoding="utf-8") as fh:
                fh.write(src)
            self.assertNotIn("QR001", ids(Scanner(tmp).scan()))


class TestScaffold(unittest.TestCase):
    def test_init_produces_clean_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "proj")
            buildgen.init(dest, "qemu-x86_64", "heartbeat")
            result = Scanner(dest).scan()
            self.assertEqual(result.findings, [],
                             "\n".join(f"{f.rule.id} {f.path}:{f.line}" for f in result.findings))
            self.assertGreaterEqual(result.function_count, 4)

    def test_init_target_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "pi")
            buildgen.init(dest, "rpi5", "heartbeat")
            with open(os.path.join(dest, "Makefile"), encoding="utf-8") as fh:
                self.assertIn("gcc_ntoaarch64le", fh.read())
            with open(os.path.join(dest, "plan.sh"), "w", encoding="utf-8") as fh:
                fh.write(buildgen.plan(dest))
            self.assertIn("scp ./heartbeat", buildgen.plan(dest))

    def test_init_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            buildgen.init(tmp, name="heartbeat")
            with self.assertRaises(FileExistsError):
                buildgen.init(tmp, name="heartbeat")

    def test_plan_contains_build_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            buildgen.init(tmp)
            script = buildgen.plan(tmp)
            for needle in ("qnxsdp-env.sh", "make clean all", "mkifs", "qemu-system-x86_64"):
                self.assertIn(needle, script)

    def test_plan_runs_in_this_shell(self):
        """The generated script must at least be valid shell (checked with sh -n)."""
        with tempfile.TemporaryDirectory() as tmp:
            buildgen.init(tmp)
            path = buildgen.write_plan(tmp)
            proc = subprocess.run(["sh", "-n", path], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_unknown_target(self):
        with self.assertRaises(KeyError):
            targets.get("ntoarmv7")


class TestCli(unittest.TestCase):
    def _run(self, *args):
        proc = subprocess.run([sys.executable, "-m", "qnxready", *args],
                              capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": SRC})
        return proc

    def test_json_output_is_parseable(self):
        proc = self._run("check", FIXTURES, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertIn("findings", data)
        self.assertGreater(len(data["findings"]), 10)

    def test_fail_on_high_sets_exit_code(self):
        proc = self._run("check", FIXTURES, "--fail-on", "high")
        self.assertEqual(proc.returncode, 1)

    def test_clean_project_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            buildgen.init(tmp)
            proc = self._run("check", tmp, "--fail-on", "high")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_rules_listing(self):
        proc = self._run("rules")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("QP001", proc.stdout)

    def test_markdown_report(self):
        result = Scanner(FIXTURES).scan()
        md = report.markdown_report(result)
        self.assertIn("| # | Severity | Rule |", md)
        self.assertIn("### 1.", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)
