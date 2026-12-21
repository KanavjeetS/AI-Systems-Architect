"""The SYNAPSE-X MCP servers.

* ``synapse-x-repo``   — read-only inspection of a project directory (sandboxed to one root).
* ``synapse-x-review`` — pure text tools: design-doc review, code audit, planning, scaffolding.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from mcp.server.mcpserver.exceptions import ToolError

from synapse_x.errors import InputError


@contextmanager
def tool_errors() -> Iterator[None]:
    """Report caller mistakes as MCP tool errors the model can read and act on."""
    try:
        yield
    except InputError as exc:
        raise ToolError(str(exc)) from exc
