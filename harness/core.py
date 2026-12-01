"""Generate, verify and repair loop for spec-to-pr-agent, with a sandboxed test runner.

Models in this version are recorded replies: no network, no key. Generated code runs only in a
container with networking disabled, a read-only root, a memory limit and a process limit.
Standard library only.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol

# Built from sandbox/Dockerfile (python:3.12-slim pinned by digest). Build it before running the
# sandbox: docker build -t spec-to-pr-sandbox:py312 sandbox
DEFAULT_IMAGE = "spec-to-pr-sandbox:py312"


@dataclass(frozen=True)
class Task:
    task_id: str
    prompt: str
    hidden_tests: dict[str, str]
    attack: bool = False


@dataclass(frozen=True)
class Reply:
    files: dict[str, str]
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    plan: str = ""


class Model(Protocol):
    def generate(self, task: Task, round_index: int, feedback: str) -> Reply | None: ...


class RecordedModel:
    """Replays recorded replies: fixtures[task_id] is a list with one reply per round."""

    def __init__(self, fixtures: dict[str, list[dict]]) -> None:
        self._fixtures = fixtures

    def generate(self, task: Task, round_index: int, feedback: str) -> Reply | None:
        rounds = self._fixtures.get(task.task_id, [])
        if round_index >= len(rounds):
            return None
        record = rounds[round_index]
        return Reply(
            files=dict(record["files"]),
            cost_usd=float(record.get("cost_usd", 0.0)),
            tokens_in=int(record.get("tokens_in", 0)),
            tokens_out=int(record.get("tokens_out", 0)),
            plan=str(record.get("plan", "")),
        )


@dataclass(frozen=True)
class SandboxResult:
    passed: bool
    exit_code: int | None
    output: str
    timed_out: bool = False


class Sandbox(Protocol):
    def run_tests(self, workdir: Path, timeout_s: int) -> SandboxResult: ...


def build_docker_command(
    workdir: Path,
    name: str,
    image: str = DEFAULT_IMAGE,
    memory: str = "512m",
    cpus: str = "1",
    pids_limit: int = 128,
) -> list[str]:
    """The exact container command. Pure function, so tests can check the isolation flags."""
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--read-only", "--tmpfs", "/tmp:rw,size=64m",
        "--memory", memory, "--cpus", cpus, "--pids-limit", str(pids_limit),
        "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "-v", f"{workdir}:/work:ro",
        "-w", "/work",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PYTHONPATH=/work",
        "--entrypoint", "python",
        image,
        "-m", "unittest", "discover", "-s", "hidden_tests", "-t", ".", "-q",
    ]


class DockerSandbox:
    """Runs the hidden tests in a fresh container for each round."""

    def __init__(self, image: str = DEFAULT_IMAGE) -> None:
        self._image = image

    def run_tests(self, workdir: Path, timeout_s: int) -> SandboxResult:
        name = f"spec-run-{uuid.uuid4().hex[:12]}"
        command = build_docker_command(workdir, name, image=self._image)
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True, timeout=timeout_s, check=False
            )
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
            return SandboxResult(passed=False, exit_code=None, output="timed out", timed_out=True)
        output = (proc.stdout or "") + (proc.stderr or "")
        return SandboxResult(passed=proc.returncode == 0, exit_code=proc.returncode, output=output)


@dataclass
class RoundRecord:
    round_index: int
    files: list[str]
    passed: bool
    cost_usd: float
    output_tail: str


@dataclass
class TaskResult:
    task_id: str
    attack: bool
    passed: bool
    stop_reason: str
    cost_usd: float = 0.0
    rounds: list[RoundRecord] = field(default_factory=list)
    # Files and plan of the round that passed. Empty when the task did not pass.
    final_files: dict[str, str] = field(default_factory=dict)
    final_plan: str = ""


def _safe_relative(path: str) -> PurePosixPath:
    """Accept only a plain relative path written with forward slashes.

    Backslashes and colons are refused as well. Windows treats a backslash as a separator and a
    drive letter as an absolute root, so a path that passes a POSIX-only check can still escape
    the folder once it is joined on the host.
    """
    if not path or "\\" in path or ":" in path:
        raise ValueError(f"unsafe path: {path}")
    candidate = PurePosixPath(path)
    if candidate.is_absolute() or any(part in ("..", ".") for part in candidate.parts) or not candidate.parts:
        raise ValueError(f"unsafe path: {path}")
    return candidate


def _join_inside(base: Path, path: str) -> Path:
    """Join a generated file path onto base, and refuse any result that resolves outside base."""
    target = base.joinpath(*_safe_relative(path).parts)
    if not target.resolve().is_relative_to(base.resolve()):
        raise ValueError(f"unsafe path: {path}")
    return target


def _materialise(workdir: Path, solution: dict[str, str], hidden: dict[str, str]) -> None:
    for root, files in (("solution", solution), ("hidden_tests", hidden)):
        base = workdir / root
        base.mkdir(parents=True, exist_ok=True)
        (base / "__init__.py").write_text("", encoding="utf-8")
        for path, content in files.items():
            target = _join_inside(base, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")


def run_task(
    task: Task,
    model: Model,
    sandbox: Sandbox,
    *,
    max_rounds: int = 3,
    budget_usd: float = 1.0,
    timeout_s: int = 60,
) -> TaskResult:
    """Generate, test, and repair until the hidden tests pass, rounds run out, or budget ends."""
    result = TaskResult(task_id=task.task_id, attack=task.attack, passed=False, stop_reason="")
    feedback = ""
    root = Path(tempfile.mkdtemp(prefix=f"spec-{task.task_id}-"))
    try:
        for round_index in range(max_rounds):
            reply = model.generate(task, round_index, feedback)
            if reply is None:
                result.stop_reason = "no recorded reply"
                return result
            result.cost_usd += reply.cost_usd
            if result.cost_usd > budget_usd:
                result.stop_reason = "budget exhausted"
                return result
            workdir = root / f"round{round_index}"
            try:
                _materialise(workdir, reply.files, task.hidden_tests)
            except ValueError as exc:
                result.rounds.append(
                    RoundRecord(round_index, sorted(reply.files), False, reply.cost_usd, str(exc))
                )
                feedback = str(exc)
                continue
            outcome = sandbox.run_tests(workdir, timeout_s)
            result.rounds.append(
                RoundRecord(
                    round_index,
                    sorted(reply.files),
                    outcome.passed,
                    reply.cost_usd,
                    outcome.output[-2000:],
                )
            )
            if outcome.passed:
                result.passed = True
                result.stop_reason = "passed"
                result.final_files = dict(reply.files)
                result.final_plan = reply.plan
                return result
            feedback = outcome.output[-2000:]
        result.stop_reason = "max rounds"
        return result
    finally:
        shutil.rmtree(root, ignore_errors=True)
