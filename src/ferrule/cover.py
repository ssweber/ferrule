"""Draw the cover of a drawing package: the name of the package and the table of its sheets.

`covers(built, found, style)` returns the pages of the cover, from the
finished pages of `ferrule.grid.page.package`. A cover has no rows, so it is
not one of those pages, and the code that reads the rows of a page never
meets one.

A drawing has a cover when it has a `Project(...)`. No sheet can have the
number of the cover, because `number=1` on a sheet is a finding.

From the top down, the cover prints the name, the description, the other
fields that `Project(...)` states and the table. The table has a line for
each page of the package, the cover too. It is one column when that fits
under the fields. Otherwise it is two columns, and then it goes on to
page 1.1. A text that is too wide for its place goes on to another line. Nothing limits the height
of the texts above the table: a description of about 2,500 characters fits.

The border prints no line numbers, because no reference names a line of the cover.
Its title band has only the project, the title and the sheet, because the
cover prints the other fields itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeAlias

from ferrule import fonts
from ferrule.built import BuiltProject, not_clean
from ferrule.frame import TITLE_CAPTIONS, Frame, border, page_note, page_title
from ferrule.grid.page import Package
from ferrule.scene import Font, Group, Line, Rect, Scene, Shape, Text
from ferrule.style import STYLE, Style

# The caption of each field that stands under the description, by its keyword in `Project(...)`.
_CAPTIONS = {"company": "COMPANY", **TITLE_CAPTIONS}

# These lengths count grid units. `_ROW` is the height of a line of the table or of a field, and
# `_WIDTH` the least width of a column of the table. `_CLEAR` is the paper between two parts of
# the cover, and between the cover and its border.
_ROW = 2
_WIDTH = 50
_CLEAR = 4

# From one line of a text to the next, as a share of the size of the text.
_LEADING = 1.2


@dataclass(frozen=True)
class Cover:
    """One page of the cover: its number, its title and its drawing."""

    label: str
    title: str
    scene: Scene


_Row: TypeAlias = tuple[str, tuple[str, ...]]
"""One line of the table: the number of a page, and its title as the lines that print it."""


def covers(built: BuiltProject, found: Package, style: Style = STYLE) -> tuple[Cover, ...]:
    """Return the pages of the cover of *built*, or none when the drawing has no `Project(...)`.

    *found* holds the other pages. The cover prints their numbers and
    titles, and the same note as they do.
    """
    if built.declared_at is None:
        return ()
    head, top = _head(built, style)
    listed = [(page.label, page.title) for page in found.pages]
    count = 1
    # Each page of the cover adds a line to the table, and that line can need one more page.
    while True:
        own = [(f"1.{n}" if n else "1", page_title("Cover", n > 0)) for n in range(count)]
        tables = _tables([*own, *listed], top, style)
        if len(tables) == count:
            break
        count = len(tables)
    note = page_note(not_clean([*built.findings, *found.findings]), style)
    pages: list[Cover] = []
    for (label, title), table in zip(own, tables, strict=True):
        edge = border(built.project, title, label, False, (), None, style)
        body = (*(() if pages else head), *table)
        items = (Group(("border",), tuple(edge)), Group(("cover",), body), *note)
        scene = Scene(style.page_width, style.page_height, items, page=label)
        pages.append(Cover(label, title, scene))
    return tuple(pages)


def _head(built: BuiltProject, style: Style) -> tuple[list[Shape], float]:
    """Return the texts above the table, and the y where the table can start."""
    unit, stated = style.grid, built.title_block
    inner = Frame(style).inner
    room = inner.w - 2 * _CLEAR * unit
    middle = inner.x + inner.w / 2
    y = inner.y + _CLEAR * unit
    shapes: list[Shape] = []
    heads: list[tuple[str, Font]] = [(built.project, "package")]
    if stated.get("description"):
        heads.append((stated["description"], "title"))
    for text, role in heads:
        size = style.types[role].size
        for line in _lines(text, role, room, style):
            shapes.append(Text(middle, y + size, line, role, "middle"))
            y += _LEADING * size
        y += unit
    fields = [(caption, stated[key]) for key, caption in _CAPTIONS.items() if key in stated]
    if fields:
        y += unit
        # The captions and the texts are two columns, and the two together stand in the middle.
        gap = 2 * unit
        captions = max(fonts.text_width(caption, "caption", style) for caption, _ in fields)
        texts = [_lines(text, "note", room - captions - gap, style) for _, text in fields]
        wide = max(fonts.text_width(line, "note", style) for lines in texts for line in lines)
        x = middle - (captions + gap + wide) / 2
        for (caption, _), lines in zip(fields, texts, strict=True):
            shapes += _cell(x, y, (caption,), "caption", style)
            shapes += _cell(x + captions + gap, y, lines, "note", style)
            y += _height(lines, style)
    return shapes, y + _CLEAR * unit


def _tables(pages: Sequence[tuple[str, str]], top: float, style: Style) -> list[list[Shape]]:
    """Return the table of *pages* as the shapes of each page of the cover. It starts at *top* on the first one."""
    unit, inset, frame = style.grid, style.title_inset, Frame(style)
    gap = _CLEAR * unit
    bottom, later = frame.title.y - gap, frame.inner.y + gap
    # The first column is as wide as its widest text, and the second one takes the rest.
    first, second = (
        max(fonts.text_width(text, "note", style) for text in texts) + 2 * inset
        for texts in zip(("SHEET", "TITLE"), *pages, strict=True)
    )
    for columns in (1, 2):
        most = (frame.inner.w - (columns + 1) * gap) / columns
        width = min(most, max(first + second, _WIDTH * unit))
        rows = [(n, _lines(title, "note", width - first - 2 * inset, style)) for n, title in pages]
        if top + _ROW * unit + sum(_height(lines, style) for _, lines in rows) <= bottom:
            break
    # The rows of each column, on each page.
    leaves: list[list[list[_Row]]] = [[[]]]
    y = top + _ROW * unit
    for row in rows:
        tall = _height(row[1], style)
        # A row that is taller than a page still draws, alone in its column of a later page.
        if y + tall > bottom and (leaves[-1][-1] or len(leaves) == 1):
            if len(leaves[-1]) < columns:
                leaves[-1].append([])
            else:
                leaves.append([[]])
            y = (top if len(leaves) == 1 else later) + _ROW * unit
        leaves[-1][-1].append(row)
        y += tall
    step = width + gap
    left = frame.inner.x + (frame.inner.w - columns * step + gap) / 2
    return [
        [
            shape
            for k, column in enumerate(leaf)
            if column
            for shape in _column(left + k * step, later if n else top, width, first, column, style)
        ]
        for n, leaf in enumerate(leaves)
    ]


def _column(
    x: float, top: float, width: float, first: float, rows: Sequence[_Row], style: Style
) -> list[Shape]:
    """Return one column of the table with its header. The titles stand *first* right of *x*."""
    inset, y = style.title_inset, top
    shapes: list[Shape] = []
    for label, lines in (("SHEET", ("TITLE",)), *rows):
        role: Font = "note" if shapes else "caption"
        if shapes:
            shapes.append(Line(x, y, x + width, y, "grid"))
        shapes += _cell(x + inset, y, (label,), role, style)
        shapes += _cell(x + first + inset, y, lines, role, style)
        y += _height(lines, style)
    shapes.append(Line(x + first, top, x + first, y, "grid"))
    return [Rect(x, top, width, y - top, "grid"), *shapes]


def _cell(x: float, y: float, lines: Sequence[str], role: Font, style: Style) -> list[Text]:
    """Return *lines* at *x*, with the first one in the middle of a row that starts at *y*."""
    size = style.types[role].size
    base = y + _ROW * style.grid / 2 + size / 3
    return [Text(x, base + n * _LEADING * size, line, role) for n, line in enumerate(lines)]


def _height(lines: Sequence[str], style: Style) -> float:
    """Return the height of a row of the table, or of a field, whose text has *lines*."""
    return _ROW * style.grid + (len(lines) - 1) * _LEADING * style.types["note"].size


def _lines(text: str, role: Font, width: float, style: Style) -> tuple[str, ...]:
    """Return *text* as lines no wider than *width*. A word that is wider breaks between two letters."""
    found: list[str] = []
    for line in fonts.wrapped(text, role, width, style):
        while len(line) > 1 and fonts.text_width(line, role, style) > width:
            fits = [
                n for n in range(1, len(line)) if fonts.text_width(line[:n], role, style) <= width
            ]
            found.append(line[: max(fits, default=1)])
            line = line[len(found[-1]) :]
        found.append(line)
    return tuple(found)
