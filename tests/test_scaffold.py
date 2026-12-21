from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from synapse_x.audit import audit_code
from synapse_x.planning import Plan, SpawningPlan, Task, rule_based_plan
from synapse_x.scaffold import app_name_from_prompt, generate_deployment, generate_service


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Build a todo API", "todo"),  # regression: used to be "a"
        ("Create a simple inventory-tracker", "inventorytracker"),
        ("Make 3d engine", "engine"),
        ("build a the", "service"),
    ],
)
def test_app_name(prompt: str, expected: str) -> None:
    assert app_name_from_prompt(prompt) == expected


def _plan_with_titles(*titles: str) -> Plan:
    tasks = [
        Task(id=i, category="backend", title=t, description="", assigned_agent="dev_agent", priority="low")
        for i, t in enumerate(titles, start=1)
    ]
    return Plan(
        prompt="Build orders",
        intent="x",
        categories=["backend"],
        task_graph=tasks,
        spawning_plan=SpawningPlan(dev_agent=True, devops_agent=False),
        engine="fake",
    )


def test_hostile_task_titles_still_produce_valid_python() -> None:
    # Regression: titles were pasted into identifiers and string literals unescaped, so an
    # LLM-produced title like these generated a module that did not parse.
    plan = _plan_with_titles('Login / "SSO" flow', "class", "2FA setup", "Login / SSO flow", "!!!")
    service = generate_service(plan)
    tree = ast.parse(service.files["main.py"])
    names = [n.name for n in tree.body if isinstance(n, ast.AsyncFunctionDef)]
    assert len(names) == len(set(names))
    assert {"login_sso_flow", "login_sso_flow_2", "task_class", "task_2fa_setup", "task"} <= set(names)
    assert '"task": "Login / \\"SSO\\" flow"' in service.files["main.py"]


def test_default_crud_when_no_backend_tasks() -> None:
    plan = rule_based_plan("Deploy with docker")
    service = generate_service(plan)
    assert [r.path for r in service.route_definitions][-1] == "/items/{item_id}"
    assert "HTTPException" in service.files["main.py"]


def test_ci_workflow_does_not_mask_failures() -> None:
    # Regression: the generated workflow ran `pytest ... || echo "No tests yet"`.
    ci = generate_deployment("todo").files[".github/workflows/ci.yml"]
    assert "||" not in ci.split("Smoke test")[0]
    assert "pytest" in ci


def test_dockerfile_matches_generated_files() -> None:
    # Regression: the Dockerfile copied requirements.txt, which was never generated.
    plan = rule_based_plan("Build a todo API and deploy it with docker")
    service = generate_service(plan)
    dockerfile = generate_deployment(service.app_name).files["Dockerfile"]
    for line in dockerfile.splitlines():
        if line.startswith("COPY") and "--from" not in line:
            assert line.split()[1] in service.files


@pytest.mark.parametrize("prompt", ["Build a todo API with auth", "Deploy with docker", 'Create "weird" / service'])
def test_generated_project_passes_its_own_lint_and_tests(tmp_path: Path, prompt: str) -> None:
    plan = rule_based_plan(prompt)
    service = generate_service(plan)
    files = dict(service.files)
    healed = audit_code(files["main.py"]).healed_code
    assert healed is not None
    files["main.py"] = healed
    for rel, content in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    lint = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "."], cwd=tmp_path, capture_output=True, text=True
    )
    assert lint.returncode == 0, lint.stdout
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=tmp_path, capture_output=True, text=True
    )
    assert tests.returncode == 0, tests.stdout + tests.stderr
