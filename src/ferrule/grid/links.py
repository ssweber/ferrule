"""Draw the mark of a mechanical interlock: a dashed line between two symbols, with an open triangle on it.

`linked(placed)` returns the page with the shapes of each entry of layer
"links". Every symbol and every text has its place before that, and none of
them moves for a link. The placement keeps a description that stands between
the two symbols narrow, to leave the line room (`_Placer._free`). Sam ruled on
the look (`docs/decisions.md`).

The line runs from the one symbol to the other, in the pen of the dashed link
between their poles. It starts at that link where the link passes the outer
poles, and at the pole elsewhere, as on a US contactor. Each text that stands
on it interrupts it, with the clear paper that the text needs. A piece that is
shorter than one dash is left out, because it would look like a dot.

No other device stands under the upper symbol before the lower one
(`Glyph.interlocked`), so the line is straight. When the two stand in two
columns, it has one step, right above the lower symbol. Another device can
stand further up in that column.

The triangle points down on every page. It stands in the middle of the longest
part of the line where it touches no text, no symbol and no wire. When the
triangle or the line has no room, the page draws neither, and it gets a
`page-crowded` warning (`ferrule.grid.overlaps`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from itertools import pairwise
from typing import TypeAlias

from ferrule import fonts, symbols
from ferrule.grid.layers import AtCell, Entry
from ferrule.grid.placed import Placed
from ferrule.scene import Box, Line, Polygon, Shape

_Part: TypeAlias = tuple[float, float]
"""A part of a straight line: where it starts and where it ends."""

_Span: TypeAlias = tuple[float, float, float, float]
"""Where a box starts and ends along the lines of the page, and then across them."""

_Spot: TypeAlias = tuple[float, float]
"""A place along the lines of the page and across them."""


_ASPECT = 0.8
"""The height of the triangle of an interlock over its width."""


def linked(placed: Placed, wires: Iterable[Box]) -> Placed:
    """Return *placed* with the shapes of each entry of layer "links". *wires* are the lines of the page."""
    links = {i for i, entry in enumerate(placed.entries) if entry.layer == "links"}
    others = [put for put in placed.puts if put.entry not in links]
    texts = [fonts.clear(text, placed.style) for put in others for text in put.texts]
    inks = [*wires, *(symbols.ink([shape], placed.style) for put in others for shape in put.shapes)]
    puts = (
        replace(put, shapes=_link(placed, placed.entries[put.entry], texts, inks))
        if put.entry in links
        else put
        for put in placed.puts
    )
    return replace(placed, puts=tuple(puts))


def _link(placed: Placed, entry: Entry, texts: list[Box], inks: list[Box]) -> tuple[Shape, ...]:
    """Return the triangle and the line of *entry*, clear of *texts*, or nothing when one has no room.

    The triangle is clear of *inks* too.
    """
    style, flow = placed.style, placed.flow
    dash = style.pens.link.dash or 0.0
    half = style.sizes.interlock_half
    high = _ASPECT * half
    path = _path(placed, entry, [flow.spans(box) for box in texts])
    solid = [*texts, *inks, *(sym.box for sym in placed.glyphs)]
    grown = [Box(b.x - half, b.y - high, b.w + 2 * half, b.h + 2 * high) for b in solid]
    # The triangle stands clear of a corner of the line too.
    corner = max(half, high)
    spots = [
        (stop - start, _at(run, (start + stop) / 2))
        for run in pairwise(path)
        for start, stop in _open(run, [flow.spans(box) for box in grown], corner)
    ]
    if not spots:
        return ()
    x, y = flow.xy(*max(spots, key=lambda each: each[0])[1])
    triangle = Polygon(((x - half, y - high), (x + half, y - high), (x, y + high)), "detail")
    # A level line meets the two sides of the triangle halfway up, where it is half as wide.
    gaps = [flow.spans(box) for box in (*texts, Box(x - half / 2, y - high, half, 2 * high))]
    lines = [
        Line(*flow.xy(*_at(run, start)), *flow.xy(*_at(run, stop)), "link")
        for run in pairwise(path)
        for start, stop in _open(run, gaps)
        if stop - start >= dash
    ]
    return (triangle, *lines) if lines else ()


def _path(placed: Placed, entry: Entry, texts: list[_Span]) -> list[_Spot]:
    """Return the corners of the line of *entry*, from the one symbol to the other.

    A step in the line stands past every symbol over the second one, in the middle of the
    longest part that *texts* leave free.
    """
    poles: list[_Span] = []
    for at in (entry.at, entry.to):
        assert isinstance(at, AtCell)
        index = placed.grid.cells[at.track, at.column].glyph
        assert index is not None
        sym = placed.glyphs[index]
        links = [shape for shape in sym.shapes if isinstance(shape, Line) and shape.role == "link"]
        link = placed.flow.spans(symbols.ink(links or sym.shapes, placed.style))
        lines = [placed.flow.across(pin.x, pin.y) for pin in sym.pins]
        # A link that shows only between the poles ends before the outer poles do.
        through = link[2] < min(lines) and max(lines) < link[3]
        poles.append(link if through else placed.flow.spans(sym.box))
    (a0, a1, _, top), (b0, b1, bottom, _) = poles
    # The link of the first symbol ends on a dash, so the line starts one gap later.
    gap = placed.style.pens.link.dash or 0.0
    first, last = ((a0 + a1) / 2, top + gap), ((b0 + b1) / 2, bottom - gap)
    if first[0] == last[0]:
        return [first, last]
    left, right = sorted((first[0], last[0]))
    boxes = [placed.flow.spans(sym.box) for sym in placed.glyphs]
    over = [stop for a, b, _, stop in boxes if a < right and left < b and stop < bottom]
    start = max(first[1], *over)
    free = _open(((last[0], start), last), texts) or [(start, last[1])]
    step = sum(max(free, key=lambda part: part[1] - part[0])) / 2
    return [first, (first[0], step), (last[0], step), last]


def _at(run: tuple[_Spot, _Spot], place: float) -> _Spot:
    """Return the spot of *run* that is at *place* on the axis that it runs along."""
    (a0, c0), (a1, _) = run
    return (a0, place) if a0 == a1 else (place, c0)


def _open(run: tuple[_Spot, _Spot], blocks: list[_Span], short: float = 0.0) -> list[_Part]:
    """Return the parts of *run* that no box of *blocks* covers. *short* is left out at each end."""
    (a0, c0), (a1, c1) = run
    if a0 == a1:
        hit = [(start, stop) for left, right, start, stop in blocks if left < a0 < right]
        low, high = sorted((c0, c1))
    else:
        hit = [(start, stop) for start, stop, left, right in blocks if left < c0 < right]
        low, high = sorted((a0, a1))
    low, high = low + short, high - short
    found: list[_Part] = []
    for start, stop in sorted(hit):
        if low < min(start, high):
            found.append((low, min(start, high)))
        low = max(low, stop)
    return [*found, (low, high)] if low < high else found
