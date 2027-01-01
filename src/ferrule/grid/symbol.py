"""The symbol of a glyph, drawn in a style: the one way that a module of the grid gets a symbol.

`symbols.symbol()` puts the slots of the texts where its `texts` argument
says, and it takes the default style's text settings when a caller passes
none. `symbol()` here always passes `style.labels`, so each page of the grid
puts the texts where its own style says. `tests/test_layers.py` checks that
no other module of the grid calls `symbols.symbol()`, `symbols.spread()`,
`symbols.stubs()`, `symbols.picture()` or `symbols.name_mark()`.

A name has no symbol in a set. `NAME_MARKS` says what each kind of name
draws and where its references stand, and `name_mark()` draws it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from types import MappingProxyType

from ferrule import symbols
from ferrule.grid.cells import CAPSULES, Glyph, GlyphKind
from ferrule.labels import as_read, labels_of
from ferrule.style import Style


def symbol(glyph: Glyph, style: Style, chained: bool = False) -> symbols.Symbol:
    """Return the symbol of *glyph* in *style*, with its slots where `style.labels` says.

    Its lines run the way that `Style.circuits` says. The glyph must name a symbol: a name,
    an arrow or a join has none. A span's symbol is its box over lines one
    line gap apart (`spread()`). Every symbol has a chevron at a pin for
    each plug of `Glyph.plugs`. When a line of the glyph has a pin on its
    right, such as the `Return` pin of a load, every symbol has pin "out".
    When a line comes to the glyph from the left, every symbol has pin "in".
    A thermocouple has none where a block starts from it. A load where two
    lines or more end, such as a coil on L1 and L2, has no lead on its right.
    *chained* is as in `ferrule.labels.Labels.slots()`.
    """
    assert glyph.symbol is not None
    if glyph.parts:
        return spread(glyph, tuple(i * style.line_gap for i in range(glyph.lines)), style)

    ends = glyph.kind == "end" and glyph.lines > 1
    ends = ends and all(first and last is None for first, last in glyph.pins)

    def drawn(through: bool) -> symbols.Symbol:
        assert glyph.symbol is not None
        return symbols.symbol(
            glyph.symbol,
            glyph.lines,
            glyph.nc,
            style,
            style.labels,
            glyph.plugs,
            through,
            _terminals(glyph),
            glyph.loop,
            ends,
            chained,
        )

    found = drawn(any(last is not None for _, last in glyph.pins))
    if glyph.kind != "source" and found.pin("in", 0) is None:
        return drawn(True)
    return found


def _terminals(glyph: Glyph) -> symbols.Terminals:
    """Return each pin of *glyph* that has a name.

    A PLC card draws a terminal there, and a transformer draws a lead.
    """
    found: list[tuple[symbols.PinName, int]] = []
    for line, (first, last) in enumerate(glyph.pins):
        found += [("in", line)] if first is not None else []
        found += [("out", line)] if last is not None else []
    return tuple(found)


def full_lines(glyph: Glyph) -> list[int]:
    """Return the lines of the span *glyph* that have a part or a pin, in order.

    The other lines are empty. The box of the span ends at the last of
    these lines (`spread`).
    """
    return [k for k, part in enumerate(glyph.parts) if part or any(glyph.pins[k])]


def spread(glyph: Glyph, ys: tuple[float, ...], style: Style) -> symbols.Symbol:
    """Return the box of the span *glyph* in *style*, with its lines at *ys* across the lines (`symbols.spread`).

    A cable's capsule has room for what each core prints (`Glyph.printed`).
    It draws the spare cores of `Glyph.spares` on its last lines, and a
    chevron at a pin for each plug of `Glyph.plugs`.
    """
    assert glyph.symbol is not None
    # An empty line of the span stands on the last line before it that is not empty. So a capsule
    # draws nothing for it, and a box that a page cut splits ends at its last pin.
    full = full_lines(glyph)
    ys = tuple(ys[max((k for k in full if k <= line), default=line)] for line in range(len(ys)))
    return symbols.spread(
        glyph.symbol,
        ys,
        style,
        style.labels,
        glyph.printed if glyph.symbol in CAPSULES else (),
        len(glyph.spares),
        glyph.plugs,
        _terminals(glyph),
    )


def marks_figure(glyph: Glyph, style: Style) -> bool:
    """Say whether the reference from part *glyph* to its figure has a mark.

    `Labels.card_mark` decides it for a PLC card. Every other part has the
    mark.
    """
    return symbol(glyph, style).names != "card" or labels_of(style).card_mark


@cache
def picture(name: str, nc: bool, style: Style) -> symbols.Picture:
    """Return contact *name* as a contact list draws it: small, with its line running to the right.

    It is `symbols.picture()` on a grid unit that is `Style.contact_scale`
    of the page's. So every length of the symbol shrinks alike, and the pens
    stay. A list reads from left to right on an upright page too.
    """
    small = replace(style.pitch, unit=style.pitch.unit * style.contact_scale)
    return symbols.picture(name, nc, as_read(replace(style, pitch=small)))


@cache
def roomy(style: Style, gap: float, stub: float, half: float, width: float) -> Style:
    """Return *style* with the sizes that the texts of one symbol need.

    *gap* is the space between two lines of the symbol, and *stub* the
    length of its stubs. Both are on the grid. *half* is how far a box
    reaches past its first line and its last, and *width* how long the
    box is along its lines. A symbol drawn in the returned style has the
    same form as one drawn in *style*.
    """
    unit = style.grid
    return replace(
        style,
        pitch=replace(style.pitch, pole=round(gap / unit), stub=round(stub / unit)),
        symbols=replace(style.symbols, box_half_height=half / unit, width=width / unit),
    )


def spreads(name: str, style: Style) -> bool:
    """Say whether symbol *name* in *style* can stand as one box over the rows of a span.

    Its entry in the set says so (`symbols.Entry.spread`).
    """
    return symbols.entry(name, style.symbol_set).spread is not None


def prints(name: str, style: Style) -> symbols.Names:
    """Say where symbol *name* in *style* prints the names of its pins (`symbols.Symbol.names`)."""
    return symbols.symbol(name, style=style, labels=style.labels).names


def outputs(name: str, style: Style) -> int:
    """Return how many outputs symbol *name* in *style* has a place for beside a `Return` pin (`symbols.Entry.outputs`)."""
    return symbols.entry(name, style.symbol_set).outputs


def stubs(name: str, lines: int, style: Style) -> frozenset[symbols.StubName]:
    """Return the stubs that symbol *name* on *lines* lines has a pin for in *style*."""
    return symbols.stubs(name, lines, style)


@dataclass(frozen=True)
class NameMark:
    """What a name of one kind draws, and where its references stand.

    `mark` is what stands at the end of each line of the name: nothing, an
    arrow, a terminal or an earth mark (`symbols.Mark`). When `beside` is
    True and the name stands beside its line, its references stand beside
    the name, on the side away from the line, such as
    "CALL_HEAT 15 (8-06)". Otherwise
    they stand under the name, or over it when the name stands over its
    line (`symbols.name_mark`).

    When `turned` is True, the name and its references at the end of an
    upright line read as the wire numbers of the page do.

    A name of one line prints the number of its line after its words,
    such as "CALL_HEAT 15", when no line runs into it. When `numbered` is
    True, it does so when a line runs into it too
    (`ferrule.grid.layers`).
    """

    mark: symbols.Mark
    beside: bool = False
    numbered: bool = False
    turned: bool = False


NAME_MARKS: Mapping[GlyphKind, NameMark] = MappingProxyType(
    {
        "rail": NameMark("name"),
        "point": NameMark("name"),
        # The Tumbler PDF prints the references of an arrow to another sheet beside its
        # name. The arrow prints the number of its line after its words, as "CALL_HEAT 15".
        "arrow": NameMark("arrow", beside=True, numbered=True),
        "return": NameMark("return"),
        # The name of an earth pin ends at the terminal of the pin, as a return does.
        "pin": NameMark("return"),
        "ground": NameMark("earth"),
        # The references of each end of a page cut stand beside its name, and both turn with
        # an upright line. Then the ends of a cut of three lines, one pole
        # pitch apart, print their references apart.
        "onward": NameMark("arrow", beside=True, turned=True),
        "from": NameMark("name", beside=True, turned=True),
    }
)
"""What each kind of glyph of `ferrule.grid.cells.NAME_KINDS` draws at its name."""


def over_text(glyph: Glyph, sides: frozenset[symbols.Side], style: Style) -> bool:
    """Say whether *glyph* is an arrow that stands over its text (`Labels.arrow_over_text`).

    *sides* holds each side of the page on which a line leaves the glyph.
    An arrow that a row comes in from has a line on another side than the
    top, and it never stands over its text.
    """
    return glyph.kind == "arrow" and sides == {"top"} and labels_of(style).arrow_over_text


def name_mark(
    glyph: Glyph,
    sides: frozenset[symbols.Side],
    ends: tuple[tuple[float, float], ...],
    style: Style,
) -> symbols.Symbol:
    """Return what the name *glyph* draws, as `symbols.name_mark` returns it for the kind of the glyph.

    *sides* holds each side of the page on which a line leaves the name,
    and *ends* where each line of the name ends, from the end of line 0.
    """
    found = NAME_MARKS[glyph.kind]
    under = over_text(glyph, sides, style)
    # The line of a glyph that joins another one goes on to that one, so no mark ends it.
    mark = found.mark if glyph.joins is None else "name"
    return symbols.name_mark(sides, ends, mark, style, found.beside, found.turned, under)
