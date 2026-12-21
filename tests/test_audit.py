from __future__ import annotations

import ast

import pytest

from synapse_x.audit import audit_code, detect_issues, ensure_import, tidy_imports
from synapse_x.errors import InputError

BARE_SERVICE = '''"""Bare service."""
from fastapi import FastAPI

app = FastAPI()


@app.get("/")
async def root() -> dict[str, str]:
    return {"ok": "yes"}
'''


def ids(code: str) -> set[str]:
    return {i.id for i in detect_issues(code)}


def test_detects_missing_basics() -> None:
    assert ids(BARE_SERVICE) == {
        "MISSING_LOGGING",
        "NO_ERROR_HANDLING",
        "NO_INPUT_VALIDATION",
        "NO_CORS",
        "NO_RATE_LIMITING",
    }


def test_syntax_error_is_reported_and_not_fixed() -> None:
    result = audit_code("def broken(:\n    pass\n")
    assert [i.id for i in result.issues] == ["SYNTAX_ERROR"]
    assert result.issues[0].line == 1
    assert result.healed_code is None
    assert result.notes == ["the module does not parse, so no fixes were attempted"]


def test_fixes_produce_parseable_code_with_sorted_imports() -> None:
    result = audit_code(BARE_SERVICE)
    assert set(result.fixed) == {"MISSING_LOGGING", "NO_ERROR_HANDLING", "NO_CORS"}
    assert set(result.advisory) == {"NO_INPUT_VALIDATION", "NO_RATE_LIMITING"}
    assert result.healed_code is not None
    ast.parse(result.healed_code)
    assert result.healed_code.startswith(
        '"""Bare service."""\nimport logging\nimport os\n\nfrom fastapi import FastAPI, Request\n'
    )
    assert "detail" not in result.healed_code  # the generated handler must not leak exception text
    assert ids(result.healed_code) == {"NO_INPUT_VALIDATION", "NO_RATE_LIMITING"}


def test_secret_fix_respects_future_import() -> None:
    # Regression: the old healer prepended "import os" above `from __future__ import ...`,
    # which is a SyntaxError.
    code = '"""Doc."""\nfrom __future__ import annotations\n\nAPI_KEY = "sk-test-not-real"\ndb_password = \'hunter2\'\n'
    result = audit_code(code)
    assert "HARDCODED_SECRETS" in result.fixed
    assert result.healed_code is not None
    ast.parse(result.healed_code)
    assert 'API_KEY = os.environ.get("API_KEY", "")' in result.healed_code
    assert 'db_password = os.environ.get("DB_PASSWORD", "")' in result.healed_code
    lines = result.healed_code.splitlines()
    assert lines.index("from __future__ import annotations") < lines.index("import os")


def test_hardcoded_secret_line_number() -> None:
    issue = next(i for i in detect_issues('x = 1\ntoken = "abc"\n') if i.id == "HARDCODED_SECRETS")
    assert issue.line == 2


def test_fix_skipped_without_app() -> None:
    result = audit_code("import logging\nlogger = logging.getLogger()\n")
    assert "NO_ERROR_HANDLING" not in result.fixed
    assert any("NO_ERROR_HANDLING: automatic fix skipped" in n for n in result.notes)


def test_apply_fixes_false() -> None:
    result = audit_code(BARE_SERVICE, apply_fixes=False)
    assert result.healed_code is None
    assert result.fixed == []
    assert len(result.advisory) == 5


@pytest.mark.parametrize(("code", "message"), [("", "empty"), (" \n", "empty"), ("x" * 200_001, "too long")])
def test_input_errors(code: str, message: str) -> None:
    with pytest.raises(InputError, match=message):
        audit_code(code)


def test_ensure_import_is_idempotent() -> None:
    code = "import os\n\nx = 1\n"
    assert ensure_import(code, "import os") == code
    assert ensure_import(code, "import sys").startswith("import os\nimport sys\n")


def test_tidy_imports_leaves_complex_blocks_alone() -> None:
    multi = "from a import (\n    b,\n)\nimport os\n"
    assert tidy_imports(multi) == multi
    relative = "from . import x\nimport os\n"
    assert tidy_imports(relative) == relative
    single = "import os\n"
    assert tidy_imports(single) == single
    merged = tidy_imports("from typing import cast\nimport sys\nfrom typing import Any\nimport fastapi\n")
    assert merged == "import sys\nfrom typing import Any, cast\n\nimport fastapi\n"
