"""One circuit gets one answer, however it is written and wherever its two ways to the motor meet.

Each circuit has two ways from the lines to a motor. They meet at terminals, at an overload, past
the overload, or at the motor. Each way is written with rows or with `.pin()`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_build import build_text
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Contact, Load, Return, Through

POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))

class Protected(Contactor):
    poles = Through(*POLES, symbol="power_contact", default=True, protects="breaker")

class Tripping(Contactor):
    moves = {"coil": ("poles", "aux"), "poles": ("trip",)}
    trip = Contact(nc=("95", "96"))

class Faulting(SoftStarter):
    moves = {"poles": ("run",)}

class Meter(Device):
    poles = Through(*POLES, default=True)
    supply = Load("A1", Return("A2"), symbol="box")

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    TB = Strip("TB", T=Terminals(12, wires=6))
    M1 = Motor("M1").pin(Earth, PE)
"""
DRIVE = 'V1 = Drive("V1", volts_in="480vac", volts_out="480vac").pin(Earth, PE)'
DEVICES = {
    **{tag: f'{tag} = Contactor("{tag}").spare("coil")' for tag in ("B", "F", "K", "R")},
    **{tag: f'{tag} = Overload("{tag}").spare("95", "96", "97", "98")' for tag in ("OL1", "OL2")},
    **{tag: f'{tag} = Protected("{tag}").spare("coil")' for tag in ("PC1", "PC2")},
    **{tag: f'{tag} = Tripping("{tag}").spare("coil", "trip")' for tag in ("TC1", "TC2")},
    "SS": 'SS = SoftStarter("SS").spare("A1", "A2", "ST", "Run")',
    "FS": 'FS = Faulting("FS").spare("A1", "A2", "ST", "Run")',
    "PM": 'PM = Meter("PM").spare("A1", "A2")',
    "DS": 'DS = Disconnect("DS")',
    "CB": 'CB = Breaker("CB", poles=3)',
    "FD": 'FD = FusedDisconnect("FD")',
    "V1": DRIVE,
}
BY_NUMBER = ("DS", "CB", "FD")
LINES = ("L1", "L2", "L3")
TURNED = LINES[::-1]
X = ("X1", "X2", "X3")
OUTPUT = ('V1["U/T1"]', 'V1["V/T2"]', 'V1["W/T3"]')
FEED_V1 = "    with power(L1, L2, L3): load(V1)\n"


def ahead(*tags: str) -> str:
    """Return a row from the lines through *tags* to the points X1, X2 and X3."""
    through = ", ".join(f"{tag}.poles" for tag in tags)
    return f"    with power(L1, L2, L3), wire({through}) as (X1, X2, X3): ...\n"


# F and R turn the motor either way, ahead of the points X1, X2 and X3.
PAIR_AHEAD = (
    ahead("F")
    + "    with power(L3, L2, L1): feed(R.poles)\n"
    + '@R.pin({"2T1": X1, "4T2": X2, "6T3": X3})\n'
)

Way = tuple[tuple[str, ...], str]
"""Where a way starts, and the tags of the devices on it."""

# Each circuit: the rows ahead, the two ways, and the answer.
CIRCUITS: dict[str, tuple[str, Way, Way, str]] = {
    "a soft starter and its bypass": ("", (LINES, "SS"), (LINES, "B"), ""),
    "a line contactor ahead of the soft starter": ("", (LINES, "K SS"), (LINES, "B"), ""),
    "a line contactor ahead of both": (ahead("K"), (X, "SS"), (X, "B"), ""),
    "a breaker ahead of both": (ahead("CB"), (X, "SS"), (X, "B"), ""),
    "a disconnect and a line contactor ahead": (ahead("DS", "K"), (X, "SS"), (X, "B"), ""),
    "a breaker ahead of each": ("", (LINES, "CB SS"), (LINES, "FD B"), ""),
    "a reversing pair ahead of both": (PAIR_AHEAD, (X, "SS"), (X, "B"), ""),
    "a reversing pair ahead of the soft starter": (
        PAIR_AHEAD,
        (X, "SS"),
        (LINES, "B"),
        "warning",
    ),
    "a contactor that turns the motor the other way": (
        "",
        (LINES, "SS"),
        (TURNED, "B"),
        "warning",
    ),
    "two contactors": ("", (LINES, "F"), (LINES, "B"), "warning"),
    "a drive with an output contactor": (FEED_V1, (OUTPUT, "K"), (LINES, "B"), "warning"),
    "a soft starter with a fault contact": ("", (LINES, "FS"), (LINES, "B"), ""),
    "contactors that protect the motor": ("", (LINES, "PC1"), (TURNED, "PC2"), "warning"),
    "one contactor that protects the motor": ("", (LINES, "PC1"), (LINES, "B"), "warning"),
    "contactors with a trip contact": ("", (LINES, "TC1"), (TURNED, "TC2"), "warning"),
}
# Ways that nothing opens, or that a part opens that is no contactor. A contactor may not meet
# them at a terminal or at an overload.
NO_STARTER: dict[str, tuple[str, Way, Way, str]] = {
    "a power meter": ("", (LINES, "PM"), (LINES, "B"), "error"),
    "a drive": (FEED_V1, (OUTPUT, ""), (LINES, "B"), "error"),
    "a drive beside a soft starter": (FEED_V1, (OUTPUT, ""), (LINES, "SS"), "error"),
}


def pins(tag: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the line pins and the load pins of *tag*."""
    if tag in BY_NUMBER:
        return ("1", "3", "5"), ("2", "4", "6")
    return ("1L1", "3L2", "5L3"), ("2T1", "4T2", "6T3")


def at(tag: str, names: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(f'{tag}["{name}"]' for name in names)


Place = tuple[str, tuple[str, ...]]
"""How a row ends at a place, and the pins of the place."""
TERMINALS: Place = ("feed(TB[1, 2, 3])", ("TB[1]", "TB[2]", "TB[3]"))
AHEAD_OF_OL: Place = ("feed(OL1.poles)", at("OL1", pins("OL1")[0]))
MOTOR: Place = ("load(M1)", at("M1", ("T1", "T2", "T3")))
FROM_OL = "    with power(OL1.poles): load(M1)\n"
# Where each of the two ways ends, and the row from there to the motor.
PLACES: dict[str, tuple[Place, Place, str]] = {
    "terminals": (TERMINALS, TERMINALS, "    with power(TB[1, 2, 3]): load(M1)\n"),
    "an overload": (AHEAD_OF_OL, AHEAD_OF_OL, FROM_OL),
    "past an overload": (AHEAD_OF_OL, MOTOR, FROM_OL),
    "past an overload, the other way round": (MOTOR, AHEAD_OF_OL, FROM_OL),
    "the motor": (MOTOR, MOTOR, ""),
}
# Which of the two ways `.pin()` writes.
WRITTEN = {"rows": (False, False), "one .pin()": (True, False), "the other .pin()": (False, True)}


def written(way: Way, place: Place, by_pin: bool) -> str:
    """Return *way* to *place*, as a row or as `.pin()` calls. An `@` marks a call."""
    start, tags = way[0], way[1].split()
    end, ends = place
    if not by_pin or not tags:
        through = f", wire({', '.join(f'{tag}.poles' for tag in tags)})" if tags else ""
        return f"    with power({', '.join(start)}){through}: {end}\n"
    text = ""
    for tag in tags:
        line, load = pins(tag)
        text += pinned(tag, line, start)
        start = at(tag, load)
    return text + pinned(tags[-1], pins(tags[-1])[1], ends)


def pinned(tag: str, names: tuple[str, ...], points: tuple[str, ...]) -> str:
    pairs = ", ".join(f'"{name}": {point}' for name, point in zip(names, points, strict=True))
    return f"@{tag}.pin({{{pairs}}})\n"


def drawing(
    circuit: tuple[str, Way, Way, str], place: tuple[Place, Place, str], by_pin: tuple[bool, bool]
) -> str:
    """Return the drawing file of *circuit*. The `.pin()` calls come after the sheet."""
    before, one, two, _ = circuit
    first, second, after = place
    ways = written(one, first, by_pin[0]) + written(two, second, by_pin[1])
    if after == FROM_OL and "feed(OL1.poles)" not in ways:
        # A row starts only at an overload that a row feeds.
        after = pinned("OL1", pins("OL1")[1], MOTOR[1])
    body = before + ways + after
    rows = [line for line in body.splitlines() if not line.startswith("@")]
    calls = [line[1:] for line in body.splitlines() if line.startswith("@")]
    used = [text for tag, text in DEVICES.items() if f"{tag}." in body or f"{tag}[" in body]
    if "load(V1)" in body and DRIVE not in used:
        used.append(DRIVE)
    sheet = ['with Sheet("S"):', *rows]
    return HEAD + "\n".join([*(f"    {text}" for text in used), *sheet, *calls]) + "\n"


ERRORS = ("rows-joined", "contact-twice", "bypassed")


def answers(built: BuiltProject) -> list[Finding]:
    """Return the findings of *built* on the two ways that meet.

    The warning about the reversing pair F and R ahead of them is left out.
    """
    codes = (*ERRORS, "contactors-both-on")
    return [f for f in built.findings if f.code in codes and "F and R feed" not in f.problem]


def answer(built: BuiltProject) -> str:
    """Return the worst level of `answers`, or "" when there is none."""
    levels = {f.level for f in answers(built)}
    return next((level for level in ("error", "warning") if level in levels), "")


@pytest.mark.parametrize(("circuit", "place", "by_pin"), cross(CIRCUITS, PLACES, WRITTEN))
def test_a_circuit_has_one_answer(
    tmp_path: Path,
    circuit: tuple[str, Way, Way, str],
    place: tuple[Place, Place, str],
    by_pin: tuple[bool, bool],
) -> None:
    path, built = build_text(tmp_path, drawing(circuit, place, by_pin), "panel.py")
    assert answer(built) == circuit[-1], [str(f) for f in answers(built)]
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        again = ferrule.build(other)
        assert {f.message for f in answers(again)} == {f.message for f in answers(built)}


@pytest.mark.parametrize("place", ["terminals", "an overload"])
@pytest.mark.parametrize("circuit", NO_STARTER.values(), ids=NO_STARTER)
def test_a_contactor_beside_a_part_that_is_no_starter(
    tmp_path: Path, circuit: tuple[str, Way, Way, str], place: str
) -> None:
    text = drawing(circuit, PLACES[place], WRITTEN["rows"])
    _, built = build_text(tmp_path, text, "panel.py")
    assert answer(built) == "error"


def test_a_bypass_of_a_soft_starter_keeps_every_wire(tmp_path: Path) -> None:
    circuit, place = CIRCUITS["a soft starter and its bypass"], PLACES["terminals"]
    _, built = build_text(tmp_path, drawing(circuit, place, WRITTEN["rows"]), "panel.py")
    ends = {(str(w.start), str(w.end).split(":")[0]) for w in built.wires}
    assert {(f"{tag}:{pin}", "TB") for tag in ("SS", "B") for pin in pins("B")[1]} <= ends


def test_the_warning_names_the_control_supply_of_the_soft_starter(tmp_path: Path) -> None:
    circuit = CIRCUITS["a contactor that turns the motor the other way"]
    text = drawing(circuit, PLACES["the motor"], WRITTEN["rows"])
    _, built = build_text(tmp_path, text, "panel.py")
    (found,) = answers(built)
    assert found.message == (
        "B and SS feed the same point. Make sure that they cannot be on at the same time."
    )
    assert found.hint == (
        "put an NC contact of SS in series with the coil of B and an NC contact of B in series "
        "with the control supply of SS"
    )
