"""Say which wires of the build run along each link of a sheet, once the composer has set every link.

`stamp(built, cells, texts)` returns the cells of a composed sheet with
the wires of each link (`Link.wires`) and the run of each wire.

Each wire of the build runs from one of its ends to the other along the
links of its point. An end is a place of the sheet:

- the side of a part, or a screw, that draws the end's pin;
- a name or an arrow that lists the end (`Port.names`), for a way that
  runs along a line into it;
- every name and arrow of the point, when no cell of the sheet draws the
  end, such as a pin on another sheet.

A wire runs along links between glyphs, and through wire cells, and it
crosses a crossing straight. It stops at the first glyph that it
reaches: a part, a screw or a name. The names and the arrows of one
point on a sheet stand for one place, so a wire can run into one of them
and on from another. That step costs more than any way along links, so
a wire runs through the names only when no way along links joins its
ends. Of the names, those with one text are nearer each other than
those with two. A wire whose ends the sheet both draws runs along at
least one link: a name that lists an end is not a way to it by itself.

A wire takes the shortest way: the fewest links, and then the way whose
links come first in the order of their tracks, columns and sides. The
links are set before the stamper runs, and a way depends only on them,
so the stamps do not depend on the order in which the composer drew its
lines. A wire with no way, because the sheet draws neither end or no
links join them, is on no link.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from heapq import heappop, heappush
from typing import Literal

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import SIDES, STEP, Cell, Link, Side, groups

# One net of a cell: its track, its column and the sides that it joins.
_Node = tuple[int, int, str]
# A link, as the track and the column of the cell that owns it and "E" or "S".
_Key = tuple[int, int, Side]
# A place of a wire's way: a net of a cell, an end of a wire, the names with one text, or
# every name of the point.
_Place = (
    tuple[Literal["net"], _Node]
    | tuple[Literal["end"], str]
    | tuple[Literal["text"], str]
    | tuple[Literal["across"], str]
)
# How a wire came to a place: along a link, by a step that takes no link, or from its start.
_By = Literal["link", "jump", "start"]
# How far a wire has come: 1 once it has stepped through the names of its point, else 0, and
# then the links that it took, with the cost of each step between names of two texts.
_Cost = tuple[int, int]
# How far a wire has come to a place, the links it took, and how it came there.
_State = tuple[int, int, tuple[_Key, ...], _Place, _By]


def stamp(
    built: BuiltProject,
    cells: Mapping[tuple[int, int], Cell],
    texts: Callable[[int], str],
) -> tuple[dict[tuple[int, int], Cell], dict[str, int]]:
    """Return *cells* with the wires of each link, and the number of links of each wire.

    *texts* gives the text of the glyph of each index that a cell names.
    """
    sheet = _Sheet(cells, texts, built)
    found: dict[_Key, set[str]] = {}
    runs: dict[str, int] = {}
    for wire in sorted(built.wires, key=lambda w: w.id):
        way = _Ways(sheet, wire).shortest()
        if way is None:
            continue
        runs[wire.id] = len(way)
        for key in way:
            found.setdefault(key, set()).add(wire.id)
    out = dict(cells)
    for at, cell in cells.items():
        east, south = cell.east, cell.south
        if east is not None:
            east = Link(east.point, tuple(sorted(found.get((*at, "E"), ()))))
        if south is not None:
            south = Link(south.point, tuple(sorted(found.get((*at, "S"), ()))))
        if east != cell.east or south != cell.south:
            out[at] = replace(cell, east=east, south=south)
    return out, runs


class _Sheet:
    """What every wire of a sheet reads: the ends that each glyph holds, and the names of each point."""

    def __init__(
        self,
        cells: Mapping[tuple[int, int], Cell],
        texts: Callable[[int], str],
        built: BuiltProject,
    ) -> None:
        self.cells = cells
        # The ends that each net of a glyph holds: its pin and what it lists.
        self.holds: dict[_Node, frozenset[str]] = {}
        # The text of each name and arrow of each point, by its net.
        self.names: dict[str, dict[_Node, str]] = {}
        self.drawn: set[str] = set()
        # The nets of the glyphs that hold each end, in the order of their cells.
        self.at: dict[str, list[_Node]] = {}
        for (track, column), cell in sorted(cells.items()):
            for group in groups(cell):
                port = cell.port(group)
                if port is None:
                    continue
                node = (track, column, group)
                held = {name for name in (port.pin, *port.names) if name is not None}
                self.drawn |= held
                if cell.token in ("name", "arrow") and port.pin is None and port.point is not None:
                    assert cell.glyph is not None
                    self.names.setdefault(port.point, {})[node] = texts(cell.glyph)
                self.holds[node] = frozenset(held)
                for name in held:
                    self.at.setdefault(name, []).append(node)
        # Each step through the names costs more than every way along links of the sheet.
        self.step = 1 + sum((c.east is not None) + (c.south is not None) for c in cells.values())


class _Ways:
    """The places that one wire can run through on a sheet, and the steps between them."""

    def __init__(self, sheet: _Sheet, wire: BuiltWire) -> None:
        self.cells = sheet.cells
        self.wire = wire
        self.ends = tuple(wire.drawn or (wire.start, wire.end))
        self.holds = sheet.holds
        self.at = sheet.at
        self.names = sheet.names.get(wire.point, {}) if wire.point is not None else {}
        self.away = {end for end in self.ends if end not in sheet.drawn}
        self.step = sheet.step

    def shortest(self) -> tuple[_Key, ...] | None:
        """Return the links of the shortest way from one end of the wire to the other, or None."""
        start, end = self.ends[0], self.ends[-1]
        if start == end:
            return None
        goal: _Place = ("end", end)
        first: _Place = ("end", start)
        best: dict[tuple[_Place, _By], tuple[int, int, tuple[_Key, ...]]] = {
            (first, "jump"): (0, 0, ())
        }
        todo: list[_State] = [(0, 0, (), first, "jump")]
        while todo:
            named, cost, way, place, by = heappop(todo)
            if place == goal:
                return way
            if best[place, by] < (named, cost, way):
                continue
            for (through, more), key, other, came in self._steps(place, by):
                if place == first:
                    came = "start"
                if other[0] == "end" and other != goal:
                    continue
                if key is not None and key in way:
                    continue
                taken = tuple(sorted((*way, key))) if key is not None else way
                found = (max(named, through), cost + more, taken)
                if (other, came) not in best or found < best[other, came]:
                    best[other, came] = found
                    heappush(todo, (*found, other, came))
        return None

    def _steps(self, place: _Place, by: _By) -> Iterator[tuple[_Cost, _Key | None, _Place, _By]]:
        """Yield each step from *place*, which the wire came to *by*: its cost, the link it takes or None, where it goes, and how.

        A glyph that the wire starts at joins no other end of it: a name
        that lists both ends draws the wire by itself (`Glyph.wire`), and
        the wire runs along links from there too, when it can.
        """
        match place:
            case ("end", name):
                for node in self.at.get(name, ()):
                    yield (0, 0), None, ("net", node), "jump"
                if name in self.away:
                    yield (1, 0), None, ("across", ""), "jump"
            case ("text", text):
                for node, other in sorted(self.names.items()):
                    if other == text:
                        yield (1, 0), None, ("net", node), "jump"
                yield (1, self.step), None, ("across", ""), "jump"
            case ("across", _):
                for text in sorted(set(self.names.values())):
                    yield (1, self.step), None, ("text", text), "jump"
                for end in sorted(self.away):
                    yield (1, 0), None, ("end", end), "jump"
            case ("net", node):
                track, column, group = node
                cell = self.cells[track, column]
                glyph = cell.token not in ("wire", "crossing")
                # A glyph holds its ends for a way that runs along a line into it. A name
                # that lists a screw drawn elsewhere is not a way to the screw by itself.
                if glyph and by == "link":
                    for name in sorted(self.holds.get(node, ())):
                        yield (0, 0), None, ("end", name), "jump"
                if glyph and node in self.names:
                    yield (0, 0), None, ("text", self.names[node]), "jump"
                if glyph and by == "link":
                    # A wire stops at the first glyph that it reaches.
                    return
                for side in SIDES:
                    if side not in group:
                        continue
                    link = self._link(track, column, side)
                    if link is None or link[1].point != self.wire.point:
                        continue
                    if side == "W" and not self._into(cell):
                        continue
                    key, _ = link
                    dt, dc = STEP[side]
                    far = (track + dt, column + dc)
                    there = self.cells.get(far)
                    if there is None:
                        continue
                    back = {"N": "S", "S": "N", "E": "W", "W": "E"}[side]
                    net = next((g for g in groups(there) if back in g), None)
                    if back == "W" and not self._into(there):
                        continue
                    if net is not None:
                        yield (0, 1), key, ("net", (*far, net)), "link"

    def _into(self, cell: Cell) -> bool:
        """Say whether the wire may run along the link on the W side of *cell*.

        The W side of a screw takes in the wire that its row brings into
        the screw (`Port.wire`), and no other. Every other line from a
        screw leaves it on its E side.
        """
        if cell.token != "screw" or cell.w is None or cell.w.wire is None:
            return True
        return cell.w.wire == self.wire.id

    def _link(self, track: int, column: int, side: Side) -> tuple[_Key, Link] | None:
        """Return the key and the link on *side* of the cell at (*track*, *column*), or None."""
        match side:
            case "E" | "S":
                cell = self.cells[track, column]
                link = cell.east if side == "E" else cell.south
                return ((track, column, side), link) if link is not None else None
            case "W" | "N":
                owner = (track, column - 1) if side == "W" else (track - 1, column)
                cell = self.cells.get(owner)
                if cell is None:
                    return None
                link = cell.east if side == "W" else cell.south
                own: Side = "E" if side == "W" else "S"
                return ((*owner, own), link) if link is not None else None
