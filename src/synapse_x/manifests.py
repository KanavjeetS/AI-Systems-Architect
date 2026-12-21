"""Parse dependency manifests into one uniform shape.

Supported: ``pyproject.toml`` (PEP 621, PEP 735 groups, Poetry), ``requirements*.txt``,
``package.json``, ``go.mod`` and ``Cargo.toml``. Parsing is purely local: nothing is
resolved against a package index.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from packaging.requirements import InvalidRequirement, Requirement
from pydantic import BaseModel, Field

from synapse_x.errors import InputError

Ecosystem = Literal["python", "node", "go", "rust"]
Scope = Literal["runtime", "dev", "optional", "peer", "build"]

_REQUIREMENTS_RE = re.compile(r"^requirements([-_.][\w.-]*)?\.txt$|^[\w.-]*requirements\.txt$")
_EXACT_NAMES: dict[str, Ecosystem] = {
    "pyproject.toml": "python",
    "package.json": "node",
    "go.mod": "go",
    "Cargo.toml": "rust",
}

SUPPORTED_MANIFESTS = "pyproject.toml, requirements*.txt, package.json, go.mod, Cargo.toml"


class Dependency(BaseModel):
    """One declared dependency."""

    name: str
    specifier: str = Field(description="Version constraint as declared; empty when unconstrained.")
    scope: Scope
    group: str | None = Field(default=None, description="Extra, dependency group or similar sub-grouping.")


class Manifest(BaseModel):
    """A parsed manifest file."""

    path: str = Field(description="Path relative to the workspace root.")
    kind: str = Field(description="Manifest file type, e.g. 'pyproject.toml'.")
    ecosystem: Ecosystem
    project_name: str | None
    dependencies: list[Dependency]
    warnings: list[str] = Field(default_factory=list)


def manifest_ecosystem(filename: str) -> Ecosystem | None:
    """Return the ecosystem for a supported manifest filename, else ``None``."""
    if filename in _EXACT_NAMES:
        return _EXACT_NAMES[filename]
    if _REQUIREMENTS_RE.match(filename):
        return "python"
    return None


def parse_manifest(filename: str, text: str, path: str) -> Manifest:
    """Parse ``text`` as the manifest type implied by ``filename``."""
    if filename == "pyproject.toml":
        return _parse_pyproject(text, path)
    if filename == "package.json":
        return _parse_package_json(text, path)
    if filename == "go.mod":
        return _parse_go_mod(text, path)
    if filename == "Cargo.toml":
        return _parse_cargo(text, path)
    if _REQUIREMENTS_RE.match(filename):
        return _parse_requirements(text, path)
    raise InputError(f"unsupported manifest '{filename}'; supported: {SUPPORTED_MANIFESTS}")


# ── Python ───────────────────────────────────────────────────────────────────


def _pep508(spec: str, scope: Scope, group: str | None, warnings: list[str]) -> Dependency | None:
    try:
        req = Requirement(spec)
    except InvalidRequirement:
        warnings.append(f"unparseable requirement: {spec!r}")
        return None
    specifier = str(req.specifier) if req.specifier else (req.url or "")
    return Dependency(name=req.name, specifier=specifier, scope=scope, group=group)


def _load_toml(text: str, path: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{path}: invalid TOML: {exc}") from exc


def _string_list(value: object, where: str, warnings: list[str]) -> list[str]:
    if not isinstance(value, list):
        warnings.append(f"{where} is not a list; ignored")
        return []
    items: list[str] = []
    for item in value:
        if isinstance(item, str):
            items.append(item)
        elif not (isinstance(item, dict) and "include-group" in item):
            warnings.append(f"{where} has a non-string entry; ignored")
    return items


def _parse_pyproject(text: str, path: str) -> Manifest:
    data = _load_toml(text, path)
    warnings: list[str] = []
    deps: list[Dependency] = []

    def add(specs: Iterable[str], scope: Scope, group: str | None) -> None:
        for spec in specs:
            dep = _pep508(spec, scope, group, warnings)
            if dep is not None:
                deps.append(dep)

    project = data.get("project", {})
    if not isinstance(project, dict):
        project = {}
    add(_string_list(project.get("dependencies", []), "project.dependencies", warnings), "runtime", None)
    optional = project.get("optional-dependencies", {})
    if isinstance(optional, dict):
        for extra, specs in optional.items():
            add(_string_list(specs, f"optional-dependencies.{extra}", warnings), "optional", str(extra))

    groups = data.get("dependency-groups", {})
    if isinstance(groups, dict):
        for group, specs in groups.items():
            add(_string_list(specs, f"dependency-groups.{group}", warnings), "dev", str(group))

    build = data.get("build-system", {})
    if isinstance(build, dict):
        add(_string_list(build.get("requires", []), "build-system.requires", warnings), "build", None)

    poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
    if isinstance(poetry, dict):
        deps.extend(_poetry_table(poetry.get("dependencies", {}), "runtime", None))
        poetry_groups = poetry.get("group", {})
        if isinstance(poetry_groups, dict):
            for group, table in poetry_groups.items():
                if isinstance(table, dict):
                    deps.extend(_poetry_table(table.get("dependencies", {}), "dev", str(group)))

    name = project.get("name") or (poetry.get("name") if isinstance(poetry, dict) else None)
    return Manifest(
        path=path,
        kind="pyproject.toml",
        ecosystem="python",
        project_name=str(name) if name else None,
        dependencies=deps,
        warnings=warnings,
    )


def _poetry_table(table: object, scope: Scope, group: str | None) -> list[Dependency]:
    if not isinstance(table, dict):
        return []
    deps: list[Dependency] = []
    for name, spec in table.items():
        if name == "python":
            continue
        deps.append(Dependency(name=str(name), specifier=_table_spec(spec), scope=scope, group=group))
    return deps


def _table_spec(spec: object) -> str:
    """Render a TOML dependency value (string or inline table) as a constraint string."""
    if isinstance(spec, str):
        return spec
    if isinstance(spec, Mapping):
        if "version" in spec:
            return str(spec["version"])
        for key in ("path", "git", "url"):
            if key in spec:
                return f"{key}:{spec[key]}"
        if spec.get("workspace") is True:
            return "workspace"
    return ""


def _parse_requirements(text: str, path: str) -> Manifest:
    warnings: list[str] = []
    deps: list[Dependency] = []
    logical_lines: list[tuple[int, str]] = []
    buffer, start = "", 0
    for number, raw in enumerate(text.splitlines(), start=1):
        if not buffer:
            start = number
        line = raw.rstrip()
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        logical_lines.append((start, buffer + line))
        buffer = ""
    if buffer:
        logical_lines.append((start, buffer))

    for number, line in logical_lines:
        content = re.sub(r"(^|\s)#.*$", "", line).strip()
        if not content:
            continue
        if content.startswith(("-r", "--requirement", "-c", "--constraint")):
            warnings.append(f"line {number}: includes another file ({content}); not followed")
            continue
        if content.startswith(("-e", "--editable")):
            warnings.append(f"line {number}: editable install ({content}); skipped")
            continue
        if content.startswith("-"):
            continue  # pip options such as --index-url apply to the whole file
        # pip allows per-requirement options after the spec; drop them.
        content = re.split(r"\s--?\w", content, maxsplit=1)[0].strip()
        dep = _pep508(content, "runtime", None, warnings)
        if dep is None:
            warnings[-1] = f"line {number}: {warnings[-1]}"
        else:
            deps.append(dep)
    return Manifest(
        path=path,
        kind="requirements.txt",
        ecosystem="python",
        project_name=None,
        dependencies=deps,
        warnings=warnings,
    )


# ── Node ─────────────────────────────────────────────────────────────────────

_NODE_SECTIONS: tuple[tuple[str, Scope], ...] = (
    ("dependencies", "runtime"),
    ("devDependencies", "dev"),
    ("peerDependencies", "peer"),
    ("optionalDependencies", "optional"),
)


def _parse_package_json(text: str, path: str) -> Manifest:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise InputError(f"{path}: expected a JSON object at the top level")
    warnings: list[str] = []
    deps: list[Dependency] = []
    for section, scope in _NODE_SECTIONS:
        table = data.get(section, {})
        if not isinstance(table, dict):
            warnings.append(f"{section} is not an object; ignored")
            continue
        for name, spec in table.items():
            if not isinstance(spec, str):
                warnings.append(f"{section}.{name} has a non-string version; ignored")
                continue
            deps.append(Dependency(name=str(name), specifier=spec, scope=scope))
    name = data.get("name")
    return Manifest(
        path=path,
        kind="package.json",
        ecosystem="node",
        project_name=name if isinstance(name, str) else None,
        dependencies=deps,
        warnings=warnings,
    )


# ── Go ───────────────────────────────────────────────────────────────────────

_GO_REQ_RE = re.compile(r"^(?P<mod>\S+)\s+(?P<ver>v\S+)(?P<rest>.*)$")


def _parse_go_mod(text: str, path: str) -> Manifest:
    warnings: list[str] = []
    deps: list[Dependency] = []
    module: str | None = None
    in_block = False
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("module "):
            module = line.split(None, 1)[1].strip().strip('"')
            continue
        if line.startswith("require ("):
            in_block = True
            continue
        if in_block and line == ")":
            in_block = False
            continue
        entry: str | None = None
        if in_block:
            entry = line
        elif line.startswith("require "):
            entry = line[len("require ") :].strip()
        if entry is None:
            continue
        match = _GO_REQ_RE.match(entry)
        if match is None:
            warnings.append(f"line {number}: unparseable require: {entry!r}")
            continue
        group = "indirect" if "// indirect" in match["rest"] else None
        deps.append(Dependency(name=match["mod"], specifier=match["ver"], scope="runtime", group=group))
    return Manifest(
        path=path,
        kind="go.mod",
        ecosystem="go",
        project_name=module,
        dependencies=deps,
        warnings=warnings,
    )


# ── Rust ─────────────────────────────────────────────────────────────────────

_CARGO_SECTIONS: tuple[tuple[str, Scope], ...] = (
    ("dependencies", "runtime"),
    ("dev-dependencies", "dev"),
    ("build-dependencies", "build"),
)


def _parse_cargo(text: str, path: str) -> Manifest:
    data = _load_toml(text, path)
    deps: list[Dependency] = []
    for section, scope in _CARGO_SECTIONS:
        table = data.get(section, {})
        if isinstance(table, dict):
            for name, spec in table.items():
                deps.append(Dependency(name=str(name), specifier=_table_spec(spec), scope=scope))
    package = data.get("package", {})
    name = package.get("name") if isinstance(package, dict) else None
    return Manifest(
        path=path,
        kind="Cargo.toml",
        ecosystem="rust",
        project_name=str(name) if name else None,
        dependencies=deps,
    )
