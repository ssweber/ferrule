"""Find the places in the drawing file that put each end of each wire on a sheet (decisions #199).

A wire is drawn where it was written. Each connection that asks for a
wire (`Model.wire_of`) carries the place that made it (`Connection.place`):

- A row, a `power()` or a `ret=` puts both ends of its wire on its sheet.
- A `.pin()` is on no sheet. It is drawn with the rows that name its own
  pin, so it puts both ends of its wire on the places of those rows. A
  row names a pin when the pin is on a line of a part that a `power()`,
  a `wire()` header or an end names (`Collected.drawn`), as the Return
  pins of a load are. A `ret=` draws a name, and no pin. A `.pin()` of
  several pins asks for a wire to each, and each wire is drawn with its
  own pin. The pins of a `jumpered=True` `.pin()` are one place, so a
  row that names one of them names them all. The wires of an odd return
  are drawn with its one pin. The far end of the `.pin()`, such as a
  contact of an odd return or a terminal, puts nothing there, because
  other rows that name it draw their own wires.
- A jumper that a device type declares is part of the device, and the
  wire from a supply's output to its name is the output's. Each is drawn
  with the rows that name its pins, whatever names the supply.
- A row that names a bank whole, as `power(TB.P)`, puts the terminal
  that the build picks at its end only when the build made the wire from
  that row, as `BuiltBankRef.picks` lists it. Another row that asks for
  the same wire names only the bank there, so it puts nothing at that
  end.
- An end that comes from an `as` name is also on the place of the block
  whose `as` names it (`Connection.a_as` and `b_as`), since that block
  draws the name's line and its arrow.
- An end at a device's screw that a `power()`, a `ret=` or a `.pin()`
  names, as in `R1["A2"]`, is also on the places of the rows of the same
  sheet that name that pin, since the wire leaves the screw where they
  draw it (`Connection.screw`). A row of another sheet that names the pin
  draws the pin with its own wires only.

So an earth pin, a Return pin that no part holds and a pin that only the
figure of a block draws have no place on a sheet: no row names them, and
a stub or a figure draws them (decisions #175).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ferrule.connect import Collected, Connection, Place

if TYPE_CHECKING:
    from ferrule.ids import TerminalId
    from ferrule.resolve import Model

Ends = tuple[frozenset[Place], frozenset[Place]]
"""The places of the two ends of a wire, in the order of the ends that the rows draw."""


def wire_places(model: Model) -> list[Ends]:
    """Return the places of the two ends of each wire of *model*, in the order of `model.wires`.

    The ends are those that the rows draw: `ModelWire.drawn` on a wire of a
    chain, and the wire's own connection on any other wire. The order of
    the rows does not change the result.
    """
    col = model.collected
    drawn = _Drawn(col)
    asked: dict[int, list[Connection]] = {}
    for c, index in model.wire_of:
        asked.setdefault(index, []).append(c)
    found: list[Ends] = []
    for index, wire in enumerate(model.wires):
        ends = wire.drawn or wire.connection
        a: set[Place] = set()
        b: set[Place] = set()
        for c in asked.get(index) or [wire.connection]:
            here = drawn.both(c)
            # A row that names a bank whole, and whose wire the build made from another
            # row's, puts the bank there and not the terminal that the build picked for
            # that row (`BuiltBankRef.picks`).
            picked = c is ends
            at_a = (here if picked or c.a_by is None else set()) | drawn.named(
                c.a, c.a_as, c.screw, c.place
            )
            at_b = (here if picked or c.b_by is None else set()) | drawn.named(
                c.b, c.b_as, False, c.place
            )
            if fits(c.a, c.a_at, ends.a, ends.a_at) and fits(c.b, c.b_at, ends.b, ends.b_at):
                a |= at_a
                b |= at_b
            elif fits(c.a, c.a_at, ends.b, ends.b_at) and fits(c.b, c.b_at, ends.a, ends.a_at):
                a |= at_b
                b |= at_a
            else:
                # Two outputs of one supply name are one end of a wire, so the connection
                # can name another node of that end. Both ends are on all its places.
                a |= at_a | at_b
                b |= at_a | at_b
        found.append((frozenset(a), frozenset(b)))
    return found


class _Drawn:
    """The places of the rows that draw each pin, with the pins of a jumpered run as one."""

    def __init__(self, col: Collected) -> None:
        self.col = col
        # The pins of each jumpered run, by each of its pins.
        self.runs: dict[int, set[int]] = {}
        for run in col.runs:
            pins = {col.pin(run.decl.device, name) for name in run.pins}
            for node in pins:
                self.runs.setdefault(node, set()).update(pins)

    def at(self, nodes: set[int]) -> set[Place]:
        """Return the places of the rows that draw a pin of *nodes* or of a run with one."""
        nodes = nodes | {other for node in nodes for other in self.runs.get(node, ())}
        return {place for node in nodes for place in self.col.drawn.get(node, ())}

    def both(self, c: Connection) -> set[Place]:
        """Return the places that draw both ends of *c*, as the module docstring says."""
        place = c.place
        if place is None or (c.kind == "supply" and place.decl is not None):
            # A device's own jumper, and the wire from a supply's output to its name, which a
            # `.pin()` that names the supply asks for: the rows that name the pins draw them.
            return self.at({c.a, c.b})
        decl = place.decl
        if decl is None:
            return {place}
        pins = {self.col.pin(decl.device, name) for name in self.col.effective.get(id(decl), ())}
        # A `.pin()` of several pins asks for a wire to each, and each is drawn where its pin
        # is. The wires of an odd return end at none of its pins but are drawn with its one pin.
        return {place} | self.at(pins & {c.a, c.b} or pins)

    def named(self, node: int, named: Place | None, screw: bool, by: Place | None) -> set[Place]:
        """Return the places of an end that an `as` name or a screw that the file names puts there.

        A screw is drawn by the rows that name its pin on the sheet of the place *by* that
        names the screw. A row of another sheet draws the pin with its own wires only.
        """
        found = {named} if named is not None else set()
        if not screw:
            return found
        rows = self.at({node})
        if by is not None and by.sheet is not None:
            rows = {place for place in rows if place.sheet == by.sheet}
        return found | rows


def fits(node: int, at: TerminalId | None, other: int, other_at: TerminalId | None) -> bool:
    """Say whether one end of a connection can be the same end as another's.

    An end that names a bank whole, with no terminal, fits any terminal of the bank.
    """
    return node == other and (at is None or other_at is None or at == other_at)
