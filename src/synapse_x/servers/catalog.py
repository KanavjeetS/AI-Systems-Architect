"""Describe the MCP servers and their tools (used by the HTTP API's /mcp/servers)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from synapse_x.servers.repo import SERVER_NAME as REPO_NAME
from synapse_x.servers.repo import create_repo_server
from synapse_x.servers.review import SERVER_NAME as REVIEW_NAME
from synapse_x.servers.review import create_review_server


class ToolInfo(BaseModel):
    name: str
    description: str


class ServerInfo(BaseModel):
    name: str
    command: str
    transport: str = "stdio"
    tools: list[ToolInfo]


async def describe_servers() -> list[ServerInfo]:
    """List each server's tools by asking the real server objects."""
    servers = [
        (REPO_NAME, "synapse-x-repo-mcp --root <project-dir>", create_repo_server(Path("."))),
        (REVIEW_NAME, "synapse-x-review-mcp", create_review_server()),
    ]
    result: list[ServerInfo] = []
    for name, command, server in servers:
        tools = await server.list_tools()
        result.append(
            ServerInfo(
                name=name,
                command=command,
                tools=[ToolInfo(name=t.name, description=(t.description or "").split("\n")[0]) for t in tools],
            )
        )
    return result
