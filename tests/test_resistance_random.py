"""Random circuits, each built without a resistor and with one or two.

Each resistor stands in series with a part, beside a part, or across a load. Beside a part or
across a load, it can be a snubber: a resistor and a capacitor in series. Each circuit has one
supply and up to three loads. The loads can share a feed and a return, through fuses, contacts,
poles with a rating, and the outputs of a PLC card that switch either side. A relay on another
supply has a resistor in series and a capacitor across its coil.

A resistor changes no current that the build counts, and no error or warning. It can only add the
warning `screw-full`, because it puts a wire on the screw of a load. The other shapes, in which
the build says less behind a resistor, are in test_resistance.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from random import Random

import pytest
from crossed import HYPOTHESIS, cross
from test_build import build_text

from ferrule import BuiltProject

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Group, Through
from ferrule.quantities import Amps


class Card(Device):
    a, b = Through("V", "A"), Through("V", "B")
    outs = Group("a", "b", common="V", per_point=Amps(0.5), per_common=Amps(0.8))


class Output(Device):
    a = Through("V", "A")
    outs = Group("a", common="V", per_point=Amps(0.5))


class Pole(Device):
    takes = {"amps": ("rating", "out")}
    out = Contact(no=("1", "2"), solid_state=True)


with Location("Main"):
    P, N = Rail.supply("P", neutral="N", volts="120vac")
    DC, M = Rail.supply("DC", "M", volts="24vdc")
    A1, A2, A3, AN = Rail.supply("A1", "A2", "A3", neutral="AN", volts="208y/120vac")
    LS1, LS2, LS3, LS4, LS5, LS6 = (LimitSwitch(f"LS{n}") for n in range(1, 7))
    CR1 = ControlRelay("CR1", contacts="NO NC NO NC").spare("coil")
"""
# The lines of a supply, its return, and how a load of some amps states its voltage and draw.
SUPPLIES = {
    "AC": (["P"], "N", 'volts="120vac", va={va:g}'),
    "DC": (["DC"], "M", 'volts="24vdc", ma={ma:g}'),
    "three lines": (["A1", "A2", "A3"], "AN", 'volts="120vac", va={va:g}'),
}


@dataclass
class Row:
    """A row from *start*. Without an *end*, its last wire goes to other rows by the name `as_`."""

    start: str
    ret: str
    items: list[str]
    end: str = ""
    as_: str = ""

    @property
    def text(self) -> str:
        ret = f", ret={self.ret}" if self.ret else ""
        wire = f", wire({', '.join(self.items)})" if self.items else ""
        name = f" as {self.as_}" if self.as_ else ""
        return f"with power({self.start}{ret}){wire}{name}: {self.end or '...'}"


def circuit(pick: Random, supply: str) -> tuple[list[str], list[Row]]:
    """Return the declarations and the rows of a random circuit on *supply*."""
    lines, back, states = SUPPLIES[supply]
    declared: list[str] = []
    contacts = [f"LS{n}.no" for n in range(1, 7)]
    turns = ["CR1.contact[1]", "CR1.contact[2].nc", "CR1.contact[3]", "CR1.contact[4].nc"]
    pick.shuffle(turns)

    def item(kinds: str) -> str:
        kind = pick.choice(kinds.split())
        if kind == "Output":
            tag = f"CD{len(declared)}"
            declared.append(f'{tag} = Output("{tag}")')
            return f"{tag}.a"
        if kind in ("Fuse", "Pole"):
            tag = f"{kind[0]}U{len(declared)}"
            declared.append(f'{tag} = {kind}("{tag}", amps={pick.choice([0.5, 1, 1.5, 2])})')
            return tag
        if kind == "or" and len(contacts) > 1:
            return f"Or({contacts.pop()}, {contacts.pop()})"
        return contacts.pop()

    def items(kinds: str, most: int) -> list[str]:
        return [item(kinds) for _ in range(pick.randint(0, most)) if len(contacts) > 1]

    rows: list[Row] = []
    if shared := items("contact contact Output Pole Fuse", 1):
        rows.append(Row(back, "", shared, as_="B"))
        back = "B"
    if len(lines) == 1 and (shared := items("Fuse Fuse Pole contact or Output", 2)):
        rows.append(Row(lines[0], "", shared, as_="X"))
        lines = ["X"]
    # Two outputs of one card, each for a load of its own. They switch the returns, or the feeds.
    pair = pick.choice(["", "returns", "feeds" if len(lines) == 1 else ""])
    count = pick.randint(1 + bool(pair), 3)
    if pair:
        declared.append('CD = Card("CD")')
    for n in range(1, count + 1):
        own, branch = back, items("contact contact Fuse Pole or Output", 2)
        branch += [turns.pop()] * (pick.random() < 0.4)
        if n < 3 and pair == "returns":
            rows.append(Row(back, "", [f"CD.{'ab'[n - 1]}"], as_=f"B{n}"))
            own = f"B{n}"
        elif n < 3 and pair == "feeds":
            branch.insert(0, f"CD.{'ab'[n - 1]}")
        amps = pick.choice([0.2, 0.4, 0.6, 0.9, 1.2])
        draw = states.format(va=120 * amps, ma=1000 * amps)
        declared.append(f'SV{n} = SolenoidValve("SV{n}", {draw})')
        rows.append(Row(pick.choice(lines), own, branch, end=f"load(SV{n})"))
    return declared, rows


def place(pick: Random, where: str, declared: list[str], rows: list[Row], n: int = 1) -> None:
    """Put resistor *n*, or a snubber, in the circuit. *where* is "in series", "beside" or "across"."""
    snubber = where != "in series" and pick.random() < 0.5
    r, c = f"R{n}", f"C{n}"
    declared.append(f'{r} = Resistor("{r}")')
    if snubber:
        declared.append(f'{c} = Capacitor("{c}")')
    spots = [(row, i) for row in rows for i in range(len(row.items))]
    if where == "across" or not spots:
        load = pick.choice([row.end[5:-1] for row in rows if row.end])
        other = c if snubber else r
        declared[-1] += f'.pin("2", {load}["2"])'
        rows.append(Row(f'{load}["1"]', "", [r] * snubber, end=f"feed({other})"))
        return
    row, i = pick.choice(spots)
    if where == "in series":
        # The common of CD is on one point, so nothing goes ahead of its outputs.
        row.items.insert(i + ("CD." in row.items[i] or pick.randint(0, 1)), r)
    else:
        branch = f"And({r}, {c})" if snubber else r
        inside = row.items[i].removeprefix("Or(").removesuffix(")")
        row.items[i] = f"Or({inside}, {branch})"


def build(tmp_path: Path, declared: list[str], rows: list[Row]) -> BuiltProject:
    lines = [*(f"    {x}" for x in declared), 'with Sheet("S"):', *(f"    {x.text}" for x in rows)]
    return build_text(tmp_path, HEAD + "\n".join(lines) + "\n", "panel.py")[1]


def counted(built: BuiltProject) -> dict[tuple[str, object], float]:
    """Return the current that the build counts for each fuse, and for each output and common."""
    found: dict[tuple[str, object], float] = {}
    for guard in built.protections:
        found |= {(guard.device, i): x.amps for i, x in enumerate(guard.poles)}
    for group in built.groups:
        found |= {(group.device, x.part): x.amps for x in group.currents}
        assert group.common is not None
        found[group.device, None] = group.common.amps
    return found


def said(built: BuiltProject) -> set[tuple[str, str, str]]:
    """Return the level and the code of each error and warning, and the first word of its message.

    The word names a part. `screw-full` is left out.
    """
    found = [f for f in built.findings if f.level != "info" and f.code != "screw-full"]
    return {(f.level, f.code, f.message.split()[0]) for f in found}


SEEDS = [
    pytest.param(seed, marks=() if seed < 60 else HYPOTHESIS, id=f"{seed}") for seed in range(200)
]
PLACES = {"in series": 1, "beside": 1, "across": 1, "two places": 2}
# A relay that has nothing to do with the other circuit.
RELAY = """\
CR9 = ControlRelay("CR9", volts="12vdc", ma=20).spare("contact")
R9 = Resistor("R9")
C9 = Capacitor("C9").pin({"1": CR9["A1"], "2": CR9["A2"]})
"""


@pytest.mark.parametrize(
    ("seed", "supply", "where"),
    cross(SEEDS, {name: name for name in SUPPLIES}, {name: name for name in PLACES}),
)
def test_a_resistor_changes_no_current_and_no_finding(
    tmp_path: Path, seed: int, supply: str, where: str
) -> None:
    pick = Random(f"{seed} {supply} {where}")
    declared, rows = circuit(pick, supply)
    without = build(tmp_path, declared, rows)
    for n in range(1, PLACES[where] + 1):
        spot = where if PLACES[where] == 1 else pick.choice([*PLACES][:3])
        place(pick, spot, declared, rows, n)
    declared += RELAY.splitlines()
    rows.append(Row("DC", "M", ["R9"], end="load(CR9)"))
    built = build(tmp_path, declared, rows)
    assert counted(built) == pytest.approx(counted(without))
    assert said(built) == said(without)
