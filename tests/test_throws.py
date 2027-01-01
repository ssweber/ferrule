"""Loads that no position of one relay or switch turns on together, against a trial of each position.

`Trial` closes the contacts of a drawing in each position of its relays and
its selector switch, and it reads no code of ferrule. Every rating and draw
in these drawings is made up.
"""

from __future__ import annotations

import itertools
import math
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


@pytest.mark.parametrize("relays", [6, 7, 30])
def test_relays_that_share_no_load_each_turn_on_one_of_their_loads(relays: int) -> None:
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
    assert currents(build(text), "fuse") == [pytest.approx(relays)] * 2


def horns(rows: str, relays: int = 7, off: int = 1000, more: str = "") -> BuiltProject:
    """Return a drawing with a 5 A fuse F1 and *relays* relays on a wye. Each relay has two horns, H
    of 1 A and G of *off* mA.

    *more* is the text of more devices, and *rows* that of the sheet.
    """
    text = f"""from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load
from ferrule.quantities import Amps
class Heater(Device):
    coil = Load("1", "2", "3", draw=Amps(1))
L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="208Y/120vac")
with Location("Panel"):
    F1 = Fuse("F1", amps=5)
    R = ControlRelay("R", contacts="NO NC NC").spare("coil")
    A = [ControlRelay(f"A{{n}}", contacts="NO NC").spare("coil") for n in range({relays})]
    H = [Horn(f"H{{n}}", ma=1000) for n in range({relays})]
    G = [Horn(f"G{{n}}", ma={off}) for n in range({relays})]
    HX = Horn("HX", ma=100)
{more}with Sheet("Horns"):
{rows}"""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))


def test_a_small_load_out_of_phase_brings_no_load_back_into_the_sum() -> None:
    rows = """    with power(L1), wire(F1) as X: ...
    for a, h, g in zip(A, H, G):
        with power(X, ret=N):
            with wire(a.contact[1]): load(h)
            with wire(a.contact[2].nc): load(g)
    with power(X, ret=L2): load(HX)
"""
    (pole,) = horns(rows).protections[0].poles
    # Seven horns of 1 A, and 0.1 A that is 30 degrees ahead of them.
    assert pole.amps == pytest.approx(math.hypot(7 + 0.1 * math.cos(math.pi / 6), 0.05), abs=1e-5)


def test_a_position_with_less_amps_gives_the_most_when_its_loads_are_in_phase() -> None:
    more = """    BIG, Q2, Q3 = Horn("BIG", ma=6000), Horn("Q2", ma=4000), Horn("Q3", ma=4000)
"""
    rows = """    with power(N), wire(F1) as X: ...
    with power(L1, ret=X), wire(R.contact[1]): load(BIG)
    with power(L2, ret=X), wire(R.contact[2].nc): load(Q2)
    with power(L3, ret=X), wire(R.contact[3].nc): load(Q3)
    for a, h, g in zip(A, H, G):
        with power(L1, ret=X):
            with wire(a.contact[1]): load(h)
            with wire(a.contact[2].nc): load(g)
"""
    built = horns(rows, more=more)
    (pole,) = built.protections[0].poles
    # Q2 and Q3 have 8 A together, and out of phase they draw 4 A. So R turns on BIG.
    assert pole.amps == 6 + 7
    assert [f.level for f in built.findings if f.code == "protection-current"] == ["error"]


@pytest.mark.parametrize("always", [False, True])
def test_many_relays_that_switch_loads_out_of_phase_count_all_their_loads(always: bool) -> None:
    rows = """    with power(N), wire(F1) as X: ...
    for n, (a, h, g) in enumerate(zip(A, H, G)):
        with power(L1, ret=X), wire(a.contact[1]): load(h)
        with power(L1 if n > 6 else L2 if n % 2 else L3, ret=X), wire(a.contact[2].nc): load(g)
"""
    rows += "    with power(L2, ret=X): load(HX)\n" if always else ""
    (pole,) = horns(rows, relays=11, off=1100).protections[0].poles
    # All loads on L1 count. The most is 11.4 A, in the position that turns on H of the first seven.
    assert pole.amps == pytest.approx(7 * 1 + 4 * 2.1)
    # No contact turns HX off, so no contact is the reason that the sum leaves it out.
    about = [why for why in pole.uncounted if why.startswith("HX")]
    assert len(about) == always and not any("position of the contacts" in why for why in about)


MIXED = {
    # T draws from L1 or from L2, and G only from L1. So G gives more than T alone, and T gives more
    # beside HX.
    "a load on one of two lines": (
        """    HY, T, K = Horn("HY", ma=5000), Horn("T", ma=1000), Horn("K", ma=1100)
    S = ControlRelay("S", contacts="NO NC").spare("coil")
    TC = Strip("TC", T=Terminals(1))
""",
        """    with power(N), wire(F1) as X: ...
    with power(L1), wire(S.contact[1]): feed(TC[1])
    with power(L2), wire(S.contact[2].nc): feed(TC[1])
    with power(L2, ret=X): load(HY)
    with power(TC[1], ret=X), wire(R.contact[1]): load(T)
    with power(L1, ret=X), wire(R.contact[2].nc): load(K)
""",
    ),
    # The build can't tell the direction of the current of U, so U counts in full.
    "a load of unknown direction": (
        """    HY, K = Horn("HY", ma=5000), Horn("K", ma=1100)
    TC = Strip("TC", T=Terminals(1))
    U = Heater("U").pin({"1": TC[1], "2": L2, "3": N})
""",
        """    with power(L1), wire(F1) as X: ...
    with power(X, ret=L2): load(HY)
    with power(X, ret=L3), wire(R.contact[2].nc): load(K)
    with power(X), wire(R.contact[1]): feed(TC[1])
""",
    ),
    # Z needs both relays, and each of the others is on without one of them.
    "a load behind the relays of two others": (
        """    D, E, Z = Horn("D", ma=3000), Horn("E", ma=3000), Horn("Z", ma=4000)
    S = ControlRelay("S", contacts="NO NC").spare("coil")
""",
        """    with power(L1), wire(F1) as X: ...
    with power(X, ret=N), wire(R.contact[2].nc): load(D)
    with power(X, ret=N), wire(S.contact[2].nc): load(E)
    with power(X, ret=N), wire(R.contact[1], S.contact[1]): load(Z)
""",
    ),
}


@pytest.mark.parametrize("name", MIXED)
def test_the_heaviest_position_alone_does_not_decide(name: str) -> None:
    (pole,) = horns(MIXED[name][1], more=MIXED[name][0]).protections[0].poles
    assert pole.amps == pytest.approx(6)


def test_a_group_with_too_many_positions_counts_all_its_loads() -> None:
    # A contact of R stands before both contacts of each relay, so all loads are in one group.
    rows = """    with power(L1), wire(F1) as X: ...
    with power(X), wire(R.contact[1]) as Y: ...
    with power(X), wire(R.contact[2].nc) as Z: ...
    for n, (a, h, g) in enumerate(zip(A, H, G)):
        with power(Z if n % 2 else Y, ret=N):
            with wire(a.contact[1]): load(h)
            with wire(a.contact[2].nc): load(g)
"""
    (few,), (many,) = (horns(rows, n).protections[0].poles for n in (4, 7))
    assert (few.amps, many.amps) == (2, 14)
