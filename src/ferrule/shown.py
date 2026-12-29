"""Place what the `show=` of a sheet draws under each other on pages, and break it where a page ends.

`laid()` takes the table of each strip (`ferrule.striptable`) and the drawing of each cable
(`ferrule.cablesheet`), in the order of the `show=`. `ferrule.grid.page` says where on a page they
may stand. This module knows nothing of the grid.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from ferrule import fonts
from ferrule.rows import CLEAR
from ferrule.scene import Box, Group
from ferrule.style import STYLE, Style


class Shown(Protocol):
    """A table of a strip, or the drawing of a cable, not placed yet. A page can end between two of its `rows`."""

    @property
    def rows(self) -> Sequence[object]:
        """What it draws under its head, from the top down."""
        ...

    @property
    def width(self) -> float:
        """Its width, in points."""
        ...

    def tall(self, start: int, stop: int) -> float:
        """Return the height of the rows from *start* up to *stop*, with the head."""
        ...

    def part(self, x: float, y: float, start: int, stop: int) -> Group:
        """Return the rows from *start* up to *stop* with the head, from (x, y) on."""
        ...


def laid(shown: Iterable[Shown], first: Box, room: Box, style: Style = STYLE) -> list[list[Group]]:
    """Return what each page has of *shown*, placed.

    The items stand under each other in the order of *shown*, then in the
    next column, and then on the next page. *first* is the room on the first
    page, and *room* that on each later one. An item that is longer than a
    whole column breaks between two rows. Each part of it has the head.
    """
    unit = style.grid
    pages: list[list[Group]] = [[]]
    box, x, y, wide = first, first.x, first.y, 0.0
    for each in shown:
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
                # A row that is taller than a page still draws, alone on its page.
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


def cited(refs: str, least: float, style: Style) -> tuple[str, ...]:
    """Return the references *refs* as the lines of a DRAWN AT column that is at least *least* wide."""
    return fonts.wrapped(refs, "xref", max(least, fonts.narrowest(refs, style)), style)
