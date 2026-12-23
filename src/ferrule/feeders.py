"""Say which rows may meet at one point, by the devices that feed each row.

At a terminal, the resolver asks that the rows of a place bring one circuit,
or that they lead back to one wire through contacts
(`resolve._Resolver._terminals`). A bank, and a core of a cable, are such
places too. This module lifts one of the reasons to refuse a place.

- Rows from two or more contactors may meet at a terminal, when nothing else
  that is wired there could feed it. The check `contactors-both-on` warns
  that the contactors must not be on at the same time. An overload, a breaker
  or a fuse may stand between a contactor and the terminal. The line side of
  a part has a rule of its own (`resolve._Resolver._from_contactors`).

`Feeders` reads what the file asks for and not the points, because the
resolver asks it before it joins the rows of a place.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from ferrule.connect import Collected, groups
from ferrule.movers import trips
from ferrule.parts import Through
from ferrule.project import DeviceRec, RecordedProject


@dataclass(frozen=True, eq=False)
class Side:
    """One side of a Through part: part *name* of *rec*, or its NC side when `nc`."""

    rec: DeviceRec
    name: str
    nc: bool

    @property
    def part(self) -> Through:
        """The part that the side belongs to."""
        part = self.rec.parts[self.name]
        assert isinstance(part, Through)
        return part

    @property
    def contactor(self) -> int | None:
        """The `id()` of the contactor whose main poles these are, or None.

        The poles of a block are those of the device that names its parts.
        """
        host = self.rec.named_on or self.rec
        return id(host) if host.contactor and not self.part.contact else None

    @cached_property
    def carries(self) -> bool:
        """True for a fuse, a breaker and the heaters of an overload."""
        return self.part.protects is not None or trips(self.rec, self.name)


@dataclass(frozen=True)
class _Feed:
    """A way that current can come to a run, from the run `start`, through a pole of `side`.

    `forward` is False from the load side of a pole to its line side.
    """

    start: int
    side: Side
    forward: bool

    @property
    def contactor(self) -> int | None:
        """The `id()` of the contactor whose main pole this is, or None."""
        return self.side.contactor


class Feeders:
    """The conductors and the poles of a drawing, followed against the current.

    `sides` finds the side of a part by the two pins of a pole. `carried`
    lists the line pin and the load pin of each pole of an overload, a
    breaker or a fuse.
    """

    def __init__(self, project: RecordedProject, col: Collected) -> None:
        self.sides: dict[frozenset[int], Side] = {}
        for rec in project.devices:
            for name, part in rec.parts.items():
                if isinstance(part, Through):
                    for nc, poles in ((False, part.poles), (True, part.nc)):
                        side = Side(rec, name, nc)
                        for a, b in poles:
                            pins = frozenset((col.pin(rec, a.name), col.pin(rec, b.name)))
                            self.sides[pins] = side
        poles = [(a, b, self.sides[frozenset((a, b))]) for a, b in col.poles]
        self.carried = [(a, b) for a, b, side in poles if side.carries]
        self._read_conductors(col)
        # The poles that can open between two runs, by the run that each way through them leads to.
        self._opens: dict[int, list[_Feed]] = {}
        for a, b, side in poles:
            if not side.carries:
                for start, end, forward in ((a, b, True), (b, a, False)):
                    feed = _Feed(self._run(start), side, forward)
                    self._opens.setdefault(self._run(end), []).append(feed)

    def _read_conductors(self, col: Collected) -> None:
        """Read what conducts at all times."""
        ties: list[tuple[int, int]] = []
        rows: list[tuple[int, int]] = []
        pinned: list[tuple[int, int]] = []
        for c in col.connections:
            if c.kind in ("pin", "feed"):
                pinned.append((c.a, c.b))
            elif c.kind == "row" and not {c.a, c.b} <= col.terminals:
                rows.append((c.a, c.b))
            else:
                ties.append((c.a, c.b))
        sources = [n.index for n in col.nodes if n.source or n.kind == "supply"]
        # Pins that mounting, a jumper, a bar or an `Or` joins are one node, and so are
        # terminals that a row joins.
        node = groups(ties)
        # Where a row lands, the resolver keeps the row and not the `.pin()`.
        out = {b for _, b in col.poles} | {n.index for n in col.nodes if n.source}
        landed = {node(b) for _, b in rows}
        pinned = [(a, b) for a, b in pinned if b in out or node(b) not in landed]
        # A run is all the pins that conductors join, also through overloads, breakers and fuses.
        self._run = groups([*ties, *rows, *pinned, *self.carried])
        self._live = {self._run(n) for n in sources}

    # ── contactors ──────────────────────────────────────────────────────

    def contactors_meet(self, terminal: int) -> bool:
        """Say whether two or more contactors, and nothing else, feed *terminal*.

        Each contactor feeds it from one line. No contactor feeds another one
        of them, because joining their load sides would then bypass it.
        """
        place = self._run(terminal)
        if place in self._live:
            return False
        lines: dict[int, set[int]] = {}
        for feed in self._opens.get(place, []):
            if feed.contactor is not None and feed.forward:
                lines.setdefault(feed.contactor, set()).add(feed.start)
            elif feed.start != place and self._live & self._reach(feed.start, place):
                return False
        if len(lines) < 2 or any(len(each) > 1 for each in lines.values()):
            return False
        for contactor, (line,) in lines.items():
            behind = self._reach(line)
            feeds = [feed for run in behind - self._live for feed in self._opens.get(run, [])]
            # The poles of one contactor may be in series (`single_phase=True`).
            others = lines.keys() - {contactor}
            if place in behind or any(f.forward and f.contactor in others for f in feeds):
                return False
        return True

    def _reach(self, run: int, place: int | None = None) -> set[int]:
        """Return *run* and the runs that could feed it, up to the first live one on each way.

        With a *place*, the search avoids that run, and it follows a
        contactor both ways. Without one, it goes from the load side of a
        contactor to its line side only.
        """
        found = {run}
        walk = [run]
        for at in walk:
            for feed in [] if at in self._live else self._opens.get(at, []):
                back = feed.contactor is None or feed.forward or place is not None
                if back and feed.start != place and feed.start not in found:
                    found.add(feed.start)
                    walk.append(feed.start)
        return found
