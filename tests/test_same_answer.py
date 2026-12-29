"""Two rows that meet get one answer, however the file spells the place where they meet.

`PAIRS` and `MOTORS` are tables of two ways that meet. Each entry has the
true electrical state of the pair, and `STATES` has the finding for each
state. A short that goes silent in one spelling is the fault to look for. So
the usual run builds every pair in every spelling, and takes no sample.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_build import build_text
from test_feed import three_lines
from test_parallel_outputs import (
    CABLE,
    DIODES,
    FUSES,
    LOOPS,
    LS,
    PLC,
    PX,
    SELECTOR,
    SSR,
    STRIP,
    drawing,
)

import ferrule
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.grid.page import package
from ferrule.hardware import automationdirect, generic
from ferrule.parts import Part, Through
from ferrule.project import DeviceRec

# The finding at a load or in an `Or`, and the one at a terminal, a bank or a core. An error has
# an exclamation mark.
STATES = {
    # One line of one supply feeds both ways. A terminal gets a warning, because the drawing can
    # name the wrong one.
    "parallel paths": ("", "paths-meet"),
    "outputs in parallel": ("rows-joined!", "rows-joined!"),
    "outputs in parallel while contacts are closed": ("outputs-both-on", "outputs-both-on"),
    "a wire past a part": ("bypassed!", "bypassed!"),
    "a wire past parts in series": ("rows-joined!", "rows-joined!"),
    # Two sides of one supply, and nothing between them opens in normal running.
    "a short": ("rows-joined!", "rows-joined!"),
    "a short while contacts are closed": ("short-when-closed", "short-when-closed"),
    "a short while both contactors are on": ("contactors-both-on", "contactors-both-on"),
    "one contact": ("", ""),
    "poles on two lines": ("short-when-closed", "rows-joined!"),
    # No position of the switch or the relay closes both contacts, or a coil never has power.
    "never closed together": ("", ""),
    # Wires alone join them, or a part is on the way of one of them.
    "two supplies on one wire": ("two-sources!", "rows-joined!"),
    "two supplies": ("supplies-meet", "supplies-meet"),
    "two loops": ("", "rows-joined!"),
    # The poles of a soft starter are solid-state outputs.
    "two poles of one soft starter": ("", "rows-joined!"),
}
CODES = {code.rstrip("!") for each in STATES.values() for code in each if code} | {"contact-twice"}

RELAYS = "".join(
    f'K{n} = ControlRelay("K{n}", contacts="NO NC").pin(Return, N1)\n'
    f'B{n} = LimitSwitch("B{n}")\n@with power(P), wire(B{n}.no): load(K{n})\n'
    for n in (1, 2)
)
SPARE = "".join(f'K{n} = ControlRelay("K{n}", contacts="NO NC").spare("coil")\n' for n in (1, 2))
BREAKERS = 'CB1, CB2 = Breaker("CB1", poles=1), Breaker("CB2", poles=1)\n'
CB = 'CB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)\n'
DRUM = 'DR1 = Drum("DR1")\n'
MAIN = 'DS1 = Disconnect("DS1", main=True)\n@with power(L1, L2, L3): feed(DS1)\n'
METERS = 'PM1 = Meter("PM1").pin({"V": P, "0": N1})\n'
# The three poles of a contactor on one line.
POLES = (
    'C3 = Contactor("C3").pin(Return, N1)\nB3 = LimitSwitch("B3")\n'
    "@with power(P), wire(B3.no): load(C3)\n@with power(P, P, P): feed(C3.poles)\n"
)
ONE = "@with power(P), wire({}) as X: ...\n"
BEHIND = ONE + "@with power(P), wire({}) as Y: ...\n"
FIRST = "@with power(P, P, P): feed(C4.poles)\n"
FIRST_C4 = 'C4 = Contactor("C4").spare("coil")\n'
HAND = 'S1 = Selector("S1", positions="HAND AUTO", contacts="HAND AUTO")\n'
CB1 = 'CB1 = Breaker("CB1", poles=1)\n'
OUTPUTS = 'DO1 = TwoCommons("DO1")\n'
SUPPLY = 'PS1 = PowerSupply("PS1", volts_out="24vdc").pin("L", L1).pin("N", L2).pin(Earth, PE)\n'
TYPES = """\
from ferrule.hardware.automationdirect import *
X1, X2 = Rail.supply("X1", neutral="X2", volts="120vac")
Y1, Y2 = Rail.supply("Y1", neutral="Y2", volts="120vac")
@dataclass(kw_only=True)
class TwoCommons(PlcModule):
    a = Through("C1", "1", symmetric=True)
    b = Through("C2", "2", symmetric=True)
    one = Group("a", common="C1")
    two = Group("b", common="C2")
@dataclass(kw_only=True)
class Drum(Device):
    a = Contact(no=("1", "2"))
    b = Contact(no=("3", "4"))
@dataclass(kw_only=True)
class Meter(Device):
    a = Through("1", "2")
    b = Through("3", "4")
    supply = Load("V", Return("0"), symbol="box")
@dataclass(kw_only=True)
class Soft(Device):
    soft_starter = True
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True)
@dataclass(kw_only=True)
class OwnCT(Device):
    line = Window()
    out = Source("X1", "X2", default=True)
"""
# The state, the devices, and the two ways. A way is a source and the parts after it. A line of
# the devices that starts with an `@` is a row.
Pair = tuple[str, str, tuple[str, str], tuple[str, str]]
PAIRS: dict[str, Pair] = {
    "two switches": ("parallel paths", LS, ("P", "LS1.no"), ("P", "LS2.no")),
    "two relay contacts": (
        "parallel paths",
        RELAYS,
        ("P", "K1.contact[1]"),
        ("P", "K2.contact[1]"),
    ),
    "a relay contact and a selector": (
        "parallel paths",
        RELAYS + SELECTOR,
        ("P", "K1.contact[1]"),
        ("P", "S1.hand"),
    ),
    "hand, and auto with a relay": (
        "parallel paths",
        RELAYS + SELECTOR,
        ("P", "S1.hand"),
        ("P", "S1.auto, K1.contact[1]"),
    ),
    "hand, and an output of a PLC": (
        "parallel paths",
        PLC + LS,
        ("P", "LS1.no"),
        ("P", "PLC1.y[1]"),
    ),
    "relay outputs of two commons": ("parallel paths", OUTPUTS, ("P", "DO1.a"), ("P", "DO1.b")),
    "two fuses": ("parallel paths", FUSES, ("P", "D1"), ("P", "D2")),
    "two breakers": ("parallel paths", BREAKERS, ("P", "CB1"), ("P", "CB2")),
    "a fuse and a switch": ("parallel paths", FUSES + LS, ("P", "D1"), ("P", "LS1.no")),
    "two solid-state relays": ("parallel paths", SSR, ("P", "S1"), ("P", "S2")),
    "a sensor and a switch": ("parallel paths", PX + LS, ("P", "PX1"), ("P", "LS1.no")),
    "a diode after each sensor": (
        "parallel paths",
        PX + DIODES,
        ("P", "PX1, D1"),
        ("P", "PX2, D2"),
    ),
    "two sensors": ("outputs in parallel", PX, ("P", "PX1"), ("P", "PX2")),
    "two outputs of a PLC": (
        "outputs in parallel",
        PLC,
        ("P", "PLC1.y[1]"),
        ("P", "PLC1.y[2]"),
    ),
    "a sensor with a switch, and an output of a PLC": (
        "outputs in parallel while contacts are closed",
        PX + PLC + LS,
        ("P", "PX1, LS1.no"),
        ("P", "PLC1.y[1]"),
    ),
    "a wire beside a switch": ("a wire past a part", LS, ("P", ""), ("P", "LS1.no")),
    "a wire beside two switches": (
        "a wire past parts in series",
        LS,
        ("P", ""),
        ("P", "LS1.no, LS2.no"),
    ),
    "two lines": ("a short", "", ("L1", ""), ("L2", "")),
    "two lines through fuses": ("a short", FUSES, ("L1", "D1"), ("L2", "D2")),
    "two lines through one fuse": ("a short", FUSES, ("L1", "D1"), ("L3", "")),
    "two lines through breakers": ("a short", BREAKERS, ("L2", "CB1"), ("L3", "CB2")),
    "a line and its neutral": ("a short", "", ("P", ""), ("N1", "")),
    "a line and its neutral through fuses": ("a short", FUSES, ("P", "D1"), ("N1", "D2")),
    "plus and minus": ("a short", SUPPLY, ("PS1.pos", ""), ("PS1.neg", "")),
    "plus and minus through fuses": (
        "a short",
        SUPPLY + FUSES,
        ("PS1.pos", "D1"),
        ("PS1.neg", "D2"),
    ),
    "two lines, one switch": (
        "a short while contacts are closed",
        LS,
        ("L1", "LS1.no"),
        ("L2", ""),
    ),
    "two lines, two switches": (
        "a short while contacts are closed",
        LS,
        ("L1", "LS1.no"),
        ("L2", "LS2.no"),
    ),
    "two lines, two relays": (
        "a short while contacts are closed",
        RELAYS,
        ("L1", "K1.contact[1]"),
        ("L3", "K2.contact[1]"),
    ),
    "two lines, a switch and fuses": (
        "a short while contacts are closed",
        FUSES + LS,
        ("L1", "D1, LS1.no"),
        ("L2", "D2"),
    ),
    "two lines, two solid-state relays": (
        "a short while contacts are closed",
        SSR,
        ("L1", "S1"),
        ("L2", "S2"),
    ),
    "a line and its neutral, two switches": (
        "a short while contacts are closed",
        LS,
        ("P", "LS1.no"),
        ("N1", "LS2.no"),
    ),
    "plus and minus, two switches": (
        "a short while contacts are closed",
        SUPPLY + LS,
        ("PS1.pos", "LS1.no"),
        ("PS1.neg", "LS2.no"),
    ),
    "two lines, a selector": (
        "never closed together",
        SELECTOR,
        ("L1", "S1.hand"),
        ("L2", "S1.auto"),
    ),
    "two lines, both sides of a relay": (
        "never closed together",
        RELAYS,
        ("L1", "K1.contact[1]"),
        ("L2", "K1.contact[2].nc"),
    ),
    # The type of the switch doesn't say what moves its contacts, so they may close together.
    "two lines, a drum switch": (
        "a short while contacts are closed",
        DRUM,
        ("L1", "DR1.a"),
        ("L2", "DR1.b"),
    ),
    "plus and minus, a drum switch": (
        "a short while contacts are closed",
        SUPPLY + DRUM,
        ("PS1.pos", "DR1.a"),
        ("PS1.neg", "DR1.b"),
    ),
    "two lines behind the main disconnect": ("a short", MAIN, ('DS1["2"]', ""), ('DS1["4"]', "")),
    "two lines behind the main disconnect, two fuses": (
        "a short",
        MAIN + FUSES,
        ('DS1["2"]', "D1"),
        ('DS1["4"]', "D2"),
    ),
    "two lines, two power meters": ("a short", METERS, ("L1", "PM1.a"), ("L2", "PM1.b")),
    "two lines, a power meter": ("a short", METERS, ("L1", "PM1.a"), ("L2", "")),
    "two lines, a power meter and a switch": (
        "a short while contacts are closed",
        METERS + LS,
        ("L1", "PM1.a, LS1.no"),
        ("L2", ""),
    ),
    "one line, two poles of a power meter": (
        "parallel paths",
        METERS,
        ("L1", "PM1.a"),
        ("L1", "PM1.b"),
    ),
    "two fuses behind one pole of a contactor": (
        "parallel paths",
        POLES + FUSES,
        ('C3["2T1"]', "D1"),
        ('C3["2T1"]', "D2"),
    ),
    # The poles close together, so they are one contact with several poles in parallel.
    "two poles of one contactor": (
        "one contact",
        POLES,
        ('C3["2T1"]', ""),
        ('C3["4T2"]', ""),
    ),
    "two poles of one contactor, a fuse after each": (
        "one contact",
        POLES + FUSES,
        ('C3["2T1"]', "D1"),
        ('C3["4T2"]', "D2"),
    ),
    "two poles of one contactor behind a switch": (
        "one contact",
        POLES.replace(
            "wire(B3.no): load(C3)", "wire(B3.no): load(C3)\n@with power(P), wire(LS1.no) as X: ..."
        ).replace("P, P, P", "X, X, X")
        + LS,
        ('C3["2T1"]', ""),
        ('C3["4T2"]', ""),
    ),
    # The line sides are not one point, so LS1 also feeds what LS2 feeds while C3 is on.
    **{
        f"two poles of one contactor behind {name}": (
            "parallel paths",
            POLES.replace("@with power(P, P, P)", f"{rows}@with power({lines})") + more,
            ('C3["2T1"]', ""),
            ('C3["4T2"]', ""),
        )
        for name, rows, lines, more in (
            ("two switches", BEHIND.format("LS1.no", "LS2.no"), "X, Y, P", LS),
            ("two fuses", BEHIND.format("D1", "D2"), "X, Y, P", FUSES),
            ("a sensor and a switch", BEHIND.format("PX1", "LS2.no"), "X, Y, P", LS + PX),
            ("both contacts of a selector", BEHIND.format("S1.hand", "S1.auto"), "X, Y, P", HAND),
            ("a switch on one line", ONE.format("LS1.no"), "X, P, P", LS),
            ("a breaker on one line", ONE.format("CB1"), "X, P, P", CB1),
            ("a pole of another contactor", FIRST, 'C4["2T1"], P, P', FIRST_C4),
            ("two poles of another contactor", FIRST, 'C4["2T1"], C4["4T2"], P', FIRST_C4),
        )
    },
    **{
        f"two poles of one soft starter{name}": (
            "two poles of one soft starter",
            f'SS1 = Soft("SS1")\n{more}@with power({lines}): feed(SS1.poles)\n',
            ('SS1["2T1"]', ""),
            ('SS1["4T2"]', ""),
        )
        for name, more, lines in (
            ("", "", "P, P, P"),
            (" behind a switch on one line", LS + ONE.format("LS1.no"), "X, P, P"),
        )
    },
    "two poles of one contactor on two lines": (
        "poles on two lines",
        POLES.replace("P, P, P", "L1, L2, L3"),
        ('C3["2T1"]', ""),
        ('C3["4T2"]', ""),
    ),
    "two lines, two relays with no coil circuit": (
        "never closed together",
        SPARE,
        ("L1", "K1.contact[1]"),
        ("L2", "K2.contact[1]"),
    ),
    "two supplies": ("two supplies on one wire", "", ("P", ""), ("P2", "")),
    "two supplies, two switches": ("two supplies", LS, ("P", "LS1.no"), ("P2", "LS2.no")),
    "two supplies, one switch": ("two supplies", LS, ("P", "LS1.no"), ("P2", "")),
    "two supplies, two fuses": ("two supplies", FUSES, ("P", "D1"), ("P2", "D2")),
    "two supplies, a fuse and a switch": (
        "two supplies",
        FUSES + LS,
        ("P", "D1"),
        ("P2", "LS2.no"),
    ),
    "two supplies, two breakers": ("two supplies", BREAKERS, ("P", "CB1"), ("P2", "CB2")),
    # The build can't tell a diode from any other part that only passes current.
    "two supplies, two diodes": ("two supplies", DIODES, ("P", "D1"), ("P2", "D2")),
    "two AC supplies": ("two supplies on one wire", "", ("X1", ""), ("Y1", "")),
    "two AC supplies, two switches": ("two supplies", LS, ("X1", "LS1.no"), ("Y1", "LS2.no")),
    "two AC supplies, one switch": ("two supplies", LS, ("X1", "LS1.no"), ("Y1", "")),
    "two AC supplies, two fuses": ("two supplies", FUSES, ("X1", "D1"), ("Y1", "D2")),
    "two AC supplies, a switch and then a fuse": (
        "two supplies",
        FUSES + LS,
        ("X1", "LS1.no, D1"),
        ("Y1", ""),
    ),
    "two AC supplies, a relay contact and then a breaker": (
        "two supplies",
        RELAYS + BREAKERS,
        ("X1", "K1.contact[1], CB1"),
        ("Y1", "CB2"),
    ),
    "two AC supplies, a power meter": ("two supplies", METERS, ("X1", "PM1.a"), ("Y1", "")),
    "an AC and a DC supply, a power meter": (
        "two supplies",
        METERS,
        ("X1", "PM1.a"),
        ("P", ""),
    ),
    "two AC supplies, a selector": (
        "never closed together",
        SELECTOR,
        ("X1", "S1.hand"),
        ("Y1", "S1.auto"),
    ),
    "two supplies, a selector": (
        "never closed together",
        SELECTOR,
        ("P", "S1.hand"),
        ("P2", "S1.auto"),
    ),
    "two supplies, both sides of a relay": (
        "never closed together",
        RELAYS,
        ("P", "K1.contact[1]"),
        ("P2", "K1.contact[2].nc"),
    ),
    "two loop transmitters": ("two loops", LOOPS, ("P", "LT1"), ("P", "LT2")),
}
# How each of the two rows ends, and where the row to the load starts.
ROWS = {
    "a coil": ("load(R1)", "load(R1)", ""),
    "a terminal": ("feed(TB[9])", "feed(TB[9])", "TB[9]"),
    "terminals that a row joins": ("feed(TB[9])", "feed(TB[10])", "TB[10]"),
    "banks that a comb joins": ("feed(TB.A)", "feed(TB.B)", "TB.A"),
    "a core": ("feed(CBL1[1])", "feed(CBL1[1])", "CBL1[1]"),
    "a terminal and a coil": ("feed(TB[9])", "load(R1)", "TB[9]"),
}
# The ends of the two branches of an `Or`.
BRANCHES = {
    "an Or": ("", ""),
    "an Or with a terminal in one branch": (", TB[9]", ""),
    "an Or with a terminal in each branch": (", TB[9]", ", TB[9]"),
}
AT_TERMINAL = {"a terminal", "terminals that a row joins", "banks that a comb joins", "a core"}


def to_load(start: str) -> str:
    """Return the rows from the place *start* of `ROWS` to the load, if the rows end on no load."""
    joined = "with power(TB[9]): feed(TB[10])\n" if start == "TB[10]" else ""
    return joined + (f"with power({start}): load(R1)\n" if start else "")


def spellings(pair: Pair) -> dict[str, str]:
    """Return the rows of *pair* at each place of `ROWS` and `BRANCHES` that can hold them.

    A branch of an `Or` has a part in it, so a plain wire has no spelling there.
    """
    _, _, *ways = pair
    found = {}
    for swapped in ("", ", the other way round"):
        for place, (one, two, after) in ROWS.items():
            lands = list(zip(ways, (one, two), strict=True))
            text = "".join(
                f"with power({start}){f', wire({parts})' if parts else ''}: {end}\n"
                for (start, parts), end in (lands[::-1] if swapped else lands)
            )
            found[place + swapped] = text + to_load(after)
        for place, ends in BRANCHES.items():
            if all(parts for _, parts in ways):
                points = "".join(
                    f"with power({start}), wire({parts}) as {name}: ...\n"
                    for name, (start, parts) in zip("XY", ways, strict=True)
                )
                one, two = (
                    f"And({n}{end})" if end else n for n, end in zip("XY", ends, strict=True)
                )
                branches = f"{two}, {one}" if swapped else f"{one}, {two}"
                found[place + swapped] = (
                    f"{points}with power({ways[0][0]}), wire(Or({branches})): load(R1)\n"
                )
    return found


def written(devices: str, sheet: str) -> str:
    """Return the file with *sheet* and *devices*, whose lines that start with an `@` are rows."""
    lines = devices.splitlines(keepends=True)
    parts = "".join(line for line in lines if not line.startswith("@"))
    first = "".join(line[1:] for line in lines if line.startswith("@"))
    text = drawing(STRIP + parts, first + sheet, CABLE).replace("MAIN = ", f"{TYPES}MAIN = ", 1)
    return three_lines(text)


def build(tmp_path: Path, devices: str, sheet: str) -> BuiltProject:
    """Build the file that `written()` returns."""
    return build_text(tmp_path, written(devices, sheet), "panel.py")[1]


def answer(built: BuiltProject) -> str:
    """Return each code of `CODES` that *built* has, with an exclamation mark for an error."""
    found = {(f.code, "!" * (f.level == "error")) for f in built.findings if f.code in CODES}
    return " ".join(sorted(code + mark for code, mark in found))


@pytest.mark.parametrize("name", PAIRS)
def test_a_pair_has_the_answer_of_its_state_in_every_spelling(tmp_path: Path, name: str) -> None:
    pair = PAIRS[name]
    state, devices = pair[:2]
    # R1 returns to a side of the supply that is on neither row.
    back = "PS1.neg" if "PS1" in pair[2][0] else "N2" if "N1" in pair[3] else "N1"
    r1 = f'R1 = ControlRelay("R1").pin(Return, {back}).spare("contact")\n'
    if "PS1" in back:
        # PS1 is declared before the relay that returns to it.
        r1 = devices + r1
        devices = ""
    found, expected = {}, {}
    for place, sheet in spellings(pair).items():
        found[place] = answer(build(tmp_path, r1 + devices, sheet))
        expected[place] = STATES[state][place.partition(", the other")[0] in AT_TERMINAL]
        landed = ("two supplies on one wire", "two loops", "two poles of one soft starter")
        if state in landed and "in each branch" in place:
            # Both rows land on the terminal.
            expected[place] = STATES[state][1]
    assert found == expected


@pytest.mark.parametrize(
    ("ahead", "lines", "paths"),
    [
        ("@with power(P, P, P), wire(CB3) as (X, Y, Z): ...\n", "X, Y, Z", ["CB3", "CB3"]),
        (BEHIND.format("LS1.no", "LS2.no"), "X, Y, P", ["LS1.no", "LS2.no"]),
    ],
)
def test_the_hint_for_poles_of_one_contactor_names_them(
    tmp_path: Path, ahead: str, lines: str, paths: list[str]
) -> None:
    devices = POLES.replace("@with power(P, P, P)", f"{ahead}@with power({lines})") + LS
    devices += 'CB3 = Breaker("CB3", poles=3)\n'

    def rows(one: str, two: str) -> str:
        return f'with power(C3["2T1"]): feed(TB[{one}])\nwith power(C3["4T2"]): feed(TB[{two}])\n'

    (found,) = [f for f in build(tmp_path, devices, rows("9", "9")).findings if f.code in CODES]
    assert (
        found.message == f"2 paths from P lead to TB:9: {paths[0]}, C3.poles / {paths[1]}, C3.poles"
    )
    assert found.hint == (
        "feed the line sides of C3:2T1 and C3:4T2 from one point, or land each on its own terminal"
    )
    # The reader does the one thing, or the other.
    one_point = devices.replace(ahead, "").replace(f"power({lines})", "power(P, P, P)")
    for text, sheet in ((one_point, rows("9", "9")), (devices, rows("9", "10"))):
        assert answer(build(tmp_path, text, sheet)) == ""


# The devices, the rows, and the message and the hint of the error.
PAST_PARTS = {
    "a coil": (
        LS,
        "with power(P), wire(LS1.no, LS2.no): load(R1)\nwith power(P): load(R1)\n",
        "A wire connects P to R1:A1 around LS1.no and LS2.no, so R1:A1 stays on P when they open.",
        "remove that wire, or the row through LS1.no and LS2.no",
    ),
    "a terminal, beside two sensors": (
        PX + LS,
        "with power(P):\n    with wire(PX2, LS2.no): feed(TB[9])\n    with wire(PX1, LS1.no): feed(TB[9])\n"
        "    feed(TB[9])\nwith power(TB[9]): load(R1)\n",
        "A wire connects P to TB:9 around PX1.contact[1] and LS1.no, so TB:9 stays on P when they open.",
        "remove that wire, or the row through PX1.contact[1] and LS1.no",
    ),
    "a name along the row": (
        LS,
        "with power(P):\n    with wire(LS1.no) as X: ...\nwith power(X):\n"
        "    with wire(LS2.no, LS3.no): load(R1)\n    load(R1)\n",
        "A wire connects LS1:14 to R1:A1 around LS2.no and LS3.no, so R1:A1 stays on LS1:14 when they open.",
        "remove that wire, or the row through LS2.no and LS3.no",
    ),
    "an Or": (
        LS,
        "with power(P), wire(LS1.no) as X: ...\n"
        "with power(P), wire(Or(And(X, TB[9]), And(X, LS2.no, LS3.no, TB[9]))): load(R1)\n",
        "A wire connects LS1:14 to TB:9 around LS2.no and LS3.no, so TB:9 stays on LS1:14 when they open.",
        "remove that wire, or the branch through LS2.no and LS3.no",
    ),
    "three lines": (
        CB + 'M1 = Motor("M1").pin(Earth, PE)\n',
        "with power(L1, L2, L3), wire(CB1, CB2): load(M1)\nwith power(L1, L2, L3): load(M1)\n",
        "A wire connects L1 to M1:T1 around CB1 and CB2, so M1:T1 stays on L1 when they open. "
        "A wire connects L2 to M1:T2 around CB1 and CB2, so M1:T2 stays on L2 when they open. "
        "A wire connects L3 to M1:T3 around CB1 and CB2, so M1:T3 stays on L3 when they open.",
        "remove those wires, or the row through CB1 and CB2",
    ),
    # The error is about the short, because it is the worse fault.
    "a second line": (
        LS,
        "with power(P), wire(LS1.no, LS2.no): load(R1)\nwith power(P): load(R1)\n"
        "with power(N1): load(R1)\n",
        "These lines come from different points, and R1:A1 would connect them.",
        "start these lines from one point, or give each a load of its own",
    ),
    "two parts beside one": (
        LS,
        "with power(P), wire(LS1.no, Or(LS2.no, LS3.no)): load(R1)\nwith power(P): load(R1)\n",
        "A wire connects P to R1:A1 around LS1.no and LS2.no, so R1:A1 stays on P when they open.",
        "remove that wire, or the row through LS1.no and LS2.no",
    ),
}


@pytest.mark.parametrize("name", PAST_PARTS)
def test_the_error_says_that_a_wire_leads_past_the_parts(tmp_path: Path, name: str) -> None:
    devices, sheet, message, hint = PAST_PARTS[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, sheet)
    (one,) = (f for f in built.errors if f.code in CODES)
    assert (one.message, one.hint) == (message, hint)


# Each row has two lines, and the device joins the two pins that they land on.
ON_JOINED_PINS = {
    "two lines": ("with power(L1, L2): load(W1)\n", "a short"),
    "two lines through a breaker": ("with power(L1, L2), wire(CB1): load(W1)\n", "a short"),
    "a line and its neutral": ("with power(P, N1): load(W1)\n", "a short"),
    "two lines through a switch each": (
        "with power(L1), wire(LS1.no) as X: ...\nwith power(L2), wire(LS2.no) as Y: ...\n"
        "with power(X, Y): load(W1)\n",
        "a short while contacts are closed",
    ),
    "one line": ("with power(L1, L1): load(W1)\n", "parallel paths"),
}


@pytest.mark.parametrize("name", ON_JOINED_PINS)
def test_the_lines_of_one_row_can_meet_on_pins_that_the_device_joins(
    tmp_path: Path, name: str
) -> None:
    sheet, state = ON_JOINED_PINS[name]
    devices = f'W1 = Twin("W1").pin(Return, L3)\nCB1 = Breaker("CB1", poles=2)\n{LS}'
    built = build(tmp_path, devices, sheet)
    assert answer(built) == STATES[state][0]
    for found in built.errors:
        if found.code == "rows-joined":
            assert found.message == (
                "These lines come from different points, and W1:1 would connect them."
            )


# Two switches feed a terminal, and the terminal feeds the common V1 of the PLC.
TO_A_COMMON = {
    "a .pin()": ('"V1": TB[9], "V2": P', ""),
    "a row": ('"V2": P', "with power(TB[9]): feed(PLC1.y[1])\n"),
}


@pytest.mark.parametrize("name", TO_A_COMMON)
def test_a_pin_and_a_row_from_the_terminal_have_one_answer(tmp_path: Path, name: str) -> None:
    pins, row = TO_A_COMMON[name]
    plc = f'PLC1 = C0_10DD2E_D("PLC1").pin({{("C1", "C2", "C0", "0V"): N1, "24vdc": P, {pins}}})\n'
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    lands = "".join(f"with power(P), wire(LS{n}.no): feed(TB[9])\n" for n in (1, 2))
    sheet = f"{lands}{row}with power(PLC1.y[1]): load(R1)\n"
    assert answer(build(tmp_path, r1 + LS + plc, sheet)) == "paths-meet"


# ── three lines ─────────────────────────────────────────────────────────

CONTACTORS = "".join(
    f'C{n} = Contactor("C{n}").pin(Return, N1)\nB{n} = LimitSwitch("B{n}")\n'
    f"@with power(P), wire(B{n}.no): load(C{n})\n"
    for n in (1, 2)
)
DS = 'DS1, DS2 = Disconnect("DS1"), Disconnect("DS2")\n'
STRAIGHT, REVERSED, TWO_TURNED = "L1, L2, L3", "L3, L2, L1", "L2, L1, L3"
MOTORS: dict[str, Pair] = {
    "two contactors, reversed": (
        "a short while both contactors are on",
        CONTACTORS,
        (STRAIGHT, "C1"),
        (REVERSED, "C2"),
    ),
    "two contactors, straight": (
        "a short while both contactors are on",
        CONTACTORS,
        (STRAIGHT, "C1"),
        (STRAIGHT, "C2"),
    ),
    "two breakers": ("parallel paths", CB, (STRAIGHT, "CB1"), (STRAIGHT, "CB2")),
    "two breakers, reversed": ("a short", CB, (STRAIGHT, "CB1"), (REVERSED, "CB2")),
    "two breakers, two lines of three turned": (
        "a short",
        CB,
        (STRAIGHT, "CB1"),
        (TWO_TURNED, "CB2"),
    ),
    "wires, two lines of three turned": ("a short", "", (STRAIGHT, ""), (TWO_TURNED, "")),
    "two disconnects": ("parallel paths", DS, (STRAIGHT, "DS1"), (STRAIGHT, "DS2")),
    "two disconnects, reversed": (
        "a short",
        DS,
        (STRAIGHT, "DS1"),
        (REVERSED, "DS2"),
    ),
    "a disconnect and a contactor": (
        "parallel paths",
        DS + CONTACTORS,
        (STRAIGHT, "DS1"),
        (STRAIGHT, "C1"),
    ),
    "a disconnect and a contactor, reversed": (
        "a short while contacts are closed",
        DS + CONTACTORS,
        (STRAIGHT, "DS1"),
        (REVERSED, "C1"),
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", MOTORS)
def test_two_ways_to_a_motor_have_one_answer(tmp_path: Path, name: str, step: int) -> None:
    state, devices, *ways = MOTORS[name]
    found = []
    for end, after in (
        ("load(M1)", ""),
        ("feed(TB[9, 10, 11])", "with power(TB[9, 10, 11]): load(M1)\n"),
    ):
        rows = "".join(
            f"with power({start}){f', wire({parts})' if parts else ''}: {end}\n"
            for start, parts in ways[::step]
        )
        motor = 'M1 = Motor("M1").pin(Earth, PE)\n'
        found.append(answer(build(tmp_path, motor + devices, rows + after)))
    if state != "parallel paths":
        # The line that is not turned round has parallel paths to its terminal.
        found[1] = found[1].removeprefix("paths-meet ")
    assert tuple(found) == STATES[state]


# Four solid-state relays turn a motor either way. The lever closes Q1 and Q2, or Q3 and Q4.
HALVES = [
    "with power(L1), wire(Q1): {0}\nwith power(L2), wire(Q2): {1}\n"
    "with power(P), wire(S1.hand):\n    load(Q1)\n    load(Q2)\n",
    "with power(L2), wire(Q3): {0}\nwith power(L1), wire(Q4): {1}\n"
    "with power(P), wire(S1.auto):\n    load(Q3)\n    load(Q4)\n",
]


@pytest.mark.parametrize("step", [1, -1])
def test_solid_state_relays_may_reverse_a_motor_through_terminals(
    tmp_path: Path, step: int
) -> None:
    rows = "".join(HALVES[::step]).format("feed(TB[9])", "feed(TB[10])")
    relays = "".join(f'Q{n} = SolidStateRelay("Q{n}").pin(Return, N1)\n' for n in range(1, 5))
    devices = f'{SELECTOR}{relays}M1 = Motor("M1").pin(Earth, PE)\n'
    built = build(tmp_path, devices, rows + "with power(TB[9, 10], L3): load(M1)\n")
    assert answer(built) == ""
    ends = {(str(w.start), str(w.end)) for w in built.wires}
    assert {("Q1:2", "TB:9"), ("Q2:2", "TB:10"), ("Q3:2", "TB:9"), ("Q4:2", "TB:10")} <= ends


# ── every part that passes current ──────────────────────────────────────

SHIPPED = {
    name: kind
    for module in (generic, automationdirect)
    for name in module.__all__
    if isinstance(kind := getattr(module, name), type) and issubclass(kind, Device)
}
# The declaration of each type that needs more than a tag to have all its parts. A block is
# mounted on its host. The last types are a user's own.
DECLARED = {
    "AuxBlock": 'Contactor("X1").mount(AuxBlock(aux="NO NC"))',
    "Breaker": 'Breaker("X1", poles=3)',
    "C0_04AD_1": 'C0_04AD_1("X1", cpu=PLC1)',
    "C0_04THM": 'C0_04THM("X1", cpu=PLC1)',
    "C0_16ND3": 'C0_16ND3("X1", cpu=PLC1)',
    "C0_16TD2": 'C0_16TD2("X1", cpu=PLC1)',
    "ContactBlock": 'Pushbutton("X1").mount(ContactBlock(contacts="NO NC"))',
    "Contactor": 'Contactor("X1", aux="NO NC")',
    "ControlRelay": 'ControlRelay("X1", contacts="NO NC")',
    "Cordset": 'Cordset("X1", connector=M12_4)',
    "ECX1030": 'Pushbutton("X1").mount(ECX1030())',
    "ECX1040": 'Pushbutton("X1").mount(ECX1040())',
    "Extension": 'Extension("X1", connector=M12_4)',
    "FieldBox": 'FieldBox("X1", connector=M12_4)',
    "Motor": 'Motor("X1", speed_switch="NO")',
    "PH50MLI": 'PH50MLI("X1", primary="480vac", secondary="120vac")',
    "Pushbutton": 'Pushbutton("X1", contacts="NO NC")',
    "MaintainedPushbutton": 'MaintainedPushbutton("X1", contacts="NO NC")',
    "Reactor": 'Reactor("X1", poles=3)',
    "Selector": 'Selector("X1", positions="HAND OFF AUTO", contacts="HAND AUTO")',
    "TimerBlock": 'Contactor("X1").mount(TimerBlock(on_delay="5 s"))',
    "TimerRelay": 'TimerRelay("X1", on_delay="5 s", contacts="NO NC")',
    "Transformer": 'Transformer("X1", primary="480vac", secondary="120vac")',
    "Diode": 'Diode("X1")',
    "Drum": 'Drum("X1")',
    "Meter": 'Meter("X1")',
}
# The parts that conduct in normal running. Every other part has a contact or an output that
# can open.
CLOSED = {
    "Breaker.poles",
    "Disconnect.poles",
    "FusedDisconnect.poles",
    "Fuse.poles",
    "Overload.poles",
    "Reactor.poles",
    "Diode.d",
    "Meter.a",
    "Meter.b",
}


def power_to(recs: list[DeviceRec], used: Part) -> str:
    """Return the `.pin()` that gives power to each load of X1 with no pin of the part *used*."""
    pins: dict[str, str] = {}
    for rec in recs:
        for part in rec.parts.values():
            first, *others = part.pin_names or [""]
            if part.role == "Load" and not {first, *others} & {*used.pin_names}:
                pins |= {first: "P", **dict.fromkeys(others, "N1")}
    return f"X1.pin({{{', '.join(f'{json.dumps(pin)}: {rail}' for pin, rail in pins.items())}}})\n"


@pytest.mark.parametrize("name", sorted(SHIPPED.keys() | DECLARED))
def test_a_line_through_any_part_that_meets_another_line_has_one_answer(
    tmp_path: Path, name: str
) -> None:
    """L1 comes through the part and L2 along a wire, and they meet at a coil or at a terminal."""
    default = f'{name}("X1")'
    devices = f"{PLC}X1 = {DECLARED.get(name, default)}\n"
    path = tmp_path / "parts.py"
    path.write_text(written(devices, "pass"), encoding="utf-8")
    project = ferrule.record(path)
    assert not project.findings, f"list the declaration of {name} in DECLARED"
    recs = [rec for rec in project.devices if rec.tag == "X1"]
    (rec,) = (rec for rec in recs if rec.type == name)
    # One part of each family is enough, such as one of 16 outputs.
    parts: dict[tuple[str, bool, bool], tuple[str, Through]] = {}
    for part_name, part in rec.parts.items():
        if isinstance(part, Through):
            family = part_name.partition("[")[0], bool(part.poles), bool(part.nc)
            parts.setdefault(family, (part_name, part))
    found, expected = {}, {}
    for part_name, part in parts.values():
        for nc, poles in [side for side in ((False, part.poles), (True, part.nc)) if side[1]]:
            state = "a short while contacts are closed"
            if f"{name}.{part_name}" in CLOSED:
                state = "a short"
            elif part.resists:
                # It drops a voltage, so it joins two lines no more than an open contact does.
                state = "one contact"
            elif f"{name}.{part_name}" == "LoopTransmitter.loop":
                # The transmitter limits the current, so this is no short.
                state = "two loops"
            lines = ", ".join(["L1", "L3", "L3"][: len(poles)])
            ends = ", ".join(["X", "Y", "Z"][: len(poles)])
            way = f"with power({lines}), wire({rec.part_text(part_name)}{part.mark(nc)}) as ({ends},): ...\n"
            power = power_to(recs, part)
            for place in ("a coil", "a terminal"):
                one, two, after = ROWS[place]
                sheet = f"{way}with power(X): {one}\nwith power(L2): {two}\n{to_load(after)}"
                r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
                key = f"{part_name}{nc} at {place}"
                found[key] = answer(build(tmp_path, r1 + devices + power, sheet))
                expected[key] = STATES[state][place in AT_TERMINAL]
    assert found == expected


# ── an `Or` that the build refuses ──────────────────────────────────────

REFUSED = {
    "two sensors": (PX, "Or(PX1, PX2)"),
    "two sensors after a switch": (PX + LS, "LS1.no, Or(PX1, PX2)"),
    "three branches": (PX + LS, "Or(PX1, LS1.no, PX2)"),
    "an Or in an Or": (PX + LS, "Or(LS1.no, And(LS2.no, Or(PX1, PX2)))"),
}


@pytest.mark.parametrize("name", REFUSED)
def test_a_refused_or_still_has_a_page(tmp_path: Path, name: str) -> None:
    devices, parts = REFUSED[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, f"with power(P), wire({parts}): load(R1)\n")
    assert answer(built) == "rows-joined!"
    pages = package(built)
    assert pages.pages
    assert "page-mismatch" not in {f.code for f in pages.findings}


# Each short passes two places where rows meet, or a `.pin()`, so no single place shows it.
FIXED = {
    "through a load and a terminal": (
        FUSES + LS + 'R2 = ControlRelay("R2").pin(Return, N1).spare("contact")\n',
        "with power(L2), wire(LS1.no) as Y: ...\nwith power(L1), wire(D1): feed(TB[9])\n"
        "with power(Y): feed(TB[9])\nwith power(TB[9]): load(R1)\n"
        "with power(L2), wire(D2): load(R2)\nwith power(Y): load(R2)\n",
        "L1 reaches L2 through D1 and D2, with no load between.",
    ),
    "through a pin after a row": (
        FUSES,
        'with power(P), wire(D1) as A: load(R1)\nD2.pin("1", A).pin("2", N1)\n',
        "P reaches N1 through D1 and D2, with no load between.",
    ),
}


@pytest.mark.parametrize("name", FIXED)
def test_a_short_with_no_contact_in_it_is_an_error_wherever_it_runs(
    tmp_path: Path, name: str
) -> None:
    devices, sheet, message = FIXED[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, sheet)
    assert [f.message for f in built.errors if f.code == "short-when-closed"] == [message]


OL = 'OL1 = Overload("OL1").spare("trip", "3L2", "4T2", "5L3", "6T3")\n'
ON_CT = (
    f'{OL}OL1.pin("1L1", CT1["X1"]).pin("2T1", CT1["X2"])\n'
    'LT1 = PilotLight("LT1").pin(Return, N1)\n@with power(P), wire(CT1): load(LT1)\n'
)
# The devices with their rows, and what the check says.
WARNED = {
    "a part of a user's own type, such as a meter": (
        'PM1 = Meter("PM1").pin("1", P).pin("2", N1).pin({"V": P, "0": N1}).spare("3", "4")\n',
        ["P reaches N1 through PM1.a, with no load between."],
    ),
    "the heaters of an overload on a current transformer": (
        f'CT1 = CurrentTransformer("CT1", ratio="100:5")\n{ON_CT}',
        [],
    ),
    "a current transformer of a user's own type": (f'CT1 = OwnCT("CT1")\n{ON_CT}', []),
}


@pytest.mark.parametrize("name", WARNED)
def test_a_part_that_may_draw_current_gives_no_error(tmp_path: Path, name: str) -> None:
    devices, messages = WARNED[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, "with power(P): load(R1)\n")
    assert [f.message for f in built.findings if f.code == "short-when-closed"] == messages
    assert [f for f in built.errors if f.code in CODES] == []


def test_a_wire_past_parts_to_two_terminals_names_both(tmp_path: Path) -> None:
    sheet = (
        "with power(P), wire(LS1.no, LS2.no): feed(TB[9])\nwith power(P): feed(TB[10])\n"
        "with power(TB[9]): feed(TB[10])\nwith power(TB[9]): load(R1)\n"
    )
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    (one,) = (f for f in build(tmp_path, r1 + LS, sheet).errors if f.code == "rows-joined")
    assert "so TB:9 and TB:10 stay on P when they open." in one.message
