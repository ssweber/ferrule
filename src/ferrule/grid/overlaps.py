"""Find what has no room on a page that is placed.

`overlaps(placed)` returns each text that stands on another text, on a symbol
or on a line, or too close to it. `crowded(placed)` returns a problem for each
of them, and one for each mechanical interlock whose mark has no room. These
functions read a `Placed` (`ferrule.grid.placed`) and move nothing.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from ferrule import fonts, symbols
from ferrule.grid.cells import Problem, close_tracks, fixed_tracks, tracks_of
from ferrule.grid.layers import (
    AtBox,
    AtCell,
    AtComment,
    AtList,
    AtPort,
    AtSlot,
    AtWire,
    Entry,
    OnGlyph,
    line_of,
)
from ferrule.grid.placed import Placed, around, around_texts, sides_of, wires
from ferrule.scene import Box, Text, struck


@dataclass(frozen=True)
class Overlap:
    """A text of a placed page that stands on another text, on a symbol or its stub, or on a line, or too close to it.

    `over` is the other text, or None. `glyph` is the index of the glyph
    whose symbol or stub the text stands on, or None. When both are set,
    the text stands on a letter that the symbol draws, such as the "M" of a
    motor. A text on two letters has an overlap for each. `wire` is the
    track and the column of the cell whose line the text stands on, or None.
    `entry` is the index of the entry that prints `text`, and `other` the
    index of the entry that prints `over`. `touches` is False when paper
    shows between the two, but less of it than the clear gap
    (`ferrule.fonts.clear`). `lacks` holds each track between the lines of the
    two, with the points that the gap before it lacks. It is empty when no
    wider gap parts the two.
    """

    text: Text
    over: Text | None
    glyph: int | None
    entry: int
    other: int | None = None
    wire: tuple[int, int] | None = None
    touches: bool = True
    lacks: Mapping[int, float] = field(default_factory=dict)


_SHELF = 24.0
"""The height of a shelf of `_shelved`, in points: about two lines of text."""


def overlaps(placed: Placed, own_ink: bool = True) -> list[Overlap]:
    """Return each text of *placed* that stands on another text, on the ink of a symbol or on a line, or too close to it.

    A text needs the paper of `ferrule.fonts.clear()` to itself.

    The ink of another glyph is the box of its symbol, the box of its
    stub and the box of each picture of its contact list. A text can stand
    inside the box of its own symbol, such as the name of a pin of a PLC.
    So only the strokes of that glyph (`ferrule.scene.struck`) and the
    letters in it count for the text. The lines are those of `wires()` and the
    sides of the boxes around locations. A text may stand on none of them, not
    even on a line of its own glyph.

    A wider gap parts two things that stand at two lines when each track
    between those lines is a fixed one or a close one. `Overlap.lacks`
    says how much wider. Every other track has its room already. No gap
    parts a text from the ink of its own symbol, and without *own_ink* the
    function does not look there.
    """
    st = placed.style
    grid = placed.grid
    tied = [a or b for a, b in zip(fixed_tracks(grid), close_tracks(grid), strict=True)]

    def lines(index: int) -> tuple[int | None, range]:
        """Return the glyph of entry *index* and the tracks of the lines that it stands at."""
        at = placed.entries[index].at
        if not isinstance(at, OnGlyph):
            return None, range(0)
        glyph = grid.glyphs[at.glyph]
        rows, line = tracks_of(glyph), line_of(grid, at)
        return at.glyph, rows if line is None else rows[line : line + 1]

    def nearest(rows: range, box: Box) -> int:
        """Return the track of *rows* whose line is nearest to the middle of *box*."""
        _, _, over, under = placed.flow.spans(box)
        return min(rows, key=lambda t: abs(2 * placed.tracks[t].at - over - under))

    def lacks(
        one: range, box: Box, two: range, other: Box, symbol: bool = False
    ) -> dict[int, float]:
        """Return `Overlap.lacks` for *box*, a text with the tracks *one*, and *other*, a thing with the tracks *two*.

        A text stands at the nearest of its tracks. A *symbol* stands at all
        of its tracks, so the one that counts is the nearest to the text. The
        gaps between the two tracks share what the two things lack.
        """
        if not one or not two:
            return {}
        a = nearest(one, box)
        b = min(max(a, two[0]), two[-1]) if symbol else nearest(two, other)
        (_, _, a0, a1), (_, _, b0, b1) = placed.flow.spans(box), placed.flow.spans(other)
        between = range(min(a, b) + 1, max(a, b) + 1)
        if not all(tied[t] for t in between):
            return {}
        return dict.fromkeys(between, (a1 - b0 if a < b else b1 - a0) / max(len(between), 1))

    boxed = [(text, fonts.ink(text, st), put.entry) for put in placed.puts for text in put.texts]
    texts = [(text, box, fonts.cleared(box, st), entry) for text, box, entry in boxed]
    papers: dict[int, list[Box]] = {}
    for _, _, room, entry in texts:
        papers.setdefault(entry, []).append(room)
    # The paper of all the lines of each entry, because they make room as one.
    whole = {entry: around(rooms) for entry, rooms in papers.items()}
    inks = [(sym.box, index) for index, sym in enumerate(placed.glyphs)]
    own = {index: list(sym.shapes) for index, sym in enumerate(placed.glyphs)}
    # The letters that a symbol draws in its ink, such as the "M" of a motor.
    letters = {
        index: [(s, fonts.box(s, st)) for s in sym.shapes if isinstance(s, Text)]
        for index, sym in enumerate(placed.glyphs)
    }

    def letters_in(glyph: int, by: Box) -> list[Text]:
        """Return each letter in the ink of *glyph* that *by* meets."""
        return [each for each, at in letters[glyph] if by.meets(at)]

    for put in placed.puts:
        entry = placed.entries[put.entry]
        if put.shapes and isinstance(entry.at, AtPort | AtWire | AtList):
            inks.append((symbols.ink(list(put.shapes), st), entry.at.glyph))
            own[entry.at.glyph] += put.shapes
    found: list[Overlap] = []
    beside = _shelved([box for _, box, _, _ in texts])
    for k, (a, box, room, first) in enumerate(texts):
        for b, other, _, second in (texts[i] for i in beside(room) if i > k):
            touches = box.meets(other)
            lack = lacks(lines(first)[1], whole[first], lines(second)[1], whole[second])
            found.append(Overlap(a, b, None, first, second, None, touches, lack))
    drawn = [(line, at, range(at[0], at[0] + 1)) for line, _, at in wires(placed)]
    for put in placed.puts:
        if isinstance(at := placed.entries[put.entry].at, AtBox):
            first = grid.glyphs[at.glyphs[0]]
            for side in sides_of(symbols.ink(list(put.shapes), st)):
                drawn.append((side, (first.track, first.column), range(0)))
    inked, lined = _shelved([box for box, _ in inks]), _shelved([line for line, _, _ in drawn])
    for text, box, room, index in texts:
        glyph, one = lines(index)
        done: set[int] = set()
        for other, owner in (inks[i] for i in inked(room)):
            if owner != glyph:
                lack = lacks(one, whole[index], tracks_of(grid.glyphs[owner]), other, symbol=True)
                touches = box.meets(other)
                for letter in letters_in(owner, box if touches else room) or [None]:
                    found.append(Overlap(text, letter, owner, index, None, None, touches, lack))
            elif own_ink and owner not in done:
                touches = bool(letters_in(owner, box)) or struck(own[owner], box)
                met = letters_in(owner, box if touches else room)
                if touches or met or struck(own[owner], room):
                    done.add(owner)
                    for letter in met or [None]:
                        found.append(Overlap(text, letter, owner, index, touches=touches))
        # One overlap for a text, whatever number of lines it stands on.
        near = [drawn[i] for i in lined(room)]
        if near:
            touches = any(box.meets(line) for line, _, _ in near)
            # A line across the rows can run past the text. No gap parts those two.
            each = [lacks(one, whole[index], at, line) for line, _, at in near]
            lack = max(each, key=lambda lack: sum(lack.values())) if all(each) else {}
            found.append(Overlap(text, None, None, index, None, near[0][1], touches, lack))
    return found


def _shelved(boxes: Sequence[Box]) -> Callable[[Box], list[int]]:
    """Return a function that lists which of *boxes* a box meets, by index and in order.

    Each box lies on the shelves of the page that it reaches over, so a
    question looks at the few boxes that are near.
    """
    shelves: dict[int, list[int]] = {}

    def reach(box: Box) -> range:
        return range(math.floor(box.y / _SHELF), math.floor((box.y + box.h) / _SHELF) + 1)

    for index, box in enumerate(boxes):
        for shelf in reach(box):
            shelves.setdefault(shelf, []).append(index)

    def met(by: Box) -> list[int]:
        near = {index for shelf in reach(by) for index in shelves.get(shelf, ())}
        return sorted(index for index in near if by.meets(boxes[index]))

    return met


def crowded(placed: Placed) -> list[Problem]:
    """Return a problem for each overlap of *placed*, which quotes the texts that the page prints.

    A line of text has one problem for each symbol, which names every letter
    of the symbol that the line stands on. A mechanical interlock whose mark
    has no room is a problem too (`ferrule.grid.links`).
    """
    groups: dict[tuple[object, ...], list[Overlap]] = {}
    for i, each in enumerate(overlaps(placed)):
        key = (each.entry, each.glyph, each.text) if each.glyph is not None else (i,)
        groups.setdefault(key, []).append(each)
    found: list[Problem] = []
    for group in groups.values():
        near = [each for each in group if each.touches] or group
        first = near[0]
        over = " and ".join(dict.fromkeys(f'"{x.over.text}"' for x in near if x.over is not None))
        parts = [over] if over else []
        if first.glyph is not None:
            parts.append(f"the symbol of {placed.grid.glyphs[first.glyph].text}")
        text = f'"{first.text.text}" {fonts.stands(first.touches)} {" in ".join(parts) or "a line"}'
        found.append(Problem("crowded", *_cell(placed, first.entry), text))
    found += [
        _unshown(placed, placed.entries[put.entry])
        for put in placed.puts
        if placed.entries[put.entry].layer == "links" and not put.shapes
    ]
    return found


def _unshown(placed: Placed, entry: Entry) -> Problem:
    """Return the problem of a mechanical interlock whose mark, the link *entry*, has no room."""
    cells = [at for at in (entry.at, entry.to) if isinstance(at, AtCell)]
    ends = [placed.grid.cells[at.track, at.column].glyph for at in cells]
    glyphs = {index: placed.grid.glyphs[index].text for index in ends if index is not None}
    first, last = (placed.flow.spans(placed.glyphs[index].box) for index in glyphs)
    # The description of one of the two stands between them.
    between = [
        glyphs[at.glyph]
        for put in placed.puts
        if placed.entries[put.entry].wrap and put.texts
        if isinstance(at := placed.entries[put.entry].at, AtSlot) and at.glyph in glyphs
        if first[2] < placed.flow.spans(around_texts(put.texts, placed.style))[2] < last[2]
    ]
    hint = "leave more room between the two, such as with shorter texts"
    if between:
        hint = f"shorten the description of {between[0]}, or leave it out"
    text = (
        f"the mechanical interlock of {' and '.join(glyphs.values())} is not shown, because the "
        "texts between the two leave its line no room"
    )
    return Problem("crowded", cells[0].track, cells[0].column, text, hint)


def _cell(placed: Placed, index: int) -> tuple[int, int]:
    """Return the track and the column of the glyph that entry *index* hangs on, or (0, 0).

    A comment hangs on no glyph, and it returns its track.
    """
    at = placed.entries[index].at
    if isinstance(at, OnGlyph | AtList):
        glyph = placed.grid.glyphs[at.glyph]
        return glyph.track, glyph.column
    return (at.track, 0) if isinstance(at, AtComment) else (0, 0)
