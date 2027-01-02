"""Say which item of a sheet draws each terminal that the sheet names.

`claims(built, sheet)` returns the `Claims` of a ladder sheet. It reads
only the build and follows no line. It knows no column, no page and no
style, and it returns the same table whatever the order of the
declarations. The composer asks it whether each header, load, sense and
feed draws its terminal (`Claims.at`). The check of the pages never reads
it, because a mistake here would then hide the fault that it makes.

A terminal here is a terminal of a strip, a core of a cable, or a bank
that a wire ends at because the bank was full. A `Spot` is one place of
the sheet that names a terminal.

A block that starts at a bank is a rail, and each of its rows passes its
own terminal of the bank. So the rules hold for the headers in each such
block apart from the rest of the sheet (`Screws.homes`). A terminal that a
feed lands on elsewhere on the sheet has a symbol there, and one more in
the block.

These rules pick the spots that draw a terminal. "First" is in the order
that the page stacks the rows and the branches of each `Or`:

- Among the headers whose row goes on from the terminal, the first one
  that brings a wire into it draws it. When none brings one, the first of
  these headers draws it. The composer starts the line of any other header
  at that symbol, or at a name of the terminal.
- A row can name a bank whole, take its wire in at one terminal and go on
  from another. The header is then the end of a line at the terminal that
  the wire comes in at. It draws that terminal, and a header whose row
  goes on from the terminal draws it too. Two branches of
  one `Or` can share the symbol. This happens when the first brings a wire
  to the terminal and goes on from another one, and the second goes on from
  the terminal and brings no wire. The second branch then draws the
  terminal, with the wire of the first.
- A header that brings a wire of its own draws the terminal again. So does
  a header that brings the same wire after a part that both rows repeat.
  A wire from a pin that several outputs share, such as V1 of a PLC card, is
  the exception. The sheet draws it once, as it does the pin.
- A load, a sense or a feed that brings a wire draws the terminal where
  the wire lands, unless a header or an earlier end draws that wire. The
  symbol is the end of a line, so it never takes the place of the symbol
  of a header.
- A load, a sense or a feed that brings no wire draws nothing when another
  item draws the terminal.
- A contact in the return of a load always draws its terminal.
- Each item that brings no wire to a full bank draws a symbol, because
  each stands for another terminal that the bank does not have.
- An item at a bank that no wire ends at draws nothing.
- An item that brings no wire draws a symbol when an error of the build
  names its line. The error can be the reason that the build has no wire
  there. The symbol then shows which terminal the row names.

`ferrule.grid.branches` can move the symbol of a terminal into a branch of
an `Or`, or out of one. The same spot still draws it.

`ferrule.grid.compose` decides two cases, because they depend on the lines
of the page:

- A terminal that no item names has no spot. The first line that starts or
  lands at it draws it.
- A row can go on from another terminal of a bank than the one that its
  wire comes in at. When only a load, a sense or a feed draws that other
  terminal, the row draws it too.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, NamedTuple, TypeAlias

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BuiltBankRef,
    BuiltEnd,
    BuiltGround,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPower,
    BuiltProject,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    OddReturn,
    odd_returns,
    part_refs,
    shared_pins,
)
from ferrule.grid.screws import Body, Screws, StripEnd, pins
from ferrule.ids import BankId, PinId, WireId

Path: TypeAlias = tuple[int, ...]
"""The way to a place, as an index at each level."""

Role = Literal["header", "end", "contact"]
"""What names the terminal: a header, a load, sense or feed, or a contact in the return of a load."""


class Spot(NamedTuple):
    """One place of a sheet that names a terminal, as the build has it.

    `node` is the way to a row or an end: the index of its block in
    `BuiltSheet.blocks`, and then its index in each `body`. `place` is the
    way to the part in the header or the end, and then its line. Each level
    counts the items of a header, the branches of an `Or` as the row writes
    them, or the places in parentheses. For a contact, `place` holds the
    part of the load, the line, the contact and the contact's line.
    """

    node: Path
    role: Role
    place: Path


class Claim(NamedTuple):
    """The terminal that a spot names, and whether the item draws a symbol of it there."""

    pin: StripEnd
    draws: bool


@dataclass(frozen=True)
class Claims:
    """Who draws each terminal that a sheet names.

    `spots` has the claim of each spot, and `owner` the spot that draws
    each terminal. When several draw it, that is the first header whose row
    goes on from the terminal, or else the first of the others.
    """

    spots: Mapping[Spot, Claim]
    owner: Mapping[StripEnd, Spot]
    # The spot of each line of a header or an end, by the `id()` of its reference and the line.
    # The build makes a reference for each place of a row.
    lines: Mapping[tuple[int, int], Spot] = field(compare=False, repr=False)

    def at(self, ref: BuiltRef, line: int) -> Claim | None:
        """Return the claim of line *line* of *ref*, a part of a header or an end, or None when it names no terminal."""
        spot = self.lines.get((id(ref), line))
        return None if spot is None else self.spots[spot]


class _Mention(NamedTuple):
    """A line of an item that names a terminal, with the wire that it brings.

    `item` is the row or the end. `leads` says whether only terminals stand
    before the part on its line, back to the split of an `Or`. `fork` is
    the place of the `Or` that has a branch that starts with the part, or
    None.
    """

    item: BuiltRow | BuiltEnd
    spot: Spot
    ref: BuiltRef
    line: Sequence[BuiltPinAt]
    leads: bool
    fork: Path | None = None


def claims(built: BuiltProject, sheet: BuiltSheet) -> Claims:
    """Return the table of *sheet*."""
    screws = Screws(built)
    wrong = {(at.where.file, at.where.line) for error in built.errors for at in error.frames}
    found: list[tuple[tuple[int, bool], Spot, StripEnd, WireId | None, _Mention, bool]] = []
    lines: dict[tuple[int, int], Spot] = {}
    mentions = list(_mentions(sheet.blocks, (), odd_returns(built)))
    homes = screws.homes(sheet.blocks)
    exits = shared_pins(built)
    for k, each in enumerate(mentions):
        pin = each.line[0].pin if each.line else None
        if pin is None or not isinstance(pin, StripEnd):
            continue
        spot, wire = each.spot, each.line[0].wire
        # The rows that go on from the terminal come before the lines that end there, and the headers
        # before the ends. What brings a wire comes before what brings none.
        rank = 2
        if spot.role == "header":
            rank = 0 if _leaves(each, pin, mentions[k + 1 :], screws) else 1
        # The error can be the reason that the build has no wire here.
        lost = wire is None and (each.item.file, each.item.line) in wrong
        found.append(((rank, wire is None), spot, pin, wire, each, lost))
        if spot.role != "contact":
            lines[id(each.ref), spot.place[-1]] = spot
    found.sort(key=lambda each: each[0])
    spots: dict[Spot, Claim] = {}
    # The first spot that draws each terminal, for each block from a bank and, by 0, for the sheet.
    owners: defaultdict[int, dict[StripEnd, Spot]] = defaultdict(dict)
    # The row and the `Or` of each header that starts a branch at a terminal, brings no wire, and
    # draws the terminal.
    forks: dict[Spot, tuple[Path, Path | None]] = {}
    # Each terminal with a symbol, and the wire that the symbol draws the end of.
    symbols: set[tuple[int, StripEnd, WireId | None]] = set()
    for (rank, _), spot, pin, wire, each, lost in found:
        # The symbols outside a block from a bank don't count for a row that leaves its rail.
        home = homes.get((id(each.item), screws.one(pin)), 0) if spot.role == "header" else 0
        fork, first = (spot.node, each.fork), owners[home].get(pin)
        # The place of a branch that is one part has 2 more levels than the `Or`, and the place of
        # the first part of an `And` has 3.
        deeper = 0 if each.fork is None else len(spot.place) - len(each.fork)
        # This branch goes on from another terminal, and the branch of `first` from this one.
        shared = rank == 1 and deeper == 3 and first is not None and forks.get(first) == fork
        again = (home, pin, wire) in symbols
        own = wire is not None and not (shared or (again and (each.leads or wire.start in exits)))
        full = wire is None and isinstance(pin, BankId)
        draws = lost or (
            not screws.bare(pin) and (first is None or own or full or spot.role == "contact")
        )
        spots[spot] = Claim(pin, draws)
        if draws:
            for place in {0, home}:
                owners[place].setdefault(pin, spot)
            if deeper in (2, 3) and wire is None:
                forks[spot] = fork
        if draws or shared:
            symbols |= {(place, pin, wire) for place in (0, home)}
    return Claims(spots, owners[0], lines)


def _leaves(each: _Mention, pin: StripEnd, later: Sequence[_Mention], screws: Screws) -> bool:
    """Say whether the row of *each*, a header that names *pin*, goes on from *pin*.

    It does, unless the row names a bank whole. The wire can then come in
    at one terminal, and every wire that leaves the bank can leave another.
    `BuiltBankRef.picks` lists the terminal of each. The row still goes on
    from *pin* when a later item of the row or of its body names *pin*
    again. *later* holds the lines after *each*.
    """
    if not isinstance(each.ref, BuiltBankRef):
        return True
    ends = [(pick.terminal, screws.wires[pick.wire]) for pick in each.ref.picks]
    left = {end for end, wire in ends if (wire.drawn or (wire.start, wire.end))[0] == end}
    node = each.spot.node
    return (
        not left
        or pin in left
        or any(
            other.spot.node[: len(node)] == node and other.line and other.line[0].pin == pin
            for other in later
        )
    )


def _mentions(
    body: Sequence[Body], node: Path, switched: Mapping[PinId, OddReturn]
) -> Iterator[_Mention]:
    """Yield each line of a part that an item of *body* names, in the order that the page stacks them.

    *switched* holds the odd return of each Return pin that has one.
    """
    for k, item in enumerate(body):
        at = (*node, k)
        if isinstance(item, BuiltEnd):
            yield from _parts(item, Spot(at, "end", ()), box(item.item, {}))
            if item.kind == "load":
                yield from _contacts(at, item, switched)
            continue
        if not isinstance(item, BuiltPower):
            yield from _parts(item, Spot(at, "header", ()), header(item.items, {}))
        yield from _mentions(item.body, at, switched)


def _parts(
    item: BuiltRow | BuiltEnd, spot: Spot, found: Box, leads: bool = True, fork: Path | None = None
) -> Iterator[_Mention]:
    """Yield each line of each part in *found*, which stands at *spot*.

    *leads* and *fork* are those of the `_Mention` of its first part.
    """
    if found.kind == "part" and not isinstance(found.item, BuiltGround):
        assert isinstance(found.item, BuiltPartRef | BuiltBankRef)
        for i, line in enumerate(found.item.pins):
            at = spot._replace(place=(*spot.place, i))
            yield _Mention(item, at, found.item, line, leads, fork if found.lines == 1 else None)
    for k in found.stack if found.kind == "parallel" else range(len(found.boxes)):
        each = found.boxes[k]
        at = spot._replace(place=(*spot.place, k))
        parallel = found.kind == "parallel"
        start = spot.place if parallel else fork if k == 0 else None
        yield from _parts(item, at, each, leads or parallel, start)
        if found.kind == "series" and leads:
            inside = pins(each.item) if each.item is not None else ()
            leads = bool(inside) and all(isinstance(pin.pin, StripEnd) for pin in inside)


def _contacts(
    node: Path, load: BuiltEnd, switched: Mapping[PinId, OddReturn]
) -> Iterator[_Mention]:
    """Yield each contact in the return of *load*. A Return pin on several lines counts once."""
    seen: set[PinId] = set()
    for k, ref in enumerate(part_refs(load.item)):
        for i, line in enumerate(ref.pins):
            pin = line[-1].pin if len(line) > 1 else None
            if not isinstance(pin, PinId) or pin in seen or pin not in switched:
                continue
            seen.add(pin)
            for j, contact in enumerate(switched[pin].contacts):
                if contact.pins:
                    spot = Spot(node, "contact", (k, i, j, 0))
                    yield _Mention(load, spot, contact, contact.pins[0], False)
