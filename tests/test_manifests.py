from __future__ import annotations

import pytest

from synapse_x.errors import InputError
from synapse_x.manifests import manifest_ecosystem, parse_manifest
from tests.conftest import PACKAGE_JSON, PYPROJECT


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("pyproject.toml", "python"),
        ("requirements.txt", "python"),
        ("requirements-dev.txt", "python"),
        ("dev-requirements.txt", "python"),
        ("package.json", "node"),
        ("go.mod", "go"),
        ("Cargo.toml", "rust"),
        ("setup.cfg", None),
        ("README.md", None),
    ],
)
def test_manifest_ecosystem(name: str, expected: str | None) -> None:
    assert manifest_ecosystem(name) == expected


def test_pyproject_scopes() -> None:
    m = parse_manifest("pyproject.toml", PYPROJECT, "pyproject.toml")
    assert m.project_name == "demo-api"
    by_name = {d.name: d for d in m.dependencies}
    assert by_name["fastapi"].specifier == ">=0.110"
    assert by_name["fastapi"].scope == "runtime"
    assert by_name["httpx"].specifier == ""
    assert (by_name["psycopg"].scope, by_name["psycopg"].group) == ("optional", "postgres")
    assert (by_name["pytest"].scope, by_name["pytest"].group) == ("dev", "dev")
    assert by_name["hatchling"].scope == "build"
    assert m.warnings == []


def test_pyproject_poetry_and_bad_entries() -> None:
    text = """
[project]
dependencies = ["ok>=1", "not a valid ===spec"]
[tool.poetry]
name = "poetic"
[tool.poetry.dependencies]
python = "^3.11"
requests = "^2.31"
local = {path = "../local"}
[tool.poetry.group.test.dependencies]
pytest = {version = "^8"}
"""
    m = parse_manifest("pyproject.toml", text, "pyproject.toml")
    deps = {d.name: d for d in m.dependencies}
    assert "python" not in deps
    assert deps["requests"].specifier == "^2.31"
    assert deps["local"].specifier == "path:../local"
    assert (deps["pytest"].scope, deps["pytest"].group, deps["pytest"].specifier) == ("dev", "test", "^8")
    assert any("unparseable" in w for w in m.warnings)


def test_invalid_toml_is_an_input_error() -> None:
    with pytest.raises(InputError, match="invalid TOML"):
        parse_manifest("pyproject.toml", "[project\nname=", "pyproject.toml")


def test_requirements_txt() -> None:
    text = (
        "# comment\n"
        "fastapi>=0.110  # web\n"
        "uvicorn[standard]==0.30.1 \\\n"
        "    --hash=sha256:abc\n"
        "-r base.txt\n"
        "-e .\n"
        "--index-url https://example.invalid/simple\n"
        "pkg @ https://example.invalid/pkg.whl\n"
        "!!!\n"
    )
    m = parse_manifest("requirements.txt", text, "requirements.txt")
    deps = {d.name: d.specifier for d in m.dependencies}
    assert deps == {"fastapi": ">=0.110", "uvicorn": "==0.30.1", "pkg": "https://example.invalid/pkg.whl"}
    assert any("includes another file" in w for w in m.warnings)
    assert any("editable" in w for w in m.warnings)
    assert any(w.startswith("line 9:") for w in m.warnings)


def test_package_json() -> None:
    m = parse_manifest("package.json", PACKAGE_JSON, "web/package.json")
    assert m.project_name == "demo-web"
    scopes = {d.name: d.scope for d in m.dependencies}
    assert scopes == {"react": "runtime", "react-dom": "runtime", "vite": "dev"}


def test_package_json_errors() -> None:
    with pytest.raises(InputError, match="invalid JSON"):
        parse_manifest("package.json", "{", "package.json")
    with pytest.raises(InputError, match="JSON object"):
        parse_manifest("package.json", "[]", "package.json")
    m = parse_manifest("package.json", '{"dependencies": [], "devDependencies": {"x": 1}}', "package.json")
    assert m.dependencies == []
    assert len(m.warnings) == 2


def test_go_mod() -> None:
    text = """module example.com/svc

go 1.22

require github.com/single/dep v1.2.3

require (
\tgithub.com/a/b v0.1.0
\tgolang.org/x/text v0.14.0 // indirect
\tbroken
)
"""
    m = parse_manifest("go.mod", text, "go.mod")
    assert m.project_name == "example.com/svc"
    deps = {d.name: (d.specifier, d.group) for d in m.dependencies}
    assert deps == {
        "github.com/single/dep": ("v1.2.3", None),
        "github.com/a/b": ("v0.1.0", None),
        "golang.org/x/text": ("v0.14.0", "indirect"),
    }
    assert len(m.warnings) == 1


def test_cargo_toml() -> None:
    text = """
[package]
name = "crate"
[dependencies]
serde = { version = "1", features = ["derive"] }
tokio = "1.38"
local = { path = "../local" }
[dev-dependencies]
proptest = "1"
[build-dependencies]
cc = "1"
"""
    m = parse_manifest("Cargo.toml", text, "Cargo.toml")
    deps = {d.name: (d.specifier, d.scope) for d in m.dependencies}
    assert deps["serde"] == ("1", "runtime")
    assert deps["local"] == ("path:../local", "runtime")
    assert deps["proptest"] == ("1", "dev")
    assert deps["cc"] == ("1", "build")


def test_unsupported_manifest() -> None:
    with pytest.raises(InputError, match="unsupported manifest"):
        parse_manifest("setup.py", "", "setup.py")
