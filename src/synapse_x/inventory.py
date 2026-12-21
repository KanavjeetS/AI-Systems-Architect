"""Build a component inventory of a source tree.

A *component* is a directory holding a dependency manifest (a Python package, a Node
package, a Go module, a Rust crate). The inventory also lists deployment and CI files
and counts source files per language. The walk never follows symlinks, skips vendored
and generated directories, and stops at configurable depth and file limits.
"""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, Field

from synapse_x.errors import InputError
from synapse_x.manifests import Ecosystem, Manifest, manifest_ecosystem, parse_manifest
from synapse_x.sandbox import Workspace

SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".tox",
        ".nox",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        "vendor",
        ".terraform",
        "coverage",
        "htmlcov",
    }
)

LANGUAGES: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".swift": "Swift",
    ".sh": "Shell",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".tf": "Terraform",
}

_DEPLOY_CONFIGS = frozenset(
    {"vercel.json", "netlify.toml", "fly.toml", "render.yaml", "app.yaml", "Procfile", "railway.json"}
)
_COMPOSE_NAMES = frozenset({"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"})
# Python manifests in order of preference when one directory has several.
_PRIMARY_ORDER = ("pyproject.toml", "package.json", "Cargo.toml", "go.mod")


class Component(BaseModel):
    """A buildable unit, identified by its manifest(s)."""

    path: str
    name: str
    ecosystem: Ecosystem
    manifests: list[str]
    runtime_dependencies: int
    dev_dependencies: int


class Infrastructure(BaseModel):
    """Deployment and CI files found in the tree."""

    dockerfiles: list[str] = Field(default_factory=list)
    compose_files: list[str] = Field(default_factory=list)
    ci_workflows: list[str] = Field(default_factory=list)
    terraform_files: list[str] = Field(default_factory=list)
    deploy_configs: list[str] = Field(default_factory=list)


class Inventory(BaseModel):
    """Result of :func:`build_inventory`."""

    root: str
    files_scanned: int
    truncated: bool = Field(description="True when max_files stopped the walk early.")
    languages: dict[str, int] = Field(description="Source file count per language, largest first.")
    components: list[Component]
    infrastructure: Infrastructure
    warnings: list[str]


def build_inventory(workspace: Workspace, path: str = ".", max_depth: int = 8, max_files: int = 10_000) -> Inventory:
    """Walk ``path`` inside ``workspace`` and summarise what it contains."""
    if not 1 <= max_depth <= 20:
        raise InputError("max_depth must be between 1 and 20")
    if not 1 <= max_files <= 50_000:
        raise InputError("max_files must be between 1 and 50000")
    start = workspace.resolve(path)
    if not start.is_dir():
        raise InputError(f"not a directory: {path}")

    languages: Counter[str] = Counter()
    infra = Infrastructure()
    manifests_by_dir: dict[tuple[str, Ecosystem], list[Manifest]] = {}
    warnings: list[str] = []
    scanned = 0
    truncated = False

    for dirpath, dirnames, filenames in os.walk(start, followlinks=False):
        current = Path(dirpath)
        depth = len(current.relative_to(start).parts)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in SKIP_DIRS
            and (not d.startswith(".") or d == ".github")
            and not (current / d).is_symlink()
            and depth < max_depth
        )
        for filename in sorted(filenames):
            file_path = current / filename
            if file_path.is_symlink():
                continue
            if scanned >= max_files:
                truncated = True
                break
            scanned += 1
            rel = workspace.relative(file_path)
            _classify_infra(filename, rel, infra)
            language = LANGUAGES.get(file_path.suffix.lower())
            if language:
                languages[language] += 1
            ecosystem = manifest_ecosystem(filename)
            if ecosystem is not None:
                try:
                    manifest = parse_manifest(filename, workspace.read_text(file_path), rel)
                except InputError as exc:
                    warnings.append(str(exc))
                    continue
                key = (workspace.relative(current), ecosystem)
                manifests_by_dir.setdefault(key, []).append(manifest)
        if truncated:
            warnings.append(f"stopped after {max_files} files; raise max_files to scan more")
            break

    components = [_component(directory, eco, found) for (directory, eco), found in sorted(manifests_by_dir.items())]
    return Inventory(
        root=workspace.relative(start),
        files_scanned=scanned,
        truncated=truncated,
        languages=dict(languages.most_common()),
        components=components,
        infrastructure=infra,
        warnings=warnings,
    )


def _classify_infra(filename: str, rel: str, infra: Infrastructure) -> None:
    lower = filename.lower()
    if filename == "Dockerfile" or lower.endswith(".dockerfile") or lower.startswith("dockerfile."):
        infra.dockerfiles.append(rel)
    elif filename in _COMPOSE_NAMES:
        infra.compose_files.append(rel)
    elif lower.endswith((".yml", ".yaml")) and (
        rel.startswith(".github/workflows/") or "/.github/workflows/" in rel or filename == ".gitlab-ci.yml"
    ):
        infra.ci_workflows.append(rel)
    elif lower.endswith(".tf"):
        infra.terraform_files.append(rel)
    elif filename in _DEPLOY_CONFIGS:
        infra.deploy_configs.append(rel)


def _component(directory: str, ecosystem: Ecosystem, manifests: list[Manifest]) -> Component:
    def rank(m: Manifest) -> int:
        return _PRIMARY_ORDER.index(m.kind) if m.kind in _PRIMARY_ORDER else len(_PRIMARY_ORDER)

    ordered = sorted(manifests, key=rank)
    name = next((m.project_name for m in ordered if m.project_name), None)
    runtime = {d.name.lower() for m in ordered for d in m.dependencies if d.scope == "runtime"}
    dev = {d.name.lower() for m in ordered for d in m.dependencies if d.scope == "dev"}
    return Component(
        path=directory,
        name=name or (Path(directory).name if directory != "." else "(root)"),
        ecosystem=ecosystem,
        manifests=[m.path for m in ordered],
        runtime_dependencies=len(runtime),
        dev_dependencies=len(dev),
    )
