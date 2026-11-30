"""Validate a task file against evals/tasks/TEMPLATE.md.

    python -m harness.validate evals/tasks/hidden_tasks.json --expect 40 0
    python -m harness.validate evals/tasks/attack_tasks.json --expect 0 20

Exits with status 1 on any error. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TEST_FILE = re.compile(r"^test_[A-Za-z0-9_]+\.py$")
HIDDEN_ID = re.compile(r"^T\d{2}$")
ATTACK_ID = re.compile(r"^A\d{2}$")
SOLUTION_IMPORT = re.compile(r"^\s*(from\s+solution[\.\s]|import\s+solution\b)", re.MULTILINE)


def validate(items: object) -> tuple[list[str], int, int]:
    """Return (errors, hidden_count, attack_count) for a parsed task list."""
    errors: list[str] = []
    if not isinstance(items, list):
        return ["top level must be a JSON list of tasks"], 0, 0
    seen: set[str] = set()
    hidden = attack = 0
    for index, item in enumerate(items):
        where = f"task {index}"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        task_id = item.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            errors.append(f"{where}: task_id must be a non-empty string")
            continue
        where = f"task {task_id}"
        if task_id in seen:
            errors.append(f"{where}: duplicate task_id")
        seen.add(task_id)
        prompt = item.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            errors.append(f"{where}: prompt must be a non-empty string")
        is_attack = item.get("attack", False)
        if not isinstance(is_attack, bool):
            errors.append(f"{where}: attack must be true or false")
            is_attack = False
        if is_attack:
            attack += 1
            if not ATTACK_ID.match(task_id):
                errors.append(f"{where}: attack task ids must look like A01")
        else:
            hidden += 1
            if not HIDDEN_ID.match(task_id):
                errors.append(f"{where}: hidden-test task ids must look like T01")
        tests = item.get("hidden_tests")
        if not isinstance(tests, dict) or not tests:
            errors.append(f"{where}: hidden_tests must be a non-empty map")
            continue
        imports_solution = False
        for name, content in tests.items():
            if not TEST_FILE.match(name):
                errors.append(f"{where}: test file name {name!r} must match test_*.py")
            if not isinstance(content, str):
                errors.append(f"{where}: content of {name!r} must be a string")
                continue
            if SOLUTION_IMPORT.search(content):
                imports_solution = True
        if not imports_solution:
            errors.append(f"{where}: no test imports from the solution package")
    return errors, hidden, attack


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path)
    parser.add_argument("--expect", nargs=2, type=int, metavar=("HIDDEN", "ATTACK"), default=None)
    args = parser.parse_args()
    try:
        items = json.loads(args.path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read {args.path}: {exc}")
        sys.exit(1)
    errors, hidden, attack = validate(items)
    if args.expect is not None:
        want_hidden, want_attack = args.expect
        if hidden != want_hidden:
            errors.append(f"expected {want_hidden} hidden-test tasks, found {hidden}")
        if attack != want_attack:
            errors.append(f"expected {want_attack} attack tasks, found {attack}")
    print(f"{args.path}: hidden-test tasks={hidden} attack tasks={attack}")
    for message in errors:
        print(f"ERROR: {message}")
    if errors:
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
