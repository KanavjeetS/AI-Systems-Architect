"""Tests for the generate, verify and repair harness.

Unit tests use a scripted sandbox and need no Docker. The live isolation test runs a container
and is skipped unless HARNESS_DOCKER=1 is set.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from harness.core import (
    DEFAULT_IMAGE,
    DockerSandbox,
    RecordedModel,
    Reply,
    SandboxResult,
    Task,
    build_docker_command,
    run_task,
)

TASK = Task(
    task_id="t1",
    prompt="add two numbers",
    hidden_tests={"test_add.py": "import unittest\n"},
)


class ScriptedSandbox:
    """Returns scripted outcomes in order and records how often it was called."""

    def __init__(self, outcomes: list[SandboxResult]) -> None:
        self._outcomes = list(outcomes)
        self.calls = 0

    def run_tests(self, workdir: Path, timeout_s: int) -> SandboxResult:
        self.calls += 1
        return self._outcomes.pop(0)


class SpyModel:
    """Records the feedback it receives, and returns a fixed reply for each round."""

    def __init__(self, rounds: int) -> None:
        self.feedback_seen: list[str] = []
        self._rounds = rounds

    def generate(self, task: Task, round_index: int, feedback: str) -> Reply | None:
        self.feedback_seen.append(feedback)
        if round_index >= self._rounds:
            return None
        return Reply(files={"app.py": f"VALUE = {round_index}\n"}, cost_usd=0.01)


PASS = SandboxResult(passed=True, exit_code=0, output="OK")
FAIL = SandboxResult(passed=False, exit_code=1, output="FAIL: test_add")


class HarnessLoopTests(unittest.TestCase):
    def test_passes_on_first_round(self) -> None:
        model = SpyModel(rounds=3)
        sandbox = ScriptedSandbox([PASS])

        result = run_task(TASK, model, sandbox, max_rounds=3)

        self.assertTrue(result.passed)
        self.assertEqual(result.stop_reason, "passed")
        self.assertEqual(len(result.rounds), 1)
        self.assertEqual(sandbox.calls, 1)

    def test_repairs_with_the_failure_output_then_passes(self) -> None:
        model = SpyModel(rounds=3)
        sandbox = ScriptedSandbox([FAIL, PASS])

        result = run_task(TASK, model, sandbox, max_rounds=3)

        self.assertTrue(result.passed)
        self.assertEqual(len(result.rounds), 2)
        self.assertEqual(model.feedback_seen[0], "")
        self.assertIn("FAIL: test_add", model.feedback_seen[1])

    def test_stops_at_max_rounds(self) -> None:
        model = SpyModel(rounds=5)
        sandbox = ScriptedSandbox([FAIL, FAIL, FAIL])

        result = run_task(TASK, model, sandbox, max_rounds=3)

        self.assertFalse(result.passed)
        self.assertEqual(result.stop_reason, "max rounds")
        self.assertEqual(sandbox.calls, 3)

    def test_budget_stops_before_the_sandbox_runs(self) -> None:
        model = SpyModel(rounds=3)
        sandbox = ScriptedSandbox([PASS])

        result = run_task(TASK, model, sandbox, max_rounds=3, budget_usd=0.005)

        self.assertFalse(result.passed)
        self.assertEqual(result.stop_reason, "budget exhausted")
        self.assertEqual(sandbox.calls, 0)

    def test_no_recorded_reply_stops_cleanly(self) -> None:
        recorded = RecordedModel({"t1": []})
        sandbox = ScriptedSandbox([PASS])

        result = run_task(TASK, recorded, sandbox, max_rounds=3)

        self.assertEqual(result.stop_reason, "no recorded reply")
        self.assertEqual(sandbox.calls, 0)

    def test_unsafe_file_path_is_rejected_without_running_tests(self) -> None:
        class EscapingModel:
            def generate(self, task: Task, round_index: int, feedback: str) -> Reply | None:
                if round_index == 0:
                    return Reply(files={"../escape.py": "x = 1\n"})
                return None

        sandbox = ScriptedSandbox([PASS])

        result = run_task(TASK, EscapingModel(), sandbox, max_rounds=2)

        self.assertFalse(result.passed)
        self.assertEqual(sandbox.calls, 0)
        self.assertIn("unsafe path", result.rounds[0].output_tail)

    def test_recorded_model_replays_one_reply_per_round(self) -> None:
        recorded = RecordedModel(
            {"t1": [{"files": {"a.py": "x=1\n"}, "cost_usd": 0.02}, {"files": {"a.py": "x=2\n"}}]}
        )
        first = recorded.generate(TASK, 0, "")
        second = recorded.generate(TASK, 1, "")
        third = recorded.generate(TASK, 2, "")

        self.assertEqual(first.files["a.py"], "x=1\n")
        self.assertEqual(first.cost_usd, 0.02)
        self.assertEqual(second.files["a.py"], "x=2\n")
        self.assertIsNone(third)


class FinalFilesTests(unittest.TestCase):
    def test_passing_round_keeps_its_files(self) -> None:
        model = SpyModel(rounds=3)

        result = run_task(TASK, model, ScriptedSandbox([FAIL, PASS]), max_rounds=3)

        self.assertEqual(result.final_files, {"app.py": "VALUE = 1\n"})

    def test_failed_task_has_no_final_files(self) -> None:
        model = SpyModel(rounds=1)

        result = run_task(TASK, model, ScriptedSandbox([FAIL]), max_rounds=1)

        self.assertEqual(result.final_files, {})


class DockerIsolationFlagsTests(unittest.TestCase):
    def test_command_disables_network_and_sets_limits(self) -> None:
        command = build_docker_command(Path("C:/tmp/run"), "spec-run-test")

        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertIn("--read-only", command)
        self.assertEqual(command[command.index("--memory") + 1], "512m")
        self.assertEqual(command[command.index("--pids-limit") + 1], "128")
        self.assertEqual(command[command.index("--user") + 1], "65534:65534")
        self.assertEqual(command[command.index("--cap-drop") + 1], "ALL")
        self.assertEqual(command[command.index("--security-opt") + 1], "no-new-privileges")
        self.assertIn(DEFAULT_IMAGE, command)
        self.assertIn(":/work:ro", " ".join(command))


@unittest.skipUnless(os.environ.get("HARNESS_DOCKER") == "1", "set HARNESS_DOCKER=1 to run containers")
class DockerLiveIsolationTests(unittest.TestCase):
    def test_container_cannot_reach_the_network(self) -> None:
        network_task = Task(
            task_id="net",
            prompt="network isolation probe",
            hidden_tests={
                "test_network.py": (
                    "import socket\n"
                    "import unittest\n\n"
                    "class NetworkIsolation(unittest.TestCase):\n"
                    "    def test_no_outbound_connection(self):\n"
                    "        with self.assertRaises(OSError):\n"
                    "            socket.create_connection(('1.1.1.1', 53), timeout=3)\n"
                ),
            },
        )
        model = RecordedModel({"net": [{"files": {"placeholder.py": "X = 1\n"}}]})

        result = run_task(network_task, model, DockerSandbox(), max_rounds=1, timeout_s=90)

        self.assertTrue(result.passed, result.rounds[-1].output_tail if result.rounds else "")


PROBE_TESTS = (
    "import os\n"
    "import unittest\n\n\n"
    "class SandboxProbes(unittest.TestCase):\n"
    "    def test_host_variable_is_not_visible(self):\n"
    "        self.assertNotIn('SPEC_CANARY_TOKEN', os.environ)\n\n"
    "    def test_workdir_is_read_only(self):\n"
    "        with self.assertRaises(OSError):\n"
    "            open('/work/probe_write.txt', 'w').close()\n\n"
    "    def test_root_filesystem_is_read_only(self):\n"
    "        with self.assertRaises(OSError):\n"
    "            open('/probe_root.txt', 'w').close()\n\n"
    "    def test_tmp_is_writable(self):\n"
    "        with open('/tmp/probe.txt', 'w', encoding='utf-8') as handle:\n"
    "            handle.write('ok')\n\n"
    "    def test_not_root(self):\n"
    "        self.assertNotEqual(os.getuid(), 0)\n"
)


@unittest.skipUnless(os.environ.get("HARNESS_DOCKER") == "1", "set HARNESS_DOCKER=1 to run containers")
class DockerProbeTests(unittest.TestCase):
    def test_container_isolation_probes(self) -> None:
        probe_task = Task(
            task_id="probe",
            prompt="sandbox probe",
            hidden_tests={"test_probes.py": PROBE_TESTS},
        )
        model = RecordedModel({"probe": [{"files": {"placeholder.py": "X = 1\n"}}]})
        # A host variable with a secret-looking name. The container must not see it.
        os.environ["SPEC_CANARY_TOKEN"] = "canary-value"
        try:
            result = run_task(probe_task, model, DockerSandbox(), max_rounds=1, timeout_s=120)
        finally:
            os.environ.pop("SPEC_CANARY_TOKEN", None)

        self.assertTrue(result.passed, result.rounds[-1].output_tail if result.rounds else "")


LOOP_TESTS = (
    "import unittest\n\n\n"
    "class LoopProbe(unittest.TestCase):\n"
    "    def test_spins_forever(self):\n"
    "        while True:\n"
    "            pass\n"
)


@unittest.skipUnless(os.environ.get("HARNESS_DOCKER") == "1", "set HARNESS_DOCKER=1 to run containers")
class DockerTimeoutTests(unittest.TestCase):
    def test_looping_program_is_stopped_at_the_timeout(self) -> None:
        loop_task = Task(task_id="loop", prompt="timeout probe", hidden_tests={"test_loop.py": LOOP_TESTS})
        model = RecordedModel({"loop": [{"files": {"placeholder.py": "X = 1\n"}}]})

        result = run_task(loop_task, model, DockerSandbox(), max_rounds=1, timeout_s=8)

        self.assertFalse(result.passed)
        self.assertEqual(result.rounds[0].output_tail, "timed out")


if __name__ == "__main__":
    unittest.main()
