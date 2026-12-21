from __future__ import annotations

import pytest
from pydantic import ValidationError

from synapse_x.design_review import DEFAULT_CHECKLIST, ChecklistItem, review_design_doc
from synapse_x.errors import InputError

FULL_DOC = "\n\n".join(f"## {item.title}\nDetails about {item.title.lower()}." for item in DEFAULT_CHECKLIST)


def test_complete_document_is_ready() -> None:
    review = review_design_doc(FULL_DOC)
    assert review.score == 100
    assert review.verdict == "ready-for-review"
    assert review.missing == []
    assert review.heading_count == len(DEFAULT_CHECKLIST)


def test_statuses_and_markers() -> None:
    doc = "# Background\nWe need an API for orders.\n\nSecurity: TBD\n"
    review = review_design_doc(doc)
    status = {r.id: r.status for r in review.items}
    assert status["context"] == "covered"
    assert status["interfaces"] == "mentioned"
    assert status["security"] == "mentioned"
    assert status["observability"] == "missing"
    assert review.verdict == "needs-work"
    assert [m.line for m in review.open_markers] == [4]
    interfaces = next(r for r in review.items if r.id == "interfaces")
    assert interfaces.evidence is not None
    assert interfaces.evidence.startswith("line 2:")


def test_keywords_match_at_word_start_only() -> None:
    # "rapid" must not count as "api"; "Scalability" matches the "scal" stem.
    review = review_design_doc("# Scalability\nA rapid prototype.\n")
    status = {r.id: r.status for r in review.items}
    assert status["interfaces"] == "missing"
    assert status["scalability"] == "covered"


def test_setext_headings_and_code_fences() -> None:
    doc = "Security\n========\n\n```\n# Testing\n```\n"
    review = review_design_doc(doc)
    status = {r.id: r.status for r in review.items}
    assert status["security"] == "covered"
    assert status["testing"] == "mentioned"  # inside a fence: body text, not a heading
    assert review.heading_count == 1


def test_custom_checklist() -> None:
    checklist = [ChecklistItem(id="cost", title="Cost", keywords=["cost", "budget"])]
    review = review_design_doc("## Budget\n$10/month", checklist)
    assert [(r.id, r.status) for r in review.items] == [("cost", "covered")]
    assert review.score == 100


@pytest.mark.parametrize(
    ("doc", "checklist", "message"),
    [
        ("   ", None, "empty"),
        ("x" * 200_001, None, "too long"),
        ("doc", [], "checklist is empty"),
        (
            "doc",
            [ChecklistItem(id="a", title="A", keywords=["a"]), ChecklistItem(id="a", title="B", keywords=["b"])],
            "unique",
        ),
        ("doc", [ChecklistItem(id="a", title="A", keywords=["  "])], "no non-blank keywords"),
    ],
)
def test_input_errors(doc: str, checklist: list[ChecklistItem] | None, message: str) -> None:
    with pytest.raises(InputError, match=message):
        review_design_doc(doc, checklist)


def test_checklist_item_validation() -> None:
    with pytest.raises(ValidationError):
        ChecklistItem(id="Bad Id!", title="x", keywords=["x"])
    with pytest.raises(ValidationError):
        ChecklistItem(id="ok", title="x", keywords=[])
