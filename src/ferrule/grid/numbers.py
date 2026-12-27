"""Line up the wire numbers of a page, so that they stand in few places along the lines.

`lined_up(placed, lines, stay)` returns the page with its wire numbers moved along their
runs. The placement has put each number at the middle of its run, and
everything else has its place too. Nothing but the numbers and the marks of
their wires moves, so no page gets bigger.

A number can stand anywhere in the middle half of its run, with the
clearances that the placement gave it. The run ends where its line ends. It
ends earlier at a thing that the number can't pass: a pin, a corner, a hop,
the side of a box or another text. The numbers of the lines of one glyph move
as one.

The numbers settle in three steps:

1. The numbers of the long runs stand in columns. The first column has as
   many of them as can stand at one place, and the next has as many of the
   rest. A column stands at the middle of the stretch that its numbers have
   in common. Step 3 parts two columns that stand too close. After that, a
   column never moves.
2. The other numbers act like drops of water. The two nearest groups with a
   stretch in common merge, until no two are left. The merged group stands
   where the one with more numbers stood. A column counts as a group whose
   stretch is one place, so a number can join it and never moves it.
3. Two groups that stand less than one grid unit apart look like a mistake.
   When they have no stretch in common, the smaller one moves away until the
   two stand one unit apart, if its stretch is long enough.

Two drops can merge at any distance. Their runs are short, so no number moves
far.

The mark of a wire stays halfway between its number and what stands before the
pin, which is the pin itself or the side of a box.

Each number moves by itself, so two of them, or their marks, can come too
close on two lines that stand near each other. `ferrule.grid.place` finds
that, and lines the page up again. The numbers into those glyphs then stay at
the middle of their runs (*stay*).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, TypeAlias

from ferrule import fonts, symbols
from ferrule.grid.layers import AtBox, AtLead, AtWire
from ferrule.scene import Box

if TYPE_CHECKING:
    from ferrule.grid.place import Placed

_Key: TypeAlias = tuple[int, int]
"""The glyph that a run goes into, and its line. The line is 0 when the numbers of all lines move as one."""

_LONG = 3
"""The length of a long run, in leads (`Style.lead`).

The runs of a page have two kinds. A run between two symbols of a row is as short as its texts
allow. The run before a load is as long as the page leaves it. On the pages of Tumbler and the pump,
no run is between 2.5 and 8 leads long. A break that each page finds between its own runs would be
the same there, but one more row could move it.
"""

# Two places closer than this are one place. Sums of the same sizes can differ by a rounding error.
_SAME = 1e-6


@dataclass(frozen=True)
class _Number:
    """The wire numbers of one glyph, which stand one over the other, and the marks on their runs.

    `puts` and `marks` are indices of `Placed.puts`. `place` is the middle of
    the numbers along the lines, and they can stand from `lo` to `hi`. `run`
    is the length of the run.
    """

    puts: tuple[int, ...]
    marks: tuple[int, ...]
    place: float
    lo: float
    hi: float
    run: float


@dataclass(frozen=True)
class _Group:
    """Numbers that stand at one place. They have the stretch from `lo` to `hi` in common."""

    place: float
    lo: float
    hi: float
    numbers: tuple[_Number, ...]

    @property
    def weight(self) -> int:
        return sum(len(each.puts) for each in self.numbers)


def lined_up(placed: Placed, lines: Iterable[Box], stay: Collection[int] = ()) -> Placed:
    """Return *placed* with its wire numbers in few places.

    *lines* are the lines of the page and the sides of its boxes. The numbers
    into the glyphs *stay* don't move.
    """
    puts, leads = list(placed.puts), dict(placed.leads)
    numbers = _numbers(placed, lines, stay)
    long = _LONG * placed.style.lead
    space = placed.style.grid
    columns = _apart(_columns([each for each in numbers if each.run >= long]), space)
    # A column has its place, so a drop can join it and never moves it.
    columns = [replace(each, lo=each.place, hi=each.place) for each in columns]
    # Drops at one place have it in common, so they start as one group.
    short: dict[float, list[_Number]] = {}
    for each in numbers:
        if each.run < long:
            short.setdefault(each.place, []).append(each)
    drops = [
        _Group(place, max(each.lo for each in held), min(each.hi for each in held), tuple(held))
        for place, held in short.items()
    ]
    for group in _apart(_merged(columns + drops), space):
        for number in group.numbers:
            step = group.place - number.place
            for k in (*number.puts, *number.marks):
                put = puts[k]
                # The mark is halfway to what stands before the pin, so it moves half as far.
                dx, dy = placed.flow.xy(step if k in number.puts else step / 2, 0.0)
                texts = tuple(replace(text, x=text.x + dx, y=text.y + dy) for text in put.texts)
                shapes = tuple(symbols.move(shape, dx, dy) for shape in put.shapes)
                puts[k] = replace(put, texts=texts, shapes=shapes)
                if isinstance(at := placed.entries[put.entry].at, AtLead):
                    leads[at.glyph, at.line] = (texts[0].x, texts[0].y)
    return replace(placed, puts=tuple(puts), leads=leads)


def _columns(numbers: list[_Number]) -> list[_Group]:
    """Return *numbers* in groups, each at the middle of the stretch that its numbers have in common.

    The first group is the one with the most numbers that can stand at one
    place. The next one is the largest group of the rest. So one row with a
    shorter run gets a place of its own, and it doesn't move the column of
    the others. Between two places for equally many numbers, the one nearer
    to the loads is taken, because the loads stand in line.
    """
    found = []
    while numbers:
        # A largest group can always stand where one of its stretches starts.
        columns = [[each for each in numbers if each.lo <= at.lo <= each.hi] for at in numbers]
        column = max(
            columns,
            key=lambda held: (sum(len(each.puts) for each in held), max(n.lo for n in held)),
        )
        lo, hi = max(each.lo for each in column), min(each.hi for each in column)
        numbers = [each for each in numbers if each not in column]
        found.append(_Group((lo + hi) / 2, lo, hi, tuple(column)))
    return found


def _merged(groups: list[_Group]) -> list[_Group]:
    """Return *groups* after the two nearest with a stretch in common have merged, until no two have one.

    The merged group stands where the one with more numbers stood, or halfway
    between two equal ones, and moves only as far as the common stretch asks.

    Two groups at one place always have it in common. So the distance and the
    place name one pair, and the order of *groups* changes nothing.
    """
    while True:
        near = [
            (round(b.place - a.place, 6), round(a.place, 6), i, j)
            for i, a in enumerate(groups)
            for j, b in enumerate(groups)
            if i != j and a.place <= b.place and max(a.lo, b.lo) <= min(a.hi, b.hi)
        ]
        if not near:
            return groups
        _, _, i, j = min(near)
        a, b = groups[i], groups[j]
        lo, hi = max(a.lo, b.lo), min(a.hi, b.hi)
        place = (a.place + b.place) / 2
        if a.weight != b.weight:
            place = max(a, b, key=lambda group: group.weight).place
        groups = [group for k, group in enumerate(groups) if k not in (i, j)]
        groups.append(_Group(min(max(place, lo), hi), lo, hi, a.numbers + b.numbers))


def _apart(groups: list[_Group], space: float) -> list[_Group]:
    """Return *groups* with each one *space* away from the others, where its stretch lets it.

    A group that can't move comes first, and then the one with the most
    numbers. Each later group moves as little as it can.
    """
    found: list[_Group] = []
    for group in sorted(groups, key=lambda each: (each.lo < each.hi, -each.weight, each.place)):
        spots = [group.place, *(each.place + way * space for each in found for way in (-1, 1))]
        free = [
            spot
            for spot in spots
            if group.lo <= spot <= group.hi
            and all(abs(spot - each.place) >= space - _SAME for each in found)
        ]
        place = min(free, key=lambda spot: (abs(spot - group.place), spot), default=group.place)
        found.append(replace(group, place=place))
    return found


def _numbers(placed: Placed, lines: Iterable[Box], stay: Collection[int] = ()) -> list[_Number]:
    """Return the wire numbers of each glyph, with the stretch that they can stand on.

    The numbers into the glyphs *stay* can stand only where they are. Those
    into a name over several columns are left out, because each stands on the
    short lead of its own column.
    """
    st, flow, glyphs = placed.style, placed.flow, placed.grid.glyphs
    clear_gap = st.clear_gap
    puts: dict[_Key, list[int]] = {}
    marks: dict[_Key, list[int]] = {}
    # What a number must stay clear of, and the run of a mark.
    things: list[tuple[_Key | None, tuple[float, float, float, float]]]
    things = [(None, flow.spans(sym.box)) for sym in placed.glyphs]
    for line in lines:
        a0, a1, c0, c1 = flow.spans(line)
        # A line across the run can cross it with a hop.
        reach = st.hop if a0 == a1 else 0.0
        things.append((None, (a0 - reach, a1 + reach, c0, c1)))
    for k, put in enumerate(placed.puts):
        at, key = placed.entries[put.entry].at, None
        if isinstance(at, AtLead | AtWire) and not glyphs[at.glyph].across:
            # Each line of a span has a run of its own.
            own = (at.glyph, at.line if glyphs[at.glyph].parts else 0)
            if isinstance(at, AtLead):
                puts.setdefault(own, []).append(k)
                continue
            if at.pin == "in":
                marks.setdefault(own, []).append(k)
                key = own
        boxes = [fonts.box(text, st) for text in put.texts]
        if put.shapes and not isinstance(at, AtBox):
            boxes.append(symbols.ink(list(put.shapes), st))
        things += [(key, flow.spans(box)) for box in boxes]
    found = []
    for key, held in puts.items():
        # The free part of the run, and where the first mark on the run starts.
        start, end, mark = 0.0, flow.along(placed.width, placed.height), math.inf
        place = half = 0.0
        for k in held:
            (text,), at = placed.puts[k].texts, placed.entries[placed.puts[k].entry].at
            assert isinstance(at, AtLead)
            line = placed.tracks[glyphs[at.glyph].track + at.line].at
            _, _, c0, c1 = flow.spans(fonts.clear(text, st))
            a0, a1, _, _ = flow.spans(fonts.box(text, st))
            place, half = (a0 + a1) / 2, max(half, (a1 - a0) / 2 + st.label_gap)
            on: list[tuple[float, float]] = []
            for run, (b0, b1, d0, d1) in things:
                own_line = b0 < b1 and d0 == d1 and abs(d0 - line) < clear_gap
                if own_line and abs(d0 - line) < _SAME:
                    on.append((b0, b1))
                if own_line or d0 > max(c1, line) + _SAME or d1 < min(c0, line) - _SAME:
                    continue
                if run == key:
                    mark = min(mark, b0)
                    continue
                if b0 < place:
                    start = max(start, b1)
                if b1 > place:
                    end = min(end, b0)
            # The line itself, from the number to both of its ends. A page draws it in pieces.
            first = last = place
            for b0, b1 in sorted(on):
                if b0 <= last + _SAME:
                    last = max(last, b1)
            for b0, b1 in sorted(on, key=lambda piece: -piece[1]):
                if b1 >= first - _SAME:
                    first = min(first, b0)
            if first < last:
                start, end = max(start, first), min(end, last)
        margin = max(half, (end - start) / 4)
        # The mark moves half as far as the number, so the number can go twice the way to it.
        lo, hi = start + margin, min(end - margin, 2 * (mark - half) - place)
        # Where the run is off the middle of its free part, or has no more room, the number can stay.
        # The places are rounded, so that two equal sums of sizes are one place.
        place, lo, hi = (round(n, 6) for n in (place, min(lo, place), max(hi, place)))
        if key[0] in stay:
            lo = hi = place
        # A run is exactly as long as `_LONG` on some pages, so its length is rounded too.
        run_length = round(end - start, 6)
        found.append(_Number(tuple(held), tuple(marks.get(key, ())), place, lo, hi, run_length))
    return found
