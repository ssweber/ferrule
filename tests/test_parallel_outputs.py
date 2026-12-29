"""Rows that wire two solid-state outputs in parallel, for good or while some contacts are closed."""

from __future__ import annotations

from heapq import heappop
from pathlib import Path
from typing import Any

import pytest
from test_build import build_text
from test_feed import three_lines
from test_resolve import shuffled
from test_ret import panel

import ferrule.feeders
from ferrule.built import BuiltProject

HEAD = """\
from dataclasses import dataclass
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.parts import *
@dataclass(kw_only=True)
class Diode(Device):
    d = Through("1", "2", default=True)
@dataclass(kw_only=True)
class RelayOut(PlcModule):
    a = Through("C", "1", symmetric=True)
    b = Through("C", "2", symmetric=True)
    outs = Group("a", "b", common="C")
@dataclass(kw_only=True)
class TwoLines(Device):
    both = Load("1", "2", Return("3"), default=True)
@dataclass(kw_only=True)
class Twin(TwoLines):
    link = Jumper("1", "2")
"""
TB = 'TB = Strip("TB", T=Terminals(4, wires=6))\n'
R1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
R2 = R1.replace("R1", "R2")
PX = "".join(f'PX{n} = Sensor("PX{n}").pin(Return, N1)\n' for n in (1, 2))
NPN = "".join(f'PX{n} = Sensor("PX{n}", switching="NPN").pin("BN", P)\n' for n in (1, 2))
LS = "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in (1, 2, 3))
PLC = 'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): N1, ("V1", "V2", "24vdc"): P})\n'
SSR = "".join(f'S{n} = SolidStateRelay("S{n}").pin({{"3": P, "4": N1}})\n' for n in (1, 2))
LAMP = 'H1 = PilotLight("H1").pin(Return, N1)\n'
FUSES = 'D1, D2 = Fuse("D1"), Fuse("D2")\n'
LOOPS = 'LT1, LT2 = LoopTransmitter("LT1"), LoopTransmitter("LT2")\n'
DIODES = 'D1, D2 = Diode("D1"), Diode("D2")\n'
RELAY_OUT = 'DO1 = RelayOut("DO1")\n'
RELAY = 'K1 = ControlRelay("K1", contacts="NO NC").spare("coil")\n'
SELECTOR = 'S1 = Selector("S1", positions="HAND AUTO", contacts="HAND AUTO")\n'
SENSORS = ("PX1", "PX2")
NAMES = ("PX1.contact[1]", "PX2.contact[1]")


def rows(one: str, two: str, first: str = "load(R1)", second: str = "") -> str:
    """Return a row through *one* that ends in *first*, and a row through *two* in *second*."""
    ends = (one, first), (two, second or first)
    return "".join(f"with power(P), wire({way}): {end}\n" for way, end in ends)


def for_good(outputs: tuple[str, str], place: str) -> str:
    """Return the message of the error that *place* joins the two *outputs*."""
    names = " and ".join(outputs)
    return f"{names} are solid-state outputs, and {place} would join them in parallel."


def drawing(devices: str, sheet: str, cable: str = "") -> str:
    """Return a drawing file with *devices* and the rows *sheet*, and *cable* before the devices."""
    text = panel(devices, sheet).replace("MAIN = ", f"{HEAD}MAIN = ", 1)
    return text.replace("with MAIN:\n", f"{cable}with MAIN:\n", 1)


# ── each pair at each place ─────────────────────────────────────────────

# The parts of the two rows, the devices, and the answer at a load and at a terminal. An answer
# is a code of `ANSWERS`, or nothing. Only `paths-meet` depends on the place. It can show a wrong
# terminal number, and a load has none.
ANSWERS = ("rows-joined", "outputs-both-on", "paths-meet")
LEVELS = {"rows-joined": "error", "outputs-both-on": "warning", "paths-meet": "warning"}
FIXED = ("rows-joined", "rows-joined")
CLOSING = ("outputs-both-on", "outputs-both-on")
MAY = ("", "paths-meet")
NONE = ("", "")
PAIRS = {
    "two sensors": ("PX1", "PX2", PX, FIXED),
    "two outputs of a PLC": ("PLC1.y[1]", "PLC1.y[2]", "", FIXED),
    "a sensor and an output of a PLC": ("PX1", "PLC1.y[1]", PX, FIXED),
    "fuses after the sensors": ("PX1, D1", "PX2, D2", PX + FUSES, FIXED),
    "fuses before the sensors": ("D1, PX1", "D2, PX2", PX + FUSES, FIXED),
    "switches after the sensors": ("PX1, LS1.no", "PX2, LS2.no", PX + LS, CLOSING),
    "switches before the sensors": ("LS1.no, PX1", "LS2.no, PX2", PX + LS, CLOSING),
    "a switch before one and after the other": ("LS1.no, PX1", "PX2, LS2.no", PX + LS, CLOSING),
    "a switch after one sensor": ("PX1, LS1.no", "PX2", PX + LS, CLOSING),
    "a switch before one sensor": ("LS1.no, PX1", "PX2", PX + LS, CLOSING),
    "switches after outputs of a PLC": ("PLC1.y[1], LS1.no", "PLC1.y[2], LS2.no", LS, CLOSING),
    "a selector switch after the sensors": ("PX1, S1.hand", "PX2, S1.auto", PX + SELECTOR, NONE),
    "a selector switch before the sensors": ("S1.hand, PX1", "S1.auto, PX2", PX + SELECTOR, NONE),
    "a relay after the sensors": (
        "PX1, K1.contact[1]",
        "PX2, K1.contact[2].nc",
        PX + RELAY,
        NONE,
    ),
    "a relay before the sensors": (
        "K1.contact[1], PX1",
        "K1.contact[2].nc, PX2",
        PX + RELAY,
        NONE,
    ),
    "a fuse and a switch after one sensor": ("PX1, LS1.no, D1", "PX2", PX + LS + FUSES, CLOSING),
    "two switches": ("LS1.no", "LS2.no", LS, MAY),
    "a sensor and a switch": ("PX1", "LS1.no", PX + LS, MAY),
    "relay outputs of a PLC": ("DO1.a", "DO1.b", RELAY_OUT, MAY),
    "a relay output of a PLC and a sensor": ("DO1.a", "PX1", RELAY_OUT + PX, MAY),
    "an output of a PLC and a switch": ("PLC1.y[1]", "LS1.no", LS, MAY),
    "diodes after the sensors": ("PX1, D1", "PX2, D2", PX + DIODES, MAY),
    "fuses": ("D1", "D2", FUSES, MAY),
    "a fuse before one of two switches": ("D1, LS1.no", "LS2.no", FUSES + LS, MAY),
    # A `.pin()` alone says that V1 of the PLC is on P.
    "a switch after a sensor, and an output of a PLC": (
        "PX1, LS1.no",
        "PLC1.y[1]",
        PX + LS,
        CLOSING,
    ),
    "a selector switch before a sensor and after a PLC": (
        "S1.hand, PX1",
        "PLC1.y[1], S1.auto",
        PX + SELECTOR,
        NONE,
    ),
    # The output of a solid-state relay counts as a contact.
    "solid-state relays": ("S1", "S2", SSR, MAY),
    "solid-state relays and switches": ("S1, LS1.no", "S2, LS2.no", SSR + LS, MAY),
    "a solid-state relay and a switch": ("S1", "LS1.no", SSR + LS, MAY),
    "a solid-state relay and a sensor": ("S1", "PX1", SSR + PX, MAY),
    "a solid-state relay and an output of a PLC": ("S1", "PLC1.y[1]", SSR, MAY),
    "a solid-state relay after a sensor": ("PX1, S1", "PX2", SSR + PX, CLOSING),
}
STRIP = 'TB = Strip("TB", A=Bank(4), J=Comb(), B=Bank(4), T=Terminals(4, wires=6))\n'
CABLE = 'FIELD = Location("Field")\nCBL1 = Cable("CBL1", cores=2, ends=(MAIN, FIELD))\n'
# How each row ends, what follows the rows, and the name of the place in a message.
PLACES = {
    "a coil": ("load(R1)", "load(R1)", "", "R1:A1"),
    "a lamp": ("load(H1)", "load(H1)", "", "H1:X1"),
    "an input": ("sense(PLC1.x[1])", "sense(PLC1.x[1])", "", "PLC1:X1"),
    "a terminal": ("feed(TB[9])", "feed(TB[9])", "with power(TB[9]): load(R1)\n", "TB:9"),
    "terminals that a row joins": (
        "feed(TB[9])",
        "feed(TB[10])",
        "with power(TB[9]): feed(TB[10])\nwith power(TB[10]): load(R1)\n",
        "TB:9 and TB:10",
    ),
    "one bank": ("feed(TB.A)", "feed(TB.A)", "with power(TB.A): load(R1)\n", "TB.A"),
    "banks that a comb joins": ("feed(TB.A)", "feed(TB.B)", "with power(TB.B): load(R1)\n", "TB.A"),
    "a core": ("feed(CBL1[1])", "feed(CBL1[1])", "with power(CBL1[1]): load(R1)\n", "CBL1:1"),
    "a branch of an Or": ("", "feed(TB[9])", "", "TB:9"),
}
LOADS = {"a coil": "R1:A1", "a lamp": "H1:X1", "an input": "PLC1:X1"}


def at(pair: str, place: str, swapped: bool = False) -> str:
    """Return the drawing where the rows of *pair* meet at *place*, in the other order if *swapped*."""
    one, two, devices, _ = PAIRS[pair]
    first, second, after, _ = PLACES[place]
    if swapped:
        one, two = two, one
    sheet = rows(one, two, first, second) + after
    if place == "a branch of an Or":
        # The first row is a branch that ends on the terminal, and LT1 is the other branch.
        devices += 'LT1 = LimitSwitch("LT1")\n'
        sheet = rows(f"Or(And({one}, TB[9]), LT1.no)", two, "load(R1)", second)
    if place == "a lamp":
        devices += LAMP
    return drawing(R1 + PLC + STRIP + devices, sheet, CABLE)


def answer(built: BuiltProject) -> str:
    """Return the codes of `ANSWERS` that *built* has."""
    return " ".join(f.code for f in built.findings if f.code in ANSWERS)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("pair", PAIRS)
def test_a_pair_has_one_answer_at_every_place(tmp_path: Path, pair: str, place: str) -> None:
    expected = PAIRS[pair][3][place not in LOADS]
    if place == "a branch of an Or" and not expected:
        # LT1 is one more path, with no output on it.
        expected = "paths-meet"
    levels = [LEVELS[expected]] if expected else []
    _, built = build_text(tmp_path, at(pair, place), "panel.py")
    _, swapped = build_text(tmp_path, at(pair, place, swapped=True), "panel.py")
    assert (answer(built), answer(swapped)) == (expected, expected)
    for each in (built, swapped):
        assert [f.level for f in each.findings if f.code in ANSWERS] == levels
    if end := LOADS.get(place):
        lands = [w for w in built.wires if end in (str(w.start), str(w.end))]
        # An error leaves the rows out, and a warning leaves every wire.
        assert bool(lands) == (expected != "rows-joined")


# ── one drawing at a time ───────────────────────────────────────────────

SHARED = "with power(P), wire(LS3.no) as X: load(R2)\n"
FOUR = "".join(f'PX{n} = Sensor("PX{n}").pin(Return, N1)\n' for n in range(1, 5))
TWIN = 'W1 = Twin("W1").pin(Return, N1)\n'
TWO_LINES = 'W1 = TwoLines("W1").pin(Return, N1)\n'
OR_AND_PX3 = " ".join(
    f"TB:1 joins the solid-state outputs PX{n}.contact[1] and PX3.contact[1] in parallel "
    "while LS1.no is closed."
    for n in (1, 2)
)
# The devices, the rows, and the message of each `rows-joined` or `outputs-both-on` finding.
ONE_BY_ONE = {
    "sensors that switch the negative": (
        PLC + NPN,
        rows(*SENSORS, "sense(PLC1.x[1])").replace("power(P)", "power(N1)"),
        [for_good(NAMES, "PLC1:X1")],
    ),
    "two terminals of one coil": (
        R1 + PX + TB,
        rows(*SENSORS, "feed(TB[1])", "feed(TB[2])")
        + "with power(TB[1]): load(R1)\nwith power(TB[2]): load(R1)\n",
        [for_good(NAMES, "R1:A1")],
    ),
    "a terminal and a coil": (
        R1 + PX + TB,
        rows(*SENSORS, "feed(TB[1])", "load(R1)") + "with power(TB[1]): load(R1)\n",
        [for_good(NAMES, "R1:A1")],
    ),
    "a second coil on one sensor": (
        R1 + R2 + PX,
        rows(*SENSORS, "\n    load(R1)\n    load(R2)", "load(R2)"),
        [for_good(NAMES, "R2:A1")],
    ),
    "a switch beside two sensors": (
        R1 + PX + LS,
        rows(*SENSORS) + "with power(P), wire(LS1.no): load(R1)\n",
        [for_good(NAMES, "R1:A1")],
    ),
    # Both sensors get their supply through LS3, so no contact stands between the two.
    "one switch before both sensors": (
        R1 + R2 + PX + LS,
        SHARED + "with power(X), wire(PX1): load(R1)\nwith power(X), wire(PX2): load(R1)\n",
        [for_good(NAMES, "R1:A1")],
    ),
    "one switch before both sensors, and one after": (
        R1 + R2 + PX + LS,
        SHARED + "with power(X), wire(PX1, LS1.no): load(R1)\nwith power(X), wire(PX2): load(R1)\n",
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no is closed."
        ],
    ),
    "two switches in parallel after one sensor, and a third row": (
        R1 + PX + LS,
        rows("PX1, Or(LS1.no, LS2.no)", "PX2") + "with power(P), wire(LS3.no): load(R1)\n",
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while a contact "
            "such as LS1.no is closed."
        ],
    ),
    "two switches in parallel after each sensor": (
        R1 + PX + LS + LS.replace("LS", "LT"),
        rows("PX1, Or(LS1.no, LS2.no)", "PX2, Or(LT1.no, LT2.no)"),
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while contacts such "
            "as LS1.no and LT1.no are closed. Make sure that these contacts are never closed at the same time."
        ],
    ),
    "two NO contacts of one relay": (
        R1 + PX + RELAY.replace("NO NC", "NO NO"),
        rows("K1.contact[1], PX1", "PX2, K1.contact[2]"),
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while K1.contact[1] "
            "and K1.contact[2] are closed. K1 closes these contacts at the same time."
        ],
    ),
    "the two NC contacts of one e-stop": (
        R1 + PX + 'ES1 = EStop("ES1", contacts="NC NC")\n',
        rows("ES1.contact[1].nc, PX1", "ES1.contact[2].nc, PX2"),
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while ES1.contact[1].nc "
            "and ES1.contact[2].nc are closed. ES1 closes these contacts at the same time."
        ],
    ),
    "two terminals that a row joins": (
        R1 + PX + LS + TB,
        rows("PX1, LS1.no", "PX2", "feed(TB[1])", "feed(TB[2])")
        + "with power(TB[1]): feed(TB[2])\nwith power(TB[2]): load(R1)\n",
        [
            "TB:1 and TB:2 join the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no is "
            "closed."
        ],
    ),
    # Only the sensors land on the coil. The outputs of the PLC come before them.
    "outputs of a PLC before the sensors": (
        R1 + PLC + PX,
        rows("PLC1.y[1], PX1", "PLC1.y[2], PX2"),
        [for_good(NAMES, "R1:A1")],
    ),
    # The output of a solid-state relay counts as a contact.
    "solid-state relays": (SSR + LAMP, rows("S1", "S2", "load(H1)"), []),
    "a sensor and a solid-state relay": (PX + SSR + LAMP, rows("PX1", "S1", "load(H1)"), []),
    "a solid-state relay with a switch in series, and another one": (
        SSR + LAMP + LS,
        rows("S1, LS1.no", "S2", "load(H1)"),
        [],
    ),
    "solid-state relays, at a terminal": (
        SSR + LAMP + TB,
        rows("S1", "S2", "feed(TB[1])") + "with power(TB[1]): load(H1)\n",
        [],
    ),
    "solid-state relays with switches in series, at a terminal": (
        SSR + LAMP + TB + LS,
        rows("S1, LS1.no", "S2, LS2.no", "feed(TB[1])") + "with power(TB[1]): load(H1)\n",
        [],
    ),
    "a sensor and a solid-state relay with switches in series, at a terminal": (
        PX + SSR + LAMP + TB + LS,
        rows("PX1, LS1.no", "S1, LS2.no", "feed(TB[1])") + "with power(TB[1]): load(H1)\n",
        [],
    ),
    "a solid-state relay in series with a sensor": (
        PX + SSR + LAMP,
        rows("PX1, S1", "PX2", "load(H1)"),
        [
            "H1:X1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while "
            "S1.out is closed."
        ],
    ),
    "a switch in an Or that ends on a terminal": (
        R1 + PX + LS + TB,
        "with power(P), wire(Or(And(PX2, LS2.no, TB[1]), LS1.no)): load(R1)\n"
        "with power(P), wire(PX1): feed(TB[1])\n",
        [
            "TB:1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS2.no is "
            "closed."
        ],
    ),
    "a switch beside two outputs of a PLC, at a terminal": (
        R1 + PLC + LS + TB,
        rows("PLC1.y[1], LS1.no", "PLC1.y[2], LS2.no", "feed(TB[1])")
        + "with power(P), wire(LS3.no): feed(TB[1])\nwith power(TB[1]): load(R1)\n",
        [
            "TB:1 joins the solid-state outputs PLC1.y[1] and PLC1.y[2] in parallel while LS1.no and LS2.no are "
            "closed. Make sure that these contacts are never closed at the same time."
        ],
    ),
    # A jumper ties the two line pins of W1, so one row brings both outputs to one point.
    "one row that brings both outputs": (
        PX + TWIN,
        "with power(P), wire(PX1) as X: ...\nwith power(P), wire(PX2) as Y: ...\n"
        "with power(X, Y): load(W1)\n",
        [for_good(NAMES, "W1:1")],
    ),
    "four sensors on two pins of one load": (
        FOUR + TWO_LINES,
        "".join(f"with power(P), wire(PX{n}) as {name}: ...\n" for n, name in enumerate("ABCD", 1))
        + "with power(A, B): load(W1)\nwith power(C, D): load(W1)\n",
        [
            for_good(("PX1.contact[1]", "PX3.contact[1]"), "W1:1")
            + " "
            + for_good(("PX2.contact[1]", "PX4.contact[1]"), "W1:2")
        ],
    ),
    "a switch before an Or of sensors, at a terminal": (
        R1 + FOUR + TB + LS,
        rows("LS1.no, Or(PX1, PX2)", "PX3", "feed(TB[1])") + "with power(TB[1]): load(R1)\n",
        [for_good(NAMES, "this Or"), OR_AND_PX3],
    ),
    "a switch after an Or of sensors, at a terminal": (
        R1 + FOUR + TB + LS,
        rows("Or(PX1, PX2), LS1.no", "PX3", "feed(TB[1])") + "with power(TB[1]): load(R1)\n",
        [for_good(NAMES, "this Or"), OR_AND_PX3],
    ),
    "a switch that a .pin() wires to a sensor": (
        R1 + R2 + PX + 'LS1 = LimitSwitch("LS1").pin("13", PX1["BK"])\n',
        'with power(P), wire(PX1): load(R2)\nwith power(LS1["14"]): load(R1)\n'
        "with power(P), wire(PX2): load(R1)\n",
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no is closed."
        ],
    ),
    "a switch that a .pin() wires the other way round": (
        R1 + R2 + PX + 'LS1 = LimitSwitch("LS1").pin("14", PX1["BK"])\n',
        'with power(P), wire(PX1): load(R2)\nwith power(LS1["13"]): load(R1)\n'
        "with power(P), wire(PX2): load(R1)\n",
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no is closed."
        ],
    ),
    "two switches": (
        R1 + PX + LS,
        rows("PX1, LS1.no", "LS2.no, PX2"),
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no and LS2.no are "
            "closed. Make sure that these contacts are never closed at the same time."
        ],
    ),
    "three sensors": (
        R1 + PX + PX.splitlines()[0].replace("PX1", "PX3") + "\n" + LS,
        rows("PX1, LS1.no", "PX2, LS2.no") + "with power(P), wire(PX3): load(R1)\n",
        [
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no and LS2.no are "
            "closed. Make sure that these contacts are never closed at the same time. "
            "R1:A1 joins the solid-state outputs PX1.contact[1] and PX3.contact[1] in parallel while LS1.no is closed. "
            "R1:A1 joins the solid-state outputs PX2.contact[1] and PX3.contact[1] in parallel while LS2.no is closed."
        ],
    ),
    "an Or": (
        R1 + PX,
        "with power(P), wire(Or(PX1, PX2)): load(R1)\n",
        [for_good(NAMES, "this Or")],
    ),
    "an Or beside a switch, at a terminal": (
        R1 + PX + LS + TB,
        rows("Or(PX1, PX2)", "LS1.no", "feed(TB[1])") + "with power(TB[1]): load(R1)\n",
        [for_good(NAMES, "this Or")],
    ),
    "an Or with a switch in one branch": (
        R1 + PX + LS,
        "with power(P), wire(Or(And(PX1, LS1.no), PX2)): load(R1)\n",
        [
            "This Or joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel "
            "while LS1.no is closed."
        ],
    ),
    "an Or with a switch in each branch, at a terminal": (
        R1 + PX + LS + TB,
        "with power(P), wire(Or(And(PX1, LS1.no, TB[1]), And(PX2, LS2.no, TB[1]))): load(R1)\n",
        [
            "TB:1 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel while LS1.no and LS2.no are "
            "closed. Make sure that these contacts are never closed at the same time."
        ],
    ),
    "one sensor by two switches": (
        R1 + PX + LS,
        "with power(P), wire(PX1) as X: ...\n"
        "with power(X), wire(LS1.no): load(R1)\nwith power(X), wire(LS2.no): load(R1)\n",
        [],
    ),
    "a sensor that feeds the other": (
        R1 + PX,
        "with power(P), wire(PX1) as X: load(R1)\nwith power(X), wire(PX2): load(R1)\n",
        [],
    ),
}


@pytest.mark.parametrize("name", ONE_BY_ONE)
def test_the_finding_names_the_outputs_and_the_contacts(tmp_path: Path, name: str) -> None:
    devices, sheet, messages = ONE_BY_ONE[name]
    _, built = build_text(tmp_path, drawing(devices, sheet), "panel.py")
    codes = ("rows-joined", "outputs-both-on")
    assert [f.message for f in built.findings if f.code in codes] == messages


@pytest.mark.parametrize(
    ("pair", "hint"),
    [
        ("two sensors", "land each output on a place of its own, such as an input or a relay coil"),
        (
            "two outputs of a PLC",
            "land one output here, and combine the outputs in the PLC program",
        ),
    ],
)
def test_the_error_marks_each_row_and_says_what_to_do(tmp_path: Path, pair: str, hint: str) -> None:
    _, built = build_text(tmp_path, at(pair, "a coil"), "panel.py")
    (found,) = [f for f in built.findings if f.code == "rows-joined"]
    assert (len(found.frames), found.hint) == (2, hint)


def test_the_hint_for_contacts_of_one_device_can_be_followed(tmp_path: Path) -> None:
    text = drawing(*ONE_BY_ONE["two NO contacts of one relay"][:2])
    _, built = build_text(tmp_path, text, "panel.py")
    (found,) = [f for f in built.findings if f.code == "outputs-both-on"]
    assert found.hint == (
        "land each output on a place of its own, such as an input or a relay coil"
    )


# ── outputs on two supplies ─────────────────────────────────────────────

# Each row is a rail and the parts after it. The rows meet at a coil or at a terminal. No position
# of S1 closes both of its contacts. Two outputs in parallel and two supplies that meet are two
# facts, so each has its warning.
BOTH = ["outputs-both-on", "supplies-meet"]
TWO_SUPPLIES = {
    "sensors on two supplies": (PX + LS, [("P", "PX1, LS1.no"), ("P2", "PX2, LS2.no")], BOTH),
    "sensors on two supplies, and one switch": (
        PX + LS,
        [("P", "PX1, LS1.no"), ("P2", "PX2")],
        BOTH,
    ),
    "sensors on two supplies, and a selector switch": (
        PX + SELECTOR,
        [("P", "PX1, S1.hand"), ("P2", "PX2, S1.auto")],
        [],
    ),
    "a selector switch on two supplies": (SELECTOR, [("P", "S1.hand"), ("P2", "S1.auto")], []),
    "a sensor and a solid-state relay on two supplies": (
        PX + SSR + LS,
        [("P", "PX1, LS1.no"), ("P2", "S1, LS2.no")],
        ["supplies-meet"],
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", TWO_SUPPLIES)
def test_outputs_and_contacts_that_join_two_supplies_get_a_warning(
    tmp_path: Path, name: str, step: int
) -> None:
    devices, lines, expected = TWO_SUPPLIES[name]
    for end, after in (("load(R1)", ""), ("feed(TB[1])", "with power(TB[1]): load(R1)\n")):
        lands = [f"with power({s}), wire({way}): {end}\n" for s, way in lines]
        text = drawing(R1 + devices + TB, "".join(lands[::step]) + after)
        built = build_text(tmp_path, text, "panel.py")[1]
        found = [f.code for f in built.findings if f.code in (*ANSWERS, "supplies-meet")]
        assert sorted(found) == expected
        # Each row keeps its wire.
        last = {way.split(", ")[-1].split(".")[0] for _, way in lines}
        place = "TB:1" if after else "R1:A1"
        starts = {str(w.start).split(":")[0] for w in built.wires if str(w.end) == place}
        assert starts == last


@pytest.mark.parametrize("two", ["LT2", "LS1.no"])
def test_a_loop_transmitter_shares_no_terminal(tmp_path: Path, two: str) -> None:
    """The currents of two 4-20 mA loops add up, and a switch beside one shorts it."""
    sheet = rows("LT1", two, "feed(TB[1])") + "with power(TB[1]): load(R1)\n"
    for text in (sheet, rows(f"Or(And(LT1, TB[1]), And({two}, TB[1]))", "LS2.no").split("\n")[0]):
        built = build_text(tmp_path, drawing(R1 + TB + LOOPS + LS, text), "panel.py")[1]
        assert answer(built) == "rows-joined"


# Two rows from two supplies, or from two lines of one supply, each with a contact, and the
# findings at a coil and at a terminal.
TWO_LINES_MEET = {
    "switches on two supplies": (LS, "P:LS1.no", "P2:LS2.no", [["supplies-meet"]] * 2),
    "switches on two lines": (LS, "L1:LS1.no", "L2:LS2.no", [["short-when-closed"]] * 2),
    "solid-state relays on two supplies": (SSR, "P:S1", "P2:S2", [["supplies-meet"]] * 2),
    "a PNP sensor and an NPN sensor": (
        PX.splitlines()[0] + "\n" + NPN.splitlines()[1] + "\n" + LS,
        "P:PX1, LS1.no",
        "N1:PX2, LS2.no",
        [["outputs-both-on", "short-when-closed"]] * 2,
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", TWO_LINES_MEET)
def test_rows_from_two_supplies_get_one_answer_at_a_coil_and_at_a_terminal(
    tmp_path: Path, name: str, step: int
) -> None:
    devices, one, two, expected = TWO_LINES_MEET[name]
    pairs = [way.split(":") for way in (one, two)[::step]]
    answers = []
    for end, after in (("load(R1)", ""), ("feed(TB[1])", "with power(TB[1]): load(R1)\n")):
        sheet = "".join(f"with power({rail}), wire({part}): {end}\n" for rail, part in pairs)
        text = three_lines(drawing(R1 + TB + devices, sheet + after))
        built = build_text(tmp_path, text, "panel.py")[1]
        answers.append(
            [
                f.code
                for f in built.findings
                if f.code in (*ANSWERS, "short-when-closed", "supplies-meet")
            ]
        )
    assert answers == expected


# PX2 reaches TB:1 on a wire of the `Or`, and not on a row that lands there.
IN_AN_OR = {
    "a terminal in one branch": "with power(P), wire(Or(And(LS1.no, TB[1]), PX2)): load(R1)\n",
    "a switch after the branches": "with power(P), wire(Or(And(LS1.no, TB[1]), PX2), LS2.no): load(R1)\n",
    "a terminal in each branch": (
        "with power(P), wire(Or(And(LS1.no, TB[1]), And(PX2, TB[2]))): load(R1)\n"
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", IN_AN_OR)
def test_a_sensor_in_the_branch_of_an_or_counts_at_the_terminal(
    tmp_path: Path, name: str, step: int
) -> None:
    sheet = [IN_AN_OR[name], "with power(P), wire(PX3): feed(TB[1])\n"]
    devices = R1 + PX + PX.splitlines()[0].replace("PX1", "PX3") + "\n" + LS + TB
    text = drawing(devices, "".join(sheet[::step]))
    assert answer(build_text(tmp_path, text, "panel.py")[1]) == "rows-joined"


# ── one sensor, and solid-state relays ──────────────────────────────────


@pytest.mark.parametrize("step", [1, -1])
def test_one_sensor_through_two_switches_may_meet_a_third_switch(tmp_path: Path, step: int) -> None:
    lands = [
        "with power(X), wire(LS1.no): feed(TB[1])\n",
        "with power(X), wire(LS2.no): feed(TB[1])\n",
        "with power(P), wire(LS3.no): feed(TB[1])\n",
    ]
    sheet = "with power(P), wire(PX1) as X: load(R2)\n" + "".join(lands[::step])
    text = drawing(R1 + R2 + PX + LS + TB, sheet + "with power(TB[1]): load(R1)\n")
    assert answer(build_text(tmp_path, text, "panel.py")[1]) == "paths-meet"


# Four solid-state relays turn a motor either way, as two contactors do. Q1 and Q2 are on for
# forward, and Q3 and Q4 for reverse.
HALVES = [
    "with power(L1), wire(Q1) as T1: ...\nwith power(L2), wire(Q2) as T2: ...\n"
    "with power(T1, T2, L3): load(M1)\n"
    "with power(P), wire(S1.fwd):\n    load(Q1)\n    load(Q2)\n",
    "with power(L2), wire(Q3) as U1: ...\nwith power(L1), wire(Q4) as U2: ...\n"
    "with power(U1, U2, L3): load(M1)\n"
    "with power(P), wire(S1.rev):\n    load(Q3)\n    load(Q4)\n",
]


@pytest.mark.parametrize("step", [1, -1])
def test_solid_state_relays_may_reverse_a_motor(tmp_path: Path, step: int) -> None:
    devices = (
        'S1 = Selector("S1", positions="FWD OFF REV", contacts="FWD REV")\n'
        + "".join(f'Q{n} = SolidStateRelay("Q{n}").pin(Return, N1)\n' for n in range(1, 5))
        + 'M1 = Motor("M1").pin(Earth, PE)\n'
    )
    text = three_lines(drawing(devices, "".join(HALVES[::step])))
    built = build_text(tmp_path, text, "panel.py")[1]
    assert answer(built) == ""
    ends = {(str(w.start), str(w.end)) for w in built.wires}
    assert {("Q1:2", "M1:T1"), ("Q2:2", "M1:T2"), ("Q3:2", "M1:T1"), ("Q4:2", "M1:T2")} <= ends


# ── the size of the search ──────────────────────────────────────────────

PAIRED = range(1, 13)


@pytest.mark.parametrize("place", ["load(R1)", "feed(TB[1])"])
def test_pairs_of_switches_in_series_do_not_multiply_the_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    """Twelve pairs in series make 4,096 ways to the sensor. The search follows 64 at a node."""
    switches = "".join(f'A{n}, B{n} = LimitSwitch("A{n}"), LimitSwitch("B{n}")\n' for n in PAIRED)
    pairs = ", ".join(f"Or(A{n}.no, B{n}.no)" for n in PAIRED)
    text = drawing(R1 + PX + TB + switches, rows(f"PX1, {pairs}", "PX2", place))
    steps = 0

    def step(heap: list[Any]) -> Any:
        nonlocal steps
        steps += 1
        return heappop(heap)

    monkeypatch.setattr(ferrule.feeders, "heappop", step)
    _, built = build_text(tmp_path, text, "panel.py")
    assert "outputs-both-on" in {f.code for f in built.findings}
    assert 0 < steps < 4000


ORDERS = {name: drawing(*case[:2]) for name, case in ONE_BY_ONE.items()}
ORDERS |= {f"{pair}, a terminal": at(pair, "a terminal") for pair in PAIRS}


@pytest.mark.parametrize("name", ORDERS)
def test_the_order_of_the_rows_changes_nothing(tmp_path: Path, name: str) -> None:
    for seed in (1, 2):
        forward, mixed = shuffled(tmp_path, ORDERS[name], seed)
        assert mixed == forward
