"""The references layer of a page: which glyph prints a cross-reference, and what the reference names.

`ferrule.xref` says what each reference reads. This module says where the
grid prints one. Each is an entry of the layer "references" on slot "refs"
of a glyph:

- Under a part that moves other parts, such as a coil, one entry for each
  place where a row names a part that it moves. Under a part that another
  part moves, such as a contact, one entry for each place where a row
  names the part that moves it.
- Under a part of a device drawn as a block that prints none of those, one
  entry with the mark of a figure. It names each figure of the device that
  draws a pin of the part, at the place of the part's first pin on it
  (decisions #206).
- At the name at an arrow to or from another sheet, one entry that names
  each arrow at the other end of the point.
- At the name at an arrow of a page cut, one entry that names the arrow
  at the other end of its line, on the other page.
- At the name of a rail that stands for a supply output of a device drawn
  as a block, one entry that names the output's terminal on each figure
  that draws it.

Slot "refs" of a name stands under the name, or over the name when the
name stands over its line (`ferrule.symbols.name_mark`). Beside its line,
the references of an arrow and of each end of a page cut stand beside the
name (`ferrule.grid.symbol.NAME_MARKS`).

A reference names a place on a page, and a page has its places only when
it is placed. So `references()` returns each entry with a stand-in for
its text, which is as wide as the widest text that the entry can print,
and with a `Cite` that says what the entry names. The placement leaves
room for the stand-in. `ferrule.grid.page` then reads the places of every
page and gives each entry its text, so no place on a page depends on the
text of a reference.

`Room` holds what the count of the entries needs from the whole project:
which part moves which, where the rows name each part, and the arrows of
every sheet. `room()` reads it from the grids of the sheets before any
sheet is cut into pages. A cut moves no glyph from its sheet, so the
count holds for the pages. How many figures draw a pin is known only once
the pages are cut and the figures placed. So `Room.figures` holds every
page that any earlier cut gave a figure of each pin, and
`ferrule.grid.page` cuts again while a reference names more figures
than that. A page that a later cut no longer draws a figure on stays in
the set, so the room is an upper bound, and a reference can print in
less width than it holds.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ferrule import fonts, xref
from ferrule.built import BuiltProject
from ferrule.grid.cells import CUT_KINDS, Glyph, Grid, cells_of, parts_of
from ferrule.grid.layers import AtSlot, Entry, layers
from ferrule.ids import NodeId, PinId
from ferrule.style import STYLE, Style

# The kinds of glyph that draw a part of a device.
PART_KINDS = frozenset({"part", "end", "source"})


@dataclass(frozen=True)
class Room:
    """What the sheets of one project leave room for under their parts and after their names.

    `moves` says which part of each device moves which others. `named`
    holds, for each part, whether each place where a row names it is NC.
    `ends` holds the arrow of each name of a point that goes on to another
    sheet or comes from one. `blocks` holds the tag of each device drawn
    as a block, and `outputs` each pin of a supply output of such a
    device, such as PWS1:+. `widest` is the widest reference to any
    place on a page of the project. `figures` holds each page that any
    earlier cut gave a figure of each pin of a block, by the pin's id,
    such as PLC1:X1. It can hold a page that the last cut no longer
    draws that figure on.
    """

    moves: xref.Moves
    named: Mapping[xref.Key, tuple[bool, ...]]
    ends: tuple[xref.End, ...]
    blocks: frozenset[str]
    outputs: frozenset[PinId]
    widest: str
    figures: Mapping[PinId, frozenset[str]] = field(default_factory=dict)

    def on_figures(self, pins: Iterable[NodeId]) -> int:
        """Return how many pages `figures` gives the figures of *pins*, at least 1."""
        return max(1, len(set().union(*(self.figures.get(pin, ()) for pin in pins))))


@dataclass(frozen=True)
class Cite:
    """What one entry of the references layer names.

    `glyph` is the index of the glyph that prints the entry. `kind` says
    what the entry names:

    - "part": line `line` of the references under the glyph's part
      (`xref.Moves.refs`).
    - "figure": each figure of the glyph's device that draws a pin of the
      glyph, at the place of the glyph's first pin on it.
    - "arrow": each arrow at the other end of the point of the glyph,
      which is an arrow of a point or of a page cut.
    - "output": the terminal of supply output `pin` on each figure of its
      device that draws it.
    """

    glyph: int
    kind: Literal["part", "figure", "arrow", "output"]
    line: int = 0
    pin: PinId | None = None


def room(
    built: BuiltProject,
    grids: Sequence[Grid],
    labels: Iterable[str],
    style: Style = STYLE,
    figures: Mapping[PinId, frozenset[str]] | None = None,
) -> Room:
    """Return the room for references that *grids*, the grid of each sheet of *built*, need.

    *labels* holds the number of each page as it prints, such as "4.1".
    *figures* holds each page that an earlier cut gave a figure of each
    pin of a block, by the pin's id. Without it, each reference to a
    figure gets room for one figure.
    """
    named: dict[xref.Key, list[bool]] = {}
    ends: list[xref.End] = []
    for grid in grids:
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind in PART_KINDS and glyph.device is not None:
                for _, part in parts_of(glyph):
                    if part is not None:
                        named.setdefault((glyph.device, part), []).append(glyph.nc)
            found = end(grid, index)
            if found is not None and found.pair is None:
                ends.append(found)
    blocks = [device for device in built.devices if device.drawn_as == "block"]
    outputs = frozenset(
        PinId(device.tag, pin)
        for device in blocks
        for part in device.parts
        if part.role == "Source"
        for pin in part.pins
    )
    return Room(
        xref.Moves(built),
        {key: tuple(sorted(found)) for key, found in named.items()},
        tuple(ends),
        frozenset(device.tag for device in blocks),
        outputs,
        xref.widest_text(labels, style),
        dict(figures or {}),
    )


def end(grid: Grid, index: int, spot: xref.Spot | None = None) -> xref.End | None:
    """Return the arrow end that glyph *index* of *grid* is, at *spot*, or None for any other glyph.

    An arrow that a line runs into from the left or from above is where
    its point leaves the page. Any other arrow is where the point comes
    in. An arrow of a page cut names its cut by the two pages and by its
    line through the cut. So it matches only the arrow at the other end
    of that line, on the other page, even when its point crosses the cut
    on several lines.
    """
    glyph = grid.glyphs[index]
    if glyph.kind != "arrow" and glyph.kind not in CUT_KINDS:
        return None
    cells = [grid.cells[at] for at in cells_of(glyph)]
    points = frozenset(p.point for cell in cells for p in cell.ports if p.point is not None)
    if glyph.kind in CUT_KINDS:
        # The pages on the two sides of a cut keep the tracks or the columns across it in
        # line. So the line of an arrow has one number on both pages: its column when the
        # cut runs across the page, and its track when the cut runs down it.
        down = bool({side for cell in cells for side in cell.sides} & {"N", "S"})
        line = f"column {glyph.column}" if down else f"track {glyph.track}"
        if glyph.kind == "onward":
            return xref.End("to", points, spot, f"{grid.label}>{glyph.page} {line}")
        return xref.End("from", points, spot, f"{glyph.page}>{grid.label} {line}")
    sides = {side for cell in cells for side in cell.sides}
    return xref.End("to" if sides <= {"W", "N"} else "from", points, spot)


def output(grid: Grid, glyph: Glyph, room: Room) -> PinId | None:
    """Return the supply output of a block device that the rail name *glyph* stands for, or None."""
    if glyph.kind != "rail":
        return None
    names = [name for at in cells_of(glyph) for port in grid.cells[at].ports for name in port.names]
    return next((name for name in names if isinstance(name, PinId) and name in room.outputs), None)


def references(grid: Grid, room: Room, style: Style = STYLE) -> list[tuple[Entry, Cite]]:
    """Return each entry of the references layer of *grid*, with a stand-in for its text, and what it names."""
    wide = room.widest
    # A reference can read "(not drawn)", which can be wider than the widest reference.
    one = max(wide, xref.NOT_DRAWN, key=lambda text: fonts.text_width(text, "xref", style))
    found: list[tuple[Entry, Cite]] = []
    for index, glyph in enumerate(grid.glyphs):
        at = AtSlot(index, "refs")
        if glyph.kind in PART_KINDS and glyph.device is not None:
            key = (glyph.device, glyph.part or "")
            lines = room.moves.lines(key, room.named) if glyph.part else 0
            mark = "no" if key in room.moves.moved else None
            for line in range(lines):
                found.append((Entry("references", at, one, mark=mark), Cite(index, "part", line)))
            if not lines and glyph.device in room.blocks:
                pins = [port.pin for cell in cells_of(glyph) for port in grid.cells[cell].ports]
                count = room.on_figures(pin for pin in pins if pin is not None)
                text = " ".join([wide] * (count - 1) + [one])
                found.append((Entry("references", at, text, mark="figure"), Cite(index, "figure")))
            continue
        own = end(grid, index)
        if own is not None:
            count = 1 if own.pair is not None else xref.expected(own, room.ends)
            if count:
                text = " ".join([wide] * (count - 1) + [one])
                found.append((Entry("references", at, text), Cite(index, "arrow")))
            continue
        pin = output(grid, glyph, room)
        if pin is not None:
            text = " ".join([wide] * (room.on_figures([pin]) - 1) + [one])
            found.append((Entry("references", at, text), Cite(index, "output", pin=pin)))
    return found


def entries(
    grid: Grid, built: BuiltProject, room: Room, style: Style = STYLE
) -> tuple[tuple[Entry, ...], dict[int, Cite]]:
    """Return every layer entry of *grid* for a page of a package, and what each reference names.

    The entries are those of `ferrule.grid.layers.layers` with the
    references of this module in place of its own. The second value holds
    the `Cite` of each reference, by the index of its entry.
    """
    base = [entry for entry in layers(grid, built, style) if entry.layer != "references"]
    found = references(grid, room, style)
    cites = {len(base) + k: cite for k, (_, cite) in enumerate(found)}
    return (*base, *(entry for entry, _ in found)), cites
