"""Loads that no position of one relay or switch turns on together, against a trial of each position.

`Trial` closes the contacts of a drawing in each position of its relays and
its selector switch, and it reads no code of ferrule. Every rating and draw
in these drawings is made up.
"""

from __future__ import annotations

import itertools
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

import ferrule
from ferrule.built import BuiltProject

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through
from ferrule.quantities import Amps

class Card(Device):
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V", per_point=Amps(RATED), per_common=Amps(RATED))

PE = Rail.earth("PE")
with Location("Main"):
    PWS1 = PowerSupply("PWS1", volts_out="24vdc", amps=RATED).pin(Earth, PE).spare("L", "N")
    P, M = PWS1.pos("P"), PWS1.neg("M")
    F1 = Fuse("F1", amps=RATED)
    CB1 = Breaker("CB1", poles=1, amps=RATED)
    CD1 = Card("CD1")
    TB = Strip("TB", A=Bank(3), J=Comb(), B=Bank(9))
    R1 = ControlRelay("R1", contacts="NO NO NO NO NC NC NC NC").spare("coil")
    R2 = ControlRelay("R2", contacts="NO NO NO NO NC NC NC NC").spare("coil")
    SS = Selector("SS", positions="HAND OFF AUTO", contacts="HAND HAND AUTO AUTO OFF HAND_AUTO")
"""


@dataclass(frozen=True)
class Side:
    """The contacts of *mover* that are closed in *spots*, as the drawing writes them."""

    mover: str
    spots: frozenset[int]
    names: tuple[str, ...]


def _relay(tag: str) -> tuple[Side, Side]:
    no = tuple(f"{tag}.contact[{i}]" for i in (1, 2, 3, 4))
    nc = tuple(f"{tag}.contact[{i}].nc" for i in (5, 6, 7, 8))
    return Side(tag, frozenset({1}), no), Side(tag, frozenset({0}), nc)


K1, N1 = _relay("R1")
K2, N2 = _relay("R2")
HAND = Side("SS", frozenset({0}), ("SS.hand[1]", "SS.hand[2]"))
OFF = Side("SS", frozenset({1}), ("SS.off",))
AUTO = Side("SS", frozenset({2}), ("SS.auto[3]", "SS.auto[4]"))
EITHER = Side("SS", frozenset({0, 2}), ("SS.hand_auto",))
POSITIONS = {"R1": 2, "R2": 2, "SS": 3}

Way = tuple[tuple[Side, ...], ...]
"""The contacts to one load: an `Or` of rows, each with its contacts in series."""


@dataclass(frozen=True)
class Trial:
    """Loads of the amps *amps*, each behind the contacts of *ways*."""

    ways: tuple[Way, ...]
    amps: tuple[float, ...]

    def states(self) -> Iterator[dict[str, int]]:
        for spots in itertools.product(*map(range, POSITIONS.values())):
            yield dict(zip(POSITIONS, spots, strict=True))

    def on(self, way: Way, state: dict[str, int]) -> bool:
        return any(all(state[x.mover] in x.spots for x in row) for row in way)

    @property
    def most(self) -> float:
        """The largest sum of the loads that one position of every contact turns on."""
        return max(
            sum(a for way, a in zip(self.ways, self.amps, strict=True) if self.on(way, state))
            for state in self.states()
        )

    @property
    def by_device(self) -> bool:
        """Whether the positions of each device alone say when a load is on."""
        for way in self.ways:
            on = [tuple(state.values()) for state in self.states() if self.on(way, state)]
            if len(on) != len({*itertools.product(*map(set, zip(*on, strict=True)))}):
                return False
        return True

    def rows(self, site: str) -> str:
        """Return the devices and the rows, with the loads behind *site*."""
        left: dict[Side, Iterator[str]] = {}
        front, power, back = SITES[site]
        text = "".join(
            f'    H{i} = Horn("H{i}", ma={a * 1000:g})\n' for i, a in enumerate(self.amps, 1)
        )
        text += f'with Sheet("S"):\n{front}'
        for i, way in enumerate(self.ways, 1):
            each = [[next(left.setdefault(x, iter(x.names))) for x in row] for row in way]
            series = [row[0] if len(row) == 1 else f"And({', '.join(row)})" for row in each]
            wire = series[0] if len(series) == 1 else f"Or({', '.join(series)})"
            text += f"    with power({power}, ret={back}):\n"
            text += f"        with wire({wire}): load(H{i})\n" if wire else f"        load(H{i})\n"
        return text


# The rows of each part, the point that feeds the loads and the point that they return to.
SITES = {
    "fuse": ("    with power(P):\n        with wire(F1) as X: ...\n", "X", "M"),
    "breaker": ("    with power(P):\n        with wire(CB1) as X: ...\n", "X", "M"),
    "fuse in the return": ("    with power(M):\n        with wire(F1) as X: ...\n", "P", "X"),
    "output": ("    with power(P):\n        with wire(CD1.a) as X: ...\n", "X", "M"),
    "comb": ("    with power(P):\n        with wire(F1): feed(TB.A)\n", "TB.B", "M"),
}


def build(text: str, rated: float = 100) -> BuiltProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(HEAD.replace("RATED", str(rated)) + text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))


def currents(built: BuiltProject, site: str) -> list[float]:
    """Return the total of the supply, and the current of the part *site*."""
    found = [built.supplies[0].total]
    if site == "output":
        (group,) = built.groups
        assert group.common is not None
        return [*found, group.currents[0].amps, group.common.amps]
    tag = "CB1" if site == "breaker" else "F1"
    return found + [pole.amps for x in built.protections if x.device == tag for pole in x.poles]


def agrees(trial: Trial, site: str) -> None:
    """Ask that no sum is too low, and that it is the largest one when `by_device` holds."""
    built = build(trial.rows(site))
    known = ("device-unused", "unconnected-pin")
    assert not [f.message for f in built.findings if f.level == "error" and f.code not in known]
    for amps in currents(built, site):
        if trial.by_device:
            assert amps == pytest.approx(trial.most), (site, trial)
        else:
            assert trial.most - 1e-6 <= amps <= sum(trial.amps) + 1e-6, (site, trial)


ALWAYS: Way = ((K1,), (N1,))
TRIALS: dict[str, tuple[Way, ...]] = {
    "the two throws": (((K1,),), ((N1,),)),
    "two loads on one throw": (((K1,),), ((K1,),), ((N1,),)),
    "an Or of two relays": (((K1,), (K2,)), ((N1,),), ((N2,),)),
    "an Or of both throws": (ALWAYS, ((K1,),), ((N1,),)),
    "nested contacts": (((K1, K2),), ((K1, N2),), ((N1,),), ((N2,),)),
    "contacts of two relays in an Or of rows": (((K1, K2), (K1, N2)), ((N1, K2),), ((N2,),)),
    "a lamp for two relays that are off": (((K1,), (K2,)), ((N1, N2),)),
    "one of two relays": (((K1, N2), (N1, K2)), ((K1, K2),), ((N1, N2),)),
    "a selector": (((HAND,),), ((OFF,),), ((AUTO,),)),
    "a selector with a contact for two positions": (((HAND,),), ((EITHER,),), ((AUTO,),)),
    "a selector and a relay": (((HAND,), (AUTO, K1)), ((AUTO, N1),), ((OFF,),), ((K1,),)),
}


@pytest.mark.parametrize("name", TRIALS)
@pytest.mark.parametrize("site", SITES)
def test_a_sum_is_the_largest_of_one_position(site: str, name: str) -> None:
    ways = TRIALS[name]
    agrees(Trial(ways, (0.5, 0.7, 1.1, 1.3)[: len(ways)]), site)
    agrees(Trial(ways, (1.3, 1.1, 0.7, 0.5)[: len(ways)]), site)


CODES = ("protection-current", "supply-current", "point-current", "common-current")


@pytest.mark.parametrize("site", SITES)
def test_only_a_load_that_is_too_large_alone_is_over_the_rating(site: str) -> None:
    ways = TRIALS["the two throws"]
    fits, over = (build(Trial(ways, (amps, 0.6)).rows(site), 1) for amps in (0.6, 1.2))
    assert not [f.message for f in fits.findings if f.code in CODES]
    found = [f for f in over.findings if f.code in CODES]
    assert {f.level for f in found} == {"error"}
    assert len(found) == (3 if site == "output" else 2)
    assert all("1.2 A" in f.message and "H2" not in f.message for f in found)


@pytest.mark.parametrize("site", SITES)
def test_the_project_says_that_a_contact_keeps_a_load_out_of_the_sum(site: str) -> None:
    built = build(Trial(TRIALS["the two throws"], (1.2, 0.6)).rows(site))
    why = "H2.horn: no position of the contacts turns it on together with all the loads in this sum"
    sums = [x.uncounted for x in built.supplies]
    sums += [x.currents[0].uncounted for x in built.groups if site == "output"]
    tag = "CB1" if site == "breaker" else "F1"
    sums += [
        y.uncounted for x in built.protections if x.device == tag for y in x.poles if y.counted
    ]
    assert sums == [(why,)] * 2


@pytest.mark.parametrize(("relays", "amps"), [(6, 6), (7, 14)])
def test_with_too_many_positions_all_loads_add_up(relays: int, amps: float) -> None:
    text = "".join(
        f'    A{n} = ControlRelay("A{n}", contacts="SPDT").spare("coil")\n'
        f'    H{n}, G{n} = Horn("H{n}", ma=1000), Horn("G{n}", ma=1000)\n'
        for n in range(1, relays + 1)
    )
    text += 'with Sheet("S"):\n    with power(P):\n        with wire(F1) as X: ...\n'
    text += "    with power(X, ret=M):\n" + "".join(
        f"        with wire(A{n}.contact.no): load(H{n})\n        with wire(A{n}.contact.nc): load(G{n})\n"
        for n in range(1, relays + 1)
    )
    assert currents(build(text), "fuse") == [pytest.approx(amps)] * 2
