"""Template-based project scaffolding (the "Dev" and "DevOps" stages).

These are templates, not code generation by a model: the planner's backend tasks
become endpoint stubs in a FastAPI module, and deployment tasks select a Dockerfile,
a deploy script and a CI workflow. The generated project is meant to be internally
consistent: its CI installs what ``requirements.txt`` lists and runs the generated
test, and the module passes ``ruff check`` (both are checked in this repo's tests).
"""

from __future__ import annotations

import json
import keyword
import re
import textwrap

from pydantic import BaseModel, Field

from synapse_x.planning import Plan, Task


class RouteDefinition(BaseModel):
    method: str
    path: str
    description: str


class ServiceScaffold(BaseModel):
    app_name: str
    files: dict[str, str] = Field(description="Relative path -> file content.")
    route_definitions: list[RouteDefinition]


class DeploymentScaffold(BaseModel):
    files: dict[str, str]
    container_runtime: str = "Docker"
    ci_provider: str = "GitHub Actions"
    exposed_port: int = 8000
    health_endpoint: str = "/health"


_NAME_STOPWORDS = frozenset(
    {
        "build",
        "create",
        "make",
        "generate",
        "scaffold",
        "write",
        "design",
        "implement",
        "develop",
        "set",
        "up",
        "a",
        "an",
        "the",
        "me",
        "my",
        "our",
        "us",
        "simple",
        "small",
        "basic",
        "new",
        "please",
        "for",
        "with",
        "and",
    }
)


def app_name_from_prompt(prompt: str) -> str:
    """A lowercase identifier for the service: the first word of the prompt that is not filler."""
    for word in prompt.split():
        name = re.sub(r"[^a-z0-9]", "", word.lower())
        if name and name not in _NAME_STOPWORDS and not name[0].isdigit():
            return name[:40]
    return "service"


def _identifier(title: str, taken: set[str]) -> str:
    """A unique, valid Python identifier derived from ``title``."""
    base = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:30].rstrip("_") or "task"
    if base[0].isdigit() or keyword.iskeyword(base):
        base = f"task_{base}"
    name, suffix = base, 2
    while name in taken:
        name = f"{base}_{suffix}"
        suffix += 1
    taken.add(name)
    return name


_DEFAULT_ENDPOINTS = '''\
_items: dict[int, Item] = {}


@app.get("/items")
async def list_items() -> list[Item]:
    """List all items."""
    return list(_items.values())


@app.post("/items", status_code=201)
async def create_item(item: Item) -> Item:
    """Create an item."""
    item.id = len(_items) + 1
    _items[item.id] = item
    return item


@app.get("/items/{item_id}")
async def get_item(item_id: int) -> Item:
    """Get an item by id."""
    if item_id not in _items:
        raise HTTPException(status_code=404, detail="item not found")
    return _items[item_id]


@app.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: int) -> None:
    """Delete an item by id."""
    if _items.pop(item_id, None) is None:
        raise HTTPException(status_code=404, detail="item not found")
'''

_DEFAULT_ROUTES = [
    RouteDefinition(method="GET", path="/items", description="List items"),
    RouteDefinition(method="POST", path="/items", description="Create item"),
    RouteDefinition(method="GET", path="/items/{item_id}", description="Get item"),
    RouteDefinition(method="DELETE", path="/items/{item_id}", description="Delete item"),
]


def generate_service(plan: Plan) -> ServiceScaffold:
    """FastAPI module, requirements and a smoke test for the plan's backend tasks."""
    app_name = app_name_from_prompt(plan.prompt)
    backend: list[Task] = [t for t in plan.task_graph if t.category == "backend"]
    routes = [
        RouteDefinition(method="GET", path="/", description="Service info"),
        RouteDefinition(method="GET", path="/health", description="Health probe"),
    ]
    taken: set[str] = {"root", "health"}
    blocks: list[str] = []
    for task in backend:
        slug = _identifier(task.title, taken)
        # json.dumps yields a valid, fully escaped Python string literal.
        title_literal = json.dumps(task.title)
        blocks.append(
            f'@app.get("/{slug}")\n'
            f"async def {slug}() -> dict[str, str]:\n"
            f'    """Endpoint stub for a planned task."""\n'
            f'    return {{"status": "ok", "task": {title_literal}}}\n'
        )
        routes.append(RouteDefinition(method="GET", path=f"/{slug}", description=task.title))
    if blocks:
        endpoints, needs_http_exception = "\n\n".join(blocks), False
    else:
        endpoints, needs_http_exception = _DEFAULT_ENDPOINTS, True
        routes.extend(_DEFAULT_ROUTES)

    fastapi_import = (
        "from fastapi import FastAPI, HTTPException" if needs_http_exception else "from fastapi import FastAPI"
    )
    module = (
        f'"""{app_name} service, scaffolded by SYNAPSE-X."""\n\n'
        f"{fastapi_import}\n"
        "from pydantic import BaseModel\n\n"
        f'app = FastAPI(title="{app_name.capitalize()} Service", version="0.1.0")\n\n\n'
        "class Item(BaseModel):\n"
        "    id: int | None = None\n"
        "    name: str\n"
        "    description: str | None = None\n\n\n"
        '@app.get("/")\n'
        "async def root() -> dict[str, str]:\n"
        f'    return {{"service": "{app_name}", "status": "running"}}\n\n\n'
        '@app.get("/health")\n'
        "async def health() -> dict[str, bool]:\n"
        '    return {"healthy": True}\n\n\n'
        f"{endpoints}"
    )
    test = textwrap.dedent(
        """\
        from fastapi.testclient import TestClient

        from main import app

        client = TestClient(app)


        def test_health() -> None:
            response = client.get("/health")
            assert response.status_code == 200
            assert response.json() == {"healthy": True}
        """
    )
    files = {
        "main.py": module,
        "requirements.txt": "fastapi>=0.110\nuvicorn[standard]>=0.29\nhttpx>=0.27\n",
        "tests/test_main.py": test,
        "tests/__init__.py": "",
    }
    return ServiceScaffold(app_name=app_name, files=files, route_definitions=routes)


_DOCKERFILE = textwrap.dedent(
    """\
    FROM python:3.12-slim AS builder
    WORKDIR /build
    COPY requirements.txt .
    RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

    FROM python:3.12-slim
    WORKDIR /app
    RUN addgroup --system app && adduser --system --group app
    COPY --from=builder /install /usr/local
    COPY main.py .
    EXPOSE 8000
    HEALTHCHECK --interval=30s --timeout=5s --retries=3 \\
        CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
    USER app
    CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
    """
)

_DEPLOY_SCRIPT = textwrap.dedent(
    """\
    #!/usr/bin/env bash
    set -euo pipefail

    IMAGE_NAME="${IMAGE_NAME:-SERVICE_NAME}"
    TAG="${TAG:-latest}"
    PORT="${PORT:-8000}"

    docker build -t "$IMAGE_NAME:$TAG" .
    docker rm -f "$IMAGE_NAME" 2>/dev/null || true
    docker run -d --name "$IMAGE_NAME" -p "$PORT:8000" --restart unless-stopped "$IMAGE_NAME:$TAG"
    echo "Service running at http://localhost:$PORT"
    """
)

# Tests must be able to fail the build: no "|| echo" fallbacks.
_CI_WORKFLOW = textwrap.dedent(
    """\
    name: CI

    on:
      push:
        branches: [main]
      pull_request:

    permissions:
      contents: read

    jobs:
      test:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4
          - uses: actions/setup-python@v5
            with:
              python-version: "3.12"
          - run: pip install -r requirements.txt pytest ruff
          - run: ruff check .
          - run: pytest -q

      docker:
        needs: test
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4
          - run: docker build -t service .
          - name: Smoke test
            run: |
              docker run -d -p 8000:8000 --name smoke service
              for i in $(seq 1 20); do curl -fsS http://localhost:8000/health && exit 0; sleep 1; done
              docker logs smoke
              exit 1
    """
)


def generate_deployment(app_name: str) -> DeploymentScaffold:
    """Dockerfile, deploy script and CI workflow for a generated service."""
    return DeploymentScaffold(
        files={
            "Dockerfile": _DOCKERFILE,
            "deploy.sh": _DEPLOY_SCRIPT.replace("SERVICE_NAME", app_name),
            ".github/workflows/ci.yml": _CI_WORKFLOW,
        }
    )
