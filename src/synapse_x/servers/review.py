"""``synapse-x-review``: text-in, JSON-out architecture tools.

None of these tools touch the filesystem. ``plan_system`` calls an LLM only when the
server was started with ``SYNAPSE_X_LLM_PROVIDER=gemini`` (and ``GEMINI_API_KEY``);
otherwise the server makes no network calls at all.
"""

from __future__ import annotations

import argparse
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

from synapse_x import __version__
from synapse_x.audit import MAX_CODE_CHARS, AuditResult, audit_code
from synapse_x.design_review import MAX_DOCUMENT_CHARS, ChecklistItem, DesignReview, review_design_doc
from synapse_x.errors import ConfigError
from synapse_x.llm import LLMClient, llm_from_env
from synapse_x.planning import MAX_PROMPT_CHARS, Plan, plan_system
from synapse_x.scaffold import RouteDefinition, generate_deployment, generate_service
from synapse_x.servers import tool_errors

SERVER_NAME = "synapse-x-review"
PURE = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

Prompt = Annotated[
    str, Field(min_length=3, max_length=MAX_PROMPT_CHARS, description="What to build, in plain language.")
]


class ScaffoldResult(BaseModel):
    plan: Plan
    files: dict[str, str] = Field(description="Relative path -> file content. Nothing is written to disk.")
    routes: list[RouteDefinition]


def create_review_server(llm: LLMClient | None = None) -> MCPServer:
    server = MCPServer(
        SERVER_NAME,
        version=__version__,
        instructions="Architecture review tools: design-doc checklist, Python service audit, planning and scaffolding.",
    )

    @server.tool(annotations=PURE)
    def check_design_doc(
        document: Annotated[
            str, Field(min_length=1, max_length=MAX_DOCUMENT_CHARS, description="Markdown text of the design document.")
        ],
        checklist: Annotated[
            list[ChecklistItem] | None,
            Field(
                max_length=50, description="Custom checklist; omit to use the built-in 14-item architecture checklist."
            ),
        ] = None,
    ) -> DesignReview:
        """Score a design document against an architecture-review checklist.

        Each item is 'covered' (a heading addresses it), 'mentioned' (only body text does) or 'missing'.
        Also lists TODO/TBD/FIXME markers. The check is lexical; it does not judge quality.
        """
        with tool_errors():
            return review_design_doc(document, checklist)

    @server.tool(annotations=PURE)
    def audit_python_service(
        code: Annotated[
            str, Field(min_length=1, max_length=MAX_CODE_CHARS, description="Source of one Python module.")
        ],
        apply_fixes: Annotated[bool, Field(description="Return a fixed copy when automatic fixes exist.")] = True,
    ) -> AuditResult:
        """Audit a Python (FastAPI-style) module: syntax, logging, error handling, input models, CORS,
        rate limiting and hardcoded secrets. Optionally returns a fixed copy that is verified to parse."""
        with tool_errors():
            return audit_code(code, apply_fixes=apply_fixes)

    @server.tool(name="plan_system", annotations=ToolAnnotations(read_only_hint=True, open_world_hint=llm is not None))
    def plan_system_tool(prompt: Prompt) -> Plan:
        """Decompose a build request into a task graph (architecture / backend / deployment tasks).

        Rule-based unless the server was started with an LLM provider; LLM output is schema-checked
        and falls back to the rule-based plan on any failure (see 'notes')."""
        with tool_errors():
            return plan_system(prompt, llm)

    @server.tool(annotations=PURE)
    def scaffold_service(prompt: Prompt) -> ScaffoldResult:
        """Generate a FastAPI service skeleton (module, requirements, smoke test, Dockerfile, CI workflow)
        from a build request, using the rule-based planner. Returns file contents; writes nothing."""
        with tool_errors():
            plan = plan_system(prompt)
            service = generate_service(plan)
            files = dict(service.files)
            files.update(generate_deployment(service.app_name).files)
            return ScaffoldResult(plan=plan, files=files, routes=service.route_definitions)

    return server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="synapse-x-review-mcp", description=__doc__.splitlines()[0] if __doc__ else None
    )
    parser.parse_args(argv)
    try:
        llm = llm_from_env()
    except ConfigError as exc:
        parser.error(str(exc))
    create_review_server(llm).run("stdio")


if __name__ == "__main__":
    main()
