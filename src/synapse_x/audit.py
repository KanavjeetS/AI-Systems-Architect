"""Static audit of a Python web-service module, with optional automatic fixes.

This is the "Doctor" stage of the pipeline. Detection is deliberately simple: the
module must parse, and a handful of regex rules flag missing production basics
(logging, error handling, input models, CORS, rate limiting) and hardcoded secrets.
Fixes are only applied when the result still parses; otherwise the original code is
returned unchanged with a note.
"""

from __future__ import annotations

import ast
import re
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from synapse_x.errors import InputError

MAX_CODE_CHARS = 200_000

Severity = Literal["critical", "warning", "info"]


@dataclass(frozen=True)
class Rule:
    id: str
    severity: Severity
    description: str
    pattern: str
    must_match: bool


RULES: tuple[Rule, ...] = (
    Rule(
        "MISSING_LOGGING",
        "warning",
        "No logging import or logger instance detected",
        r"import logging|logging\.getLogger",
        True,
    ),
    Rule(
        "NO_ERROR_HANDLING",
        "warning",
        "No try/except blocks or exception handlers found",
        r"\btry\s*:|exception_handler",
        True,
    ),
    Rule(
        "HARDCODED_SECRETS",
        "critical",
        "Potential hardcoded secret or password",
        r"(?i)\b\w*(password|secret|api_key|token)\s*=\s*[\"'][^\"']+[\"']",
        False,
    ),
    Rule(
        "NO_INPUT_VALIDATION",
        "info",
        "No Pydantic model used for request validation",
        r"BaseModel|Field\(|validator",
        True,
    ),
    Rule("NO_CORS", "info", "CORS middleware not configured", r"CORSMiddleware", True),
    Rule("NO_RATE_LIMITING", "info", "No rate limiting detected", r"RateLimiter|slowapi|throttle", True),
)


class Issue(BaseModel):
    id: str
    severity: Severity
    description: str
    line: int | None = None


class AuditResult(BaseModel):
    issues: list[Issue]
    fixed: list[str] = Field(description="Issue ids that were fixed automatically.")
    advisory: list[str] = Field(description="Issue ids reported without an automatic fix.")
    healed_code: str | None = Field(
        description="The fixed module, or null when fixes were not requested or not possible."
    )
    notes: list[str]


def detect_issues(code: str) -> list[Issue]:
    """Return rule violations; a module that does not parse yields only SYNTAX_ERROR."""
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return [
            Issue(
                id="SYNTAX_ERROR", severity="critical", description=f"Module does not parse: {exc.msg}", line=exc.lineno
            )
        ]
    issues: list[Issue] = []
    for rule in RULES:
        match = re.search(rule.pattern, code)
        if rule.must_match and match is None:
            issues.append(Issue(id=rule.id, severity=rule.severity, description=rule.description))
        elif not rule.must_match and match is not None:
            line = code.count("\n", 0, match.start()) + 1
            issues.append(Issue(id=rule.id, severity=rule.severity, description=rule.description, line=line))
    return issues


# ── Fixes ────────────────────────────────────────────────────────────────────


def _import_insert_line(code: str) -> int:
    """Line index after the module docstring, ``__future__`` imports and the leading import block."""
    tree = ast.parse(code)
    insert_after = 0
    for index, node in enumerate(tree.body):
        is_docstring = (
            index == 0
            and isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )
        if is_docstring or isinstance(node, (ast.Import, ast.ImportFrom)):
            insert_after = node.end_lineno or node.lineno
        else:
            break
    return insert_after


def ensure_import(code: str, statement: str) -> str:
    """Add ``statement`` to the top-level import block unless it is already present."""
    if re.search(rf"^{re.escape(statement)}\s*$", code, re.MULTILINE):
        return code
    lines = code.splitlines(keepends=True)
    index = _import_insert_line(code)
    lines.insert(index, statement + "\n")
    return "".join(lines)


def _name_key(alias: ast.alias) -> tuple[int, str]:
    name = alias.name
    kind = 0 if name.isupper() and len(name) > 1 else 1 if name[:1].isupper() else 2
    return kind, name.lower()


def _render_alias(alias: ast.alias) -> str:
    return f"{alias.name} as {alias.asname}" if alias.asname else alias.name


def tidy_imports(code: str) -> str:
    """Sort and merge the leading block of single-line imports (stdlib first, then third-party).

    Fixes insert imports one at a time; this keeps the result acceptable to isort-style
    linters. Blocks containing multi-line, relative or conditional imports are left alone.
    """
    tree = ast.parse(code)
    nodes: list[ast.Import | ast.ImportFrom] = []
    for index, node in enumerate(tree.body):
        if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            break
        if node.end_lineno != node.lineno or (isinstance(node, ast.ImportFrom) and (node.level or not node.module)):
            return code
        nodes.append(node)
    if len(nodes) < 2:
        return code
    first, last = nodes[0].lineno, nodes[-1].end_lineno or nodes[-1].lineno
    lines = code.splitlines(keepends=True)
    if any(line.strip() and not line.lstrip().startswith(("import ", "from ")) for line in lines[first - 1 : last]):
        return code  # comments or other statements inside the block

    plain: dict[bool, set[str]] = {True: set(), False: set()}
    from_imports: dict[bool, dict[str, dict[str, ast.alias]]] = {True: {}, False: {}}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                is_std = alias.name.split(".")[0] in sys.stdlib_module_names
                plain[is_std].add(_render_alias(alias))
        else:
            module = node.module or ""
            is_std = module.split(".")[0] in sys.stdlib_module_names
            bucket = from_imports[is_std].setdefault(module, {})
            for alias in node.names:
                bucket[_render_alias(alias)] = alias

    sections: list[str] = []
    for is_std in (True, False):
        out = [f"import {name}\n" for name in sorted(plain[is_std], key=str.lower)]
        for module in sorted(from_imports[is_std], key=str.lower):
            aliases = sorted(from_imports[is_std][module].values(), key=_name_key)
            out.append(f"from {module} import {', '.join(_render_alias(a) for a in aliases)}\n")
        if out:
            sections.append("".join(out))
    lines[first - 1 : last] = ["\n".join(sections)]
    return "".join(lines)


def _app_assignment_end(code: str) -> int | None:
    """Line number where the top-level ``app = ...`` assignment ends, if there is one."""
    for node in ast.parse(code).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "app" for t in node.targets):
            return node.end_lineno
    return None


def _insert_after_line(code: str, line: int, block: str) -> str:
    lines = code.splitlines(keepends=True)
    lines.insert(line, block)
    return "".join(lines)


def _fix_missing_logging(code: str) -> str:
    code = ensure_import(code, "import logging")
    block = "\nlogger = logging.getLogger(__name__)\n"
    return _insert_after_line(code, _import_insert_line(code), block)


def _fix_missing_error_handling(code: str) -> str:
    if _app_assignment_end(code) is None:
        raise InputError("no top-level `app = ...` assignment to attach an exception handler to")
    code = ensure_import(code, "import logging")
    code = ensure_import(code, "from fastapi import Request")
    code = ensure_import(code, "from fastapi.responses import JSONResponse")
    handler = textwrap.dedent(
        """

        @app.exception_handler(Exception)
        async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
            logging.getLogger(__name__).exception("Unhandled error on %s", request.url.path)
            return JSONResponse(status_code=500, content={"error": "internal server error"})
        """
    )
    return code.rstrip("\n") + "\n" + handler


def _fix_missing_cors(code: str) -> str:
    if _app_assignment_end(code) is None:
        raise InputError("no top-level `app = ...` assignment to attach CORS middleware to")
    code = ensure_import(code, "import os")
    code = ensure_import(code, "from fastapi.middleware.cors import CORSMiddleware")
    end = _app_assignment_end(code) or 0
    block = textwrap.dedent(
        """
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o for o in os.getenv("CORS_ORIGINS", "").split(",") if o],
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["*"],
        )
        """
    )
    return _insert_after_line(code, end, block)


_SECRET_ASSIGNMENT = re.compile(r"(?i)\b(?P<name>\w*(?:password|secret|api_key|token))(?P<eq>\s*=\s*)[\"'][^\"']+[\"']")


def _fix_hardcoded_secrets(code: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match["name"]
        return f'{name}{match["eq"]}os.environ.get("{name.upper()}", "")'

    code = _SECRET_ASSIGNMENT.sub(replace, code)
    return ensure_import(code, "import os")


FIXERS: dict[str, Callable[[str], str]] = {
    "MISSING_LOGGING": _fix_missing_logging,
    "NO_ERROR_HANDLING": _fix_missing_error_handling,
    "NO_CORS": _fix_missing_cors,
    "HARDCODED_SECRETS": _fix_hardcoded_secrets,
}


def audit_code(code: str, apply_fixes: bool = True) -> AuditResult:
    """Audit ``code`` and, if requested, return a fixed copy."""
    if not code.strip():
        raise InputError("code is empty")
    if len(code) > MAX_CODE_CHARS:
        raise InputError(f"code is too long ({len(code)} chars, limit {MAX_CODE_CHARS})")

    issues = detect_issues(code)
    notes: list[str] = []
    fixed: list[str] = []
    healed: str | None = None

    if apply_fixes and not any(i.id == "SYNTAX_ERROR" for i in issues):
        healed = code
        for issue in issues:
            fixer = FIXERS.get(issue.id)
            if fixer is None:
                continue
            try:
                candidate = fixer(healed)
                ast.parse(candidate)
            except (InputError, SyntaxError) as exc:
                notes.append(f"{issue.id}: automatic fix skipped ({exc})")
                continue
            healed = candidate
            fixed.append(issue.id)
        if fixed:
            healed = tidy_imports(healed)
    elif apply_fixes:
        notes.append("the module does not parse, so no fixes were attempted")

    advisory = [i.id for i in issues if i.id not in fixed]
    return AuditResult(issues=issues, fixed=fixed, advisory=advisory, healed_code=healed, notes=notes)
