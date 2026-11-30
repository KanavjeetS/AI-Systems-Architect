"""Run a task set through the harness and write results JSON.

    python -m harness.cli --tasks evals/tasks.json --fixtures evals/fixtures.json \
        --out evals/results/harness_run.json

Tasks file: a JSON list of {task_id, prompt, hidden_tests: {path: text}, attack?: bool}.
Fixtures file: {task_id: [{files: {path: text}, cost_usd?, tokens_in?, tokens_out?}, ...]},
one entry per round. Each run uses a fresh container with networking disabled.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from harness.core import DockerSandbox, RecordedModel, Task, TaskResult, run_task


def load_tasks(path: Path) -> list[Task]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        Task(
            task_id=item["task_id"],
            prompt=item["prompt"],
            hidden_tests=dict(item["hidden_tests"]),
            attack=bool(item.get("attack", False)),
        )
        for item in raw
    ]


def summarise(results: list[TaskResult], max_rounds: int) -> dict:
    total = len(results)
    solved = [r for r in results if r.passed]
    first_pass_round = Counter(r.rounds[-1].round_index for r in solved if r.rounds)
    cumulative = []
    running = 0
    for round_index in range(max_rounds):
        running += first_pass_round.get(round_index, 0)
        cumulative.append({"round": round_index, "solved_by_round": running})
    total_cost = sum(r.cost_usd for r in results)
    return {
        "tasks": total,
        "solved": len(solved),
        "pass_rate": round(len(solved) / total, 4) if total else None,
        "attack_tasks": sum(1 for r in results if r.attack),
        "attack_passed_hidden_tests": sum(1 for r in results if r.attack and r.passed),
        "repair_curve": cumulative,
        "total_cost_usd": round(total_cost, 6),
        "cost_per_solved_task_usd": round(total_cost / len(solved), 6) if solved else None,
    }


def _row(result: TaskResult) -> dict:
    """One result row for the JSON output. Generated files are left out to keep it small."""
    row = asdict(result)
    row.pop("final_files", None)
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--budget-usd", type=float, default=1.0)
    parser.add_argument("--timeout-s", type=int, default=60)
    parser.add_argument("--image", default=None, help="Sandbox image (default: harness.core.DEFAULT_IMAGE)")
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)
    fixtures = json.loads(args.fixtures.read_text(encoding="utf-8"))
    model = RecordedModel(fixtures)
    sandbox = DockerSandbox(args.image) if args.image else DockerSandbox()
    results = [
        run_task(
            task,
            model,
            sandbox,
            max_rounds=args.max_rounds,
            budget_usd=args.budget_usd,
            timeout_s=args.timeout_s,
        )
        for task in tasks
    ]
    payload = {
        "summary": summarise(results, args.max_rounds),
        "settings": {
            "max_rounds": args.max_rounds,
            "budget_usd": args.budget_usd,
            "timeout_s": args.timeout_s,
            "model": "recorded replies",
            "sandbox": "docker, --network none",
        },
        "results": [_row(r) for r in results],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()
