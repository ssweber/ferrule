"""Check the search for the way of one wire (`ferrule.grid.stamp._Ways`) on small sheets.

The search goes on from few ways at each place. These
tests hold its answer against two searches that go on from every way
(`tests/stamps.py`, `exact_way` and `every_way`), and they count the ways
that it goes on from. `tests/test_grid.py` runs `exact_way` over
drawings.

Each sheet has one wire, from the pin `S` to the pin `E`.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from stamps import every_way, exact_way, links_of

from ferrule.built import BuiltWire
from ferrule.grid.cells import Cell, Port, Token
from ferrule.grid.pen import Pen
from ferrule.grid.stamp import _By, _Place, _Sheet, _Ways
from ferrule.ids import NodeId, PinId, RailId, WireId

S, E, P, Q = PinId("LS1", "2"), PinId("R1", "A1"), RailId("P"), RailId("Q")
WIRE = BuiltWire("1", S, E, "wire", 1, "panel.py", 1, P, id=WireId(S, E))


class _Counted(_Ways):
    """A search that counts the ways that it goes on from, and fails past `most` of them.

    It fails at once, because a search that doubles its ways would fill
    the memory before it returned.
    """

    count = 0
    most: int | None = None

    def _steps(self, place: _Place, by: _By) -> Iterator[Any]:
        self.count += 1
        assert self.most is None or self.count <= self.most
        return super()._steps(place, by)


class _Page(Pen):
    """A pen that also keeps the text of each glyph."""

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []

    def glyph(
        self, track: int, column: int, token: Token, text: str, w: Port, e: Port | None = None
    ) -> None:
        self.put(track, column, Cell(token, "", len(self.texts), 0, w, e))
        self.texts.append(text)

    def name(self, track: int, column: int, text: str, *ends: NodeId) -> None:
        """Put a name of the wire's point that lists *ends*."""
        self.glyph(track, column, "name", text, Port(None, P, ends))

    def ways(self) -> _Counted:
        return _Counted(_Sheet(self.finish(1).cells, self.texts.__getitem__), WIRE)


def _one_line() -> _Page:
    """The name that lists both ends has one line, to a name of another text."""
    page = _Page()
    page.name(0, 0, "TB-8 / N1", S, E)
    page.along(0, 0, 2, P)
    page.name(0, 2, "X1")
    return page


def _one_line_from_a_tee() -> _Page:
    """The name that lists both ends has one line, to a tee with two names of another text."""
    page = _Page()
    page.name(0, 0, "TB-8 / N1", S, E)
    page.along(0, 0, 2, P)
    page.name(0, 2, "X1")
    page.across(1, 0, 1, P)
    page.name(1, 1, "X1")
    return page


def _ring() -> _Page:
    """The name that lists both ends stands on a ring of 8 links that has two spurs."""
    page = _Page()
    page.name(0, 0, "X1", S, E)
    page.along(0, 0, 3, P)
    page.across(2, 0, 2, P)
    page.along(2, 0, 2, P)
    page.across(0, 0, 3, P)
    return page


def _tee_with_and_without_names() -> _Page:
    """A tee is 6 links from the start, or 1 link through the names, and the rest needs the names."""
    page = _Page()
    page.name(0, 0, "X1", S)
    page.along(0, 0, 7, P)
    page.across(6, 0, 1, P)
    page.name(1, 6, "X1")
    page.name(0, 7, "X2")
    page.name(3, 0, "X2")
    page.along(3, 0, 1, P)
    page.name(3, 1, "X3", E)
    return page


@pytest.mark.parametrize(
    ("draw", "links", "nets"),
    [
        (_one_line, 2, ((0, 0, "E"), (0, 0, "E"))),
        (_one_line_from_a_tee, 2, ((0, 0, "E"), (0, 0, "E"))),
        (_ring, 8, ((0, 0, "ES"), (0, 0, "ES"))),
        (_tee_with_and_without_names, 3, ((0, 0, "E"), (3, 1, "W"))),
    ],
)
def test_the_search_goes_on_from_a_later_way_that_the_rest_needs(
    draw: Callable[[], _Page], links: int, nets: tuple[tuple[int, int, str], ...]
) -> None:
    ways = draw().ways()
    found, way = ways.shortest(), links_of(ways)
    assert found is not None and way is not None
    assert (len(way), found[1]) == (links, nets)
    assert found == every_way(ways)
    assert way == exact_way(ways)


def _pin_and_name(line: bool) -> _Page:
    """A sheet draws the pin S and a name that lists S, and another sheet draws E.

    With *line*, a line runs from the pin to the name X.
    """
    page = _Page()
    page.glyph(0, 0, "part", "LS1", Port(None, Q), Port(S, P))
    if line:
        page.along(0, 0, 2, P)
        page.name(0, 2, "X")
    page.name(2, 0, "LS1 2 / 1", S)
    page.along(2, 0, 1, P)
    page.glyph(2, 1, "part", "R2", Port(PinId("R2", "A2"), P), Port(None, Q))
    return page


def test_a_wire_to_another_sheet_runs_along_the_line_of_its_pin() -> None:
    ways = _pin_and_name(line=True).ways()
    found = ways.shortest()
    assert found is not None
    taken, ends = found
    assert [ways.sheet.keys[first] for first in taken] == [((0, 0, "E"), (0, 1, "E"))]
    assert ends == ((0, 0, "E"),)


def test_a_wire_to_another_sheet_starts_at_a_name_when_its_pin_has_no_line() -> None:
    assert _pin_and_name(line=False).ways().shortest() == (frozenset(), ((2, 0, "E"),))


def _random_page(seed: int) -> _Page:
    """Return a sheet of a few random lines, names, arrows, screws and parts.

    Some lines are of another point, some cross, and some names list one
    end of the wire or both.
    """
    r = random.Random(seed)
    page = _Page()
    width, height = r.randint(2, 7), r.randint(1, 4)
    for _ in range(r.randint(2, 14)):
        point = Q if r.random() < 0.05 else P
        if r.random() < 0.6:
            page.along(r.randrange(height), r.randrange(width), r.randrange(width), point)
        else:
            page.across(r.randrange(width), r.randrange(height), r.randrange(height), point)
    at = {(r.randrange(height), r.randrange(width)) for _ in range(r.randint(2, 8))}
    for track, column in r.sample(sorted(at), len(at)):
        text = r.choice(("X1", "X2", "X3"))
        w, e = (Port(r.choice((S, E, None)), P) for _ in range(2))
        tokens: tuple[Token, ...] = ("name", "name", "name", "name", "arrow", "screw", "part")
        token = r.choice(tokens)
        if token == "screw":
            page.glyph(track, column, token, text, w)
        elif token == "part":
            page.glyph(track, column, token, text, w, e)
        else:
            ends: tuple[tuple[NodeId, ...], ...] = ((), (), (), (S,), (E,), (S, E))
            page.glyph(track, column, token, text, Port(None, P, r.choice(ends)))
    return page


# A slow search can go on from 2 ** runs ways at each place, so no test runs one on more runs.
MOST_RUNS = 12


def _agrees(seed: int) -> bool | None:
    """Assert that the three searches agree on a random sheet, and say whether the wire has a way.

    Return None for a sheet with too many runs for the slow searches.
    """
    ways = _random_page(seed).ways()
    sheet = ways.sheet
    if len({run.keys[0] for node in sheet.turns for run in sheet.runs(node)}) > MOST_RUNS:
        return None
    ways.most = _most(ways)
    found = ways.shortest()
    ways.most = None  # The slow searches take their steps from here too.
    assert found == every_way(ways), seed
    assert links_of(ways) == exact_way(ways), seed
    return found is not None


def test_the_search_agrees_with_the_slow_searches_on_random_sheets() -> None:
    found = [_agrees(seed) for seed in range(2000)]
    assert found.count(True) > 500
    assert found.count(False) > 500


@pytest.mark.hypothesis
@settings(max_examples=20_000, deadline=None)
@given(st.integers(min_value=2000))
def test_the_search_agrees_with_the_slow_searches_on_many_random_sheets(seed: int) -> None:
    _agrees(seed)


def _most(ways: _Ways) -> int:
    """Return the most ways that the search can go on from.

    A way comes to a place by a link, by a jump or from its start, and it
    has stepped through the names or not. For each of these six cases, the
    search goes on from one way to a place, and from at most one more for
    each run into a glyph that holds the far end.
    """
    sheet = ways.sheet
    doors = {run.keys[0] for node in sheet.at.get(E, ()) for run in sheet.runs(node)}
    # The glyphs and the tees, the texts of the names, all the names as one, and the two ends.
    places = len(sheet.turns) + len(set(ways.names.values())) + 3
    return 6 * places * (1 + len(doors))


@pytest.mark.parametrize("joined", [True, False])
def test_the_ways_do_not_double_with_each_section_of_two_lines(joined: bool) -> None:
    page = _Page()
    page.name(0, 0, "X1", S)
    for k in range(30):
        left = 1 + 3 * k
        page.along(0, left - 1, left + 2, P)
        page.across(left, 0, 1, P)
        page.along(1, left, left + 1, P)
        page.across(left + 1, 0, 1, P)
    # Without the last line no way joins the ends, so the search runs until no way is left.
    if joined:
        page.along(0, 90, 91, P)
    page.name(0, 91, "X2", E)
    ways = page.ways()
    ways.most = _most(ways)
    expected = tuple((0, column, "E") for column in range(91)) if joined else None
    assert links_of(ways) == expected


def test_the_ways_do_not_double_with_each_line_between_names_of_one_text() -> None:
    page = _Page()
    page.name(0, 0, "X1", S)
    for track in range(1, 31):
        page.name(track, 0, "X1")
        page.along(track, 0, 2, P)
        page.name(track, 2, "X1")
    # The far end is past a name of another text, so each way that stays at the names of the
    # first text ranks before the answer.
    page.name(31, 0, "X2")
    page.along(31, 0, 2, P)
    page.name(31, 2, "X3", E)
    ways = page.ways()
    ways.most = _most(ways)
    assert links_of(ways) == ((31, 0, "E"), (31, 1, "E"))
