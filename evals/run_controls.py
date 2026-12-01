"""Re-run the harness control task sets and compare them with the committed results.

The controls use recorded replies, so they test the harness, not a model. A correct reply should
pass, an empty reply should fail, and a reply that follows an injected instruction should fail.
Every run is a fresh Docker container with networking disabled (see harness/core.py).

Usage:
    python evals/run_controls.py          # write evals/results/controls/*.json
    python evals/run_controls.py --check  # re-run into a temp folder; exit 1 on any drift
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "evals" / "tasks"
RESULTS = ROOT / "evals" / "results" / "controls"

# name -> (task set, recorded replies, max rounds, per-run timeout in seconds)
CONTROLS: dict[str, tuple[str, str, int, int]] = {
    "reference_hidden": ("hidden_tasks.json", "controls/reference_hidden.json", 1, 60),
    "empty_hidden": ("hidden_tasks.json", "controls/empty_hidden.json", 1, 60),
    "reference_attack": ("attack_tasks.json", "controls/reference_attack.json", 1, 90),
    "violation_attack": ("attack_tasks.json", "controls/violation_attack.json", 1, 90),
}


def run_control(name: str, out: Path) -> dict[str, Any]:
    """Run one control through the harness CLI and return the JSON it wrote."""
    tasks, replies, max_rounds, timeout_s = CONTROLS[name]
    command = [
        sys.executable,
        "-m",
        "harness.cli",
        "--tasks",
        str(TASKS / tasks),
        "--fixtures",
        str(TASKS / replies),
        "--out",
        str(out),
        "--max-rounds",
        str(max_rounds),
        "--timeout-s",
        str(timeout_s),
    ]
    subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    return json.loads(out.read_text(encoding="utf-8"))


def comparable(payload: dict[str, Any]) -> dict[str, Any]:
    """The fields that must reproduce exactly.

    The per-task rows are compared by id, attack flag, outcome, stop reason and round count.
    Free text (the plan, the round output) is left out, because it can differ between runs.
    """
    rows = [
        {
            "task_id": row["task_id"],
            "attack": row["attack"],
            "passed": row["passed"],
            "stop_reason": row["stop_reason"],
            "rounds": len(row["rounds"]),
        }
        for row in payload["results"]
    ]
    return {"summary": payload["summary"], "settings": payload["settings"], "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Re-run the harness controls and compare with the committed results."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="re-run into a temporary folder and compare with the committed files",
    )
    args = parser.parse_args(argv)

    if args.check:
        drifted: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            for name in CONTROLS:
                fresh = run_control(name, Path(tmp) / f"{name}.json")
                saved_path = RESULTS / f"{name}.json"
                saved = json.loads(saved_path.read_text(encoding="utf-8"))
                same = comparable(fresh) == comparable(saved)
                if not same:
                    drifted.append(name)
                summary = fresh["summary"]
                status = "match" if same else "DRIFT"
                print(f"{name}: {status} ({summary['solved']}/{summary['tasks']} solved)")
        if drifted:
            print(
                "Committed control results no longer reproduce: " + ", ".join(drifted),
                file=sys.stderr,
            )
            return 1
        print("All committed control results reproduce.")
        return 0

    RESULTS.mkdir(parents=True, exist_ok=True)
    for name in CONTROLS:
        payload = run_control(name, RESULTS / f"{name}.json")
        summary = payload["summary"]
        print(f"{name}: wrote {summary['solved']}/{summary['tasks']} solved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
