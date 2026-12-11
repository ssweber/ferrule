"""Draw a placed grid as a scene: each cell, then each layer entry.

`draw(placed)` returns a `Scene`, which `ferrule.svg.svg` writes. It
decides no place. `ferrule.grid.place` gave every cell its box and every
layer entry its texts and shapes. The group of an entry that hangs on a
glyph names the glyph and its device.

`cell(placed, track, column)` returns the shapes of one cell. A line of
role "line" runs from the middle of each open side to what the cell
holds:

- A wire: the lines meet in the middle of the cell. Three lines that meet
  have a dot.
- A hop: the line along the row arcs over the line across it.
- A part or a screw: the line of the W side ends at pin "in" of the
  cell's line of the symbol, and the line of the E side at pin "out".
- A name or an arrow: the lines end where the name's line ends, in the
  middle of the cell.

The cell of a glyph's first line also holds the glyph's symbol. So the
lines of a page reach the edge of a cell only at the middle of an open
side, and two cells that are joined in the grid are joined on the page.
"""

from __future__ import annotations

from ferrule.grid.cells import NAME_KINDS, SIDES, Cell
from ferrule.grid.place import Placed
from ferrule.scene import Arc, Circle, Group, Item, Line, Scene, Shape


def draw(placed: Placed) -> Scene:
    """Return the scene of *placed*: a group for each cell, then a group for each layer entry."""
    grid = placed.grid
    items: list[Item] = []
    for (track, column), found in sorted(grid.cells.items()):
        shapes = cell(placed, track, column)
        if not shapes:
            continue
        data: tuple[tuple[str, str], ...] = (("cell", f"{track},{column}"),)
        if found.glyph is not None:
            glyph = grid.glyphs[found.glyph]
            if glyph.device is not None:
                data += (("device", glyph.device),)
        items.append(Group(("cell", found.token), tuple(shapes), data))
    for put in placed.puts:
        if put.texts or put.shapes:
            entry = placed.entries[put.entry]
            data = ()
            owner = getattr(entry.at, "glyph", None)
            if owner is not None:
                data = (("glyph", str(owner)),)
                if grid.glyphs[owner].device is not None:
                    data += (("device", grid.glyphs[owner].device),)
            items.append(Group(("layer", entry.layer), (*put.shapes, *put.texts), data))
    return Scene(placed.width, placed.height, tuple(items), fit_dashes=True)


def cell(placed: Placed, track: int, column: int) -> list[Shape]:
    """Return the shapes of the cell at (*track*, *column*)."""
    found = placed.grid.cells[track, column]
    if found.token == "hop":
        return _hop(placed, track, column)
    if found.glyph is None:
        return _wire(placed, track, column, found)
    glyph = placed.grid.glyphs[found.glyph]
    sym = placed.glyphs[found.glyph]
    line = found.line or 0
    shapes: list[Shape] = []
    for side in SIDES:
        if side not in found.sides:
            continue
        name = "in" if glyph.kind in NAME_KINDS or side != "E" else "out"
        pin = sym.pin(name, line)
        if pin is not None:
            shapes += _line(placed.side(track, column, side), (pin.x, pin.y))
    if line == 0:
        shapes += sym.shapes
    return shapes


def _line(a: tuple[float, float], b: tuple[float, float]) -> list[Shape]:
    """Return the line from *a* to *b*, or nothing when the two are one place."""
    return [] if a == b else [Line(*a, *b, "line")]


def _wire(placed: Placed, track: int, column: int, found: Cell) -> list[Shape]:
    middle = placed.middle(track, column)
    shapes: list[Shape] = []
    for side in SIDES:
        if side in found.sides:
            shapes += _line(placed.side(track, column, side), middle)
    if len(found.sides) > 2:
        shapes.append(Circle(*middle, placed.style.dot, "line", fill=True))
    return shapes


def _hop(placed: Placed, track: int, column: int) -> list[Shape]:
    """Return a hop: the line across the row runs straight, and the line along the row arcs over it."""
    st = placed.style
    x, y = placed.middle(track, column)
    north, south = placed.side(track, column, "N"), placed.side(track, column, "S")
    west, east = placed.side(track, column, "W"), placed.side(track, column, "E")
    shapes: list[Shape] = [Line(*north, *south, "line")]
    if placed.upright:
        shapes += _line(west, (x, y - st.hop))
        shapes.append(Arc(x, y, st.hop, 270, 450, "line"))
        shapes += _line((x, y + st.hop), east)
    else:
        shapes += _line(west, (x - st.hop, y))
        shapes.append(Arc(x, y, st.hop, 180, 360, "line"))
        shapes += _line((x + st.hop, y), east)
    return shapes
