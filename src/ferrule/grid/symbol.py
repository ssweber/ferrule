"""The symbol of a glyph, drawn in a style: the one way that a module of the grid gets a symbol.

`symbols.symbol()` puts the slots of the texts where its `texts` argument
says, and it takes the default style's text settings when a caller passes
none. `symbol()` here always passes `style.texts`, so each page of the grid
puts the texts where its own style says. `tests/test_layers.py` checks that
no other module of the grid calls `symbols.symbol()` or `symbols.stubs()`.
"""

from __future__ import annotations

from ferrule import symbols
from ferrule.grid.cells import Glyph
from ferrule.style import Style


def symbol(glyph: Glyph, style: Style, upright: bool = False) -> symbols.Symbol:
    """Return the symbol of *glyph* in *style*, with its slots where `style.texts` says.

    With *upright*, the symbol stands on an upright path. The glyph must
    name a symbol: a name, an arrow or a join has none.
    """
    assert glyph.symbol is not None
    return symbols.symbol(glyph.symbol, glyph.lines, glyph.nc, style, upright, style.texts)


def spread(
    glyph: Glyph, ys: tuple[float, ...], style: Style, upright: bool = False
) -> symbols.Symbol:
    """Return the box of the span *glyph* in *style*, with its lines at *ys* (`symbols.spread`)."""
    assert glyph.symbol is not None
    return symbols.spread(glyph.symbol, ys, style, upright, style.texts)


def boxed(name: str, style: Style) -> bool:
    """Say whether symbol *name* draws as a box in *style*, so that it can span rows."""
    try:
        symbols.spread(name, (0.0,), style)
    except LookupError:
        return False
    return True


def stubs(name: str, lines: int, style: Style) -> frozenset[symbols.StubName]:
    """Return the stubs that symbol *name* on *lines* lines has a pin for in *style*."""
    return symbols.stubs(name, lines, style)
