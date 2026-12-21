from __future__ import annotations

import json

import pytest

from synapse_x.errors import InputError
from synapse_x.llm import FakeLLM
from synapse_x.planning import classify, plan_system, rule_based_plan


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Build a REST API with auth", ["backend"]),
        ("Deploy it with Docker and CI/CD on AWS", ["deployment"]),
        ("Design the database schema", ["architecture"]),
        # Regression: substring matching put these in "deployment" ("social" contains "ci",
        # "special" contains "ci", "decade" contains "cd").
        ("Build a social media app", ["architecture", "backend", "deployment"]),
        ("A special app for the decade", ["architecture", "backend", "deployment"]),
        ("Make a social network API", ["backend"]),
    ],
)
def test_classify(prompt: str, expected: list[str]) -> None:
    assert classify(prompt) == expected


def test_rule_based_plan_shape() -> None:
    plan = rule_based_plan("Build an API and deploy with docker")
    assert plan.engine == "rule-based"
    assert [t.category for t in plan.task_graph] == ["backend", "backend", "deployment", "deployment"]
    assert [t.id for t in plan.task_graph] == [1, 2, 3, 4]
    assert plan.spawning_plan.dev_agent
    assert plan.spawning_plan.devops_agent


@pytest.mark.parametrize(
    ("prompt", "message"), [("hi", "at least 3"), ("  a  ", "at least 3"), ("x" * 2001, "too long")]
)
def test_prompt_validation(prompt: str, message: str) -> None:
    with pytest.raises(InputError, match=message):
        plan_system(prompt)


def test_llm_plan_is_used_when_valid() -> None:
    answer = {
        "intent": "A todo API",
        "categories": ["backend"],
        "task_graph": [
            {
                "id": 1,
                "category": "backend",
                "title": "CRUD endpoints",
                "description": "Todos",
                "assigned_agent": "dev_agent",
                "priority": "high",
            }
        ],
    }
    llm = FakeLLM(["```json\n" + json.dumps(answer) + "\n```"])
    plan = plan_system("Build a todo API", llm)
    assert plan.engine == "fake"
    assert plan.intent == "A todo API"
    assert plan.spawning_plan.dev_agent
    assert not plan.spawning_plan.devops_agent
    assert "Build a todo API" in llm.prompts[0]


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        ("not json", "not valid JSON"),
        ('{"intent": "x", "categories": ["frontend"], "task_graph": []}', "plan schema"),
    ],
)
def test_llm_failures_fall_back(response: str, reason: str) -> None:
    plan = plan_system("Build a todo API", FakeLLM([response]))
    assert plan.engine == "rule-based"
    assert len(plan.notes) == 1
    assert reason in plan.notes[0]


def test_llm_error_falls_back() -> None:
    plan = plan_system("Build a todo API", FakeLLM([]))
    assert plan.engine == "rule-based"
    assert "no responses left" in plan.notes[0]
