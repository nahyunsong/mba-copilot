"""Tests for PDF text extraction."""

from __future__ import annotations

import pymupdf

from serverless.backend import index as backend


def test_pdf_pages_are_headed_with_their_number_and_blank_ones_skipped() -> None:
    """Page numbers stay those of the file, so a citation points at the right page."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Alpha")
    doc.new_page()
    doc.new_page().insert_text((72, 72), "Gamma")

    text = backend._extract_pdf_text_best_fidelity(doc.tobytes())

    assert text == "--- Page 1 ---\nAlpha\n\n--- Page 3 ---\nGamma"
