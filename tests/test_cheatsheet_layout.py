"""Tests for the cheat sheet's layout and fit loop."""

# ruff: noqa: D103, RUF001
# Test names say what each test checks, and the maths symbols are the point.

from __future__ import annotations

from typing import Any

import pymupdf
import pytest

from serverless.backend import layout


def concept(number: int, **extra: Any) -> dict[str, Any]:
    """A typical entry; a higher number ranks higher."""
    return {
        "name": f"Concept{number:03d}",
        "topic": f"Topic {number % 4}",
        "definition": "slope of y on x, holding other vars fixed; ΔY per unit ΔX",
        "formula": "ŷ = β₀ + β₁x₁ + ε; R² = 1 − SSE/SST",
        "use": "predict/explain; corr ≠ causation → check omitted vars",
        "example": "ad spend x=10 → ŷ = 2 + 3×10 = 32\nso +1 ad unit ⇒ +3 sales",
        "example_source": "course",
        "score": number,
        **extra,
    }


def text_of(pdf: bytes) -> str:
    """All the text in a PDF."""
    with pymupdf.open("pdf", pdf) as document:
        return "".join(page.get_text() for page in document)


@pytest.mark.parametrize("paper", layout.PAPERS)
@pytest.mark.parametrize("landscape", [False, True])
@pytest.mark.parametrize("limit", [1, 2])
def test_an_overfull_sheet_is_cut_to_its_page_limit(
    paper: str, landscape: bool, limit: int
) -> None:
    """Whatever the paper, the PDF stays within the limit and says what it dropped."""
    concepts = [concept(i) for i in range(400)]

    result = layout.fit(concepts, layout.Page(paper, landscape, limit))

    assert result["fits"]
    assert result["pages"] == limit
    assert result["font"] == layout.MIN_FONT
    assert result["margin"] == layout.MIN_MARGIN
    assert result["cut"]
    text = text_of(result["pdf"])
    # The lowest-ranked went first; the highest-ranked stayed.
    assert result["cut"][0] == "Concept000"
    assert "Concept000" not in text
    assert "Concept399" in text
    assert result["kept"] + len(result["cut"]) == 400


def test_a_short_sheet_gets_larger_type_and_loses_nothing() -> None:
    result = layout.fit([concept(1), concept(2)], layout.Page())

    assert (result["pages"], result["font"], result["cut"]) == (1, layout.MAX_FONT, [])
    assert "illustrative" not in text_of(result["pdf"])


def test_pinned_concepts_survive_cuts() -> None:
    concepts = [concept(i) for i in range(400)]
    concepts[0]["pinned"] = True

    result = layout.fit(concepts, layout.Page())

    assert "Concept000" not in result["cut"]
    assert "Concept000" in text_of(result["pdf"])


def test_pins_that_cannot_fit_are_reported_not_dropped() -> None:
    result = layout.fit([concept(i, pinned=True) for i in range(400)], layout.Page())

    assert not result["fits"]
    assert result["cut"] == []


def test_made_up_examples_are_labelled_and_markup_is_printed_as_text() -> None:
    entry = concept(1, example_source="illustrative", definition="if x<y & <b>bold</b>")

    text = text_of(layout.fit([entry], layout.Page())["pdf"])

    assert "Ex (illustrative)" in text
    assert "x<y & <b>bold</b>" in text.replace("\n", " ")


def test_math_symbols_print() -> None:
    symbols = "β₀ Σ σ μ √ ≥ → ≠ ∂ ∫ x̄ ²"
    text = text_of(layout.fit([concept(1, formula=symbols)], layout.Page())["pdf"])

    assert all(symbol in text for symbol in symbols.replace(" ", ""))
