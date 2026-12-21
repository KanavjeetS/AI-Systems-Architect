from __future__ import annotations

import os
from pathlib import Path

import pytest

from synapse_x.errors import InputError
from synapse_x.sandbox import Workspace


def test_root_must_be_a_directory(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="not a directory"):
        Workspace(tmp_path / "missing")


def test_resolves_relative_paths_inside_root(workspace: Workspace) -> None:
    assert workspace.resolve("pyproject.toml") == workspace.root / "pyproject.toml"
    assert workspace.relative(workspace.resolve(".")) == "."
    assert workspace.relative(workspace.resolve("web/package.json")) == "web/package.json"


@pytest.mark.parametrize("path", ["..", "../etc/passwd", "web/../../x", "/etc/passwd"])
def test_rejects_paths_outside_root(workspace: Workspace, path: str) -> None:
    with pytest.raises(InputError, match="outside the workspace"):
        workspace.resolve(path)


def test_absolute_path_inside_root_is_allowed(workspace: Workspace) -> None:
    assert workspace.resolve(str(workspace.root / "Dockerfile")).name == "Dockerfile"


def test_rejects_symlink_escaping_root(workspace: Workspace, tmp_path_factory: pytest.TempPathFactory) -> None:
    outside = tmp_path_factory.mktemp("outside") / "secret.txt"
    outside.write_text("secret")
    os.symlink(outside, workspace.root / "link.txt")
    with pytest.raises(InputError, match="outside the workspace"):
        workspace.resolve("link.txt")


def test_rejects_nul_and_missing(workspace: Workspace) -> None:
    with pytest.raises(InputError, match="NUL"):
        workspace.resolve("a\x00b")
    with pytest.raises(InputError, match="does not exist"):
        workspace.resolve("nope.txt")


def test_read_text_limits(workspace: Workspace) -> None:
    big = workspace.root / "big.txt"
    big.write_text("x" * 100)
    with pytest.raises(InputError, match="too large"):
        workspace.read_text(big, max_bytes=10)
    with pytest.raises(InputError, match="not a file"):
        workspace.read_text(workspace.root / "web")
    binary = workspace.root / "blob.bin"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(InputError, match="UTF-8"):
        workspace.read_text(binary)
