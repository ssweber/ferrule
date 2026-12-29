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
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Attach, Contact, Load, Return, Through

POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))

class Protected(Contactor):
    poles = Through(*POLES, symbol="power_contact", default=True, protects="breaker")

class Tripping(Contactor):
    moves = {"coil": ("poles", "aux"), "poles": ("trip",)}
    trip = Contact(nc=("95", "96"))

class Combination(Contactor):
    breaker = Through(("L1", "X1"), ("L2", "X2"), ("L3", "X3"), symbol="breaker", protects="breaker")

class Heated(Contactor):
    moves = {"coil": ("poles", "aux"), "heaters": ("trip",)}
    heaters = Through(("H1", "H2"), ("H3", "H4"), ("H5", "H6"), symbol="overload_heater")
    trip = Contact(nc=("95", "96"))

class BreakerBlock(Device):
    parts_on_host = True
    breaker = Through(("Q1", "Q2"), ("Q3", "Q4"), ("Q5", "Q6"), symbol="breaker", protects="breaker")
    plug = Attach(kind="aux-front", plug=True)

class HeaterBlock(Device):
    parts_on_host = True
    moves = {"heaters": ("trip",)}
    heaters = Through(("H1", "H2"), ("H3", "H4"), ("H5", "H6"), symbol="overload_heater")
    trip = Contact(nc=("95", "96"))
    plug = Attach(kind="aux-front", plug=True)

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
    "CS": 'CS = Combination("CS").spare("coil")',
    "HS": 'HS = Heated("HS").spare("coil", "trip")',
    "BB": 'BB = Contactor("BB").mount(BreakerBlock()).spare("coil")',
    "HB": 'HB = Contactor("HB").mount(HeaterBlock()).spare("coil", "trip")',
    "SS": 'SS = SoftStarter("SS").spare("A1", "A2", "ST", "Run")',
    "FS": 'FS = Faulting("FS").spare("A1", "A2", "ST", "Run")',
    "PM": 'PM = Meter("PM").spare("A1", "A2")',
    "DS": 'DS = Disconnect("DS")',
    "MS": 'MS = Disconnect("MS", main=True)',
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
    "a disconnect ahead of a breaker beside a contactor": (
        ahead("MS"),
        (X, "CB"),
        (X, "B"),
        "error",
    ),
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
    "a breaker beside a contactor": ("", (LINES, "CB"), (LINES, "B"), "error"),
    "the lines beside a contactor": ("", (LINES, ""), (LINES, "B"), "error"),
    "a soft starter with an isolating contactor": ("", (LINES, "SS K"), (LINES, "B"), ""),
    "the same, with the bypass turned round": ("", (LINES, "SS K"), (TURNED, "B"), "warning"),
    "two soft starters": ("", (LINES, "SS"), (LINES, "FS"), "warning"),
    "two contactors in series beside one": ("", (LINES, "K F"), (LINES, "B"), "warning"),
    "a soft starter ahead of two contactors": (ahead("SS"), (X, "K"), (X, "B"), "warning"),
    "a drive with no output contactor": (FEED_V1, (OUTPUT, ""), (LINES, "B"), "error"),
    "a drive with no output contactor beside a soft starter": (
        FEED_V1,
        (OUTPUT, ""),
        (LINES, "SS"),
        "error",
    ),
}
# Ways that nothing opens, or that a part opens that is no contactor. A contactor may not meet
# them at an overload. The answer is the one at a terminal.
NO_STARTER: dict[str, tuple[str, Way, Way, str]] = {
    # The build can't tell the meter from a reactor. A contactor that bypasses a reactor is an
    # ordinary reduced-voltage starter, so neither one gets the error of a breaker beside a
    # contactor.
    "a power meter": ("", (LINES, "PM"), (LINES, "B"), ""),
    "a disconnect": ("", (LINES, "DS"), (LINES, "B"), ""),
    "a disconnect beside a soft starter": ("", (LINES, "DS"), (LINES, "SS"), ""),
    "a fused disconnect behind the same contactor": (ahead("K"), (X, "FD"), (X, "B"), "error"),
    "a line contactor ahead of a breaker beside a contactor": (
        ahead("K"),
        (X, "CB"),
        (X, "B"),
        "error",
    ),
    "a line contactor and a breaker that bypasses it too": (
        ahead("K"),
        (LINES, "CB"),
        (X, "B"),
        "",
    ),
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
    assert answer(built) == (circuit[-1] if place == "terminals" else "error")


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


BREAKER_AHEAD = (
    "    with power(L1, L2, L3), wire({0}.breaker) as (X1, X2, X3): ...\n"
    "    with power(X1, X2, X3), wire({0}.poles): feed(TB[1, 2, 3])\n",
    "    with power(TB[1, 2, 3]): load(M1)\n",
)
HEATERS_BEHIND = (
    "    with power(L1, L2, L3), wire({0}.poles): feed(TB[1, 2, 3])\n",
    "    with power(TB[1, 2, 3]), wire({0}.heaters): load(M1)\n",
)
OWN_PARTS = {
    "a breaker ahead of the poles": ("CS", *BREAKER_AHEAD),
    "a block with a breaker ahead of the poles": ("BB", *BREAKER_AHEAD),
    "heaters behind the poles": ("HS", *HEATERS_BEHIND),
    "a block with heaters behind the poles": ("HB", *HEATERS_BEHIND),
}


@pytest.mark.parametrize("second", ["power(L3, L2, L1), wire(B.poles)", "power(L3), wire(FU1)"])
@pytest.mark.parametrize("case", OWN_PARTS.values(), ids=OWN_PARTS)
def test_a_breaker_or_heaters_of_a_contactor_stay_closed(
    tmp_path: Path, case: tuple[str, str, str], second: str
) -> None:
    tag = case[0]
    one, after = (text.format(tag) for text in case[1:])
    beside = DEVICES["B"] if "B.poles" in second else 'FU1 = Fuse("FU1")'
    end = "feed(TB[1, 2, 3])" if "B.poles" in second else "feed(TB[1])"
    head = HEAD + f"    {DEVICES[tag]}\n    {beside}\n" + 'with Sheet("S"):\n'
    _, built = build_text(tmp_path, f"{head}{one}    with {second}: {end}\n{after}", "panel.py")
    assert answer(built) == ("warning" if "B.poles" in second else "error")


@pytest.mark.parametrize("starter", ["B", "SS"])
@pytest.mark.parametrize("switch", ["DS", "FD", "CB DS"])
@pytest.mark.parametrize("main", ["", "MS"])
def test_a_disconnect_may_bypass_a_starter_at_the_motor(
    tmp_path: Path, main: str, switch: str, starter: str
) -> None:
    # A person closes such a disconnect by hand, and the build can't see that it is open.
    start = X if main else LINES
    circuit = (ahead(main) if main else "", (start, switch), (start, starter), "")
    text = drawing(circuit, PLACES["the motor"], WRITTEN["rows"])
    assert answer(build_text(tmp_path, text, "panel.py")[1]) == ""


# ── a closed part from a line to the load side of a contactor ───────────

STARTER = """\
    F = Contactor("F").spare("coil")
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    FU1 = Fuse("FU1"){}
with Sheet("S"):
    with power(L1, L2, L3), wire(F.poles): feed(TB[1, 2, 3])
    with power(TB[1, 2, 3]), wire(OL1.poles): load(M1)
"""
LANDS = {
    "a terminal": "TB[1]",
    "the line side of the overload": 'OL1["1L1"]',
    "behind the overload": 'OL1["2T1"]',
    "the motor": 'M1["T1"]',
}


def fused(line: str, point: str, turned: bool = False) -> str:
    """Return a starter with the fuse FU1 from *line* to *point*, turned round when *turned*."""
    ends = (point, line) if turned else (line, point)
    return HEAD + STARTER.format('.pin("1", {}).pin("2", {})'.format(*ends))


@pytest.mark.parametrize("turned", [False, True], ids=["line on 1", "line on 2"])
@pytest.mark.parametrize("point", LANDS.values(), ids=LANDS)
@pytest.mark.parametrize("line", ["L1", "L3"])
def test_a_fuse_by_pin_keeps_the_load_side_live(
    tmp_path: Path, line: str, point: str, turned: bool
) -> None:
    path, built = build_text(tmp_path, fused(line, point, turned), "panel.py")
    (found,) = answers(built)
    assert (found.level, found.code) == ("error", "rows-joined")
    behind = point in (LANDS["behind the overload"], LANDS["the motor"])
    way = "FU1 and OL1.poles" if behind else "FU1"
    assert found.message == (
        f"{line} reaches F:2T1 through {way}. So the load side of F is live while F is open."
    )
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        assert [f.message for f in answers(ferrule.build(other))] == [found.message]


def test_the_error_shows_the_contactor_and_the_fuse(tmp_path: Path) -> None:
    text = fused("L3", 'OL1["2T1"]', turned=True)
    _, built = build_text(tmp_path, text, "panel.py")
    (found,) = answers(built)
    fuse, contactor = [text.splitlines()[frame.where.line - 1] for frame in found.frames]
    assert "FU1 = " in fuse
    assert "wire(F.poles)" in contactor
    assert found.hint == (
        "put a contactor in series with FU1, or connect FU1 to a point that F does not feed"
    )


@pytest.mark.parametrize("point", LANDS.values(), ids=LANDS)
@pytest.mark.parametrize("main", ["DS", "FD", "CB"])
def test_a_switch_ahead_of_both_hides_no_fuse(tmp_path: Path, main: str, point: str) -> None:
    text = fused("X3", point).replace("power(L1, L2, L3)", "power(X1, X2, X3)")
    calls = f'FU1.pin("1", X3).pin("2", {point})\n'
    text = text.replace(f'.pin("1", X3).pin("2", {point})', "")
    text = text.replace(
        'with Sheet("S"):\n', f'    {DEVICES[main]}\nwith Sheet("S"):\n{ahead(main)}'
    )
    _, built = build_text(tmp_path, text + calls, "panel.py")
    (found,) = answers(built)
    assert (found.level, found.code) == ("error", "rows-joined")
    behind = point in (LANDS["behind the overload"], LANDS["the motor"])
    way = f"{main}, FU1 and OL1.poles" if behind else f"{main} and FU1"
    assert found.message.startswith(f"L3 reaches F:2T1 through {way}. ")
    assert found.hint == (
        "put a contactor in series with FU1, or connect FU1 to a point that F does not feed"
    )


@pytest.mark.parametrize("line", ["L1", "L3"])
def test_the_same_fuse_in_a_row_is_an_error_once(tmp_path: Path, line: str) -> None:
    row = f"    with power({line}), wire(FU1): feed(TB[1])\n"
    _, built = build_text(tmp_path, HEAD + STARTER.format("") + row, "panel.py")
    (found,) = answers(built)
    assert (found.level, found.code) == ("error", "rows-joined")


# ── a drive, a relay and a reversing pair ───────────────────────────────


def test_the_error_names_the_way_to_the_output_of_the_drive(tmp_path: Path) -> None:
    text = drawing(
        CIRCUITS["a drive with no output contactor"], PLACES["the motor"], WRITTEN["rows"]
    )
    path, built = build_text(tmp_path, text, "panel.py")
    (found,) = answers(built)
    assert (found.level, found.code) == ("error", "rows-joined")
    assert found.message == (
        "L1 reaches V1:U/T1 through B. L2 reaches V1:V/T2 through B. L3 reaches V1:W/T3 through "
        "B. So the lines feed the output of V1 when B closes."
    )
    assert found.hint == ("put a contactor between the output of V1 and the point that B feeds")
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        assert [f.message for f in answers(ferrule.build(other))] == [found.message]


RELAY = """\
    F = {}
    DS = Disconnect("DS")
    CR1 = {}
with Sheet("S"):
    with power(L1, L2, L3), wire(DS.poles) as (X1, X2, X3), wire(F.poles): feed(TB[1, 2, 3])
    with power(TB[1, 2, 3]): load(M1)
"""


RELAY_AND_F = ('Contactor("F")', 'ControlRelay("CR1")')


@pytest.mark.parametrize("ends", [("13", "14"), ("14", "13")])
@pytest.mark.parametrize("point", ["TB[1]", 'M1["T1"]'])
@pytest.mark.parametrize(("line", "level"), [("L1", ""), ("L3", "warning"), ("X3", "warning")])
def test_a_relay_from_another_line_gets_the_warning(
    tmp_path: Path, line: str, level: str, point: str, ends: tuple[str, str]
) -> None:
    head = HEAD + RELAY.format(*(f'{kind}.spare("coil")' for kind in RELAY_AND_F))
    text = f'{head}CR1.pin("{ends[0]}", {line}).pin("{ends[1]}", {point})\n'
    path, built = build_text(tmp_path, text, "panel.py")
    assert answer(built) == level
    if level:
        (found,) = answers(built)
        assert found.message == (
            "CR1 and F feed the same point. Make sure that they cannot be on at the same time."
        )
        assert found.hint == (
            "put an NC contact of F in series with the coil of CR1 and an NC contact of CR1 in "
            "series with the coil of F"
        )
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        again = {f.message for f in answers(ferrule.build(other))}
        assert again == {f.message for f in answers(built)}


@pytest.mark.parametrize(("line", "code"), [("L1", None), ("L3", "short-when-closed")])
def test_a_solid_state_relay_beside_a_contactor_can_short_two_lines(
    tmp_path: Path, line: str, code: str | None
) -> None:
    """`contactors-both-on` would ask for an NC contact, and a solid-state relay has none."""
    relay = 'SolidStateRelay("CR1")\n    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")'
    supply = 'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
    text = HEAD.replace("PE = Rail", f"{supply}PE = Rail") + RELAY.format('Contactor("F")', relay)
    text += "    with power(P, ret=N), wire(LS1.no): load(F)\n"
    text += "    with power(P, ret=N), wire(LS2.no): load(CR1)\n"
    text += f'CR1.pin("1", {line}).pin("2", M1["T1"])\n'
    built = build_text(tmp_path, text, "panel.py")[1]
    found = [f.code for f in built.findings if "F" in f.message and "CR1" in f.message]
    assert found == ([code] if code else [])


def test_a_relay_and_a_contactor_that_lock_each_other_out_are_clean(tmp_path: Path) -> None:
    devices = ('Contactor("F", aux="NC")', 'ControlRelay("CR1", contacts="NO NC")')
    supply = 'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
    text = HEAD.replace("PE = Rail", f"{supply}PE = Rail") + RELAY.format(*devices)
    text += "    with power(P, ret=N), wire(F.aux.nc): load(CR1)\n"
    text += "    with power(P, ret=N), wire(CR1.contact[2].nc): load(F)\n"
    text += 'CR1.pin("13", L3).pin("14", TB[1])\n'
    assert answers(build_text(tmp_path, text, "panel.py")[1]) == []


# The two ways to the place ahead of F and R, and the pairs that get a warning.
AHEAD_OF_PAIR = {
    "two contactors": ("K1", "K2", ["F and R", "K1 and K2"]),
    "a soft starter and its bypass": ("SS", "K1", ["F and R"]),
}
# The place where the two ways meet, and the row from there to TB[1, 2, 3], where F and R start.
MEET_AT = {
    "terminals": ("TB[1, 2, 3]", "", ""),
    "an overload": ("OL1.poles", DEVICES["OL1"], "with power(OL1.poles): feed(TB[1, 2, 3])"),
    "an isolator between": (
        "TB[4, 5, 6]",
        DEVICES["DS"],
        "with power(TB[4, 5, 6]), wire(DS.poles): feed(TB[1, 2, 3])",
    ),
}


def answers_of_pair(built: BuiltProject) -> list[Finding]:
    """Return the findings of `answers`, with the warning about F and R."""
    return [f for f in built.findings if f.code in (*ERRORS, "contactors-both-on")]


def ahead_of_pair(ways: tuple[str, str], meet: tuple[str, str, str], more: str = "") -> str:
    """Return a drawing where the two *ways* meet at *meet*, with F and R from there to the motor."""
    place, device, row = meet
    tags = [tag for tag in (*ways, "F", "R") if tag != "SS"]
    devices = [f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags]
    devices += [DEVICES["SS"]] if "SS" in ways else []
    rows = [f"with power(L1, L2, L3), wire({tag}.poles): feed({place})" for tag in ways]
    rows += [row or "...", "with power(TB[1, 2, 3]), wire(F.poles): load(M1)"]
    rows += ["with power(TB[3, 2, 1]), wire(R.poles): load(M1)"]
    lines = [*devices, device or "...", more or "..."]
    body = [*(f"    {x}" for x in lines), 'with Sheet("S"):', *(f"    {x}" for x in rows)]
    return HEAD + "\n".join(body) + "\n"


@pytest.mark.parametrize("meet", MEET_AT.values(), ids=MEET_AT)
@pytest.mark.parametrize("case", AHEAD_OF_PAIR.values(), ids=AHEAD_OF_PAIR)
def test_two_starters_may_meet_ahead_of_a_reversing_pair(
    tmp_path: Path, case: tuple[str, str, list[str]], meet: tuple[str, str, str]
) -> None:
    one, two, pairs = case
    path, built = build_text(tmp_path, ahead_of_pair((one, two), meet), "panel.py")
    for each in (built, ferrule.build(reverse(ferrule.record(path)))):
        assert sorted(f.message.split(" feed")[0] for f in answers_of_pair(each)) == pairs
        assert {f.code for f in answers_of_pair(each)} == {"contactors-both-on"}


@pytest.mark.parametrize("case", AHEAD_OF_PAIR.values(), ids=AHEAD_OF_PAIR)
@pytest.mark.parametrize("place", ["TB[7, 8, 9]", "OL1.poles"])
def test_an_isolator_may_stand_behind_the_reversing_pair(
    tmp_path: Path, place: str, case: tuple[str, str, list[str]]
) -> None:
    one, two, pairs = case
    more = "; ".join(DEVICES[tag] for tag in ("DS", "OL1") if f"{tag}." in f"DS.{place}")
    text = ahead_of_pair((one, two), MEET_AT["terminals"], more)
    text = text.replace("load(M1)", f"feed({place})")
    text += f"    with power({place}), wire(DS.poles): load(M1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    for each in (built, ferrule.build(reverse(ferrule.record(path)))):
        assert sorted(f.message.split(" feed")[0] for f in answers_of_pair(each)) == pairs
        assert {f.code for f in answers_of_pair(each)} == {"contactors-both-on"}


def test_a_contactor_behind_the_isolator_of_a_pair_is_still_an_error(tmp_path: Path) -> None:
    # Nothing warns that B and F feed one motor, because an isolator stands between them.
    text = ahead_of_pair(("K1", "K2"), MEET_AT["terminals"], f"{DEVICES['DS']}; {DEVICES['B']}")
    text = text.replace("load(M1)", "feed(TB[7, 8, 9])")
    text += "    with power(TB[7, 8, 9]), wire(DS.poles): load(M1)\n"
    text += "    with power(L1, L2, L3), wire(B.poles): load(M1)\n"
    assert answer(build_text(tmp_path, text, "panel.py")[1]) == "error"


def test_a_soft_starter_for_two_motors_keeps_the_warnings(tmp_path: Path) -> None:
    devices, rows, _ = RIGHT["a soft starter for two motors"]
    lines = [*(f"    {x}" for x in devices), 'with Sheet("S"):', *(f"    {x}" for x in rows)]
    text = RIGHT_HEAD + MOTOR_1 + "\n".join(lines) + "\n"
    _, built = build_text(tmp_path, text, "panel.py")
    assert sorted(f.message.split(" feed")[0] for f in answers(built)) == ["B1 and K1", "B2 and K2"]


@pytest.mark.parametrize("last", ["DS", "R"])
def test_a_fuse_ahead_of_an_isolator_keeps_the_load_side_live(tmp_path: Path, last: str) -> None:
    devices = [DEVICES["F"], DEVICES[last], 'FU1 = Fuse("FU1")']
    text = HEAD + "".join(f"    {x}\n" for x in devices) + 'with Sheet("S"):\n'
    text += "    with power(L1, L2, L3), wire(F.poles): feed(TB[1, 2, 3])\n"
    text += f"    with power(TB[1, 2, 3]), wire({last}.poles): load(M1)\n"
    text += 'FU1.pin("1", L3).pin("2", TB[1])\n'
    (found,) = [f for f in answers(build_text(tmp_path, text, "panel.py")[1]) if f.level == "error"]
    assert found.message.startswith("L3 reaches F:2T1 through FU1. ")


def test_a_fuse_behind_a_reversing_pair_is_still_an_error(tmp_path: Path) -> None:
    fuse = 'FU1 = Fuse("FU1").pin("1", L3).pin("2", M1["T1"])'
    text = ahead_of_pair(("K1", "K2"), MEET_AT["terminals"], fuse)
    assert answer(build_text(tmp_path, text, "panel.py")[1]) == "error"


# ── a class of a soft starter that doesn't say so ───────────────────────

PLAIN = """\
class Soft(Device):
    moves = {"poles": ("fault",)}
    supply = Load("A1", Return("A2"), symbol="box")
    poles = Through(*POLES, default=True)
    fault = Contact(no=("95", "96"))

L1, L2, L3 = """
SAYS = ". If OS is a soft starter, write `soft_starter = True` in the class Soft"


@pytest.mark.parametrize("place", ["the motor", "terminals"])
def test_the_hint_says_how_a_class_becomes_a_soft_starter(tmp_path: Path, place: str) -> None:
    text = drawing(CIRCUITS["a soft starter and its bypass"], PLACES[place], WRITTEN["rows"])
    text = text.replace(DEVICES["SS"], 'OS = Soft("OS").spare("A1", "A2", "95", "96")')
    text = text.replace("SS.poles", "OS.poles").replace("L1, L2, L3 = ", PLAIN, 1)
    _, built = build_text(tmp_path, text, "panel.py")
    hints = [str(f.hint) for f in answers(built)]
    assert hints and all(hint.endswith(SAYS) for hint in hints)
    fixed = text.replace("class Soft(Device):", "class Soft(Device):\n    soft_starter = True")
    assert answers(build_text(tmp_path, fixed, "panel.py")[1]) == []


def test_the_hint_for_an_overload_has_no_soft_starter(tmp_path: Path) -> None:
    text = HEAD + f"    {DEVICES['B']}\n    {DEVICES['OL1']}\n" + 'with Sheet("S"):\n'
    text += "".join(
        f"    with power(L1, L2, L3), wire({tag}.poles): load(M1)\n" for tag in ("B", "OL1")
    )
    (found,) = answers(build_text(tmp_path, text, "panel.py")[1])
    assert "soft" not in str(found.hint)


# ── right drawings ──────────────────────────────────────────────────────

MOTOR_1 = '    M1 = Motor("M1").pin(Earth, PE)\n'
RIGHT_HEAD = (
    HEAD.replace(MOTOR_1, "")
    .replace(
        "\nL1, L2, L3 = ",
        """
class AutoTransformer(Device):
    line = Transform("H1", "H2", "H3", default=True)
    tap = Source("X1", "X2", "X3")

class Battery(Device):
    pos = Source("+")
    neg = Source("-", minus=True)

class OnePole(Device):
    contactor = True
    coil = Load("A1", Return("A2"), symbol="coil")
    poles = Through("1", "2", default=True)

@dataclass(kw_only=True)
class BypassSwitch(Device):
    main: bool = Main()
    normal = Through(("1", "2"), ("3", "4"), ("5", "6"), symbol="disconnect")
    bypass = Through(("7", "8"), ("9", "10"), ("11", "12"), symbol="disconnect")

class SixLead(Device):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor")

class TwoSpeed(Device):
    slow = Load("1U", "1V", "1W", symbol="motor")
    fast = Load("2U", "2V", "2W", symbol="motor")

class Three(Device):
    load = Load("1", "2", "3", symbol="box", default=True)

L1, L2, L3 = """,
        1,
    )
    .replace("Return, Through", "Main, Return, Source, Through, Transform")
    .replace(
        "PE = Rail",
        'G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")\n'
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
        "PE = Rail",
    )
)
LAMP = 'H1 = PilotLight("H1")'
MOTOR_2 = 'M2 = Motor("M2").pin(Earth, PE)'
DRIVES = [f'{tag} = Drive("{tag}", volts_out="480vac").pin(Earth, PE)' for tag in ("V1", "V2")]
SIX_LEAD = 'M3 = SixLead("M3")'
IN_DELTA = "with power(L1, L2, L3), wire(SS.poles) as (u1, v1, w1): ..."
LEADS = 'M3.pin({"U1": u1, "V1": v1, "W1": w1, "U2": L2, "V2": L3, "W2": L1})'
ON_TERMINALS = 'H1.pin("X1", TB[1]).pin("X2", TB[2])'
TWO_POLES = [f'{tag} = Contactor("{tag}").spare("coil", "5L3", "6T3")' for tag in ("K", "B")]
BY_LINES = "with power(L1, L2, L3), wire({}): {}"
FROM_TB = "with power(TB[1, 2, 3]), wire({}): {}"
CB_3 = 'CB = Breaker("CB", poles=3)'
MONITOR = 'PM1 = MonitoringRelay("PM1").spare("11", "12", "14")'
TO_TB = [("1L1", "TB[1]"), ("3L2", "TB[2]"), ("5L3", "TB[3]")]


def contactors(*tags: str) -> list[str]:
    return [f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags]


def pin(tag: str, *pairs: tuple[str, str]) -> str:
    """Return the `.pin()` of *tag* that puts each named pin on its point."""
    return f"{tag}.pin({{{', '.join(f'{name!r}: {point}' for name, point in pairs)}}})"


def across(tag: str, points: str, onto: str = "2T1 4T2 6T3") -> list[tuple[str, str]]:
    """Return the pins *onto* with those of *tag* that *points* names."""
    return [(a, f'{tag}["{b}"]') for a, b in zip(onto.split(), points.split(), strict=True)]


# The devices, the rows and the `.pin()` calls of each drawing. No contactor in them is bypassed,
# although some have a live wire on both sides while they are open.
RIGHT: dict[str, tuple[list[str], list[str], list[str]]] = {
    "a switch by hand that leads through the contactor or past it": (
        ['BS = BypassSwitch("BS")', *contactors("K")],
        [
            BY_LINES.format("BS.normal, K.poles", "load(M1)"),
            BY_LINES.format("BS.bypass", "load(M1)"),
        ],
        [],
    ),
    "an output contactor that the drive feeds from below": (
        [DRIVES[0], *contactors("K", "B")],
        ["with power(L1, L2, L3): load(V1)", BY_LINES.format("B.poles", "load(M1)")],
        [pin("K", *across("V1", "U/T1 V/T2 W/T3"), *across("M1", "T1 T2 T3", "1L1 3L2 5L3"))],
    ),
    "an autotransformer starter": (
        ['AT = AutoTransformer("AT")', *contactors("S2", "RUN")],
        [
            BY_LINES.format("S2.poles", "load(AT)"),
            'with power(AT["X1"], AT["X2"], AT["X3"]): load(M1)',
            BY_LINES.format("RUN.poles", "load(M1)"),
        ],
        [],
    ),
    "a contactor between a power supply and a battery": (
        [
            'PS1 = PowerSupply("PS1", volts_out="24vdc").pin({"L": L1, "N": L2}).pin(Earth, PE)',
            'BT = Battery("BT").pin("-", PS1["-"])',
            'FU1 = Fuse("FU1")',
            'LVD = OnePole("LVD").spare("A1", "A2")',
            LAMP,
        ],
        [
            'with power(PS1["+"], ret=PS1["-"]): load(H1)',
            'with power(BT["+"], ret=PS1["-"]), wire(FU1, LVD): load(H1)',
        ],
        [],
    ),
    "a contactor that ties two buses": (
        [
            'CB1 = Breaker("CB1", poles=3)',
            'CB2 = Breaker("CB2", poles=3)',
            *contactors("KT"),
            MOTOR_2,
        ],
        [
            BY_LINES.format("CB1.poles", "load(M1)"),
            "with power(G1, G2, G3), wire(CB2.poles): load(M2)",
        ],
        [pin("KT", *across("CB1", "2 4 6", "1L1 3L2 5L3"), *across("CB2", "2 4 6"))],
    ),
    "a generator contactor between two live supplies": (
        contactors("KG"),
        ["with power(L1, L2, L3): load(M1)"],
        [
            pin("KG", ("1L1", "L1"), ("3L2", "L2"), ("5L3", "L3")),
            pin("KG", ("2T1", "G1"), ("4T2", "G2"), ("6T3", "G3")),
        ],
    ),
    "a second contactor behind a transformer that a contactor switches": (
        ['AT = AutoTransformer("AT")', *contactors("KA", "KB")],
        [
            BY_LINES.format("KA.poles", "load(AT)"),
            'with power(AT["X1"], AT["X2"], AT["X3"]): load(M1)',
            "with power(G1, G2, G3), wire(KB.poles): load(M1)",
        ],
        [],
    ),
    "a star-delta starter": (
        [SIX_LEAD, *contactors("KM", "KD", "KS")],
        [
            "with power(L1, L2, L3), wire(KM.poles) as (u1, v1, w1): ...",
            "with power(L2, L3, L1), wire(KD.poles) as (u2, v2, w2): ...",
            "with power(u2, v2, w2): feed(KS.poles)",
        ],
        [
            'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
            'M3.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})',
        ],
    ),
    "a motor with two speeds": (
        ['M4 = TwoSpeed("M4")', *contactors("SLOW", "FAST")],
        [
            BY_LINES.format("SLOW.poles", "load(M4.slow)"),
            BY_LINES.format("FAST.poles", "load(M4.fast)"),
        ],
        [],
    ),
    "a soft starter inside the delta": (
        [SIX_LEAD, DEVICES["SS"]],
        [IN_DELTA],
        [LEADS],
    ),
    "a soft starter inside the delta with a bypass": (
        [SIX_LEAD, DEVICES["SS"], *contactors("B")],
        [IN_DELTA, "with power(L1, L2, L3): feed(B.poles)"],
        [LEADS, pin("B", ("2T1", "u1"), ("4T2", "v1"), ("6T3", "w1"))],
    ),
    "an overload behind each contactor": (
        [DEVICES["OL1"], DEVICES["OL2"], *contactors("F", "B")],
        [
            BY_LINES.format("F.poles, OL1.poles", "load(M1)"),
            BY_LINES.format("B.poles, OL2.poles", "load(M1)"),
        ],
        [],
    ),
    "a drive with an output contactor and a bypass": (
        [DRIVES[0], *contactors("K", "B")],
        [
            "with power(L1, L2, L3): load(V1)",
            'with power(V1["U/T1"], V1["V/T2"], V1["W/T3"]), wire(K.poles): load(M1)',
            BY_LINES.format("B.poles", "load(M1)"),
        ],
        [],
    ),
    "two contactors in a row behind a drive": (
        [DRIVES[0], *contactors("K", "B")],
        [
            "with power(L1, L2, L3): load(V1)",
            'with power(V1["U/T1"], V1["V/T2"], V1["W/T3"]), wire(K.poles, B.poles): load(M1)',
        ],
        [],
    ),
    "a drive for two motors": (
        [DRIVES[0], MOTOR_2, *contactors("K", "B")],
        [
            "with power(L1, L2, L3): load(V1)",
            'with power(V1["U/T1"], V1["V/T2"], V1["W/T3"]), wire(K.poles): load(M1)',
            'with power(V1["U/T1"], V1["V/T2"], V1["W/T3"]), wire(B.poles): load(M2)',
        ],
        [],
    ),
    "two drives for one motor": (
        [*DRIVES, *contactors("K", "B")],
        [
            "with power(L1, L2, L3): load(V1)",
            "with power(L1, L2, L3): load(V2)",
            'with power(V1["U/T1"], V1["V/T2"], V1["W/T3"]), wire(K.poles): load(M1)',
            'with power(V2["U/T1"], V2["V/T2"], V2["W/T3"]), wire(B.poles): load(M1)',
        ],
        [],
    ),
    "a soft starter for two motors": (
        [DEVICES["SS"], MOTOR_2, *contactors("K1", "K2", "B1", "B2")],
        [
            "with power(L1, L2, L3), wire(SS.poles) as (X1, X2, X3): ...",
            "with power(X1, X2, X3), wire(K1.poles): load(M1)",
            "with power(X1, X2, X3), wire(K2.poles): load(M2)",
            BY_LINES.format("B1.poles", "load(M1)"),
            BY_LINES.format("B2.poles", "load(M2)"),
        ],
        [],
    ),
    "a transfer between two supplies": (
        contactors("K", "B"),
        [
            BY_LINES.format("K.poles", "load(M1)"),
            "with power(G1, G2, G3), wire(B.poles): load(M1)",
        ],
        [],
    ),
    "contactors that turn a DC load either way": (
        [LAMP, *TWO_POLES],
        ["..."],
        [
            ON_TERMINALS,
            pin("B", ("1L1", "P"), ("2T1", "TB[1]"), ("3L2", "N"), ("4T2", "TB[2]")),
            pin("K", ("1L1", "P"), ("2T1", "TB[2]"), ("3L2", "N"), ("4T2", "TB[1]")),
        ],
    ),
    "the same, with the neutral on the load side": (
        [LAMP, *TWO_POLES],
        ["..."],
        [
            ON_TERMINALS,
            pin("B", ("1L1", "P"), ("2T1", "TB[1]"), ("3L2", "TB[2]"), ("4T2", "N")),
            pin("K", ("1L1", "P"), ("2T1", "TB[2]"), ("3L2", "TB[1]"), ("4T2", "N")),
        ],
    ),
    "a lamp with a contactor and a fuse on each side": (
        [LAMP, 'FU1 = Fuse("FU1")', 'FU2 = Fuse("FU2")', TWO_POLES[1]],
        [
            "with power(L1), wire(FU1): feed(TB[3])",
            "with power(L2), wire(FU2): feed(TB[4])",
        ],
        [
            ON_TERMINALS,
            pin("B", ("1L1", "TB[3]"), ("2T1", "TB[1]"), ("3L2", "TB[2]"), ("4T2", "TB[4]")),
        ],
    ),
    "capacitors behind a contactor of their own": (
        ['C1 = Three("C1")', *contactors("F", "KC")],
        [
            "with power(L1, L2, L3), wire(F.poles) as (X1, X2, X3): load(M1)",
            "with power(X1, X2, X3), wire(KC.poles): load(C1)",
        ],
        [],
    ),
    "two stages of heaters": (
        ['E1 = Three("E1")', 'E2 = Three("E2")', *contactors("K1", "K2")],
        [
            "with power(L1, L2, L3), wire(K1.poles) as (X1, X2, X3): load(E1)",
            "with power(X1, X2, X3), wire(K2.poles): load(E2)",
        ],
        [],
    ),
    "a phase monitor behind a contactor": (
        ['PM1 = MonitoringRelay("PM1").spare("11", "12", "14")', *contactors("F")],
        [
            "with power(L1, L2, L3), wire(F.poles) as (X1, X2, X3): load(M1)",
            "with power(X1, X2, X3): load(PM1)",
        ],
        [],
    ),
    "a contactor with its line on the load pins beside another one": (
        [CB_3, *contactors("K", "B")],
        [BY_LINES.format("B.poles", "load(M1)")],
        [
            pin("CB", ("1", "L1"), ("3", "L2"), ("5", "L3")),
            pin("K", *across("CB", "2 4 6"), *across("M1", "T1 T2 T3", "1L1 3L2 5L3")),
        ],
    ),
    "the same two, ahead of a reversing pair": (
        [CB_3, *contactors("K", "B", "F", "R")],
        [
            BY_LINES.format("B.poles", "feed(TB[1, 2, 3])"),
            "with power(TB[1, 2, 3]), wire(F.poles): load(M1)",
            "with power(TB[3, 2, 1]), wire(R.poles): load(M1)",
        ],
        [
            pin("CB", ("1", "L1"), ("3", "L2"), ("5", "L3")),
            pin("K", *across("CB", "2 4 6"), *TO_TB),
        ],
    ),
    "contactors that turn a load on two lines, with a fuse behind them": (
        [LAMP, 'FU2 = Fuse("FU2")', *TWO_POLES],
        ["with power(L2), wire(FU2): feed(TB[4])"],
        [
            ON_TERMINALS,
            pin("B", ("1L1", "L1"), ("2T1", "TB[1]"), ("3L2", "TB[2]"), ("4T2", "TB[4]")),
            pin("K", ("1L1", "L1"), ("2T1", "TB[2]"), ("3L2", "TB[1]"), ("4T2", "TB[4]")),
        ],
    ),
    "a star-delta starter behind a line contactor": (
        [SIX_LEAD, *contactors("K", "KM", "KD", "KS")],
        [
            "with power(L1, L2, L3), wire(K.poles) as (X1, X2, X3): ...",
            "with power(X1, X2, X3), wire(KM.poles) as (u1, v1, w1): ...",
            "with power(X2, X3, X1), wire(KD.poles) as (u2, v2, w2): ...",
            "with power(u2, v2, w2): feed(KS.poles)",
        ],
        [
            'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
            'M3.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})',
        ],
    ),
    "an autotransformer starter behind a line contactor": (
        ['AT = AutoTransformer("AT")', *contactors("K", "S2", "RUN")],
        [
            "with power(L1, L2, L3), wire(K.poles) as (X1, X2, X3): ...",
            "with power(X1, X2, X3), wire(S2.poles): load(AT)",
            'with power(AT["X1"], AT["X2"], AT["X3"]): load(M1)',
            "with power(X1, X2, X3), wire(RUN.poles): load(M1)",
        ],
        [],
    ),
    "an autotransformer starter with one line contactor": (
        ['AT = AutoTransformer("AT")', *contactors("K", "RUN")],
        [
            "with power(L1, L2, L3), wire(K.poles) as (X1, X2, X3): load(AT)",
            'with power(AT["X1"], AT["X2"], AT["X3"]): load(M1)',
            "with power(X1, X2, X3), wire(RUN.poles): load(M1)",
        ],
        [],
    ),
    "a bypass with its line on the load pins, and a monitor at the breaker": (
        [CB_3, MONITOR, DEVICES["SS"], *contactors("K", "KI")],
        [
            "with power(L1, L2, L3), wire(CB.poles) as (X1, X2, X3): load(PM1)",
            "with power(X1, X2, X3), wire(SS.poles): feed(TB[1, 2, 3])",
            FROM_TB.format("KI.poles", "load(M1)"),
        ],
        [pin("K", *across("CB", "2 4 6"), *TO_TB)],
    ),
    "the same, with a breaker for each way": (
        [CB_3, 'CB1 = Breaker("CB1", poles=3)', MONITOR, DEVICES["SS"], *contactors("K", "KI")],
        [
            BY_LINES.format("CB1.poles, SS.poles", "feed(TB[1, 2, 3])"),
            BY_LINES.format("CB.poles", "load(PM1)"),
            FROM_TB.format("KI.poles", "load(M1)"),
        ],
        [pin("K", *across("CB", "2 4 6"), *TO_TB)],
    ),
    "a reversing pair behind one breaker, one of them with its line on the load pins": (
        [CB_3, *contactors("F", "R")],
        [BY_LINES.format("CB.poles, F.poles", "load(M1)")],
        [pin("R", *across("CB", "6 4 2"), *across("M1", "T1 T2 T3", "1L1 3L2 5L3"))],
    ),
    "a soft starter inside the delta, and a bypass with its line on the load pins": (
        [CB_3, SIX_LEAD, DEVICES["SS"], *contactors("B")],
        [
            "with power(L1, L2, L3), wire(CB.poles) as (X1, X2, X3): ...",
            "with power(X1, X2, X3), wire(SS.poles) as (u1, v1, w1): ...",
        ],
        [
            'M3.pin({"U1": u1, "V1": v1, "W1": w1, "U2": X2, "V2": X3, "W2": X1})',
            pin("B", *across("CB", "2 4 6"), ("1L1", "u1"), ("3L2", "v1"), ("5L3", "w1")),
        ],
    ),
    "a contactor pole beside a pushbutton": (
        ['PB1 = Pushbutton("PB1", contacts="NO")', LAMP, 'KP = OnePole("KP").spare("A1", "A2")'],
        ["with power(L1, ret=L2), wire(PB1): load(H1)"],
        [pin("KP", ("1", "L1"), ("2", 'H1["X1"]'))],
    ),
    "two contactors in a row with a lamp between": (
        [LAMP, *contactors("F", "B")],
        ["with power(L1, L2, L3), wire(F.poles) as (X1, X2, X3), wire(B.poles): load(M1)"],
        [pin("H1", ("X1", "X1"), ("X2", "X2"))],
    ),
    "two contactors onto an overload, and a bypass by hand behind it": (
        ['OL1 = Overload("OL1").spare("trip")', 'DS = Disconnect("DS")', *contactors("K", "B")],
        [
            BY_LINES.format("K", "feed(OL1.poles)"),
            BY_LINES.format("B", "feed(OL1.poles)"),
            "with power(OL1.poles): load(M1)",
            BY_LINES.format("DS", "load(M1)"),
        ],
        [],
    ),
}


@pytest.mark.parametrize("case", RIGHT.values(), ids=RIGHT)
def test_a_right_drawing_gets_no_error(
    tmp_path: Path, case: tuple[list[str], list[str], list[str]]
) -> None:
    devices, rows, calls = case
    body = [*(f"    {x}" for x in devices), 'with Sheet("S"):', *(f"    {x}" for x in rows), *calls]
    text = "\n".join(body) + "\n"
    head = RIGHT_HEAD + (MOTOR_1 if "M1" in text else "")
    _, built = build_text(tmp_path, head + text, "panel.py")
    # A drawing with only `.pin()` calls has no row that feeds its terminals (`not-fed`).
    errors = [f for f in built.findings if f.level == "error" and f.code != "not-fed"]
    assert [f.message for f in errors] == []
