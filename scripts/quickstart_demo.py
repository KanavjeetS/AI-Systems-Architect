"""Quickstart check: start both MCP servers over stdio and call one tool on each.

Run with ``uv run python scripts/quickstart_demo.py``. Exits non-zero on any failure.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent


async def main() -> None:
    repo = StdioServerParameters(command=sys.executable, args=["-m", "synapse_x.servers.repo", "--root", str(ROOT)])
    async with Client(repo) as client:
        tools = [t.name for t in (await client.list_tools()).tools]
        print(f"synapse-x-repo tools: {', '.join(tools)}")
        result = await client.call_tool("component_inventory", {"path": "."})
        if result.is_error or result.structured_content is None:
            raise SystemExit(f"component_inventory failed: {result.content}")
        inventory = result.structured_content
        summary = [(c["path"], c["ecosystem"], c["name"]) for c in inventory["components"]]
        print("components:", json.dumps(summary))
        print("languages:", json.dumps(inventory["languages"]))

    review = StdioServerParameters(command=sys.executable, args=["-m", "synapse_x.servers.review"])
    async with Client(review) as client:
        doc = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
        result = await client.call_tool("check_design_doc", {"document": doc})
        if result.is_error or result.structured_content is None:
            raise SystemExit(f"check_design_doc failed: {result.content}")
        report = result.structured_content
        print(
            f"docs/ARCHITECTURE.md: score {report['score']}/100, verdict {report['verdict']}, missing {report['missing']}"
        )


if __name__ == "__main__":
    anyio.run(main)
