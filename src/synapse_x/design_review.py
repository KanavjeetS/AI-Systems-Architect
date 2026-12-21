"""Check a design document (Markdown) against an architecture-review checklist.

Each checklist item names a topic and a few keywords. An item is *covered* when a
heading mentions one of its keywords, *mentioned* when only body text does, and
*missing* otherwise. The check is lexical: it tells you which sections exist, not
whether they are any good.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from synapse_x.errors import InputError

MAX_DOCUMENT_CHARS = 200_000


class ChecklistItem(BaseModel):
    """One topic a design document should address."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$", description="Stable identifier, e.g. 'security'.")
    title: str = Field(min_length=1, max_length=80)
    keywords: list[str] = Field(
        min_length=1,
        max_length=10,
        description="Words that signal the topic; each matches at a word start, case-insensitively.",
    )


DEFAULT_CHECKLIST: tuple[ChecklistItem, ...] = (
    ChecklistItem(
        id="context",
        title="Context and problem",
        keywords=["context", "problem", "background", "motivation", "overview"],
    ),
    ChecklistItem(id="goals", title="Goals", keywords=["goal", "objective", "requirement"]),
    ChecklistItem(
        id="non-goals", title="Non-goals / scope", keywords=["non-goal", "non goal", "out of scope", "scope"]
    ),
    ChecklistItem(
        id="architecture",
        title="Proposed architecture",
        keywords=["architecture", "design", "proposal", "solution", "component"],
    ),
    ChecklistItem(
        id="alternatives",
        title="Alternatives considered",
        keywords=["alternative", "options considered", "trade-off", "tradeoff"],
    ),
    ChecklistItem(
        id="data",
        title="Data model and storage",
        keywords=["data model", "schema", "storage", "database", "persistence"],
    ),
    ChecklistItem(
        id="interfaces", title="APIs and interfaces", keywords=["api", "interface", "endpoint", "contract", "protocol"]
    ),
    ChecklistItem(
        id="security", title="Security and privacy", keywords=["security", "auth", "privacy", "threat", "permission"]
    ),
    ChecklistItem(
        id="scalability",
        title="Scalability and performance",
        keywords=["scal", "performance", "latency", "throughput", "capacity"],
    ),
    ChecklistItem(
        id="reliability",
        title="Reliability and failure modes",
        keywords=["reliab", "availability", "failure", "fault", "resilien"],
    ),
    ChecklistItem(
        id="observability",
        title="Observability",
        keywords=["observab", "monitoring", "metric", "logging", "alert", "tracing"],
    ),
    ChecklistItem(id="testing", title="Testing strategy", keywords=["test", "verification", "validation"]),
    ChecklistItem(
        id="rollout",
        title="Rollout and migration",
        keywords=["rollout", "roll-out", "migration", "deployment", "launch", "rollback"],
    ),
    ChecklistItem(
        id="risks", title="Risks and open questions", keywords=["risk", "open question", "unknown", "concern"]
    ),
)

Status = Literal["covered", "mentioned", "missing"]


class ItemResult(BaseModel):
    id: str
    title: str
    status: Status
    evidence: str | None = Field(description="The heading or line that matched, if any.")


class OpenMarker(BaseModel):
    line: int
    text: str


class DesignReview(BaseModel):
    score: int = Field(ge=0, le=100, description="covered=1, mentioned=0.5, averaged over items, as a percentage.")
    verdict: Literal["ready-for-review", "needs-work"]
    items: list[ItemResult]
    missing: list[str]
    open_markers: list[OpenMarker] = Field(description="TODO/TBD/FIXME/XXX lines still in the document.")
    heading_count: int
    word_count: int


_ATX_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(?P<text>.+?)\s*#*\s*$")
_SETEXT_UNDERLINE = re.compile(r"^\s{0,3}(=+|-+)\s*$")
_MARKER = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b")


def _keyword_pattern(keywords: list[str]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(k.strip().lower()) for k in keywords if k.strip())
    if not alternatives:
        raise InputError("checklist item has no non-blank keywords")
    return re.compile(rf"(?<![a-z0-9])(?:{alternatives})")


def _headings(lines: list[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    in_fence = False
    for index, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _ATX_HEADING.match(line)
        if match:
            found.append((index + 1, match["text"]))
        elif (
            index > 0
            and _SETEXT_UNDERLINE.match(line)
            and lines[index - 1].strip()
            and not _ATX_HEADING.match(lines[index - 1])
        ):
            found.append((index, lines[index - 1].strip()))
    return found


def review_design_doc(document: str, checklist: list[ChecklistItem] | None = None) -> DesignReview:
    """Score ``document`` against ``checklist`` (default: :data:`DEFAULT_CHECKLIST`)."""
    if not document.strip():
        raise InputError("document is empty")
    if len(document) > MAX_DOCUMENT_CHARS:
        raise InputError(f"document is too long ({len(document)} chars, limit {MAX_DOCUMENT_CHARS})")
    items = list(checklist) if checklist is not None else list(DEFAULT_CHECKLIST)
    if not items:
        raise InputError("checklist is empty")
    ids = [item.id for item in items]
    if len(set(ids)) != len(ids):
        raise InputError("checklist item ids must be unique")

    lines = document.splitlines()
    headings = _headings(lines)
    heading_lines = {number for number, _ in headings}
    lowered = [line.lower() for line in lines]

    results: list[ItemResult] = []
    for item in items:
        pattern = _keyword_pattern(item.keywords)
        heading = next((text for _, text in headings if pattern.search(text.lower())), None)
        if heading is not None:
            results.append(ItemResult(id=item.id, title=item.title, status="covered", evidence=heading))
            continue
        body = next(
            (n for n, line in enumerate(lowered, start=1) if n not in heading_lines and pattern.search(line)),
            None,
        )
        if body is not None:
            evidence = f"line {body}: {lines[body - 1].strip()[:120]}"
            results.append(ItemResult(id=item.id, title=item.title, status="mentioned", evidence=evidence))
        else:
            results.append(ItemResult(id=item.id, title=item.title, status="missing", evidence=None))

    points = sum(1.0 if r.status == "covered" else 0.5 if r.status == "mentioned" else 0.0 for r in results)
    score = round(100 * points / len(results))
    missing = [r.id for r in results if r.status == "missing"]
    markers = [
        OpenMarker(line=n, text=line.strip()[:160]) for n, line in enumerate(lines, start=1) if _MARKER.search(line)
    ]
    verdict: Literal["ready-for-review", "needs-work"] = (
        "ready-for-review" if score >= 80 and not missing and not markers else "needs-work"
    )
    return DesignReview(
        score=score,
        verdict=verdict,
        items=results,
        missing=missing,
        open_markers=markers,
        heading_count=len(headings),
        word_count=len(document.split()),
    )
