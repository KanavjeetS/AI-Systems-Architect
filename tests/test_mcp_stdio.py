"""Integration: start each server as a subprocess and talk to it over stdio with the SDK client."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in {"SYNAPSE_X_LLM_PROVIDER", "GEMINI_API_KEY"}}
    env["PYTHONUNBUFFERED"] = "1"
    return env


async def test_repo_server_over_stdio(project: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "synapse_x.servers.repo", "--root", str(project)],
        env=_env(),
    )
    async with Client(params) as client:
        assert client.server_info is not None
        assert client.server_info.name == "synapse-x-repo"
        names = {t.name for t in (await client.list_tools()).tools}
        assert names == {"read_dependency_manifest", "component_inventory", "check_design_doc_file"}

        manifest = await client.call_tool("read_dependency_manifest", {"path": "web"})
        assert not manifest.is_error
        assert manifest.structured_content is not None
        assert manifest.structured_content["manifests"][0]["ecosystem"] == "node"

        escape = await client.call_tool("read_dependency_manifest", {"path": "../.."})
        assert escape.is_error


async def test_review_server_over_stdio() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "synapse_x.servers.review"], env=_env())
    async with Client(params) as client:
        assert client.server_info is not None
        assert client.server_info.name == "synapse-x-review"
        review = await client.call_tool("check_design_doc", {"document": "# Architecture\n\n# Risks\n"})
        assert review.structured_content is not None
        assert review.structured_content["verdict"] == "needs-work"
        plan = await client.call_tool("plan_system", {"prompt": "Deploy it with docker"})
        assert plan.structured_content is not None
        assert plan.structured_content["categories"] == ["deployment"]
