"""A row of two lines into a load that has one pin and one `Return` pin.

`with power(L1, L2), wire(CB2): load(X1)` builds what two rows build: the
first row names the two lines with `as (a, b)`, and the second one writes
the load in `power(a, ret=b)`. The page draws both lines up to one symbol.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from crossed import cross
from page_checks import package_faults
from ways import WAYS

import ferrule
from ferrule import symbols
from ferrule.built import BuiltProject
from ferrule.drawing import move
from ferrule.findings import Finding
from ferrule.flow import LEVEL
from ferrule.grid.cells import Glyph
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.grid.symbol import symbol
from ferrule.scene import Line, Rect

HEAD = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load, Through, Transform

class Led(Device):
    takes = {"volts": ("volts", "lamp")}
    lamp = Load("A1", Return("A2"), symbol="lamp", polarized=True)

class Cutout(Device):
    first = Through(("1", "2"), ("3", "4"), symbol="contact")
    second = Through(("5", "6"), ("7", "8"), symbol="contact")

class OwnMotor(Motor):
    windings = Load("U", "V", "W", symbol="motor_3ph")

class LabeledMotor(Motor):
    labels = {"T1": "U", "T2": "V", "T3": "W"}

class OwnSupply(PowerSupply):
    input = Transform("L1", "L2", "L3", symbol="power_supply", default=True)

class PowerFactor(Device):
    unit = Load("1", Return("2"), symbol="capacitor", default=True)

class Choke(Device):
    coil = Load("1", Return("2"), symbol="reactor", default=True)

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="240vac")
H, N = Rail.supply("H", neutral="N", volts="120vac")
P, M = Rail.supply("P", neutral="M", volts="24vdc")
PE = Rail.earth("PE")
with Location("Panel"):\
"""
DEVICES = """\
    CB2 = Breaker("CB2", poles=2, amps=15)
    TB = Strip("TB", T=Terminals([1, 2]))
    TS1 = Cutout("TS1")
    TS4 = Cutout("TS4").spare("second")
    TS2 = LimitSwitch("TS2")
    TS3 = LimitSwitch("TS3")
"""

HEATER = 'HeatingElement("X1", "Tank", volts="240vac", watts=1000)'
FAN = 'Motor("X1", "Fan", hp=0.5, phases=1, volts="230vac").pin(Earth, PE)'
AC = "power(L1, L2), wire(CB2)"

# The load, the header of the row, and the codes of the errors and the warnings.
PAIRS: dict[str, tuple[str, str, set[str]]] = {
    "a heater": (HEATER, AC, set()),
    "a supply": (
        'PowerSupply("X1", volts_in="240vac", volts_out="24vdc").pin(Earth, PE).spare("+", "-")',
        AC,
        set(),
    ),
    "a coil": ('Contactor("X1", volts="240vac").spare("poles")', AC, set()),
    "a lamp": ('PilotLight("X1", color="green", volts="240vac")', AC, set()),
    # Any two lines of a 240 V delta supply feed a 230 V load.
    "a 230 V motor on L1 and L2": (FAN, AC, set()),
    "a 230 V motor on L1 and L3": (FAN, "power(L1, L3), wire(CB2)", set()),
    "a 230 V motor on L2 and L3": (FAN, "power(L2, L3), wire(CB2)", set()),
    "terminals": (HEATER, "power(L1, L2), wire(CB2, TB[1, 2])", set()),
    "a contact in each line": (HEATER, "power(L1, L2), wire(CB2, TS4.first)", set()),
    "an Or of two lines": (
        HEATER,
        "power(L1, L2), wire(CB2, Or(TS1.first, TS1.second))",
        set(),
    ),
    "a capacitor": ('PowerFactor("X1")', AC, set()),
    "a reactor": ('Choke("X1")', AC, set()),
    "a DC pair": ('SolenoidValve("X1", volts="24vdc")', "power(P, M), wire(CB2)", set()),
    "a polarized load": ('Led("X1", volts="24vdc")', "power(P, M), wire(CB2)", set()),
    "a polarized load the wrong way round": (
        'Led("X1", volts="24vdc")',
        "power(M, P), wire(CB2)",
        {"polarity"},
    ),
    "a load of another voltage": (
        'HeatingElement("X1", volts="120vac")',
        AC,
        {"volts-mismatch"},
    ),
    "one line on both sides": (HEATER, "power(L1, L1), wire(CB2)", {"same-supply"}),
}
CLEAN = [name for name, (_, _, codes) in PAIRS.items() if not codes]


def build(tmp_path: Path, load: str, rows: str) -> BuiltProject:
    """Build a drawing of X1, which *load* declares, with *rows* on one sheet.

    The drawing declares only the devices that the rows name.
    """
    found = [(line, re.match(r"    (\w+) = \w+\(", line)) for line in DEVICES.splitlines()]
    head = [HEAD, *(line for line, name in found if name and name[1] in rows)]
    body = [f"    {row}" for row in rows.splitlines()]
    path = tmp_path / "panel.py"
    text = "\n".join([*head, f"    X1 = {load}", 'with Sheet("S"):', *body])
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def told(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.level != "info"]


def facts(built: BuiltProject) -> dict[str, Any]:
    """Return what *built* says of the circuit, without the lines of the file."""
    return {
        "points": {(p.id, tuple(sorted(map(str, p.pins)))) for p in built.points},
        "wires": {(w.start, w.end, w.number, w.color, w.gauge) for w in built.wires},
        "loads": built.loads,
        "motors": built.motors,
        "protections": [replace(p, source="") for p in built.protections],
        "findings": sorted((f.level, f.code, f.message, str(f.hint)) for f in built.findings),
    }


@pytest.mark.parametrize("name", PAIRS)
def test_one_row_builds_what_two_rows_build(name: str, tmp_path: Path) -> None:
    load, start, codes = PAIRS[name]
    one = build(tmp_path, load, f"with {start}: load(X1)")
    two = build(tmp_path, load, f"with {start} as (a, b): ...\nwith power(a, ret=b): load(X1)")
    assert {f.code for f in told(one)} == codes
    # The hint of `same-supply` names each keyword that the row has.
    other = facts(two)
    other["findings"] = [
        (*found, hint.replace("power() or ret=", "power()")) for *found, hint in other["findings"]
    ]
    assert facts(one) == other


def test_the_first_line_lands_on_the_pin_and_the_second_on_the_return(tmp_path: Path) -> None:
    built = build(tmp_path, HEATER, "with power(L1, L2): load(X1)")
    assert {(str(w.start), str(w.end)) for w in built.wires} == {("L1", "X1:1"), ("L2", "X1:2")}
    (load,) = built.loads
    assert load.volts is not None and load.volts.low == 240


def test_a_name_for_both_lines_starts_the_row(tmp_path: Path) -> None:
    rows = "with power(L1, L2), wire(CB2) as HEAT: ...\nwith power(HEAT): load(X1)"
    named = build(tmp_path, HEATER, rows)
    assert not told(named)
    assert facts(named) == facts(build(tmp_path, HEATER, f"with {AC}: load(X1)"))


def test_a_contact_in_one_line_goes_in_the_row_of_that_line(tmp_path: Path) -> None:
    rows = f"with {AC} as (a, b): ...\nwith power(a, ret=b), wire(Or(TS2.no, TS3.no)): load(X1)"
    assert not told(build(tmp_path, HEATER, rows))


OWN_ROW = (
    "put the part that takes 1 line in a row of its own, `with power(A), wire(...) as T: ...`, "
    "and start the rest from T and "
)
ONE_LINE = (
    "start the row from 1 line, `with power(A, ret=B), wire(...): load(...)`, or wire a part that "
    f"takes 2 lines. If the rest of the row needs both lines, {OWN_ROW}B. After another part, "
    "`as (A, B)` names the lines"
)
ONE_OF_THREE = (
    f"wire a part that takes 3 lines, or {OWN_ROW}the other lines. After another part, "
    "`as (A, B, C)` names the lines"
)
FEED_ONE = (
    "feed a part that takes 2 lines, or end a row of 1 line there, `with power(A): feed(...)`. "
    "After another part, `as (A, B)` names the lines"
)
BOTH_WAYS = (
    "start the row from 1 line and write the other side in ret=, or start it from the 2 lines "
    "that X1 is between"
)
SINGLE = (
    "start the row from 3 lines, or, for a single-phase load, declare "
    '{}("X1", ..., phases=1), which takes 1 line and a ret=, or 2 lines'
)
POLE = "takes 1 pole, and the row brings 2 lines"
TWO_PINS = "takes 1 line and a ret=, or 2 lines, and the row brings 3"
SHORT = "takes 3 lines, and the row brings 2 lines"
THREE_PHASE = 'Motor("X1").pin(Earth, PE)'
THREE_PHASE_IN = """PowerSupply("X1", phases=3).pin(Earth, PE).spare("+", "-")"""
TRANSFORMER = 'Transformer("X1", primary="240vac", secondary="24vac").spare("X1", "X2")'
BOTH = ("with power(L1, ret=L2): load(X1)", "with power(L1, L2): load(X1)")
NAMED = "with power(L1, L2), wire(CB2) as (A, B): ..."


@dataclass(frozen=True)
class Wrong:
    """A row with a mistake: the load, the row, the findings as (code, message, hint), and what a hint says to write.

    `follow` lists the rows that a person can write after reading the hint.
    `other` is the declaration that the hint writes with another `phases=`,
    and `rows` are the rows that it then takes.
    """

    load: str
    row: str
    told: tuple[tuple[str, str, str], ...]
    follow: tuple[str, ...] = ()
    other: str = ""
    rows: tuple[str, ...] = ()


def miscount(message: str, hint: str) -> tuple[tuple[str, str, str], ...]:
    return (("line-count", message, hint),)


WRONG = {
    "three lines": Wrong(
        HEATER, "with power(L1, L2, L3): load(X1)", miscount(TWO_PINS, BOTH_WAYS), BOTH
    ),
    "three lines to a single-phase motor": Wrong(
        FAN,
        "with power(L1, L2, L3): load(X1)",
        miscount(
            TWO_PINS,
            BOTH_WAYS + ', or, for a three-phase load, declare Motor("X1", ..., phases=3)',
        ),
        BOTH,
        FAN.replace("phases=1", "phases=3"),
        ("with power(L1, L2, L3): load(X1)",),
    ),
    "two lines and a ret=": Wrong(
        HEATER,
        "with power(L1, L2, ret=N): load(X1)",
        (
            (
                "ret-lines",
                "power() starts 2 lines, and ret= needs one",
                "remove ret=. The second line lands on the Return pin of a load with two pins. "
                "Connect the return of any other load with .pin(Return, point)",
            ),
        ),
        BOTH[1:],
    ),
    "a one-pole part with nothing before it": Wrong(
        HEATER,
        "with power(L1, L2), wire(TS2.no): load(X1)",
        miscount(POLE, ONE_LINE),
        (
            "with power(L1, ret=L2), wire(TS2.no): load(X1)",
            "with power(L1, L2), wire(TS4.first): load(X1)",
            "with power(L1), wire(TS2.no) as T: ...\nwith power(T, L2): load(X1)",
        ),
    ),
    "a one-pole part after a two-pole part": Wrong(
        HEATER,
        "with power(L1, L2), wire(CB2, TS2.no): load(X1)",
        miscount(POLE, ONE_LINE),
        (
            f"{NAMED}\nwith power(A, ret=B), wire(TS2.no): load(X1)",
            "with power(L1, L2), wire(CB2, TS4.first): load(X1)",
            f"{NAMED}\nwith power(A), wire(TS2.no) as T: ...\nwith power(T, B): load(X1)",
        ),
    ),
    "a one-pole part before a two-pole part": Wrong(
        HEATER,
        "with power(L1, L2), wire(TS2.no, CB2): load(X1)",
        miscount(POLE, ONE_LINE),
        ("with power(L1), wire(TS2.no) as T: ...\nwith power(T, L2), wire(CB2): load(X1)",),
    ),
    "two one-pole parts": Wrong(
        HEATER,
        "with power(L1, L2), wire(TS2.no, TS3.no): load(X1)",
        miscount(POLE, ONE_LINE),
        (
            "with power(L1, ret=L2), wire(TS2.no, TS3.no): load(X1)",
            "with power(L1), wire(TS2.no, TS3.no) as T: ...\nwith power(T, L2): load(X1)",
        ),
    ),
    "two one-pole parts in an Or": Wrong(
        HEATER,
        "with power(L1, L2), wire(CB2, Or(TS2.no, TS3.no)): load(X1)",
        miscount(POLE, ONE_LINE) * 2,
        (
            f"{NAMED}\nwith power(A), wire(Or(TS2.no, TS3.no)) as T: ...\nwith power(T, B): load(X1)",
        ),
    ),
    "a one-pole part before a load with no Return pin": Wrong(
        TRANSFORMER,
        "with power(L1, L2), wire(CB2, TS2.no): load(X1)",
        miscount(POLE, ONE_LINE),
        (f"{NAMED}\nwith power(A), wire(TS2.no) as T: ...\nwith power(T, B): load(X1)",),
    ),
    "a one-pole part before a three-phase motor": Wrong(
        THREE_PHASE,
        "with power(L1, L2, L3), wire(TS2.no): load(X1)",
        miscount(
            "takes 1 pole, and the row brings 3 lines",
            ONE_OF_THREE,
        ),
        ("with power(L1), wire(TS2.no) as T: ...\nwith power(T, L2, L3): load(X1)",),
    ),
    "a feed() to a one-pole part": Wrong(
        HEATER,
        "with power(L1, L2), wire(CB2): feed(TS2.no)\nwith power(TS2.no, ret=L2): load(X1)",
        miscount(POLE, FEED_ONE),
        (
            f"{NAMED}\nwith power(A): feed(TS2.no)\nwith power(TS2.no, B): load(X1)",
            "with power(L1, L2), wire(CB2): feed(TS4.first)\nwith power(TS4.first): load(X1)",
        ),
    ),
    "a three-phase motor on two lines": Wrong(
        THREE_PHASE,
        f"with {AC}: load(X1)",
        miscount(SHORT, SINGLE.format("Motor")),
        ("with power(L1, L2, L3): load(X1)",),
        THREE_PHASE.replace(")", ", phases=1)", 1),
        BOTH,
    ),
    "a three-phase motor on one line and a return": Wrong(
        THREE_PHASE,
        "with power(H, ret=N): load(X1)",
        miscount("takes 3 lines, and the row brings 1 line", SINGLE.format("Motor")),
        ("with power(L1, L2, L3): load(X1)",),
        THREE_PHASE.replace(")", ", phases=1)", 1),
        ("with power(H, ret=N): load(X1)",),
    ),
    "a three-phase supply on two lines": Wrong(
        THREE_PHASE_IN,
        f"with {AC}: load(X1)",
        miscount(SHORT, SINGLE.format("PowerSupply")),
        ("with power(L1, L2, L3): load(X1)",),
        THREE_PHASE_IN.replace("phases=3", "phases=1"),
        BOTH,
    ),
    # phases= changes nothing for these classes, so no hint writes it.
    "a motor with windings of its class": Wrong(
        'OwnMotor("X1").pin(Earth, PE)',
        f"with {AC}: load(X1)",
        miscount(SHORT, "start the row from 3 lines"),
        ("with power(L1, L2, L3): load(X1)",),
    ),
    "a motor with labels of its class": Wrong(
        'LabeledMotor("X1").pin(Earth, PE)',
        f"with {AC}: load(X1)",
        miscount(SHORT, "start the row from 3 lines"),
        ("with power(L1, L2, L3): load(X1)",),
    ),
    "a supply with an input of its class": Wrong(
        'OwnSupply("X1").pin(Earth, PE).spare("+", "-")',
        f"with {AC}: load(X1)",
        miscount(SHORT, "start the row from 3 lines"),
        ("with power(L1, L2, L3): load(X1)",),
    ),
    "a return that .pin() connects too": Wrong(
        HEATER + ".pin(Return, L3)",
        "with power(L1, L2): load(X1)",
        (("pin-two-points", "X1:2 is already on L2", ""),),
    ),
}
FOLLOWED = [
    pytest.param(load, rows, id=f"{name}: {rows}")
    for name, wrong in WRONG.items()
    for load, each in ((wrong.load, wrong.follow), (wrong.other, wrong.rows))
    for rows in each
]


@pytest.mark.parametrize("name", WRONG)
def test_the_message_of_a_wrong_row_says_what_to_write(name: str, tmp_path: Path) -> None:
    wrong = WRONG[name]
    found = [(f.code, f.message, str(f.hint)) for f in told(build(tmp_path, wrong.load, wrong.row))]
    assert [(code, message) for code, message, _ in found] == [x[:2] for x in wrong.told]
    for (_, _, hint), (_, _, wanted) in zip(found, wrong.told, strict=True):
        assert not wanted or hint == wanted


@pytest.mark.parametrize(("load", "rows"), FOLLOWED)
def test_the_row_that_a_hint_describes_builds(load: str, rows: str, tmp_path: Path) -> None:
    built = build(tmp_path, load, rows)
    assert not {"line-count", "unconnected-pin"} & {f.code for f in built.findings}
    assert not built.errors


@pytest.mark.parametrize(
    ("name", "way"), cross({name: name for name in CLEAN}, {way: way for way in WAYS})
)
def test_the_page_draws_both_lines_up_to_one_symbol(name: str, way: str, tmp_path: Path) -> None:
    load, start, _ = PAIRS[name]
    built, style = build(tmp_path, load, f"with {start}: load(X1)"), WAYS[way]
    pages = package(built, style)
    grids = [page.placed.grid for page in pages.pages]
    assert not check_pages(grids, built, built.sheets[0])
    assert not package_faults(built, pages, style)
    assert not [f for f in pages.findings if f.level != "info"]
    (end,) = [g for grid in grids for g in grid.glyphs if g.kind == "end" and g.device == "X1"]
    assert (end.lines, end.pins[0][1], end.pins[1][1]) == (2, None, None)
    # Each lead of the symbol is a line of the row. A lead on the other side would end at nothing.
    drawn = symbol(end, style)
    assert [(pin.name, pin.line) for pin in drawn.pins if pin.name != "earth"] == [
        ("in", 0),
        ("in", 1),
    ]


@pytest.mark.parametrize("way", WAYS)
def test_a_heater_on_two_lines_is_one_element(way: str, tmp_path: Path) -> None:
    built, style = build(tmp_path, HEATER, f"with {AC}: load(X1)"), WAYS[way]
    glyphs = [g for page in package(built, style).pages for g in page.placed.grid.glyphs]
    (end,) = [g for g in glyphs if g.kind == "end" and g.device == "X1"]
    shapes = symbol(end, style).shapes
    (body,) = [shape for shape in shapes if isinstance(shape, Rect)]
    assert len([s for s in shapes if isinstance(s, Line)]) == (2 if way.startswith("us") else 5)
    assert max(body.w, body.h) > style.line_gap


@pytest.mark.parametrize("lines", [2, 3])
@pytest.mark.parametrize("way", WAYS)
def test_no_symbol_leaves_a_lead_on_the_right_of_a_load_where_its_lines_end(
    way: str, lines: int
) -> None:
    style, level = WAYS[way], replace(WAYS[way], circuits=LEVEL)
    names = {*symbols.ANSI, *symbols.IEC}
    for name in sorted(names):
        pins = tuple((str(line), None) for line in range(lines))
        drawn = symbol(Glyph("end", name, 0, 0, lines, "X1", pins=pins), style)
        leads = [(pin.name, pin.line) for pin in drawn.pins if pin.name != "earth"]
        assert leads == [("in", line) for line in range(lines)], name
        if not symbols.entry(name, style.symbol_set).per_line:
            continue
        # One body, and not one for each line: no shape stands again one line lower.
        sym = symbol(Glyph("end", name, 0, 0, lines, "X1", pins=pins), level)
        body = [s for s in sym.shapes if not (isinstance(s, Line) and s.y1 == s.y2 and s.x1 == 0)]
        assert body, name
        assert not any(move(s, 0, style.line_gap) in body for s in body), name
