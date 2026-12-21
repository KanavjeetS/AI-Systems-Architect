"""HTTP API for the pipeline and the dashboards.

Endpoints: ``GET /health``, ``POST /build``, ``GET /logs``, ``GET /mcp/servers`` and the
static dashboard at ``/``. Run with ``uvicorn synapse_x.api:app``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from synapse_x import __version__
from synapse_x.llm import LLMClient, llm_from_env
from synapse_x.pipeline import run_pipeline
from synapse_x.planning import MAX_PROMPT_CHARS
from synapse_x.runlog import Level, LogEntry, RunLog
from synapse_x.servers.catalog import ServerInfo, describe_servers

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


class BuildRequest(BaseModel):
    prompt: str = Field(
        min_length=3,
        max_length=MAX_PROMPT_CHARS,
        description="Natural-language description of the service to scaffold.",
        json_schema_extra={"examples": ["Build a todo API with authentication and Docker deployment"]},
    )


class HealthResponse(BaseModel):
    status: str = "healthy"
    service: str = "synapse-x"
    version: str = __version__
    llm: str = Field(description="LLM provider in use for planning, or 'none'.")


def create_app(llm: LLMClient | None = None, cors_origins: list[str] | None = None) -> FastAPI:
    log = RunLog()
    origins = cors_origins if cors_origins is not None else _env_origins()
    app = FastAPI(
        title="SYNAPSE-X",
        description="Plan, scaffold and audit a FastAPI service from a prompt; list the SYNAPSE-X MCP servers.",
        version=__version__,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health", tags=["System"])
    def health() -> HealthResponse:
        return HealthResponse(llm=llm.name if llm else "none")

    @app.get("/mcp/servers", tags=["MCP"])
    async def mcp_servers() -> list[ServerInfo]:
        """The MCP servers this package ships and the tools each one exposes."""
        return await describe_servers()

    @app.post("/build", tags=["Pipeline"])
    def build(request: BuildRequest) -> dict[str, Any]:
        """Plan -> scaffold -> deployment files -> audit. Returns the generated files; writes nothing."""
        return run_pipeline(request.prompt, log, llm)

    @app.get("/logs", tags=["Observability"])
    def logs(
        agent: Annotated[str | None, Query(max_length=64)] = None,
        level: Level | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
    ) -> list[LogEntry]:
        """Recent pipeline events, newest first (in-memory, capped at 1000)."""
        return log.query(agent=agent, level=level, limit=limit)

    return app


def _env_origins() -> list[str]:
    raw = os.environ.get("SYNAPSE_X_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [o.strip() for o in raw.split(",") if o.strip()]


app = create_app(llm=llm_from_env())
