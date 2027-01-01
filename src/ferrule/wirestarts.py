"""Find where the pages first print the number of each wire that has no number yet.

The build picks the wire numbers before a page exists. So the `ferrule` command builds a
drawing twice when `Style.wire_numbers` names a form (`ferrule.numberforms`). `starts()` lays
out the pages of the first build, and the second build numbers the wires from the places.

The layout makes room for each number. So the first layout has a stand-in for each number
that is not known yet, with the page of its sheet and two digits for the line. All digits are
equally wide. So the final number stands where the stand-in stood, when it has as many
characters. It has more of them on a page such as 2.1 and from the tenth wire on a line. There
the last layout can move a wire, and its number then names a place near it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import partial

from ferrule.built import BuiltProject
from ferrule.grid.cells import cells_of
from ferrule.grid.layers import AtLead
from ferrule.grid.page import package
from ferrule.ids import NodeId
from ferrule.numberforms import Place, form_of
from ferrule.style import Style
from ferrule.xref import line, line_number, line_y, zone


def starts(built: BuiltProject, style: Style) -> dict[NodeId, Callable[[int], str]] | None:
    """Return how to number each wire of *built* that has no number yet, by the id of its point.

    Each value makes a number from a count, such as "2091" from 1. The points come in the order
    in which the pages first print their numbers: page by page, and then line by line. A point
    whose number stands over no line of a row has no entry.

    Return None when *style* numbers the wires in sequence, and when its pages don't print
    what the number would name.
    """
    form = form_of(style)
    if form is None or not form.printed(style):
        return None
    new = {point.id for point in built.points if point.origin == "derived"}
    if not new:
        return {}
    sheets = dict.fromkeys(new, 1)
    for wire in sorted(built.wires, key=lambda wire: wire.sheets, reverse=True):
        if wire.point in new and wire.sheets:
            sheets[wire.point] = wire.sheets[0]
    stood_in = [
        replace(p, name=form.write(_place(str(sheets[p.id]), 0.0, line_y(10, style), style), 1))
        if p.id in new
        else p
        for p in built.points
    ]
    found: dict[NodeId, Callable[[int], str]] = {}
    for page in package(replace(built, points=stood_in), style).pages:
        put, printed = page.placed, []
        for entry in put.entries:
            if entry.layer == "numbers" and isinstance(at := entry.at, AtLead):
                track, column = cells_of(put.grid.glyphs[at.glyph])[at.line]
                port = put.grid.cells[track, column].w
                if port is not None and port.point in new:
                    # The number stands over its line, so the place across the lines is the track.
                    along = put.flow.along(*put.at(at))
                    printed.append((track, along, port.point))
        for track, along, point in sorted(printed, key=lambda each: each[:2]):
            x, y = put.xy(along, put.tracks[track].at)
            place = _place(put.grid.label, x, y, style)
            found.setdefault(point, partial(form.write, place))
    return found


def _place(page: str, x: float, y: float, style: Style) -> Place:
    """Return the place at (*x*, *y*) of page *page*."""
    number = line_number(page, line(y, style), replace(style, border="hundreds"))
    return Place(page, number, zone(x, y, style))
