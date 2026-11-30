"""Baseline for spec-to-pr-agent: does the current generator produce code that parses?

Runs the offline rule-based decomposition (no model key) and the dev agent's generator on
fixed prompts. Records whether each output parses, whether the agent reports success, and
whether different prompts give identical code. Run from the repository root:

    python evals/baseline_generate.py evals/results/baseline_rule_based.json
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agents.dev_agent as dev  # noqa: E402
import agents.parent_agent as parent  # noqa: E402

PROMPTS = [
    "Build a todo app",
    "Build a bank app",
    "Build an inventory API with login",
    "Build a blog with comments",
]


def measure(prompt: str) -> dict:
    analysis = parent.analyze(prompt)
    task_graph = analysis.get("task_graph", [])
    result = dev.generate(prompt, task_graph)
    code = result["service_code"]
    try:
        ast.parse(code)
        parses, error = True, None
    except SyntaxError as exc:
        parses, error = False, f"{exc.msg} at line {exc.lineno}"
    return {
        "prompt": prompt,
        "decomposition": "rule_based (no model key)",
        "backend_tasks": sum(1 for t in task_graph if t.get("category") == "backend"),
        "reports_success": bool(result["status"]["success"]),
        "parses": parses,
        "syntax_error": error,
        "code_sha256_16": hashlib.sha256(code.encode("utf-8")).hexdigest()[:16],
    }


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: baseline_generate.py <output.json>")
    rows = [measure(p) for p in PROMPTS]
    summary = {
        "prompts": len(rows),
        "reported_success": sum(r["reports_success"] for r in rows),
        "parse": sum(r["parses"] for r in rows),
        "distinct_outputs": len({r["code_sha256_16"] for r in rows}),
    }
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
