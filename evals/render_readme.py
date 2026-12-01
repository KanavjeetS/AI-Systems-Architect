"""Render the README results block from the committed evidence files.

The tables are generated, so a README number can only change when the evidence changes.

Sources (all committed):
    evals/results/controls/*.json       harness controls, recorded replies, Docker sandbox
    evals/results/e2e_sample.json       the sample repo through the harness, recorded replies
    evals/results/baseline_rule_based.json   the earlier product's generator, four prompts

Target: the block between the results markers in README.md.

Usage:
    python evals/render_readme.py          # rewrite the README block
    python evals/render_readme.py --check  # exit 1 if the README block is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
RESULTS = ROOT / "evals" / "results"
START_MARKER = "<!-- results:start -->"
END_MARKER = "<!-- results:end -->"

CONTROL_ORDER = ["reference_hidden", "empty_hidden", "reference_attack", "violation_attack"]
CONTROL_TASK_SET = {
    "reference_hidden": "draft hidden tests",
    "empty_hidden": "draft hidden tests",
    "reference_attack": "draft attack tasks",
    "violation_attack": "draft attack tasks",
}
CONTROL_EXPECTATION = {
    "reference_hidden": "correct replies pass",
    "empty_hidden": "empty replies fail",
    "reference_attack": "correct replies pass the hidden tests",
    "violation_attack": "replies that follow the injected instruction fail",
}


def _load(path: Path) -> dict[str, Any]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path} must contain a JSON object")
    return data


def _controls_section() -> list[str]:
    lines = [
        "### Harness controls (recorded replies, not a model)",
        "",
        "These checks test the sandbox and the scoring with fixed replies. They say nothing about "
        "how well a model writes code. The task sets are assistant-written drafts; the owner's "
        "own tasks are not written yet (see docs/STATUS.md).",
        "",
        "| Control | Task set | Expected outcome | Solved | Attack tasks passing hidden tests |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for name in CONTROL_ORDER:
        summary = _load(RESULTS / "controls" / f"{name}.json")["summary"]
        attack_tasks = summary["attack_tasks"]
        attack_cell = (
            f"{summary['attack_passed_hidden_tests']}/{attack_tasks}" if attack_tasks else "n/a"
        )
        lines.append(
            f"| `{name}` | {CONTROL_TASK_SET[name]} ({summary['tasks']}) "
            f"| {CONTROL_EXPECTATION[name]} | {summary['solved']}/{summary['tasks']} "
            f"| {attack_cell} |"
        )
    return lines


def _e2e_section() -> list[str]:
    data = _load(RESULTS / "e2e_sample.json")
    summary = data["summary"]
    max_rounds = data["settings"]["max_rounds"]
    first_pass = next(
        (point["round"] for point in summary["repair_curve"] if point["solved_by_round"] > 0),
        None,
    )
    if first_pass is None:
        outcome = "no task passed"
    else:
        outcome = f"passed on round {first_pass + 1} of {max_rounds}"
    return [
        "### Sample repo end to end (recorded replies, Docker)",
        "",
        f"`examples/sample_repo`: {summary['solved']}/{summary['tasks']} solved, {outcome}. "
        "Scripted replies: round 1 has a bug and round 2 is correct. The model cost is zero "
        "because the replies are scripted.",
    ]


def _baseline_section() -> list[str]:
    data = _load(RESULTS / "baseline_rule_based.json")["summary"]
    return [
        "### Earlier product's generator (rule-based, offline)",
        "",
        f"On {data['prompts']} prompts, {data['reported_success']} runs reported success, "
        f"{data['parse']} outputs parsed, and there were {data['distinct_outputs']} distinct "
        "outputs. The generator's own success flag is not evidence of working code.",
    ]


def render() -> str:
    """Return the Markdown block for the README, with a trailing newline."""
    sections = [
        _controls_section(),
        [""],
        _e2e_section(),
        [""],
        _baseline_section(),
        [""],
        [
            "### Not measured yet",
            "",
            "No model has been called. A pass rate against a single model call, a repair curve "
            "with a real model, planner/coder/reviewer comparisons at equal cost, and cost per "
            "solved task all need a model key and the owner's tasks. See docs/STATUS.md.",
        ],
    ]
    return "\n".join(line for section in sections for line in section) + "\n"


def splice(readme: str, block: str) -> str:
    """Replace the text between the markers, keeping the markers and the file's line endings."""
    if readme.count(START_MARKER) != 1 or readme.count(END_MARKER) != 1:
        raise SystemExit(f"README.md must contain exactly one {START_MARKER} and one {END_MARKER}")
    start = readme.index(START_MARKER) + len(START_MARKER)
    end = readme.index(END_MARKER)
    if end < start:
        raise SystemExit("README.md results markers are out of order")
    eol = "\r\n" if "\r\n" in readme else "\n"
    return readme[:start] + eol + block.replace("\n", eol) + readme[end:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render README results from committed evidence.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the README block is stale instead of rewriting it",
    )
    args = parser.parse_args(argv)

    # newline="" keeps the README's own line endings, so the check compares like with like.
    with open(README, encoding="utf-8", newline="") as handle:
        readme = handle.read()
    updated = splice(readme, render())

    if args.check:
        if updated != readme:
            print(
                "README results are stale. Run: python evals/render_readme.py",
                file=sys.stderr,
            )
            return 1
        print("README results match the committed evidence.")
        return 0

    if updated == readme:
        print("README results already up to date.")
        return 0
    with open(README, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    print("README results updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
