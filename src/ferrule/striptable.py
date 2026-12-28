"""Draw a terminal strip as a table, for a sheet whose `show=` lists it.

`table()` lays out the table of one strip from the build, and `laid()` places
tables on pages. `ferrule.grid.page` says where on a page the tables may stand,
and where the pages draw each terminal. This module knows nothing of the grid.

The table has a row for each block of the strip, from the first one down.
The cells of a row, from left to right, are:

- INTERIOR, each far end in the strip's own location, and WIRE, the number
  of its wire;
- the marking of the terminal, in a box;
- a second box, for the jumpers. A jumper bar is a line with a dot at each
  terminal that it joins. A ground block with no jumper bar has an earth mark
  there. The cell has no room for a bar and the mark. A comb is a line with
  two dots left of the marking;
- WIRE and EXTERIOR, the same for every other far end. A rail with no known
  location, such as an incoming line, and a core of a cable are here.
  A spare terminal says "spare" here;
- DRAWN AT, a reference to each place where the pages draw the terminal, or its
  name at the end of a line.

A block with several levels has these cells once for each level, side by
side. DRAWN AT is there once, and each of its lines names the level.

What lands on a terminal comes from `ferrule.terminallist.landed`, as it does
in the terminal list. Terminals that share a marking are one row with their
count, such as "3 (x9)". When a jumper bar joins them, the row has one dot. A
bank that has no terminal left for a wire has a row under the strip. The table
draws no bar to that row, because the line would cross the blocks between. The
terminal list names the bar. An end stop is an empty box over, between or under
the blocks. A strip with no terminals says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, NamedTuple, TypeAlias

from ferrule import fonts
from ferrule.built import BuiltStrip
from ferrule.ends import Ends
from ferrule.frame import page_title
from ferrule.ids import NodeId, TerminalId
from ferrule.rows import CLEAR, ROW, cell, height
from ferrule.scene import Anchor, Box, Circle, Font, Group, Line, Rect, Shape, Text
from ferrule.style import STYLE, Style
from ferrule.symbols import earth_mark
from ferrule.terminallist import Landed, landed


class _Kind(NamedTuple):
    """One kind of column: its head, its least width in grid units, and how its texts stand."""

    head: str
    least: float
    role: Font
    anchor: Anchor


_Name = Literal["inside", "in", "marking", "jumper", "out", "outside", "drawn"]

# The columns from left to right. All but the last one repeat for each level.
_COLUMNS: dict[_Name, _Kind] = {
    "inside": _Kind("INTERIOR", 11, "note", "end"),
    "in": _Kind("WIRE", 6, "number", "middle"),
    "marking": _Kind("", 4, "note", "middle"),
    "jumper": _Kind("", 3, "note", "middle"),
    "out": _Kind("WIRE", 6, "number", "middle"),
    "outside": _Kind("EXTERIOR", 11, "note", "start"),
    "drawn": _Kind("DRAWN AT", 9, "xref", "start"),
}

# These lengths count grid units: from a text to the side of its cell, the height of an end stop,
# from the tag to the heads of the columns, and from the middle of a comb to the marking's box.
_INSET = 0.8
_STOP = 0.6
_TITLE = 2
_COMB = 0.7

_At: TypeAlias = tuple[_Name, int]
"""A column and its level."""

_DRAWN: _At = ("drawn", 1)


@dataclass(frozen=True)
class _Row:
    """One block: the lines of text in each cell, and the levels with an earth mark.

    `cells` is the height of its cells in points, and `tall` that height with the end stop
    after the block, if there is one.
    """

    texts: Mapping[_At, tuple[str, ...]]
    earths: frozenset[int]
    cells: float
    tall: float


@dataclass(frozen=True, order=True)
class _Jumper:
    """A bar or a comb on one level, from a row to a later one, or in one row whose terminals share a marking."""

    level: int
    comb: bool
    first: int
    last: int


@dataclass(frozen=True)
class Table:
    """The table of one strip, not placed yet. `places` holds the left side and the width of each column.

    `note` is what the table prints when it has no rows.
    """

    strip: BuiltStrip
    rows: tuple[_Row, ...]
    jumpers: tuple[_Jumper, ...]
    places: Mapping[_At, tuple[float, float]]
    style: Style
    note: str = ""

    @property
    def width(self) -> float:
        """The width of the table, in points."""
        return sum(self.places[_DRAWN])

    def tall(self, start: int, stop: int) -> float:
        """Return the height of the rows from *start* up to *stop*, with the tag and the heads."""
        return self._head + sum(row.tall for row in self.rows[start:stop])

    @property
    def _head(self) -> float:
        above = _STOP * (0 in self.strip.stops)
        return (_TITLE + ROW + above) * self.style.grid

    def part(self, x: float, y: float, start: int, stop: int) -> Group:
        """Return the rows from *start* up to *stop* with the tag and the heads, from (x, y) on."""
        style, unit = self.style, self.style.grid
        levels = [level for name, level in self.places if name == "marking"]
        # The boxes of the marking and the jumpers of each level, as one box.
        boxes = [
            (x + self.places["marking", n][0], x + sum(self.places["jumper", n])) for n in levels
        ]
        middle = (boxes[0][0] + boxes[-1][1]) / 2
        shapes: list[Shape] = [
            Text(middle, y, page_title(self.strip.tag, start > 0), "tag", "middle"),
            Text(middle, y + 1.4 * unit, self.strip.location, "description", "middle"),
        ]
        heads = y + _TITLE * unit
        y += self._head
        if not self.rows:
            shapes += cell(middle, heads, (self.note,), "note", style, "middle")
            return Group(("strip",), tuple(shapes), (("strip", self.strip.tag),))
        for at in self.places:
            shapes += self._texts(x, heads, at, (_COLUMNS[at[0]].head,), "caption")
        if len(levels) > 1:
            for level, (left, right) in zip(levels, boxes, strict=True):
                words = (f"LEVEL {level}",)
                shapes += cell((left + right) / 2, heads, words, "caption", style, "middle")

        def end_stop(top: float) -> list[Shape]:
            return [Rect(a, top, b - a, _STOP * unit, "symbol") for a, b in boxes]

        if start == 0 and 0 in self.strip.stops:
            shapes += end_stop(y - _STOP * unit)
        top = foot = y
        for n in range(start, stop):
            row = self.rows[n]
            foot = y + row.cells
            shapes += [Line(x, at, x + self.width, at, "grid") for at in (y, foot)]
            for level in levels:
                for name in ("marking", "jumper"):
                    left, wide = self.places[name, level]
                    shapes.append(Rect(x + left, y, wide, row.cells, "symbol"))
            for at, lines in row.texts.items():
                shapes += self._texts(x, y, at, lines, tall=row.cells)
            for level in row.earths:
                left, wide = self.places["jumper", level]
                ex, ey = x + left + wide / 2, y + row.cells / 2
                shapes += [Line(ex, y, ex, ey, "symbol"), *earth_mark(ex, ey, style)]
            for each in self.jumpers:
                if each.first <= n <= each.last:
                    shapes += self._jumper(x, y, each, n)
            if row.tall > row.cells:
                shapes += end_stop(foot)
            y += row.tall
        sides = [left for (name, _), (left, _) in self.places.items() if name != "out"]
        shapes += [Line(x + side, top, x + side, foot, "grid") for side in [*sides, self.width]]
        return Group(("strip",), tuple(shapes), (("strip", self.strip.tag),))

    def _texts(
        self,
        x: float,
        y: float,
        at: _At,
        lines: Sequence[str],
        role: Font | None = None,
        tall: float = 0,
    ) -> list[Text]:
        """Return *lines* in the column *at* of the table at *x*, in a row at *y*."""
        kind, (left, wide), inset = _COLUMNS[at[0]], self.places[at], _INSET * self.style.grid
        dx = {"start": inset, "middle": wide / 2, "end": wide - inset}[kind.anchor]
        found = cell(x + left + dx, y, lines, role or kind.role, self.style, kind.anchor, tall)
        return [text for text in found if text.text]

    def _jumper(self, x: float, y: float, each: _Jumper, n: int) -> list[Shape]:
        """Return what row *n* at *y* draws of *each*: a dot at an end, and the line that goes on from there.

        The line goes on over an end stop, and to the edge of the table where a page ends.
        """
        left, wide = self.places["marking" if each.comb else "jumper", each.level]
        jx = x + left + (-_COMB * self.style.grid if each.comb else wide / 2)
        row = self.rows[n]
        middle = y + row.cells / 2
        above = middle if n == each.first else y
        below = middle if n == each.last else y + row.tall
        ends = n in (each.first, each.last)
        dot: list[Shape] = [Circle(jx, middle, self.style.dot, "line", True)] if ends else []
        return [*dot, Line(jx, above, jx, below, "line")] if above < below else dot


def rowed(strip: BuiltStrip, ends: Ends) -> set[NodeId]:
    """Return each terminal of *strip*, and each full bank, that has a row in its table."""
    return {each.node for each in landed(strip, ends)}


def table(
    strip: BuiltStrip,
    ends: Ends,
    drawn: Mapping[NodeId, str],
    room: float,
    style: Style = STYLE,
) -> Table:
    """Return the table of *strip*, made to fit a width of *room* points when its texts let it.

    *drawn* holds the references to the places where the pages draw each terminal.
    """
    found = landed(strip, ends)
    counts = Counter(t.marking for t in strip.terminals)
    first = {t.marking: t for t in reversed(strip.terminals)}
    levels = max((t.level for t in strip.terminals), default=1)
    banks = {t.bank: t.level for t in strip.terminals}
    # The terminals of each block, by the number of the block and the level. A full bank that has
    # no terminal left for a wire stands under the strip, on the level of its terminals.
    blocks: dict[int, dict[int, Landed]] = {}
    for n, each in enumerate(found, len(strip.terminals) + 1):
        if isinstance(each.node, TerminalId):
            t = first[each.marking]
            blocks.setdefault(t.position, {})[t.level] = each
        else:
            blocks[n] = {banks.get(each.marking, 1): each}

    rows: list[_Row] = []
    at: dict[NodeId, tuple[int, int]] = {}
    order = sorted(blocks)
    for n, position in enumerate(order):
        texts: dict[_At, tuple[str, ...]] = {}
        cited: list[str] = []
        earths: set[int] = set()
        for level, each in sorted(blocks[position].items()):
            held = isinstance(each.node, TerminalId)
            if held:
                at[each.node] = n, level
            many = counts[each.marking] if held else 1
            texts["marking", level] = (each.marking + (f" (x{many})" if many > 1 else ""),)
            inside = [w for w in each.wires if ends.location(w[0]) == strip.location]
            outside = [w for w in each.wires if w not in inside]
            texts["inside", level] = tuple(str(far) for far, _ in inside)
            texts["in", level] = tuple(number for _, number in inside)
            texts["out", level] = tuple(number for _, number in outside)
            texts["outside", level] = tuple(str(far) for far, _ in outside)
            if each.spare:
                texts["outside", level] = ("spare",)
            part = first[each.marking].terminal_part if held else None
            if part is not None and part.kind == "ground" and not each.bars:
                earths.add(level)
            if refs := drawn.get(each.node):
                least = (_COLUMNS["drawn"].least - 2 * _INSET) * style.grid
                wide = max(least, fonts.narrowest(refs, style))
                name = f"LEVEL {level} " if levels > 1 else ""
                cited += [name + line for line in fonts.wrapped(refs, "xref", wide, style)]
        texts[_DRAWN] = tuple(cited)
        after = order[n + 1] if n + 1 < len(order) else position + len(strip.terminals)
        stop = any(position <= each < after for each in strip.stops)
        cells = max(height(len(ls), _COLUMNS[name].role, style) for (name, _), ls in texts.items())
        tall = cells + stop * _STOP * style.grid
        rows.append(_Row(texts, frozenset(earths), cells, tall))
    jumpers = {
        _Jumper(level, comb, n, at[far][0])
        for each in found
        for comb, joined in ((False, each.bars), (True, each.combs))
        for far in joined
        # A line to a full bank would cross the blocks between, so there is none.
        if each.node in at and far in at
        for n, level in [at[each.node]]
        # Terminals that share a marking are joined in one row.
        if n <= at[far][0]
    }
    places = _places(rows, levels, bool(strip.combs), False, style)
    if sum(places[_DRAWN]) > room:
        places = _places(rows, levels, bool(strip.combs), True, style)
    result = Table(strip, tuple(rows), tuple(sorted(jumpers)), places, style)
    return result if rows else replace(result, note="no terminals declared")


def _places(
    rows: Sequence[_Row], levels: int, combs: bool, tight: bool, style: Style
) -> dict[_At, tuple[float, float]]:
    """Return the left side and the width of each column. With *tight*, a column is only as wide as its texts."""
    unit = style.grid
    widths: dict[_Name, float] = {}
    for name, kind in _COLUMNS.items():
        lines = [
            text for row in rows for at, ls in row.texts.items() if at[0] == name for text in ls
        ]
        wide = max(
            fonts.text_width(kind.head, "caption", style),
            *(fonts.text_width(line, kind.role, style) for line in lines),
            0,
        )
        widths[name] = wide + 2 * _INSET * unit
        if not tight:
            widths[name] = max(widths[name], kind.least * unit)
    # The jumpers and the head of a level need their room in every table.
    widths["jumper"] = _COLUMNS["jumper"].least * unit
    if levels > 1:
        head = fonts.text_width(f"LEVEL {levels}", "caption", style) + 2 * style.clear_gap
        widths["marking"] = max(widths["marking"], head - widths["jumper"])
    if combs:
        widths["in"] += unit
    repeated: list[_At] = [(n, k) for k in range(1, levels + 1) for n in _COLUMNS if n != "drawn"]
    found: dict[_At, tuple[float, float]] = {}
    x = 0.0
    for name, level in [*repeated, _DRAWN]:
        found[name, level] = x, widths[name]
        x += widths[name]
    return found


def too_wide(each: Table) -> Table:
    """Return *each* with no rows. It prints the name of the strip and a note that the table is too wide for the page."""
    places = _places((), 1, False, False, each.style)
    return replace(each, rows=(), jumpers=(), places=places, note="too wide for this page")


def laid(tables: Iterable[Table], first: Box, room: Box, style: Style = STYLE) -> list[list[Group]]:
    """Return the tables of each page, placed.

    The tables stand under each other in the order of *tables*, then in the
    next column, and then on the next page. *first* is the room on the first
    page, and *room* that on each later one. A table that is longer than a
    whole column breaks between two blocks. Each part of it has the tag and the heads.
    """
    unit = style.grid
    pages: list[list[Group]] = [[]]
    box, x, y, wide = first, first.x, first.y, 0.0
    for each in tables:
        start, count = 0, len(each.rows)
        while True:
            left = box.y + box.h - y + 1e-6
            stop = next(
                (n for n in range(count, start, -1) if each.tall(start, n) <= left),
                start,
            )
            whole = stop == count and each.tall(start, stop) <= left
            top, blank = y == box.y, not pages[-1] and box == room
            fits = x + each.width <= box.x + box.w + 1e-6
            if blank or (fits and (whole or (top and stop > start))):
                # A block that is taller than a page still draws, alone on its page.
                stop = max(stop, min(start + 1, count))
                pages[-1].append(each.part(x, y, start, stop))
                y += each.tall(start, stop) + (CLEAR + 1) * unit
                wide = max(wide, each.width)
                if stop == count:
                    break
                start = stop
            elif not top:
                x, y, wide = x + wide + (CLEAR + 2) * unit, box.y, 0.0
            else:
                pages.append([])
                box, x, y, wide = room, room.x, room.y, 0.0
    return pages
