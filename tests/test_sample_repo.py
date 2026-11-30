"""End-to-end test on examples/sample_repo.

The unit tests use scripted sandbox outcomes and need no Docker. The live test runs the hidden
tests in the real container and is skipped unless HARNESS_DOCKER=1 is set.
Standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness.approval import apply_to_branch, review_bundle, write_review
from harness.cli import load_tasks
from harness.core import DockerSandbox, RecordedModel, SandboxResult, run_task

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sample_repo"
FAIL = SandboxResult(passed=False, exit_code=1, output="FAIL: test_multiplies_integers")
PASS = SandboxResult(passed=True, exit_code=0, output="OK")


class ScriptedSandbox:
    """Returns scripted outcomes in order."""

    def __init__(self, outcomes: list[SandboxResult]) -> None:
        self._outcomes = list(outcomes)

    def run_tests(self, workdir: Path, timeout_s: int) -> SandboxResult:
        return self._outcomes.pop(0)


def _load() -> tuple:
    task = load_tasks(SAMPLE / "task.json")[0]
    replies = json.loads((SAMPLE / "replies.json").read_text(encoding="utf-8"))
    return task, RecordedModel(replies)


def _git(repo: Path, *args: str) -> str:
    command = ["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@localhost", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


class SampleRepoLoopTests(unittest.TestCase):
    def test_second_round_passes_after_a_failing_first_round(self) -> None:
        task, model = _load()

        result = run_task(task, model, ScriptedSandbox([FAIL, PASS]), max_rounds=3)

        self.assertTrue(result.passed)
        self.assertEqual(len(result.rounds), 2)
        self.assertIn("return a * b", result.final_files["calc/ops.py"])

    def test_approved_bundle_lands_on_a_branch_of_a_copy(self) -> None:
        task, model = _load()
        result = run_task(task, model, ScriptedSandbox([FAIL, PASS]), max_rounds=3)
        bundle = review_bundle(task, result)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "sample"
            shutil.copytree(SAMPLE, repo, ignore=shutil.ignore_patterns("task.json", "replies.json"))
            _git(repo, "init", "-q", "-b", "main")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "sample baseline")
            write_review(bundle, Path(tmp) / "review")

            sha = apply_to_branch(repo, "spec/S01-mul", bundle, approved=True)

            self.assertEqual(len(sha), 40)
            self.assertEqual(_git(repo, "rev-parse", "--abbrev-ref", "HEAD"), "spec/S01-mul")
            self.assertIn("return a * b", (repo / "calc" / "ops.py").read_text(encoding="utf-8"))


@unittest.skipUnless(os.environ.get("HARNESS_DOCKER") == "1", "set HARNESS_DOCKER=1 to run containers")
class SampleRepoLiveTests(unittest.TestCase):
    def test_real_container_fails_round_one_and_passes_round_two(self) -> None:
        task, model = _load()

        result = run_task(task, model, DockerSandbox(), max_rounds=3, timeout_s=90)

        self.assertTrue(result.passed, result.rounds[-1].output_tail if result.rounds else "")
        self.assertEqual(len(result.rounds), 2)
        self.assertFalse(result.rounds[0].passed)
        self.assertTrue(result.rounds[1].passed)


if __name__ == "__main__":
    unittest.main()
