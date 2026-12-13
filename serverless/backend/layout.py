"""Lay a cheat sheet out as a PDF and make it fit its page limit.

The sheet is HTML with a little CSS, flowed into columns by PyMuPDF's ``Story``, which also
says when text is left over, so every page count here is measured, never estimated.
"""

from __future__ import annotations

import html
import io
from dataclasses import dataclass, replace
from typing import Any

import pymupdf

PAPERS = ("letter", "a4")

START_FONT, MIN_FONT, MAX_FONT = 8.0, 6.0, 10.0
START_MARGIN, MIN_MARGIN = 0.3, 0.2  # inches
START_LEADING = 1.15
COLUMN_GAP = 9.0  # points


@dataclass(frozen=True)
class Page:
    """The paper a sheet is printed on and how many sheets it may take."""

    paper: str = "letter"
    landscape: bool = False
    limit: int = 1


@dataclass(frozen=True)
class Style:
    """The sizes the fit loop adjusts."""

    font: float = START_FONT
    margin: float = START_MARGIN
    leading: float = START_LEADING


def column_count(page: Page, style: Style) -> int:
    """3 or 4 columns in portrait, 4 or 5 in landscape: one more once the type is small."""
    return (4 if page.landscape else 3) + (1 if style.font < 7.5 else 0)


def tightening_steps() -> list[Style]:
    """Styles from roomiest to densest: line height, then margins, then font size."""
    steps = [Style()]
    steps += [replace(steps[-1], leading=leading) for leading in (1.07, 1.0)]
    steps += [replace(steps[-1], margin=margin) for margin in (0.25, MIN_MARGIN)]
    steps += [replace(steps[-1], font=font) for font in (7.5, 7.0, 6.5, MIN_FONT)]
    return steps


def growing_steps() -> list[Style]:
    """Larger type to try when the sheet has room to spare."""
    return [Style(font=font / 2) for font in range(int(START_FONT * 2) + 1, int(MAX_FONT * 2) + 1)]


def _css(style: Style) -> str:
    return (
        f"body {{ font-family: sans-serif; font-size: {style.font}pt;"
        f" line-height: {style.leading}; }}"
        f"h2 {{ font-size: {style.font + 0.5}pt; font-weight: normal; text-transform: uppercase;"
        " margin: 2pt 0 1pt 0; border-bottom: 0.8pt solid black; }"
        "div.c { border-bottom: 0.25pt solid #888888; padding: 0 0 1pt 0; margin: 0 0 1pt 0; }"
        "p { margin: 0; }"
    )


def sheet_html(concepts: list[dict[str, Any]]) -> str:
    """The sheet's HTML: concepts under their topic headers, only the names in bold."""
    topics: dict[str, list[dict[str, Any]]] = {}
    for concept in concepts:
        topics.setdefault(concept.get("topic") or "Key concepts", []).append(concept)

    parts: list[str] = []
    for topic, members in topics.items():
        parts.append(f"<h2>{html.escape(topic)}</h2>")
        for c in members:
            lines = [f"<b>{html.escape(c['name'])}</b>: {html.escape(c.get('definition', ''))}"]
            if c.get("formula"):
                lines.append(html.escape(c["formula"]))
            if c.get("use"):
                lines.append(f"Use/trap: {html.escape(c['use'])}")
            if c.get("example"):
                label = "Ex (illustrative)" if c.get("example_source") != "course" else "Ex"
                example = html.escape(c["example"]).replace("\n", "<br/>")
                lines.append(f"{label}: {example}")
            parts.append('<div class="c">' + "".join(f"<p>{line}</p>" for line in lines) + "</div>")
    return "".join(parts)


def draw(concepts: list[dict[str, Any]], page: Page, style: Style) -> tuple[bytes, bool]:
    """Draw up to ``page.limit`` pages. Returns the PDF and whether everything went in."""
    paper = pymupdf.paper_rect(page.paper + ("-l" if page.landscape else ""))
    margin = style.margin * 72
    columns = column_count(page, style)
    width = (paper.width - 2 * margin - COLUMN_GAP * (columns - 1)) / columns

    story = pymupdf.Story(html=sheet_html(concepts), user_css=_css(style))
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    more = 1
    for _ in range(page.limit):
        device = writer.begin_page(paper)
        for column in range(columns):
            left = margin + column * (width + COLUMN_GAP)
            more, _filled = story.place(
                pymupdf.Rect(left, margin, left + width, paper.height - margin)
            )
            story.draw(device)
            if not more:
                break
        writer.end_page()
        if not more:
            break
    writer.close()
    return buffer.getvalue(), not more


def _finish(pdf: bytes, page: Page, style: Style) -> bytes:
    """Add the thin rules between columns and shrink the embedded fonts."""
    document = pymupdf.open("pdf", pdf)
    try:
        margin = style.margin * 72
        columns = column_count(page, style)
        for sheet in document:
            width = (sheet.rect.width - 2 * margin - COLUMN_GAP * (columns - 1)) / columns
            for column in range(1, columns):
                x = margin + column * (width + COLUMN_GAP) - COLUMN_GAP / 2
                sheet.draw_line(
                    (x, margin), (x, sheet.rect.height - margin), color=(0.6, 0.6, 0.6), width=0.3
                )
        document.subset_fonts()
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()


def _shortened(concept: dict[str, Any]) -> dict[str, Any]:
    """The concept with only the first line of its example."""
    return {**concept, "example": concept.get("example", "").split("\n")[0]}


def _fewest(low: int, high: int, fits: Any) -> int:
    """The smallest n in ``low..high`` for which ``fits(n)``; ``high`` when none does."""
    while low < high:
        middle = (low + high) // 2
        if fits(middle):
            high = middle
        else:
            low = middle + 1
    return low


def _cut_to_fit(
    concepts: list[dict[str, Any]], page: Page, style: Style
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Shorten, then drop, the lowest-ranked unpinned concepts until the rest fit.

    Returns the concepts kept, the names whose examples were shortened and the names cut.
    Pinned concepts are never touched.
    """
    # Unpinned concepts, lowest rank first.
    loose = sorted(
        (i for i, c in enumerate(concepts) if not c.get("pinned")),
        key=lambda i: concepts[i].get("score", 0),
    )
    long = [i for i in loose if "\n" in concepts[i].get("example", "")]

    def shorten(count: int) -> list[dict[str, Any]]:
        chosen = set(long[:count])
        return [_shortened(c) if i in chosen else c for i, c in enumerate(concepts)]

    def fits(candidate: list[dict[str, Any]]) -> bool:
        return draw(candidate, page, style)[1]

    count = _fewest(0, len(long), lambda n: fits(shorten(n)))
    short = shorten(count)
    if fits(short):
        return short, [concepts[i]["name"] for i in long[:count]], []

    def drop(count: int) -> list[dict[str, Any]]:
        gone = set(loose[:count])
        return [c for i, c in enumerate(short) if i not in gone]

    dropped = _fewest(0, len(loose), lambda n: fits(drop(n)))
    gone = set(loose[:dropped])
    return (
        drop(dropped),
        [concepts[i]["name"] for i in long if i not in gone],
        [concepts[i]["name"] for i in loose[:dropped]],
    )


def fit(concepts: list[dict[str, Any]], page: Page) -> dict[str, Any]:
    """Make the sheet fit ``page``, keeping it as readable as it can.

    Concepts are in reading order; each has a ``score`` (higher is kept longer) and may be
    ``pinned``. Returns the PDF and what was done to make it fit.
    """
    shortened: list[str] = []
    cut: list[str] = []
    kept = concepts

    style = Style()
    pdf, ok = draw(kept, page, style)
    if ok:
        for larger in growing_steps():
            bigger_pdf, bigger_ok = draw(kept, page, larger)
            if not bigger_ok:
                break
            style, pdf = larger, bigger_pdf
    else:
        for style in tightening_steps()[1:]:
            pdf, ok = draw(kept, page, style)
            if ok:
                break
        if not ok:
            kept, shortened, cut = _cut_to_fit(concepts, page, style)
            pdf, ok = draw(kept, page, style)

    finished = _finish(pdf, page, style)
    with pymupdf.open("pdf", finished) as document:
        pages = document.page_count
    return {
        "pdf": finished,
        "pages": pages,
        "fits": ok,
        "font": style.font,
        "margin": style.margin,
        "line_height": style.leading,
        "columns": column_count(page, style),
        "shortened": shortened,
        "cut": cut,
        "kept": len(kept),
    }


def preview_images(pdf: bytes, dpi: int = 110) -> list[bytes]:
    """Each page of the PDF as a PNG, for the in-app preview."""
    with pymupdf.open("pdf", pdf) as document:
        return [page.get_pixmap(dpi=dpi).tobytes("png") for page in document]
