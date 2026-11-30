"""Human approval before anything is written to a repository.

Two steps, both local:

1. review_bundle() gathers a passing task's files, plan, test output and cost into one bundle,
   and write_review() saves it as review.json and review.md for a person to read.
2. apply_to_branch() writes the files to a new local branch and commits them. It refuses unless
   the caller passes approved=True, and it refuses any bundle whose tests did not pass.

Nothing here pushes. Pushing is a separate step that a person runs.
Standard library only; git must be on PATH.
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
from dataclasses import asdict
from pathlib import Path

from harness.core import Task, TaskResult, _safe_relative

BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
AGENT_IDENTITY = ["-c", "user.name=spec-to-pr-agent", "-c", "user.email=spec-to-pr-agent@localhost"]


class ApprovalRequired(RuntimeError):
    """Raised when a change is applied without an explicit approval."""


def unified_diff(path: str, content: str) -> str:
    """Diff for a new file. The generated files are always new to the sandbox."""
    lines = content.splitlines(keepends=True)
    return "".join(difflib.unified_diff([], lines, fromfile="/dev/null", tofile=f"b/{path}"))


def review_bundle(task: Task, result: TaskResult) -> dict:
    files = dict(sorted(result.final_files.items()))
    return {
        "task_id": task.task_id,
        "prompt": task.prompt,
        "passed": result.passed,
        "stop_reason": result.stop_reason,
        "cost_usd": round(result.cost_usd, 6),
        "plan": result.final_plan,
        "rounds": [asdict(r) for r in result.rounds],
        "files": files,
        "diff": "".join(unified_diff(path, content) for path, content in files.items()),
    }


def write_review(bundle: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "review.json"
    md_path = out_dir / "review.md"
    json_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    status = "passed" if bundle["passed"] else f"not passed ({bundle['stop_reason']})"
    lines = [
        f"# Review: {bundle['task_id']}",
        "",
        f"- Status: {status}",
        f"- Cost: ${bundle['cost_usd']:.6f}",
        f"- Files: {', '.join(bundle['files']) or 'none'}",
        "",
        "## Prompt",
        "",
        bundle["prompt"],
        "",
        "## Plan",
        "",
        bundle["plan"] or "(no plan given)",
        "",
        "## Rounds",
        "",
    ]
    for r in bundle["rounds"]:
        verdict = "passed" if r["passed"] else "failed"
        lines.append(f"- Round {r['round_index']}: {verdict}, cost ${r['cost_usd']:.6f}")
    lines += ["", "## Diff", "", "```diff", bundle["diff"].rstrip(), "```", ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def _git(repo: Path, *args: str, identity: bool = False) -> str:
    prefix = ["git", "-C", str(repo), *(AGENT_IDENTITY if identity else [])]
    proc = subprocess.run(prefix + list(args), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def apply_to_branch(repo: Path, branch: str, bundle: dict, *, approved: bool) -> str:
    """Write the approved files to a new local branch and commit them. Returns the commit id."""
    if not approved:
        raise ApprovalRequired("a person must approve this change before it is written")
    if not bundle.get("passed"):
        raise ValueError("only a bundle whose tests passed can be applied")
    if not BRANCH.match(branch) or ".." in branch or branch.endswith(("/", ".lock")):
        raise ValueError(f"unsafe branch name: {branch!r}")
    files = bundle["files"]
    # Validate every path before git is touched, so a bad path leaves no branch behind.
    targets = {path: repo.joinpath(*_safe_relative(path).parts) for path in files}

    _git(repo, "checkout", "-b", branch)
    for path, content in files.items():
        target = targets[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    _git(repo, "add", "--", *files)
    message = (
        f"Apply generated change for {bundle['task_id']}. "
        f"Tests passed after {len(bundle['rounds'])} round(s), cost ${bundle['cost_usd']:.6f}."
    )
    _git(repo, "commit", "-m", message, identity=True)
    return _git(repo, "rev-parse", "HEAD")
