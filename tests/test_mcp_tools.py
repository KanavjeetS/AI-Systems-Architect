"""Every MCP tool, called through the official SDK client against the in-process server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp_types import CallToolResult, TextContent

from synapse_x.llm import FakeLLM
from synapse_x.servers.repo import create_repo_server
from synapse_x.servers.review import create_review_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _text(result: CallToolResult) -> str:
    return " ".join(block.text for block in result.content if isinstance(block, TextContent))


async def _call(server: Any, tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async with Client(server) as client:
        return await client.call_tool(tool, arguments)


# ── synapse-x-repo ───────────────────────────────────────────────────────────


async def test_repo_tools_have_typed_schemas(project: Path) -> None:
    async with Client(create_repo_server(project)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    inventory = tools["component_inventory"].input_schema["properties"]
    assert inventory["max_depth"]["minimum"] == 1
    assert inventory["max_depth"]["maximum"] == 20
    assert tools["check_design_doc_file"].input_schema["required"] == ["path"]
    assert all(t.output_schema is not None for t in tools.values())
    assert all(t.annotations is not None and t.annotations.read_only_hint for t in tools.values())


async def test_read_dependency_manifest_directory(project: Path) -> None:
    result = await _call(create_repo_server(project), "read_dependency_manifest", {"path": "."})
    assert not result.is_error
    assert result.structured_content is not None
    manifests = result.structured_content["manifests"]
    assert [m["path"] for m in manifests] == ["pyproject.toml"]
    assert result.structured_content["total_dependencies"] == 6


async def test_read_dependency_manifest_file(project: Path) -> None:
    result = await _call(create_repo_server(project), "read_dependency_manifest", {"path": "web/package.json"})
    assert result.structured_content is not None
    assert result.structured_content["manifests"][0]["project_name"] == "demo-web"


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("../outside", "outside the workspace"),
        ("docs", "no supported manifest"),
        ("Dockerfile", "unsupported manifest"),
        ("missing.toml", "does not exist"),
    ],
)
async def test_read_dependency_manifest_errors(project: Path, path: str, message: str) -> None:
    result = await _call(create_repo_server(project), "read_dependency_manifest", {"path": path})
    assert result.is_error
    assert message in _text(result)


async def test_read_dependency_manifest_invalid_file(project: Path) -> None:
    (project / "package.json").write_text("{")
    result = await _call(create_repo_server(project), "read_dependency_manifest", {"path": "package.json"})
    assert result.is_error
    assert "invalid JSON" in _text(result)


async def test_component_inventory(project: Path) -> None:
    result = await _call(create_repo_server(project), "component_inventory", {})
    assert not result.is_error
    assert result.structured_content is not None
    names = {c["name"] for c in result.structured_content["components"]}
    assert names == {"demo-api", "demo-web"}
    assert result.structured_content["infrastructure"]["dockerfiles"] == ["Dockerfile"]


async def test_component_inventory_rejects_out_of_range_arguments(project: Path) -> None:
    result = await _call(create_repo_server(project), "component_inventory", {"max_depth": 0})
    assert result.is_error
    assert "max_depth" in _text(result)
    result = await _call(create_repo_server(project), "component_inventory", {"path": "/"})
    assert result.is_error
    assert "outside the workspace" in _text(result)


async def test_check_design_doc_file(project: Path) -> None:
    result = await _call(create_repo_server(project), "check_design_doc_file", {"path": "docs/design.md"})
    assert result.structured_content is not None
    assert result.structured_content["verdict"] == "needs-work"
    assert result.structured_content["open_markers"][0]["line"] == 7
    missing = await _call(create_repo_server(project), "check_design_doc_file", {"path": "docs"})
    assert missing.is_error
    assert "not a file" in _text(missing)
    bad_checklist = await _call(
        create_repo_server(project),
        "check_design_doc_file",
        {"path": "docs/design.md", "checklist": [{"id": "BAD ID", "title": "x", "keywords": ["x"]}]},
    )
    assert bad_checklist.is_error


def test_repo_server_requires_directory(tmp_path: Path) -> None:
    from synapse_x.errors import InputError

    with pytest.raises(InputError):
        create_repo_server(tmp_path / "nope")


# ── synapse-x-review ─────────────────────────────────────────────────────────


async def test_check_design_doc() -> None:
    doc = "# Context\n\n# Goals\n\n# Security\n"
    result = await _call(create_review_server(), "check_design_doc", {"document": doc})
    assert result.structured_content is not None
    statuses = {i["id"]: i["status"] for i in result.structured_content["items"]}
    assert statuses["security"] == "covered"
    assert statuses["testing"] == "missing"


async def test_check_design_doc_errors() -> None:
    empty = await _call(create_review_server(), "check_design_doc", {"document": "   "})
    assert empty.is_error
    assert "document is empty" in _text(empty)
    missing_arg = await _call(create_review_server(), "check_design_doc", {})
    assert missing_arg.is_error


async def test_audit_python_service() -> None:
    code = 'from fastapi import FastAPI\napp = FastAPI()\nSECRET = "not-a-real-secret"\n'
    result = await _call(create_review_server(), "audit_python_service", {"code": code})
    assert result.structured_content is not None
    assert "HARDCODED_SECRETS" in result.structured_content["fixed"]
    no_fix = await _call(create_review_server(), "audit_python_service", {"code": code, "apply_fixes": False})
    assert no_fix.structured_content is not None
    assert no_fix.structured_content["healed_code"] is None


async def test_audit_python_service_errors() -> None:
    too_long = await _call(create_review_server(), "audit_python_service", {"code": "x" * 200_001})
    assert too_long.is_error
    wrong_type = await _call(create_review_server(), "audit_python_service", {"code": 42})
    assert wrong_type.is_error


async def test_plan_system_rule_based_and_llm() -> None:
    result = await _call(create_review_server(), "plan_system", {"prompt": "Build a REST API"})
    assert result.structured_content is not None
    assert result.structured_content["engine"] == "rule-based"
    fallback = await _call(create_review_server(FakeLLM(["nope"])), "plan_system", {"prompt": "Build a REST API"})
    assert fallback.structured_content is not None
    assert fallback.structured_content["notes"]
    short = await _call(create_review_server(), "plan_system", {"prompt": "hi"})
    assert short.is_error


async def test_scaffold_service() -> None:
    result = await _call(create_review_server(), "scaffold_service", {"prompt": "Build a todo API with docker"})
    assert result.structured_content is not None
    files = result.structured_content["files"]
    assert {"main.py", "requirements.txt", "tests/test_main.py", "Dockerfile", ".github/workflows/ci.yml"} <= set(files)
    blank = await _call(create_review_server(), "scaffold_service", {"prompt": "  !  "})
    assert blank.is_error
    assert "at least 3" in _text(blank)
