"""``synapse-x-repo``: read-only tools over one project directory.

Run with ``synapse-x-repo-mcp --root /path/to/project`` (stdio transport). Every path
argument is resolved inside that root; nothing outside it is readable, symlinks are
not followed out of it, and the server makes no network calls.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

from synapse_x import __version__
from synapse_x.design_review import ChecklistItem, DesignReview, review_design_doc
from synapse_x.errors import InputError
from synapse_x.inventory import Inventory, build_inventory
from synapse_x.manifests import SUPPORTED_MANIFESTS, Manifest, manifest_ecosystem, parse_manifest
from synapse_x.sandbox import Workspace
from synapse_x.servers import tool_errors

SERVER_NAME = "synapse-x-repo"
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

RelPath = Annotated[
    str,
    Field(min_length=1, max_length=4096, description="Path relative to the server's root directory ('.' is the root)."),
]


class ManifestReport(BaseModel):
    manifests: list[Manifest]
    total_dependencies: int


def read_manifests(workspace: Workspace, path: str) -> ManifestReport:
    """Parse one manifest file, or every supported manifest directly inside a directory."""
    target = workspace.resolve(path)
    if target.is_file():
        if manifest_ecosystem(target.name) is None:
            raise InputError(f"unsupported manifest '{target.name}'; supported: {SUPPORTED_MANIFESTS}")
        candidates = [target]
    else:
        candidates = sorted(p for p in target.iterdir() if p.is_file() and manifest_ecosystem(p.name) is not None)
        if not candidates:
            raise InputError(f"no supported manifest in '{path}'; supported: {SUPPORTED_MANIFESTS}")
    manifests = [parse_manifest(p.name, workspace.read_text(p), workspace.relative(p)) for p in candidates]
    return ManifestReport(manifests=manifests, total_dependencies=sum(len(m.dependencies) for m in manifests))


def create_repo_server(root: Path) -> MCPServer:
    workspace = Workspace(root)
    server = MCPServer(
        SERVER_NAME,
        version=__version__,
        instructions=(
            "Read-only tools for understanding a software project's structure. "
            "All paths are relative to the configured project root."
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def read_dependency_manifest(path: RelPath = ".") -> ManifestReport:
        """Parse dependency manifests (pyproject.toml, requirements*.txt, package.json, go.mod, Cargo.toml).

        Pass a manifest file, or a directory to parse every supported manifest directly inside it.
        Returns declared dependencies with version constraints and scope (runtime, dev, optional, peer, build).
        """
        with tool_errors():
            return read_manifests(workspace, path)

    @server.tool(annotations=READ_ONLY)
    def component_inventory(
        path: RelPath = ".",
        max_depth: Annotated[int, Field(ge=1, le=20, description="Directory levels to descend below path.")] = 8,
        max_files: Annotated[int, Field(ge=1, le=50_000, description="Stop after scanning this many files.")] = 10_000,
    ) -> Inventory:
        """Inventory a project: components (one per manifest directory), languages, Docker/CI/IaC files.

        Skips VCS, virtualenv, node_modules and build-output directories and never follows symlinks.
        """
        with tool_errors():
            return build_inventory(workspace, path, max_depth=max_depth, max_files=max_files)

    @server.tool(annotations=READ_ONLY)
    def check_design_doc_file(
        path: RelPath,
        checklist: Annotated[
            list[ChecklistItem] | None,
            Field(
                max_length=50, description="Custom checklist; omit to use the built-in 14-item architecture checklist."
            ),
        ] = None,
    ) -> DesignReview:
        """Check a Markdown design document in the project against an architecture-review checklist."""
        with tool_errors():
            target = workspace.resolve(path)
            return review_design_doc(workspace.read_text(target), checklist)

    return server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="synapse-x-repo-mcp", description=__doc__.splitlines()[0] if __doc__ else None
    )
    parser.add_argument(
        "--root",
        default=os.environ.get("SYNAPSE_X_ROOT", "."),
        help="Project directory the tools may read (default: $SYNAPSE_X_ROOT or the current directory).",
    )
    args = parser.parse_args(argv)
    try:
        server = create_repo_server(Path(args.root))
    except InputError as exc:
        parser.error(str(exc))
    server.run("stdio")


if __name__ == "__main__":
    main()
