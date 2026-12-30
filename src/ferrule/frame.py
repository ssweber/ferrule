"""The frame of a page: its border, its zone bands, its line numbers and its title band.

`Frame` names the places of a page that depend on the style alone:

- `inner`, the inner rectangle of the border. The zone bands lie around
  it.
- `title`, the band at the foot of the inner rectangle.
- `rows`, the room that the rows of a sheet may take. It starts right of
  the column that prints line numbers beside the left rail, and it ends
  `Style.row_clear` above the title band. The figures of a page stand
  at its right edge.
- `span`, the first and the last line of `rows` that the border numbers.

`border()` returns what the border prints as `Style.border` says,
with the title band. Both `ferrule.ladder`
and `ferrule.grid.page` draw the border of a page with it. `title_cells()`
returns the cells of the title band, with the title-block fields that
`Project(...)` states. `title_overflow()` returns each
cell whose text is wider than the cell. `page_note()` returns the note above
the border.

A draft (`BuiltProject.draft`) says DRAFT twice. `page_note()` puts the word above
the border, where a person who looks at the page on a screen sees it first. A printer can
cut off that margin, so the title band says it too, under the number of the sheet. That cell has the same width on every page, on every paper
and on the cover, so the word stands at one place and takes no room from a text.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from ferrule import xref
from ferrule.fonts import text_width
from ferrule.scene import Box, Line, Rect, Shape, Text
from ferrule.style import STYLE, Style

# A line number prints at each line that a reference names, and at every fifth line that has no
# such line beside it.
EVERY = 5

# The height of the box that says DRAFT, in sizes of its text.
DRAFT_HEIGHT = 1.7

# The caption of each title-block field of `Project(...)`, by its keyword, in the order that
# the title band prints the fields from left to right.
TITLE_CAPTIONS = {
    "customer": "CUSTOMER",
    "job": "JOB NO.",
    "drawing": "DRAWING NO.",
    "drawn_by": "DRAWN BY",
    "date": "DATE",
    "checked_by": "CHECKED BY",
}


@dataclass(frozen=True)
class Frame:
    """The places of a page that depend on the style alone."""

    style: Style = STYLE

    @property
    def inner(self) -> Box:
        """The inner rectangle of the border, one zone band inside the margin."""
        st = self.style
        edge = st.margin + st.zone_band
        return Box(edge, edge, st.page_width - 2 * edge, st.page_height - 2 * edge)

    @property
    def title(self) -> Box:
        """The title band, at the foot of the inner rectangle."""
        inner = self.inner
        tall = self.style.title_height
        return Box(inner.x, inner.y + inner.h - tall, inner.w, tall)

    @property
    def rows(self) -> Box:
        """The room that the rows of a sheet may take.

        Its left side and its top are on the grid, one unit or more inside
        the room that the border leaves. The column of line numbers beside
        the left rail has that room whether the border prints it or not,
        so the setting moves no row. The column ends before `rows` starts,
        also when its numbers are long.
        """
        st = self.style
        inner = self.inner
        x = _grid(inner.x + st.zone_band, st) + st.grid
        y = _grid(inner.y, st) + st.grid
        return Box(x, y, inner.x + inner.w - x, self.title.y - st.row_clear - y)

    def room(self, figures: float = 0.0) -> Box:
        """Return the room that the rows of one page may take: `rows`, less the width of its *figures* at the right edge."""
        return replace(self.rows, w=self.rows.w - figures)

    @property
    def span(self) -> tuple[int, int]:
        """The numbers of the first and the last line of `rows` (`xref.line`)."""
        rows = self.rows
        unit = self.style.grid
        last = math.floor(round((rows.y + rows.h) / unit, 9)) * unit
        return xref.line(rows.y, self.style), xref.line(last, self.style)


def border(
    project: str,
    title: str | None,
    label: str,
    continued: bool,
    cited: Collection[int],
    span: tuple[int, int] | None,
    style: Style = STYLE,
    fields: Mapping[str, str] | None = None,
    draft: bool = False,
) -> list[Shape]:
    """Return the frame of a page, the zones and line numbers that `Style.border` asks for, and its title band.

    *label* is the number of the page as it prints, such as "4.1".
    *continued* says that the page goes on from the page before it.
    *cited* holds the number of each line of the page that a reference
    names, and *span* the first and the last line that the page numbers.
    With None, the page has no line numbers.
    *fields* holds the title-block fields that the title band prints
    (`title_cells`). *draft* says that the title band prints DRAFT.
    """
    st = style
    m, w, h = st.margin, st.page_width, st.page_height
    inner = m + st.zone_band
    shapes: list[Shape] = [
        Rect(m, m, w - 2 * m, h - 2 * m, "outline"),
        Rect(inner, inner, w - 2 * inner, h - 2 * inner, "grid"),
    ]
    size = st.types["zone"].size
    col_w = (w - 2 * m) / st.zone_columns
    for i in range(st.zone_columns if st.has_zones else 0):
        x = m + i * col_w
        if i:
            shapes += [Line(x, m, x, inner, "grid"), Line(x, h - inner, x, h - m, "grid")]
        text = str(i + 1)
        cx = x + col_w / 2
        shapes += [
            Text(cx, m + st.zone_band / 2 + size / 3, text, "zone", "middle"),
            Text(cx, h - m - st.zone_band / 2 + size / 3, text, "zone", "middle"),
        ]
    for i, letter in enumerate(st.zone_rows if st.has_zones else ""):
        row_h = (h - 2 * m) / len(st.zone_rows)
        y = m + i * row_h
        if i:
            shapes += [
                Line(m, y, inner, y, "grid"),
                Line(w - inner, y, w - m, y, "grid"),
            ]
        cy = y + row_h / 2 + size / 3
        shapes += [
            Text(m + st.zone_band / 2, cy, letter, "zone", "middle"),
            Text(w - m - st.zone_band / 2, cy, letter, "zone", "middle"),
        ]
    if st.has_lines and span is not None:
        # A column of line numbers inside the frame, left of the left rail.
        edge = inner + _column(label, span, st)
        shapes.append(Line(edge, inner, edge, h - inner - st.title_height, "grid"))
        shapes += _lines(inner, edge, label, cited, span, st)
    shapes += _title(title_cells(project, title, label, continued, fields or {}, st), st)
    if draft:
        shapes += _draft(st)
    return shapes


def _column(label: str, span: tuple[int, int], style: Style) -> float:
    """Return the width of the column of line numbers inside the frame, on page *label*.

    It is as wide as a zone band. A long number such as "4.107" makes it
    wider, up to where the rows start.
    """
    st = style
    longest = max((xref.line_number(label, n, st) for n in span), key=len)
    # The number stands in the middle, with a tick at one side of it.
    wide = text_width(longest, "zone", st) + 3 * st.text_gap
    frame = Frame(st)
    return max(st.zone_band, min(wide, frame.rows.x - frame.inner.x))


def _lines(
    left: float,
    edge: float,
    label: str,
    cited: Collection[int],
    span: tuple[int, int],
    style: Style,
) -> list[Shape]:
    """Return the line numbers of page *label*, in the column from *left* to *edge*.

    A number prints at each line of *cited*. It also prints at every
    `EVERY`th line, unless a line beside that one prints its number, so
    that two numbers stand a line apart only when references name both
    lines. A tick runs from *edge* into the column at each line, but not
    where a long number reaches it.
    """
    st = style
    size = st.types["zone"].size
    cx = (left + edge) / 2
    first, last = span
    shapes: list[Shape] = []
    for n in range(first, last + 1):
        y = xref.line_y(n, st)
        counted = n % EVERY == 0 and n - 1 not in cited and n + 1 not in cited
        number = xref.line_number(label, n, st) if n in cited or counted else ""
        if cx + text_width(number, "zone", st) / 2 < edge - st.text_gap:
            shapes.append(Line(edge, y, edge - st.text_gap, y, "grid"))
        if number:
            shapes.append(Text(cx, y + size / 3, number, "zone", "middle"))
    return shapes


@dataclass(frozen=True)
class TitleCell:
    """One cell of the title band: its left edge, its width, its caption and its text."""

    x: float
    w: float
    caption: str
    text: str


def page_title(title: str | None, continued: bool) -> str:
    """Return the title that a page of a sheet prints, from the *title* of the sheet.

    *continued* says that the page goes on from another page of its sheet.
    """
    return f"{title or ''} (continued)".lstrip() if continued else title or ""


def title_cells(
    project: str,
    title: str | None,
    label: str,
    continued: bool,
    fields: Mapping[str, str],
    style: Style = STYLE,
) -> list[TitleCell]:
    """Return the cells of the title band, from left to right.

    The band holds the project, the sheet's title, a cell for each
    title-block field of *fields*, and "Sheet n".
    *fields* maps a keyword of `TITLE_CAPTIONS` to its text. A field cell
    is as wide as its caption or its text, whichever is wider, and the
    field cells stand in the order of `TITLE_CAPTIONS`, left of the sheet
    number. The title's cell takes the room between the project's cell
    and the first field cell.
    """
    st = style
    inner = st.margin + st.zone_band
    left, right = inner, st.page_width - inner
    split1 = left + (right - left) * st.title_split
    split2 = right - st.title_sheet_width
    inset = st.title_inset
    stated: list[TitleCell] = []
    x = split2
    for key, caption in reversed(TITLE_CAPTIONS.items()):
        if key not in fields:
            continue
        text = fields[key]
        wide = max(text_width(caption, "caption", st), text_width(text, "title", st))
        x -= wide + 2 * inset
        stated.insert(0, TitleCell(x, wide + 2 * inset, caption, text))
    return [
        TitleCell(left, split1 - left, "PROJECT", project),
        TitleCell(split1, x - split1, "TITLE", page_title(title, continued)),
        *stated,
        TitleCell(split2, right - split2, "SHEET", f"Sheet {label}"),
    ]


def page_note(note: str, style: Style = STYLE) -> list[Text]:
    """Return *note* in the margin above the border, or nothing when it is empty."""
    baseline = style.margin / 2 + style.types["title"].size / 3
    return [Text(style.page_width / 2, baseline, note, "title", "middle")] if note else []


def title_overflow(cells: Sequence[TitleCell], style: Style = STYLE) -> list[TitleCell]:
    """Return each cell of *cells* whose caption or text is wider than the cell leaves room for."""
    st = style
    return [
        cell
        for cell in cells
        if max(text_width(cell.caption, "caption", st), text_width(cell.text, "title", st))
        > cell.w - 2 * st.title_inset + 1e-9
    ]


def _title(cells: Sequence[TitleCell], style: Style) -> list[Shape]:
    """Return the title band: a line at its top, and a line, a caption and a text for each cell."""
    st = style
    inner = st.margin + st.zone_band
    left, right, bottom = inner, st.page_width - inner, st.page_height - inner
    top = bottom - st.title_height
    base = top + st.title_height / 2 + st.types["title"].size / 3
    caption = top + st.types["caption"].size + st.caption_gap
    inset = st.title_inset
    shapes: list[Shape] = [Line(left, top, right, top, "outline")]
    shapes += [Line(cell.x, top, cell.x, bottom, "grid") for cell in cells[1:]]
    for cell in cells:
        shapes += [
            Text(cell.x + inset, caption, cell.caption, "caption"),
            Text(cell.x + inset, base, cell.text, "title"),
        ]
    return shapes


def _draft(style: Style) -> list[Shape]:
    """Return the word DRAFT in a box of its own, along the foot of the cell with the sheet number."""
    st = style
    band, size = Frame(st).title, st.types["title"].size
    bottom = band.y + band.h
    top = bottom - DRAFT_HEIGHT * size
    left, right = band.x + band.w - st.title_sheet_width, band.x + band.w
    return [
        Line(left, top, right, top, "outline"),
        Text((left + right) / 2, (top + bottom) / 2 + size / 3, "DRAFT", "title", "middle"),
    ]


def _grid(x: float, style: Style) -> float:
    """Return *x* moved onto the next line of the grid, or *x* when it is on one."""
    return math.ceil(round(x / style.grid, 9)) * style.grid
