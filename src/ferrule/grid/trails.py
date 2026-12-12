"""Say which wires of the build each line of a sheet draws, as the composer draws the lines.

Each line that the composer asks the pen for carries on from a pin, a name
or a split, so the composer knows where each run of lines starts. A
`Trail` is such a run: the ends of wires that its start stands for, and
the lines from the start to where the composer has it.

A `Stamper` holds the wires of the build by their ends. Where two runs
meet, at a pin, a name, the join of an `Or` or a right rail, the composer
calls `Stamper.meet()`. It stamps each wire of the build between the two
starts on the lines between them (`Pen.stamp`). A line that goes on past a
pin stands for that pin as well (`Trail.stands`), and the wires from the
pin take their lines once every row is drawn (`Stamper.stood()`). A wire
that runs through the names of its point, into one and on from another,
takes the shortest way through them (`Stamper.through_names()`), once
every row is drawn.
The pen writes the stamps on the cells as legs (`Cell.legs`), and no
later step works them out again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from heapq import heappop, heappush
from typing import Literal

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import Glyph
from ferrule.grid.pen import Course, Pen

Place = tuple[Literal["name", "end"], str]
"""A place that the runs of `Stamper.meetings` join: the names of a point with one text, or an end of a wire."""

# A run of lines that a wire is stamped on: its length, its course and the ids of its lines.
_Run = tuple[int, Course, tuple[int, ...]]

# Where a trail starts: the ends that it stands for, and its name.
_Start = tuple[frozenset[str], tuple[str, str] | None]

# The steps from each place of a point: the cost, the lines and the place that each reaches.
_Ways = dict[Place, list[tuple[int, tuple[int, ...], Place]]]


@dataclass(frozen=True)
class Trail:
    """The lines that run from where a line starts to where the composer has it.

    `ends` holds what the start stands for as an end of a wire of the
    build: the pin of a part or of a screw, or each name that a name
    lists, such as a rail's name or a screw that a rail gives. `lines`
    holds the ids of the pen's lines from the start. `name` is the point
    and the text of the name that the trail starts or ends at, or None
    when it starts at a pin.

    `stands` holds pins that the line stands for, though it does not
    start at them: a block can start at a pin of a part that a line on
    its point already reaches, and the line goes on for that block. The
    way from such a pin to where the trail meets another runs from the
    pin back along the line to the tee where the trail leaves it.
    """

    ends: frozenset[str]
    lines: tuple[int, ...] = ()
    name: tuple[str, str] | None = None
    stands: frozenset[str] = frozenset()


class Stamper:
    """Stamp the lines of a sheet with the wires of the build that they draw."""

    def __init__(self, built: BuiltProject, pen: Pen) -> None:
        self.built = built
        self.pen = pen
        # The ids of the wires of the build by their two ends, as the rows draw each wire.
        self.wires: dict[frozenset[str], list[str]] = {}
        for wire in sorted(built.wires, key=lambda w: w.id):
            ends = frozenset(wire.drawn or (wire.start, wire.end))
            if len(ends) == 2:
                self.wires.setdefault(ends, []).append(wire.id)
        self.rails = {
            p.id: p.name for p in built.points if p.origin == "rail" and p.name is not None
        }
        # The runs of lines between the names of each point and the ends of wires, by the point.
        self.meetings: dict[str, list[tuple[Place, Place, tuple[int, ...]]]] = {}
        # The run of lines that the meetings of two trails stamped each wire on, by the wire.
        self.met: dict[str, _Run] = {}
        # The lines from the start of a trail to each pin that it met, by the start and the pin.
        self.reached: dict[tuple[_Start, str], _Run] = {}
        # The pairs of trails that met, where one of them stands for pins (`Trail.stands`).
        self.standing: list[tuple[Trail, Trail]] = []

    def meet(self, trails: Iterable[Trail], others: Sequence[Trail]) -> None:
        """Stamp each pair of a trail of *trails* and a trail of *others* with the wires between their starts.

        The trails of the two groups meet at one place. A wire is between
        two starts when one of its ends, as the rows draw it, is an end of
        one start and the other end is an end of the other. The lines
        between the starts are the lines of one trail or the other: two
        trails that share a line both run it to the place where they meet,
        so the way between their starts does not. A trail that starts or
        ends at a name can draw a wire that a trail at another name of the
        point goes on with. When such a pair has no wire between its
        starts, the lines of both join the name to each end of the other
        trail, or to the other name, in `meetings` (`through_names`). A
        pair with a wire of its own draws that wire, and no way through the
        names. That does not depend on which meeting came first.
        """
        found: list[tuple[str, tuple[int, ...]]] = []
        for x, y in ((x, y) for x in trails for y in others):
            for a, b in ((x, y), (y, x)):
                if a.stands:
                    self.standing.append((a, b))
                if not b.lines and b.name is None:
                    # The trail a reached the pins that b starts at.
                    for pin in b.ends:
                        self._reach((a.ends, a.name), pin, a.lines)
            between = self.between(x.ends, y.ends)
            lines = apart(x, y)
            found += [(wire, lines) for wire in between]
            if between:
                continue
            if x.name is not None and y.name is not None:
                (point, text), (other, text2) = x.name, y.name
                if point == other and text != text2:
                    run = (("name", text), ("name", text2), lines)
                    self.meetings.setdefault(point, []).append(run)
                continue
            for named, pin in ((x, y), (y, x)):
                if named.name is not None:
                    point, text = named.name
                    for end in sorted(pin.ends):
                        run = (("name", text), ("end", end), lines)
                        self.meetings.setdefault(point, []).append(run)
        self._stamp(found)

    def _reach(self, start: _Start, pin: str, lines: tuple[int, ...]) -> None:
        """Note that a trail from *start* reaches *pin* along *lines*, unless it reached it along fewer."""
        ids = tuple(sorted(set(lines)))
        run = (self.pen.length(ids), self.pen.course(ids), ids)
        now = self.reached.get((start, pin))
        if now is None or run < now:
            self.reached[start, pin] = run

    def stood(self) -> None:
        """Stamp the wires from the pins that trails stand for, once every row is drawn.

        A trail that stands for a pin met another trail. The trail and
        the line that reaches the pin start at one place, so the lines of
        the wire are those of one of the two ways from there and not of
        both: from the pin back to the tee, and on to where the trails
        met. A pin that no trail from that start reaches gives no lines.
        """
        found: list[tuple[str, tuple[int, ...]]] = []
        for x, y in self.standing:
            for pin in sorted(x.stands - x.ends):
                reached = self.reached.get(((x.ends, x.name), pin))
                if reached is None:
                    continue
                lines = tuple(sorted(set(reached[2]) ^ set(apart(x, y))))
                found += [(wire, lines) for wire in self.between({pin}, y.ends)]
        self._stamp(found)

    def _stamp(self, found: Iterable[tuple[str, tuple[int, ...]]]) -> None:
        """Stamp each wire of *found* on the shortest of its runs of lines.

        A wire can meet on several runs, at one meeting or at several, as
        around a ring of lines. It keeps the shortest of all of them, and
        of two runs of the same length the one whose lines come first in
        the order of their tracks and columns. So the stamps do not depend
        on which meeting came first.
        """
        best: dict[str, _Run] = {}
        for wire, lines in found:
            ids = tuple(sorted(set(lines)))
            run = (self.pen.length(ids), self.pen.course(ids), ids)
            now = best.get(wire, self.met.get(wire))
            if now is None or run < now:
                best[wire] = run
        for wire, run in sorted(best.items()):
            before = self.met.get(wire)
            if before is not None:
                self.pen.unstamp(before[2], wire)
            self.pen.stamp(run[2], wire)
            self.met[wire] = run

    def between(self, ends: Iterable[str], others: Iterable[str]) -> list[str]:
        """Return the ids of the wires from an end of *ends* to an end of *others*, in sorted order."""
        found = {
            wire
            for a in ends
            for b in others
            if a != b
            for wire in self.wires.get(frozenset((a, b)), ())
        }
        return sorted(found)

    def through_names(self, glyphs: Sequence[Glyph]) -> None:
        """Stamp the lines of the wires that run through the names of a point.

        *glyphs* holds the glyphs of the sheet, which the cells of the pen
        name by index. The names of one point on a sheet stand for one
        place, so a wire can run into one of them and on from another. For
        each wire of the point that no meeting found lines for, this takes
        the shortest way from one of its ends to the other along the runs
        of `meetings`. The names with one text are one place on that way.
        Each name joins the ends that it lists, such as the rail of a
        rail's name, and every name of the point joins the ends of the
        wires of the point that no cell of the sheet draws, with no lines.
        A way from the names with one text to those with another takes a
        run that joins them where it can. When none does, the way steps
        across with no lines, as one step longer than any run of lines.
        A way runs each line once (`_way`).
        """
        drawn: set[str] = set()
        listed: dict[str, dict[str, set[str]]] = {}
        for cell in self.pen.glyphs.values():
            for port in cell.ports:
                drawn |= {name for name in (port.pin, *port.names) if name is not None}
                if cell.token in ("name", "arrow") and port.pin is None and port.point is not None:
                    assert cell.glyph is not None
                    text = glyphs[cell.glyph].text
                    listed.setdefault(port.point, {}).setdefault(text, set()).update(port.names)
        wires: dict[str | None, list[BuiltWire]] = {}
        for wire in sorted(self.built.wires, key=lambda w: w.id):
            wires.setdefault(wire.point, []).append(wire)
        for point, runs in sorted(self.meetings.items()):
            ways: _Ways = {}
            join = partial(_link, ways)
            for a, b, lines in runs:
                join(a, b, self.pen.length(lines), lines)
            names = listed.get(point, {})
            texts = sorted({text for a, b, _ in runs for kind, text in (a, b) if kind == "name"})
            texts = sorted({*texts, *names})
            away = {
                end
                for wire in wires.get(point, ())
                for end in wire.drawn or (wire.start, wire.end)
                if end not in drawn
            }
            # Every name of the point stands for the place of the point, which `across` is.
            across: Place = ("name", "")
            step = 1 + sum(self.pen.length(lines) for _, _, lines in runs)
            for text in texts:
                join(("name", text), across, step)
                for end in sorted(names.get(text, ())):
                    join(("name", text), ("end", end), 0)
            for end in sorted(away):
                join(across, ("end", end), 0)
            for wire in wires.get(point, ()):
                if wire.id in self.met:
                    continue
                start, end = wire.drawn or (wire.start, wire.end)
                lines = _way(ways, ("end", start), ("end", end), self.pen.course)
                if lines is not None:
                    self._stamp([(wire.id, lines)])

    def whole(self, names: Iterable[str], point: str | None) -> str | None:
        """Return the id of the wire that a name draws by itself, or None.

        The name draws a wire when it lists both of its ends. The name of
        a rail lists the rail too. The smallest such id counts.
        """
        listed = set(names)
        rail = self.rails.get(point) if point is not None else None
        if rail is not None:
            listed.add(rail)
        wires = self.between(listed, listed)
        return wires[0] if wires else None


def ids(*lines: int | None) -> tuple[int, ...]:
    """Return the ids of *lines* that the pen drew. None stands for a line of no length."""
    return tuple(line for line in lines if line is not None)


def extend(trails: Iterable[Trail], *lines: int | None) -> tuple[Trail, ...]:
    """Return *trails*, each with *lines* after its own lines."""
    more = ids(*lines)
    return tuple(replace(trail, lines=trail.lines + more) for trail in trails)


def apart(x: Trail, y: Trail) -> tuple[int, ...]:
    """Return the lines between the starts of *x* and *y*: the lines of one of them and not of both."""
    return tuple(sorted(set(x.lines) ^ set(y.lines)))


def from_name(ends: frozenset[str], point: str | None, text: str) -> Trail:
    """Return the trail that starts at a name of *point* with *text*, which lists *ends*."""
    return Trail(ends, (), (point, text) if point is not None else None)


def _link(ways: _Ways, a: Place, b: Place, cost: int, lines: tuple[int, ...] = ()) -> None:
    """Add a step both ways between *a* and *b* to *ways*, of cost *cost* along *lines*."""
    ways.setdefault(a, []).append((cost, lines, b))
    ways.setdefault(b, []).append((cost, lines, a))


def _way(
    ways: _Ways,
    start: Place,
    end: Place,
    course: Callable[[tuple[int, ...]], Course],
) -> tuple[int, ...] | None:
    """Return the lines of the shortest way from *start* to *end* along *ways*, or None when there is none.

    The cost of a way is the sum of the costs of its steps. Of two ways
    of one cost, the one whose *course* comes first counts.

    A way runs each line once, because a wire is drawn from one end to
    the other. A step along a line that the way already runs is no step.
    Two runs from one name can both run back along the line that feeds
    a split, one to each branch. A way that took one run into the name
    and the other out of it would put the wire on that line as on a
    spur, which ends at the name.
    """
    if start not in ways or end not in ways or start == end:
        return None
    best: dict[Place, tuple[int, Course, tuple[int, ...]]] = {start: (0, (), ())}
    todo: list[tuple[int, Course, tuple[int, ...], Place]] = [(0, (), (), start)]
    while todo:
        cost, where, lines, place = heappop(todo)
        if place == end:
            return lines
        if best[place] < (cost, where, lines):
            continue
        for more, run, other in ways[place]:
            if other[0] == "end" and other != end:
                continue
            if not set(run).isdisjoint(lines):
                continue
            merged = tuple(sorted({*lines, *run}))
            found = (cost + more, course(merged), merged)
            if other not in best or found < best[other]:
                best[other] = found
                heappush(todo, (*found, other))
    return None
