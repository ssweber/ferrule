"""Find each reference of a placed page that does not stand by the glyph that owns it.

A reference belongs to the symbol or the name that prints it (principle 7
of docs/symbols.md). It stands beside the owner or right under it, within
one line: no farther than its own size from the owner's ink or from a
text that the owner prints. A list of references that breaks into lines
has each further line that near to the line before it. The owner is nearer
to it than every other glyph and every text of another glyph. A stub
belongs to no glyph here. Its earth mark and the names that it prints own
only what the stub draws, so a reference that hangs under an earth mark
stands by the stub and not by its symbol.

`tests/test_shapes.py` runs the check on every composed drawing, and
`tests/test_look.py` runs it on the pages of Tumbler and the pump.
"""

from __future__ import annotations

import math

from ferrule import fonts, symbols
from ferrule.grid.layers import AtPort, AtSlot
from ferrule.grid.placed import Placed
from ferrule.scene import Box


def gap(a: Box, b: Box) -> float:
    """Return the distance between two boxes, 0 when they overlap."""
    dx = max(b.x - (a.x + a.w), a.x - (b.x + b.w), 0)
    dy = max(b.y - (a.y + a.h), a.y - (b.y + b.h), 0)
    return math.hypot(dx, dy)


def astray(placed: Placed) -> list[str]:
    """Return each reference of *placed* that stands away from its owner, or nearer another glyph, as a sentence."""
    st = placed.style
    # Each mark and each text of the page, with the glyph that owns it, or None for a stub.
    marks: list[tuple[Box, int | None]] = [(sym.box, i) for i, sym in enumerate(placed.glyphs)]
    texts: list[tuple[Box, int | None, int]] = []
    for n, put in enumerate(placed.puts):
        entry = placed.entries[put.entry]
        if not isinstance(entry.at, AtSlot | AtPort):
            continue
        owner = None if entry.layer == "stubs" else entry.at.glyph
        if put.shapes and entry.layer == "stubs":
            marks.append((symbols.ink(list(put.shapes), st), None))
        texts += [(fonts.box(text, st), owner, n) for text in put.texts]
    found = []
    for n, put in enumerate(placed.puts):
        entry = placed.entries[put.entry]
        if entry.layer != "references" or not isinstance(entry.at, AtSlot):
            continue
        glyph = entry.at.glyph
        for k, text in enumerate(put.texts):
            box = fonts.box(text, st)
            if put.shapes:
                # The small contact or box before the reference is part of it.
                box = _union(box, symbols.ink(list(put.shapes), st))
            own = min(
                [gap(box, b) for b, i in marks if i == glyph]
                + [gap(box, b) for b, i, m in texts if i == glyph and m != n]
                + [gap(box, fonts.box(before, st)) for before in put.texts[:k][-1:]]
            )
            others = [gap(box, b) for b, i in marks if i != glyph]
            others += [gap(box, b) for b, i, _ in texts if i != glyph]
            where = f"page {placed.grid.label}: reference {text.text!r} of glyph {glyph}"
            if own > st.types["xref"].size + 1e-9:
                found.append(f"{where} stands {own:.1f} pt from its owner")
            elif min(others, default=math.inf) <= own:
                found.append(f"{where} stands nearer another glyph than its owner, {own:.1f} pt")
    return found


def _union(a: Box, b: Box) -> Box:
    x, y = min(a.x, b.x), min(a.y, b.y)
    return Box(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)
