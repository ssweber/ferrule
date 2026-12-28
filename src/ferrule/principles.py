"""Measure a style against the eight principles of the look (docs/symbols.md).

`broken(style)` returns each principle that the sizes of *style* break, as
a `Broken` with the number of the principle and what it measured. It
returns nothing for a style with no look (`ferrule.style.Look`), because
such a style makes no promise about its sizes. `ferrule.grid.page.package`
turns each one into a warning, and the pages still draw.

Principles 1 to 7 are about sizes, and this module measures them. Parts
of principles 7 and 8 are about where the grid places texts and lines, and
the tests of the grid check those on drawn pages.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ferrule import fonts, symbols
from ferrule.scene import Font
from ferrule.style import Style, module, pen

# The roles of the texts on the drawing. The title band is not the drawing, so the title is
# left out.
DRAWING: tuple[Font, ...] = (
    "tag",
    "port",
    "cable",
    "description",
    "pin",
    "number",
    "rail",
    "mark",
    "note",
    "zone",
    "caption",
    "xref",
)

# The symbols that principle 2 leaves out: a motor reaches across the three lines of its
# phases, so it is six modules across and not one line high.
TALL = frozenset({"motor", "motor_1ph", "motor_3ph"})

# The ranges that each principle allows.
HIGH = 0.85  # Principle 2: a one-line symbol is at most this share of the line gap high.
PEN = (0.03, 0.04)  # Principle 3: the pen, as a share of the line gap.
STROKE = (0.75, 1.1)  # Principle 3: the stroke of a letter that is not bold, in pens.
MARK = (4.5, 5.5)  # Principle 5: an open round mark, in pens across.
DOT = (3.5, 4.5)  # Principle 5: a filled round mark, in pens across.
SIZES = 3  # Principle 6: the most text sizes on the drawing.
STEP = 1.4  # Principle 6: the largest text size over the smallest.


@dataclass(frozen=True)
class Broken:
    """A principle that a style breaks: its number, and what the style has against what it allows."""

    principle: int
    text: str


def broken(style: Style) -> list[Broken]:
    """Return each principle that the sizes of *style* break, in the order of the principles."""
    if style.look is None:
        return []
    return [
        *_ladder(style),
        *_empty(style),
        *_strokes(style),
        *_weight(style),
        *_marks(style),
        *_texts(style),
        *_gaps(style),
    ]


def _near(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


def _ladder(style: Style) -> list[Broken]:
    """Principle 1: a contact's gap is 1 module, its plate 2, a coil 3 and the line gap 4."""
    assert style.look is not None
    m = module(style.look) * style.pitch.unit
    k = style.sizes
    found = []
    for what, size, count in (
        ("the gap of a contact", 2 * k.plate_half_gap, 1),
        ("the plate of a contact", 2 * k.plate_half_height, 2),
        ("a coil", 2 * k.coil_radius, 3),
    ):
        if not _near(size, count * m):
            found.append(
                Broken(1, f"{what} is {size:g} pt, not {count} modules ({count * m:g} pt)")
            )
    return found


def _empty(style: Style) -> list[Broken]:
    """Principle 2: a symbol on one line leaves about a quarter of the line gap empty.

    The test allows a symbol up to 0.85 of the line gap high.
    """
    assert style.look is not None
    most = HIGH * style.look.line_gap * style.pitch.unit
    table = symbols.ANSI if style.symbol_set == "ansi" else symbols.IEC
    found = []
    for name in sorted(table):
        if name in TALL:
            continue
        for nc in (False, True) if table[name].nc else (False,):
            box = symbols.symbol(name, 1, nc, style).box
            high = style.circuits.across(box.w, box.h)
            if high > most + 1e-9:
                form = " (normally closed)" if nc else ""
                found.append(
                    Broken(2, f"the {name}{form} is {high:g} pt high, more than {most:g} pt")
                )
    return found


def _strokes(style: Style) -> list[Broken]:
    """Principle 3: the pen is 3% to 4% of the line gap, and a letter's stroke is about one pen.

    A bold letter is left out. Principle 4 measures which text is bold.
    """
    assert style.look is not None
    gap = style.look.line_gap * style.pitch.unit
    width = style.pens.line.width
    found = []
    if not PEN[0] * gap - 1e-9 <= width <= PEN[1] * gap + 1e-9:
        found.append(Broken(3, f"the pen is {width / gap:.1%} of the line gap, not 3% to 4%"))
    seen = set()
    for role in DRAWING:
        kind = style.types[role]
        if kind.bold:
            continue
        letter = fonts.stem(role, style)
        if letter is None:
            # The build can't read the stems, and the data-file error says so.
            continue
        stroke = letter / width
        if kind not in seen and not STROKE[0] <= stroke <= STROKE[1]:
            seen.add(kind)
            found.append(
                Broken(
                    3,
                    f"a letter of {kind.size:g} pt has a stroke of {stroke:.2f} pens, not 0.75 to 1.1",
                )
            )
    return found


def _weight(style: Style) -> list[Broken]:
    """Principle 4: a connected line keeps one pen, and a mark by it draws no heavier.

    A text is bold only when its field of `Style.text` says so.
    """
    pens = style.pens
    found = []
    if pens.symbol.width != pens.line.width:
        found.append(
            Broken(
                4, f"a symbol's pen is {pens.symbol.width:g} pt and a wire's {pens.line.width:g}"
            )
        )
    marks = (
        ("a cable mark", pens.detail),
        ("a dashed link", pens.link),
        ("the box of a location", pens.location),
    )
    for what, mark in marks:
        if mark.width > pens.line.width + 1e-9:
            found.append(
                Broken(
                    4,
                    f"the pen of {what} is {mark.width:g} pt, heavier than a wire's {pens.line.width:g}",
                )
            )
    for role in DRAWING:
        if style.types[role].bold and not style.text[role].bold:
            found.append(Broken(4, f"the {role} text is bold"))
    return found


def _marks(style: Style) -> list[Broken]:
    """Principle 5: a filled mark is 3.5 to 4.5 pens across, an open mark 4.5 to 5.5.

    A dot and a junction are filled. A post and a terminal are open.
    """
    assert style.look is not None
    p = pen(style.look) * style.pitch.unit
    k = style.sizes
    marks = [
        ("a dot", 2 * style.dot, DOT),
        ("a junction", 2 * k.junction_radius, DOT),
        ("a post", 2 * k.post_radius, MARK),
        ("a terminal", 2 * k.terminal_radius, MARK),
    ]
    return [
        Broken(5, f"{what} is {size / p:.2f} pens across, not {low:g} to {high:g}")
        for what, size, (low, high) in marks
        if not low - 1e-9 <= size / p <= high + 1e-9
    ]


def _texts(style: Style) -> list[Broken]:
    """Principle 6: the drawing has at most three text sizes, the largest at most 1.4 times the smallest."""
    sizes = sorted({style.types[role].size for role in DRAWING})
    found = []
    if len(sizes) > SIZES:
        listed = ", ".join(f"{size:g}" for size in sizes)
        found.append(Broken(6, f"the drawing has {len(sizes)} text sizes ({listed} pt), not 3"))
    if sizes[-1] > STEP * sizes[0] + 1e-9:
        found.append(
            Broken(6, f"the largest text is {sizes[-1] / sizes[0]:.2f} times the smallest, not 1.4")
        )
    return found


def _gaps(style: Style) -> list[Broken]:
    """Principle 7: a text stands at most half its size from its own symbol."""
    small = min(style.types[role].size for role in DRAWING)
    found = []
    for what, gap in (("a label", style.label_gap), ("a pin name", style.pin_gap)):
        if gap > small / 2 + 1e-9:
            found.append(
                Broken(7, f"{what} stands {gap:g} pt from its symbol, more than {small / 2:g} pt")
            )
    return found
