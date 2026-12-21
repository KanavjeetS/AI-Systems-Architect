from __future__ import annotations

from pathlib import Path

import pytest

from synapse_x.sandbox import Workspace

PYPROJECT = """\
[project]
name = "demo-api"
dependencies = ["fastapi>=0.110", "httpx"]

[project.optional-dependencies]
postgres = ["psycopg[binary]>=3.1"]

[dependency-groups]
dev = ["pytest>=8", {include-group = "lint"}]
lint = ["ruff"]

[build-system]
requires = ["hatchling"]
"""

PACKAGE_JSON = """\
{
  "name": "demo-web",
  "dependencies": {"react": "^19.0.0", "react-dom": "^19.0.0"},
  "devDependencies": {"vite": "^6.0.0"}
}
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A small polyglot project tree."""
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    (tmp_path / "src" / "demo").mkdir(parents=True)
    (tmp_path / "src" / "demo" / "__init__.py").write_text("")
    (tmp_path / "src" / "demo" / "app.py").write_text("print('hi')\n")
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text(PACKAGE_JSON)
    (tmp_path / "web" / "main.tsx").write_text("export {}\n")
    (tmp_path / "web" / "node_modules" / "react").mkdir(parents=True)
    (tmp_path / "web" / "node_modules" / "react" / "index.js").write_text("")
    (tmp_path / "Dockerfile").write_text("FROM python:3.12-slim\n")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("name: CI\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "design.md").write_text("# Context\nWhy.\n\n# Goals\nFast.\n\nTODO: security\n")
    return tmp_path


@pytest.fixture
def workspace(project: Path) -> Workspace:
    return Workspace(project)
