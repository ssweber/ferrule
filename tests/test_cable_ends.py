"""The cable sheet says where a wire is only when the drawing settles it.

`layouts()` lists every way to put the wires of the cores at the two ends of their cables that fits
the locations and the rows. `ferrule.cableends` has to find the ends that all of them share. The
drawings are those of `tests/test_shapes.py` with a cable, and the rows of `test_cablesheet.py`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import product
from typing import Any, cast

import pytest
import test_shapes as shapes
from test_build import TUMBLER
from test_cablesheet import NOT_SETTLED, SETTLED, SIDES

import ferrule
from ferrule.built import BuiltProject, BuiltWire
from ferrule.cableends import cable_ends
from ferrule.ends import Ends, other_end
from ferrule.groups import groups
from ferrule.ids import CoreId, WireId

At = tuple[CoreId, WireId]

DRAWINGS = [
    *(case for case in shapes._cases() if "Cable(" in cast(Any, case).values[0]),
    pytest.param(TUMBLER.read_text("utf-8"), id="tumbler"),
    *(
        pytest.param(SIDES.format(ends="(PANEL, FIELD)", rows=rows), id=name)
        for name, (rows, _) in (SETTLED | NOT_SETTLED).items()
    ),
]


def way(wire: BuiltWire, core: CoreId) -> str | None:
    return wire.ways[0 if wire.start == core else 1]


def runs(ends: Ends) -> list[list[CoreId]]:
    """Return the cores that wires of the build join to each other, in lists.

    A cable with no two locations has no end to state, so its cores are in no list.
    """
    cables = [c for c in ends.cables.values() if not c.link and len(set(c.ends or ())) == 2]
    cores = [CoreId(c.tag, core) for c in cables for core in c.cores]
    joined = [
        (cores.index(core), cores.index(far))
        for core in cores
        for wire in ends.wires_at(core)
        if isinstance(far := other_end(wire, core), CoreId) and far in cores
    ]
    of = groups(joined)
    found: dict[int, list[CoreId]] = {}
    for n, core in enumerate(cores):
        found.setdefault(of(n), []).append(core)
    return list(found.values())


def layouts(ends: Ends, cores: list[CoreId]) -> Iterator[dict[At, str]]:
    """Yield each way to put the wires of *cores* at the ends of their cables."""
    wires = [(core, wire) for core in cores for wire in ends.wires_at(core)]
    choices = []
    for core, wire in wires:
        both = ends.cables[core.tag].ends or ()
        far = other_end(wire, core)
        choices.append([place for place in both if place == ends.location(far)] or both)
    for picked in product(*choices):
        layout = {(c, w.id): place for (c, w), place in zip(wires, picked, strict=True)}
        if all(fits(ends, layout, core) for core in cores):
            yield layout


def fits(ends: Ends, layout: dict[At, str], core: CoreId) -> bool:
    """Say whether the wires of *core* in *layout* are where the rows need them."""
    wires = ends.wires_at(core)
    at = {
        kind: {layout[core, w.id] for w in wires if way(w, core) == kind}
        for kind in ("lands", "leaves")
    }
    if at["lands"] & at["leaves"]:
        return False
    for wire in wires:
        far = other_end(wire, core)
        # Two cables meet at a location that both have. When they have none, the wire runs on.
        if isinstance(far, CoreId):
            shared = set(ends.cables[core.tag].ends or ()) & set(ends.cables[far.tag].ends or ())
            if shared and layout[core, wire.id] != layout[far, wire.id]:
                return False
    return True


def bared(built: BuiltProject) -> Iterator[BuiltProject]:
    """Yield *built* with no location on its rails, and then on one device or strip more."""
    rails = replace(built, rails=type(built.rails)(replace(r, location=None) for r in built.rails))
    yield rails
    for each in (built, rails):
        for kind in ("devices", "strips"):
            things = getattr(built, kind)
            for thing in things:
                rest = (replace(t, location=None) if t is thing else t for t in things)
                yield replace(each, **{kind: type(things)(rest)})


@pytest.mark.parametrize("text", DRAWINGS)
def test_the_sheet_states_the_ends_that_every_layout_shares(text: str) -> None:
    built = ferrule.build(shapes._record(text))
    ends = Ends(built)
    full = cable_ends(ends)
    # Some drawings land a row on a core and leave it at one end of the cable. No layout fits
    # them, so nothing says what the drawing means with a location gone.
    sound = [cores for cores in runs(ends) if any(True for _ in layouts(ends, cores))]
    for less in (built, *bared(built)):
        now = Ends(less)
        found = cable_ends(now)
        for cores in sound:
            every = list(layouts(now, cores))
            shared = {
                place: every[0][place]
                for place in every[0]
                if len({layout[place] for layout in every}) == 1
            }
            stated = {place: end for place, end in found.items() if place[0] in cores}
            assert stated == shared
            # A location that is gone takes a side away, and never gives another one.
            assert stated.items() <= full.items()


@pytest.mark.parametrize("text", DRAWINGS)
def test_a_core_with_both_ends_in_one_place_settles_nothing(text: str) -> None:
    ends = Ends(ferrule.build(shapes._record(text)))
    stated = cable_ends(ends)
    for core in (core for cores in runs(ends) for core in cores):
        both = ends.cables[core.tag].ends or ()
        at = {(core, w.id): ends.location(other_end(w, core)) for w in ends.wires_at(core)}
        known = {place: end for place, end in at.items() if end in both}
        ways = {w.id: way(w, core) for w in ends.wires_at(core)}
        lands, leaves = (
            {end for (_, wire), end in known.items() if ways[wire] == kind}
            for kind in ("lands", "leaves")
        )
        if lands & leaves:
            assert {place for place in stated if place[0] == core} == known.keys()


def test_most_drawings_can_be_laid_out() -> None:
    fit = []
    for case in DRAWINGS:
        ends = Ends(ferrule.build(shapes._record(cast(Any, case).values[0])))
        fit += [
            any(True for _ in layouts(ends, cores))
            for cores in runs(ends)
            if ends.wires_at(cores[0])
        ]
    assert sum(fit) > 0.8 * len(fit)


WAYS = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Ways")
P, M = Rail.supply("P", neutral="M", volts="24vdc")
PANEL, FIELD = Location("Panel"), Location("Field")
with FIELD:
    H1, H2, H3 = Horn("H1"), Horn("H2"), Horn("H3")
    CR1 = ControlRelay("CR1").pin(Return, M)
W1 = Cable("W1", cores=9, ends=(PANEL, FIELD))
H2.pin(Return, W1[4])
H3.pin(Return, And(CR1.contact, W1[7], M))
with Sheet("Rows"):
    with power(P, ret=W1[3]), wire(Or(W1[1], W1[2])): load(H1)
    with power(M): feed(W1[3])
    with power(P): feed(W1[5])
    with power(W1[5]): feed(W1[6])
    with power(W1[6]): feed(W1[5])
    with power(P): load(CR1.coil)
    with power(P): load(H2)
    with power(P): load(H3)
"""


def test_a_wire_says_how_the_rows_draw_it_at_a_core() -> None:
    built = ferrule.build(shapes._record(WAYS))
    ways = {
        str(w.id): w.ways for w in built.wires if any("W1:" in str(n) for n in (w.start, w.end))
    }
    assert ways == {
        "P>W1:1": (None, "lands"),
        "P>W1:2": (None, "lands"),
        "W1:2>W1:1": ("leaves", "leaves"),
        "W1:1>H1:A1": ("leaves", None),
        "W1:3>H1:A2": ("leaves", None),
        "M>W1:3": (None, "lands"),
        # A `.pin()` is no row, and neither are the parts in it.
        "W1:4>H2:A2": (None, None),
        "CR1:14>W1:7": (None, None),
        "M>W1:7": (None, None),
        "P>W1:5": (None, "lands"),
        # Two rows draw this wire, each its own way.
        "W1:5>W1:6": (None, None),
    }
