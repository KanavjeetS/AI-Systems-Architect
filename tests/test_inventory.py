from __future__ import annotations

import os
from pathlib import Path

import pytest

from synapse_x.errors import InputError
from synapse_x.inventory import build_inventory
from synapse_x.sandbox import Workspace


def test_inventory_finds_components_languages_and_infra(workspace: Workspace) -> None:
    inv = build_inventory(workspace)
    assert inv.root == "."
    assert not inv.truncated
    components = {(c.path, c.ecosystem): c for c in inv.components}
    assert components[(".", "python")].name == "demo-api"
    assert components[(".", "python")].runtime_dependencies == 2
    assert components[(".", "python")].dev_dependencies == 2
    assert components[("web", "node")].name == "demo-web"
    assert inv.languages == {"Python": 2, "TypeScript": 1}  # node_modules skipped
    assert inv.infrastructure.dockerfiles == ["Dockerfile"]
    assert inv.infrastructure.ci_workflows == [".github/workflows/ci.yml"]


def test_inventory_merges_python_manifests_in_one_directory(workspace: Workspace) -> None:
    (workspace.root / "requirements.txt").write_text("fastapi\nrich\n")
    inv = build_inventory(workspace)
    root = next(c for c in inv.components if c.path == "." and c.ecosystem == "python")
    assert root.manifests == ["pyproject.toml", "requirements.txt"]
    assert root.runtime_dependencies == 3  # fastapi, httpx, rich (deduplicated)


def test_inventory_limits(workspace: Workspace) -> None:
    inv = build_inventory(workspace, max_files=2)
    assert inv.truncated
    assert inv.files_scanned == 2
    assert any("stopped after 2 files" in w for w in inv.warnings)

    shallow = build_inventory(workspace, max_depth=1)
    assert "Python" not in shallow.languages  # src/demo is two levels down


def test_inventory_subdirectory_and_errors(workspace: Workspace) -> None:
    inv = build_inventory(workspace, "web")
    assert inv.root == "web"
    assert [c.name for c in inv.components] == ["demo-web"]
    with pytest.raises(InputError, match="not a directory"):
        build_inventory(workspace, "Dockerfile")
    with pytest.raises(InputError, match="max_depth"):
        build_inventory(workspace, max_depth=0)
    with pytest.raises(InputError, match="max_files"):
        build_inventory(workspace, max_files=0)


def test_inventory_reports_broken_manifest_and_skips_symlinks(
    workspace: Workspace, tmp_path_factory: pytest.TempPathFactory
) -> None:
    (workspace.root / "web" / "package.json").write_text("{not json")
    outside = tmp_path_factory.mktemp("outside")
    (outside / "package.json").write_text('{"name": "leak"}')
    os.symlink(outside, workspace.root / "linked")
    inv = build_inventory(workspace)
    assert any("invalid JSON" in w for w in inv.warnings)
    assert all(c.name != "leak" for c in inv.components)


def test_inventory_classifies_infra_files(tmp_path: Path) -> None:
    for name in ["compose.yaml", "main.tf", "vercel.json", "api.dockerfile"]:
        (tmp_path / name).write_text("")
    inv = build_inventory(Workspace(tmp_path))
    assert inv.infrastructure.compose_files == ["compose.yaml"]
    assert inv.infrastructure.terraform_files == ["main.tf"]
    assert inv.infrastructure.deploy_configs == ["vercel.json"]
    assert inv.infrastructure.dockerfiles == ["api.dockerfile"]
    assert inv.components == []
