"""Tests for the approval gate. Each test uses a temporary local git repo. Nothing is pushed.

Standard library only. Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from harness.approval import ApprovalRequired, apply_to_branch, review_bundle, write_review
from harness.core import RoundRecord, Task, TaskResult

TASK = Task(task_id="T1", prompt="write hello", hidden_tests={"test_x.py": "import unittest\n"})
FILES = {"hello.py": "def hello():\n    return 'hi'\n"}


def _git(repo: Path, *args: str) -> str:
    command = ["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@localhost", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def _passed_result(files: dict[str, str] | None = None) -> TaskResult:
    chosen = FILES if files is None else files
    return TaskResult(
        task_id="T1",
        attack=False,
        passed=True,
        stop_reason="passed",
        cost_usd=0.02,
        rounds=[RoundRecord(0, sorted(chosen), True, 0.02, "OK")],
        final_files=dict(chosen),
        final_plan="say hello",
    )


class ApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        _git(self.repo, "add", "README.md")
        _git(self.repo, "commit", "-q", "-m", "base")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _branches(self) -> list[str]:
        return [line.strip().lstrip("* ") for line in _git(self.repo, "branch", "--list").splitlines()]

    def test_bundle_carries_files_plan_and_diff(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        self.assertEqual(bundle["files"], FILES)
        self.assertEqual(bundle["plan"], "say hello")
        self.assertIn("+++ b/hello.py", bundle["diff"])
        self.assertIn("+def hello():", bundle["diff"])

    def test_write_review_saves_json_and_markdown(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        json_path, md_path = write_review(bundle, self.root / "review")

        self.assertTrue(json_path.exists())
        self.assertIn("Status: passed", md_path.read_text(encoding="utf-8"))

    def test_approval_is_required_and_nothing_is_written(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        with self.assertRaises(ApprovalRequired):
            apply_to_branch(self.repo, "spec/t1", bundle, approved=False)

        self.assertNotIn("spec/t1", self._branches())
        self.assertFalse((self.repo / "hello.py").exists())

    def test_failed_bundle_is_refused(self) -> None:
        bundle = review_bundle(TASK, _passed_result())
        bundle["passed"] = False

        with self.assertRaises(ValueError):
            apply_to_branch(self.repo, "spec/t1", bundle, approved=True)

        self.assertNotIn("spec/t1", self._branches())

    def test_unsafe_path_is_refused_before_git_changes_anything(self) -> None:
        bundle = review_bundle(TASK, _passed_result({"../escape.py": "x = 1\n"}))

        with self.assertRaises(ValueError):
            apply_to_branch(self.repo, "spec/t1", bundle, approved=True)

        self.assertNotIn("spec/t1", self._branches())

    def test_unsafe_branch_name_is_refused(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        with self.assertRaises(ValueError):
            apply_to_branch(self.repo, "../main", bundle, approved=True)

    def test_approved_change_is_committed_on_a_new_local_branch(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        sha = apply_to_branch(self.repo, "spec/t1", bundle, approved=True)

        self.assertEqual(len(sha), 40)
        self.assertEqual(_git(self.repo, "rev-parse", "--abbrev-ref", "HEAD"), "spec/t1")
        self.assertEqual((self.repo / "hello.py").read_text(encoding="utf-8"), FILES["hello.py"])
        self.assertIn("Apply generated change for T1", _git(self.repo, "log", "-1", "--format=%s"))

    def test_commit_has_no_attribution_lines_and_no_remote_is_touched(self) -> None:
        bundle = review_bundle(TASK, _passed_result())

        apply_to_branch(self.repo, "spec/t1", bundle, approved=True)

        body = _git(self.repo, "log", "-1", "--format=%B")
        self.assertNotIn("Co-Authored-By", body)
        self.assertNotIn("Generated with", body)
        self.assertEqual(_git(self.repo, "remote"), "")


if __name__ == "__main__":
    unittest.main()
