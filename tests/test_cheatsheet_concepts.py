"""Tests for finding, checking and ranking cheat sheet concepts, and the endpoints."""

# ruff: noqa: D103, RUF001
# Test names say what each test checks, and the maths symbols are the point.

from __future__ import annotations

import base64
import hashlib
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from fastapi.testclient import TestClient

from serverless.backend import concepts
from serverless.backend import index as backend

if TYPE_CHECKING:
    import pytest

TEXT = (
    "--- Page 1 ---\nCourse overview\n\n--- Page 2 ---\nBreak-even analysis\n"
    "Units = fixed cost / (price - variable cost). A cafe with fixed cost 9,000,\n"
    "price 5 and variable cost 2 breaks even at 3000 cups."
)


def entry(**changes: Any) -> dict[str, Any]:
    """A concept as the model would return it."""
    return {
        "name": "Break-even analysis",
        "definition": "volume where profit = 0",
        "formula": "Q* = FC / (P − VC)",
        "use": "go/no-go on a launch",
        "example": "FC 9000, P 5, VC 2\nQ* = 3000 cups",
        "example_source": "course",
        "quote": "Units = fixed cost / (price - variable cost)",
        "heading": False,
        "focus": 0,
        **changes,
    }


def test_a_grounded_concept_keeps_its_page_and_course_example() -> None:
    concept = concepts.ground(entry(), TEXT, 0)

    assert concept is not None
    assert (concept["location"], concept["example_source"]) == ("p. 2", "course")
    assert concept["heading"]


def test_numbers_the_documents_lack_are_not_passed_off_as_theirs() -> None:
    concept = concepts.ground(entry(formula="Q* = 1.96 × FC", example="FC 700 → Q* = 100"), TEXT, 0)

    assert concept is not None
    assert concept["formula"] == ""
    assert concept["example_source"] == "illustrative"
    assert concepts.ground(entry(definition="always 42 units"), TEXT, 0) is None


def test_percentages_written_as_decimals_still_count_as_the_courses_numbers() -> None:
    text = "Perpetuity: with r = 9% and g = 4%, C1 = 5 gives PV = 100."
    concept = concepts.ground(
        entry(
            name="perpetuity",
            quote="",
            definition="PV of flows forever",
            formula="PV = C1/(r - g), r > g; x^2 <= y",
            example="5/(0.09 - 0.04) = 100",
        ),
        text,
        0,
    )

    assert concept is not None
    assert concept["name"] == "Perpetuity"
    assert concept["formula"] == "PV = C1/(r - g), r > g; x² ≤ y"
    assert concept["example_source"] == "course"


def test_a_concept_the_documents_never_mention_is_dropped() -> None:
    assert concepts.ground(entry(name="Black-Scholes", quote="option price"), TEXT, 0) is None


def test_stitching_drops_the_repeated_overlap() -> None:
    first = "alpha beta gamma delta epsilon zeta eta theta"
    second = "delta epsilon zeta eta theta iota kappa"

    assert concepts.stitch([first, second]) == f"{first} iota kappa"


def test_a_passage_in_a_later_batch_knows_its_page() -> None:
    found = concepts.extract(
        ["--- Page 7 ---\nSomething earlier and long enough to stand alone."],
        ["Contribution margin is price minus variable cost."],
        filename="a.pdf",
        focus="",
        complete=lambda _: json.dumps(
            {"concepts": [entry(name="Contribution margin", quote="", formula="", example="")]}
        ),
    )

    assert [(c["location"], c["filename"]) for c in found] == [("p. 7", "a.pdf")]


def test_repeats_merge_and_focus_and_headings_rank_first() -> None:
    seen = [
        {**entry(name="Sunk cost", formula="", example=""), "mentions": 1},
        {**entry(name="NPV"), "mentions": 2, "focus": 2},
        {**entry(name="Sunk costs", formula="", example=""), "mentions": 3},
    ]

    ranked = concepts.organize(
        seen,
        complete=lambda _: 'Sure: {"topics": [{"name": "Decisions", "ids": [0, 1]}]}',
    )

    assert [(c["name"], c["topic"]) for c in ranked] == [
        ("NPV", "Decisions"),
        ("Sunk costs", "Decisions"),
    ]
    assert ranked[1]["mentions"] == 4


def test_abbreviations_merge_but_the_model_cannot_merge_different_concepts() -> None:
    seen = [
        entry(name="Net present value"),
        entry(name="NPV"),
        entry(name="R-squared"),
        entry(name="Adjusted R-squared"),
    ]

    ranked = concepts.organize(seen, complete=lambda _: '{"topics": [], "same": [[0, 1, 2]]}')

    assert sorted(c["name"] for c in ranked) == [
        "Adjusted R-squared",
        "Net present value",
        "R-squared",
    ]


def test_an_unusable_grouping_reply_keeps_every_concept() -> None:
    ranked = concepts.organize([entry()], complete=lambda _: "no idea")

    assert [c["topic"] for c in ranked] == ["Other"]


def test_endpoints_read_stored_passages_and_return_a_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole flow, with stand-ins for Pinecone and the chat model."""
    stored = {"d_chunk_0": SimpleNamespace(metadata={"text": TEXT})}
    monkeypatch.setattr(
        backend,
        "get_pinecone_index",
        lambda: SimpleNamespace(
            fetch=lambda ids: SimpleNamespace(vectors={i: stored[i] for i in ids if i in stored})
        ),
    )
    replies = iter(
        [json.dumps({"concepts": [entry()]}), '{"topics": [{"name": "Costs", "ids": [0]}]}']
    )
    monkeypatch.setattr(backend, "_completer", lambda *_: lambda _messages: next(replies))
    monkeypatch.setenv("AUTH_SECRET", "s")
    client = TestClient(backend.app, headers={"x-internal-auth": hashlib.sha256(b"s").hexdigest()})

    read = client.post(
        "/cheatsheet/extract",
        json={"document_id": "d", "filename": "a.pdf", "start": 0, "total_chunks": 1},
    ).json()
    organized = client.post("/cheatsheet/organize", json={"concepts": read["concepts"]}).json()
    sheet = client.post("/cheatsheet/render", json={"concepts": organized["concepts"]}).json()

    assert read["next"] is None
    assert (sheet["pages"], sheet["cut"], len(sheet["images"])) == (1, [], 1)
    assert base64.b64decode(sheet["pdf"]).startswith(b"%PDF")
