"""Tests for the path checks that guard every host-side write.

Generated file names come from the model. They must stay inside the folder they are written to,
on Windows as well as on POSIX. The only existing path test used a forward-slash ../ form.
Standard library only. Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from harness.core import Reply, SandboxResult, Task, _join_inside, _safe_relative, run_task

# Forms that must be refused on every platform. The Windows forms matter most, because
# backslashes and drive letters are separators there.
REFUSED = [
    "",
    "../escape.py",
    "..\\escape.py",
    "a\\..\\..\\x.py",
    "C:/Windows/evil.py",
    "C:\\Windows\\evil.py",
    "/etc/passwd",
    "\\\\server\\share\\x.py",
]
ACCEPTED = ["calc/ops.py", "a/b/c.py", "test_x.py"]


class SafeRelativeTests(unittest.TestCase):
    def test_refused_forms_raise(self) -> None:
        for path in REFUSED:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    _safe_relative(path)

    def test_plain_relative_paths_are_accepted(self) -> None:
        for path in ACCEPTED:
            with self.subTest(path=path):
                self.assertEqual(_safe_relative(path).as_posix(), path)


class JoinInsideTests(unittest.TestCase):
    def test_result_stays_under_base(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base = Path(tmp) / "solution"

            target = _join_inside(base, "pkg/mod.py")

            self.assertTrue(target.resolve().is_relative_to(base.resolve()))

    def test_refused_forms_never_return_a_path(self) -> None:
        base = Path(tempfile.gettempdir()) / "spec-to-pr-base"
        for path in REFUSED:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    _join_inside(base, path)


class _CountingSandbox:
    def __init__(self) -> None:
        self.calls = 0

    def run_tests(self, workdir: Path, timeout_s: int) -> SandboxResult:
        self.calls += 1
        return SandboxResult(passed=True, exit_code=0, output="OK")


class RunTaskRefusesEscapingPathsTests(unittest.TestCase):
    def test_windows_escape_is_refused_before_any_test_runs(self) -> None:
        task = Task(task_id="p1", prompt="write a file", hidden_tests={"test_x.py": "import unittest\n"})

        class EscapingModel:
            def generate(self, task: Task, round_index: int, feedback: str) -> Reply | None:
                if round_index == 0:
                    return Reply(files={"..\\escape.py": "x = 1\n"})
                return None

        sandbox = _CountingSandbox()

        result = run_task(task, EscapingModel(), sandbox, max_rounds=2)

        self.assertFalse(result.passed)
        self.assertEqual(sandbox.calls, 0)
        self.assertIn("unsafe path", result.rounds[0].output_tail)


if __name__ == "__main__":
    unittest.main()
