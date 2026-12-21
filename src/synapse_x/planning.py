"""Turn a natural-language build request into a task graph (the "Parent" stage).

The default planner is rule-based: it classifies the request into architecture,
backend and deployment work by whole-word keyword matching and emits a fixed task
template per category. If an :class:`~synapse_x.llm.LLMClient` is supplied, its JSON
answer is validated against the same schema and used instead; any failure falls back
to the rule-based plan and says so in ``notes``.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from synapse_x.errors import InputError
from synapse_x.llm import LLMClient, LLMError

MAX_PROMPT_CHARS = 2_000

Category = Literal["architecture", "backend", "deployment"]
CATEGORIES: tuple[Category, ...] = ("architecture", "backend", "deployment")

# A keyword matches at a word start; entries ending in "*" are stems (prefix match),
# everything else must match the whole word. Whole-word matching matters: substring
# matching classified "social" as deployment work because it contains "ci".
_KEYWORDS: dict[Category, tuple[str, ...]] = {
    "architecture": (
        "design",
        "architect*",
        "structure",
        "schema",
        "database",
        "model*",
        "plan*",
        "system*",
        "scalab*",
        "pattern*",
        "microservice*",
    ),
    "backend": (
        "api*",
        "endpoint*",
        "server*",
        "route*",
        "rest",
        "restful",
        "graphql",
        "crud",
        "auth*",
        "login",
        "register",
        "backend",
        "service*",
        "function*",
        "handler*",
        "middleware",
        "fastapi",
        "flask",
        "django",
    ),
    "deployment": (
        "deploy*",
        "docker*",
        "ci",
        "cd",
        "ci/cd",
        "pipeline*",
        "kubernetes",
        "k8s",
        "aws",
        "gcp",
        "azure",
        "infra*",
        "terraform",
        "helm",
        "nginx",
        "container*",
        "cloud",
        "hosting",
    ),
}


def _compile(words: tuple[str, ...]) -> re.Pattern[str]:
    parts = [re.escape(w[:-1]) + r"\w*" if w.endswith("*") else re.escape(w) for w in words]
    return re.compile(r"(?<![\w/])(?:" + "|".join(parts) + r")(?![\w/])", re.IGNORECASE)


_PATTERNS: dict[Category, re.Pattern[str]] = {cat: _compile(words) for cat, words in _KEYWORDS.items()}


class Task(BaseModel):
    id: int = Field(ge=1)
    category: Category
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=1_000)
    assigned_agent: Literal["parent", "dev_agent", "devops_agent"]
    priority: Literal["high", "medium", "low"]


class SpawningPlan(BaseModel):
    dev_agent: bool
    devops_agent: bool
    doctor_agent: bool = True


class Plan(BaseModel):
    prompt: str
    intent: str
    categories: list[Category]
    task_graph: list[Task]
    spawning_plan: SpawningPlan
    engine: str = Field(description="'rule-based' or the LLM provider name.")
    notes: list[str] = Field(default_factory=list)


class _LLMPlan(BaseModel):
    intent: str = Field(min_length=1, max_length=300)
    categories: list[Category] = Field(min_length=1)
    task_graph: list[Task] = Field(min_length=1, max_length=25)


def classify(prompt: str) -> list[Category]:
    """Categories mentioned in ``prompt``; all three when nothing matches."""
    found = [cat for cat in CATEGORIES if _PATTERNS[cat].search(prompt)]
    return found or list(CATEGORIES)


def _validate_prompt(prompt: str) -> str:
    cleaned = prompt.strip()
    if len(cleaned) < 3:
        raise InputError("prompt must be at least 3 characters")
    if len(cleaned) > MAX_PROMPT_CHARS:
        raise InputError(f"prompt is too long ({len(cleaned)} chars, limit {MAX_PROMPT_CHARS})")
    return cleaned


def _spawning(categories: list[Category]) -> SpawningPlan:
    return SpawningPlan(dev_agent="backend" in categories, devops_agent="deployment" in categories)


def rule_based_plan(prompt: str) -> Plan:
    prompt = _validate_prompt(prompt)
    categories = classify(prompt)
    templates: list[
        tuple[Category, str, str, Literal["parent", "dev_agent", "devops_agent"], Literal["high", "medium", "low"]]
    ] = []
    if "architecture" in categories:
        templates.append(
            (
                "architecture",
                "Design system architecture",
                f"Design the architecture for: {prompt[:120]}",
                "parent",
                "high",
            )
        )
    if "backend" in categories:
        templates.append(
            (
                "backend",
                "Generate backend service code",
                "Scaffold a FastAPI application with CRUD endpoints and request models.",
                "dev_agent",
                "high",
            )
        )
        templates.append(
            (
                "backend",
                "Create API route definitions",
                "Define RESTful routes, request/response schemas and validation.",
                "dev_agent",
                "medium",
            )
        )
    if "deployment" in categories:
        templates.append(
            (
                "deployment",
                "Generate Dockerfile",
                "Create a multi-stage Dockerfile for containerised deployment.",
                "devops_agent",
                "medium",
            )
        )
        templates.append(
            (
                "deployment",
                "Create CI/CD pipeline config",
                "Generate a GitHub Actions workflow and a deployment script.",
                "devops_agent",
                "low",
            )
        )
    tasks = [
        Task(id=i, category=cat, title=title, description=desc, assigned_agent=agent, priority=prio)
        for i, (cat, title, desc, agent, prio) in enumerate(templates, start=1)
    ]
    return Plan(
        prompt=prompt,
        intent=f"Build a software system: {prompt[:80]}",
        categories=categories,
        task_graph=tasks,
        spawning_plan=_spawning(categories),
        engine="rule-based",
    )


_LLM_INSTRUCTIONS = (
    "You are a software architect. Decompose the user's build request into a task graph. "
    "Reply with ONLY a JSON object with keys: intent (string), categories (array of "
    '"architecture", "backend", "deployment"), task_graph (array of objects with id (int from 1), '
    'category, title, description, assigned_agent ("parent", "dev_agent" or "devops_agent"), '
    'priority ("high", "medium" or "low")).'
)


def _strip_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    return match.group(1) if match else text


def plan_system(prompt: str, llm: LLMClient | None = None) -> Plan:
    """Plan ``prompt`` with ``llm`` if given, else (or on any LLM failure) rule-based."""
    prompt = _validate_prompt(prompt)
    if llm is None:
        return rule_based_plan(prompt)
    try:
        raw = llm.complete(f"{_LLM_INSTRUCTIONS}\n\nUser request: {prompt}")
        parsed = _LLMPlan.model_validate(json.loads(_strip_fences(raw)))
    except LLMError as exc:
        reason = str(exc)
    except json.JSONDecodeError:
        reason = "response was not valid JSON"
    except ValidationError as exc:
        reason = f"response did not match the plan schema ({exc.error_count()} errors)"
    else:
        categories = [c for c in CATEGORIES if c in parsed.categories]
        return Plan(
            prompt=prompt,
            intent=parsed.intent,
            categories=categories,
            task_graph=parsed.task_graph,
            spawning_plan=_spawning(categories),
            engine=llm.name,
        )
    fallback = rule_based_plan(prompt)
    fallback.notes.append(f"{llm.name} plan rejected, used rule-based plan: {reason}")
    return fallback
