"""Minus outputs that wires tie are one point, however the file writes the tie.

Two rows, a row and a `.pin()`, or a `.pin()` from one output to the other
can tie them. The tie places neither output, so rows may start at each
supply. No other two sources may meet.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_resolve import reverse
from texts import printed

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import package

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Joins, Pin, Return, Source, Transform
class Supply(Device):
    groundable = True
    inp = Transform("L", Return("N"), default=True)
    pos = Source("+")
    neg = Source("-", minus=True)
    neg2 = Source("-2", minus=True)
    joined = Joins("-", "-2")
class Plain(Supply):
    neg2 = Pin("-2")
MAIN = Location("Main")
with MAIN:
    L, NN = Rail.supply("L", neutral="NN", volts="120vac")
    PE = Rail.earth("PE")
    X1 = Strip("X1", T=Terminals([1, 2, 3, 4, 5, 6, 7, 8, 9]))
    TB = Strip("TB", M=Bank(6))
    PS1, PS2, PS3, PS4 = [Supply(f"PS{k}") for k in (1, 2, 3, 4)]
    LT1, LT2, LT3, LT4 = [PilotLight(f"LT{k}") for k in (1, 2, 3, 4)]
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("CR1").spare("contact")
"""
ROWS = "".join(
    f'with power(L, ret=NN): load(PS{k})\nwith power(PS{k}["+"], ret=PS{k}["-"]): load(LT{k})\n'
    for k in (1, 2, 3, 4)
)
ROWS += "with power(L, ret=NN), wire(LS1.no): load(R1)\n"
# Each way to name the minus of supply {k} at the far end of a tie.
NAMES = {"a pin": 'PS{k}["-"]', "a second screw": 'PS{k}["-2"]', "a name": "COM{k}"}
# The supplies that the ties join, as the number of the tied one and of the one that it names.
TIES = {
    "two supplies": [(2, 1)],
    "a chain of three": [(2, 1), (3, 2)],
    "a chain of four": [(2, 1), (3, 2), (4, 3)],
    "two to one": [(2, 1), (3, 1)],
    "one to two": [(3, 1), (3, 2)],
    "a loop of two": [(1, 2), (2, 1)],
    "a loop of three": [(1, 2), (2, 3), (3, 1)],
}
# Whether a row starts at each supply that a tie names, and at each one that has a tie.
STARTS = {"no row": (0, 0), "the named": (1, 0), "the tied": (0, 1), "all": (1, 1)}
SCREWS = {"-": "-", "-2": "-2"}


def drawing(pins: list[str], rows: list[str]) -> str:
    """Return a drawing with the `.pin()`s of *pins* and with *rows* after the common rows."""
    named = {k for k in (1, 2, 3, 4) if any(f"COM{k}" in line for line in [*pins, *rows])}
    lines = [f'COM{k} = PS{k}.neg("COM")' for k in sorted(named)] + pins
    sheet = "".join(f"    {row}\n" for row in [*ROWS.splitlines(), *rows])
    return HEAD + "".join(f"{line}\n" for line in lines) + f'with Sheet("S"):\n{sheet}'


def tied(
    far: str, screw: str, start: str, ties: list[tuple[int, int]], starts: tuple[int, int]
) -> tuple[list[str], list[str]]:
    """Return the `.pin()`s of *ties*, and the rows that *starts* asks for."""
    pins = [f'PS{k}.pin("{screw}", {far.format(k=to)})' for k, to in ties]
    from_named, from_tied = starts
    at = {to for _, to in ties if from_named} | {k for k, _ in ties if from_tied}
    return pins, [f'with power(PS{k}["{start}"]): feed(X1[{k}])' for k in sorted(at)]


def build(tmp_path: Path, text: str, turned: bool = False) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    return ferrule.build(reverse(project) if turned else project)


@pytest.mark.parametrize(
    ("far", "screw", "start", "ties", "starts", "turned"),
    cross(NAMES, SCREWS, SCREWS, TIES, STARTS, {"in order": False, "reversed": True}),
)
def test_a_tie_to_a_minus_that_it_names_disagrees_with_no_row(
    tmp_path: Path,
    far: str,
    screw: str,
    start: str,
    ties: list[tuple[int, int]],
    starts: tuple[int, int],
    turned: bool,
) -> None:
    built = build(tmp_path, drawing(*tied(far, screw, start, ties, starts)), turned)
    assert built.errors == []
    (point,) = [p for p in built.points if "PS1:-" in printed(p.pins)]
    assert {f"PS{k}:-" for pair in ties for k in pair} <= set(printed(point.pins))
    assert "shared-minus" in [f.code for f in built.findings]
    assert [f for f in package(built).findings if f.code == "page-mismatch"] == []


# A place that is no minus output.
LIVE = {
    "a coil behind a contact": 'R1["A1"]',
    "the return of a coil on the 120 V": 'R1["A2"]',
    "a rail": "L",
    "the plus of a supply": 'PS4["+"]',
}


@pytest.mark.parametrize("wrong", [1, 2], ids=["the named one", "the tied one"])
@pytest.mark.parametrize(
    ("far", "live", "screw", "ties", "starts"),
    cross(
        NAMES,
        LIVE,
        SCREWS,
        {name: TIES[name] for name in ("two supplies", "a chain of three", "two to one")},
        {name: STARTS[name] for name in ("the tied", "all")},
    ),
)
def test_a_tie_hides_no_minus_on_a_live_place(
    tmp_path: Path,
    far: str,
    live: str,
    screw: str,
    ties: list[tuple[int, int]],
    starts: tuple[int, int],
    wrong: int,
) -> None:
    pins, rows = tied(far, screw, "-", ties, starts)
    built = build(tmp_path, drawing([*pins, f'PS{wrong}.pin("{screw}", {live})'], rows))
    assert {f.code for f in built.errors} & {"pin-two-points", "two-sources"}


def test_a_tie_disagrees_with_a_second_pin_of_the_same_minus(tmp_path: Path) -> None:
    pins = ['PS2.pin("-", R1["A1"])', 'PS2.pin("-", PS1["-"])']
    built = build(tmp_path, drawing(pins, []))
    assert [f.code for f in built.errors] == ["pin-two-points"]


# The `.pin()`s that tie PS2 to PS1 through a place that a row or a `ret=` wires to a minus.
THROUGH = {
    "a terminal": ['PS2.pin("-", X1[5])'],
    "the return of a load on a terminal": ['PS2.pin("-", LT1["X2"])'],
    "a name, beside a pin on its own terminal": [
        'PS2.pin("-", PS1["-"])',
        'PS1.pin("-", X1[6])',
    ],
}


@pytest.mark.parametrize("turned", [False, True], ids=["in order", "reversed"])
@pytest.mark.parametrize("name", THROUGH)
def test_a_tie_through_another_place_disagrees_with_no_row(
    tmp_path: Path, name: str, turned: bool
) -> None:
    rows = ['with power(PS1["-"]): feed(X1[5])', 'with power(PS2["-"]): feed(X1[6])']
    text = drawing(THROUGH[name], rows).replace('ret=PS1["-"]', "ret=X1[5]")
    built = build(tmp_path, text, turned)
    assert built.errors == []
    assert [f.message for f in built.findings if f.code == "shared-minus"] == [
        "PS1:- and PS2:- are one point"
    ]


def test_a_tie_through_a_terminal_hides_no_minus_on_a_live_place(tmp_path: Path) -> None:
    pins = ['PS1.pin("-", R1["A1"])', 'PS2.pin("-", X1[5])']
    rows = ['with power(PS1["-"]): feed(X1[5])', 'with power(PS2["-"]): feed(X1[6])']
    built = build(tmp_path, drawing(pins, rows))
    assert "PS1:- is already on X1:5" in [f.message for f in built.errors]


# Each way to write that the minus outputs of PS1 and PS2 meet: the place that a `ret=` may
# name, the `.pin()`s and the rows.
WAYS = {
    "two rows to a bank": (
        "TB.M",
        "",
        'with power(PS1["-"]): feed(TB.M)\nwith power(PS2["-"]): feed(TB.M)',
    ),
    "two rows to a terminal": (
        "X1[1]",
        "",
        'with power(PS1["-"]): feed(X1[1])\nwith power(PS2["-"]): feed(X1[1])',
    ),
    "two rows to terminals of a bank": (
        "TB.M",
        "",
        'with power(PS1["-"]): feed(TB[1])\nwith power(PS2["-"]): feed(TB[3])',
    ),
    "two rows to terminals that a row joins": (
        "X1[1]",
        "",
        'with power(PS1["-"]): feed(X1[1])\nwith power(PS2["-"]): feed(X1[2])\n'
        "with power(X1[1]): feed(X1[2])",
    ),
    "a row and a pin to a bank": (
        "TB.M",
        'PS2.pin("-", TB.M)',
        'with power(PS1["-"]): feed(TB.M)',
    ),
    "a pin and a row to a terminal": (
        "X1[1]",
        'PS1.pin("-", X1[1])',
        'with power(PS2["-"]): feed(X1[1])',
    ),
    "a pin to the other minus": (
        "TB.M",
        'PS2.pin("-", PS1["-"])',
        'with power(PS1["-"]): feed(TB.M)',
    ),
    "a pin to the other minus and two rows": (
        "TB.M",
        'PS2.pin("-", PS1["-"])',
        'with power(PS1["-"]): feed(TB.M)\nwith power(PS2["-"]): feed(TB.M)',
    ),
}
# The supplies whose minus has one more row that starts there.
MORE = {"no more": (), "from PS1": (1,), "from PS2": (2,), "from each": (1, 2)}


@pytest.mark.parametrize(
    ("at_place", "way", "more", "style", "turned"),
    cross(
        {"each load returns to its own supply": False, "the loads return to the place": True},
        {name: name for name in WAYS},
        MORE,
        {"us": "us", "iec": "iec"},
        {"in order": False, "reversed": True},
    ),
)
def test_each_way_to_tie_two_minus_outputs_makes_one_point(
    tmp_path: Path, at_place: bool, way: str, more: tuple[int, ...], style: str, turned: bool
) -> None:
    """The page draws each supply as a box, so it leaves out no wire to a minus."""
    place, pin, rows = WAYS[way]
    starts = [f'with power(PS{k}["-"]): feed(X1[{k + 6}])' for k in more]
    text = drawing([pin], [*rows.splitlines(), *starts])
    text = text.replace("groundable = True", 'groundable, drawn_as = True, "block"')
    if at_place:
        text = text.replace('ret=PS1["-"]', f"ret={place}").replace('ret=PS2["-"]', f"ret={place}")
    (tmp_path / "ferrule.toml").write_text(f'style = "{style}"\n', encoding="utf-8")
    built = build(tmp_path, text, turned)
    assert built.errors == []
    assert [(f.level, f.message) for f in built.findings if f.code == "shared-minus"] == [
        ("info", "PS1:- and PS2:- are one point")
    ]
    (point,) = [p for p in built.points if "PS1:-" in printed(p.pins)]
    assert {"PS2:-", "LT1:X2", "LT2:X2", *(f"X1:{k + 6}" for k in more)} <= {*printed(point.pins)}
    pages = package(built)
    assert [f for f in pages.findings if f.code in ("page-mismatch", "wire-not-drawn")] == []


# The row that grounds the place where the outputs meet. {place} is that place.
GROUNDED = {
    "not": "",
    "from the bar": "with power({place}): feed(PE)",
    "through the bar": 'with power(PS1["-"]), wire({place}): feed(PE)',
    "from a minus": 'with power(PS2["-"]): feed(PE)',
}


@pytest.mark.parametrize(
    ("way", "ground", "at_place", "turned"),
    cross(
        {name: name for name in WAYS},
        GROUNDED,
        {"each load returns to its own supply": False, "the loads return to the place": True},
        {"in order": False, "reversed": True},
    ),
)
def test_a_row_that_grounds_the_place_leaves_the_tie(
    tmp_path: Path, way: str, ground: str, at_place: bool, turned: bool
) -> None:
    place, pin, rows = WAYS[way]
    text = drawing([pin], [*rows.splitlines(), ground.format(place=place)])
    text = text.replace("groundable = True", 'groundable, drawn_as = True, "block"')
    if at_place:
        text = text.replace('ret=PS1["-"]', f"ret={place}").replace('ret=PS2["-"]', f"ret={place}")
    built = build(tmp_path, text, turned)
    assert built.errors == []
    codes = [f.code for f in built.findings]
    assert (codes.count("shared-minus"), codes.count("earth-bond")) == (1, bool(ground))
    assert [f for f in package(built).findings if f.code == "page-mismatch"] == []


@pytest.mark.parametrize("way", [way for way, (_, _, rows) in WAYS.items() if "feed(TB.M)" in rows])
def test_a_row_from_the_earth_rail_to_the_bar_is_an_error(tmp_path: Path, way: str) -> None:
    _, pin, rows = WAYS[way]
    built = build(tmp_path, drawing([pin], [*rows.splitlines(), "with power(PE): feed(TB.M)"]))
    assert "rows-joined" in [f.code for f in built.errors]


# Rows that bring two sources that never share a point. T1 is a transformer, and P and M are a
# DC supply from another panel.
APART = {
    "two plus outputs": ('PS1["+"]', 'PS2["+"]'),
    "a plus and the minus of another supply": ('PS1["+"]', 'PS2["-"]'),
    "a plus and the minus of one supply": ('PS1["+"]', 'PS1["-"]'),
    "a transformer output and a minus": ('T1["X2"]', 'PS1["-"]'),
    "two neutrals": ("NN", "M"),
    "a neutral and a minus": ("NN", 'PS1["-"]'),
    "the neutral of a DC supply and a minus": ("M", 'PS1["-"]'),
}
MEET = {
    "a bank": ("TB.M", "TB.M", ""),
    "a terminal": ("X1[1]", "X1[1]", ""),
    "terminals of a bank": ("TB[1]", "TB[3]", ""),
    "terminals that a row joins": ("X1[1]", "X1[2]", "with power(X1[1]): feed(X1[2])"),
}


@pytest.mark.parametrize(
    ("tied_too", "sources", "place", "turned"),
    cross(
        {"alone": False, "with two tied minus outputs": True},
        APART,
        MEET,
        {"in order": False, "reversed": True},
    ),
)
def test_no_other_two_sources_may_meet(
    tmp_path: Path,
    tied_too: bool,
    sources: tuple[str, str],
    place: tuple[str, str, str],
    turned: bool,
) -> None:
    (one, other), (first, second, joins) = sources, place
    rows = [f"with power({one}): feed({first})", f"with power({other}): feed({second})", joins]
    if tied_too:
        rows += [f'with power(PS{k}["-"]): feed({second})' for k in (3, 4)]
    text = drawing([], [*rows, "with power(L, NN): load(T1)"]).replace(
        "MAIN = Location",
        'P, M = Rail.supply("P", neutral="M", volts="24vdc")\nMAIN = Location',
    )
    made = 'T1 = Transformer("T1", primary="120vac", secondary="24vac")'
    text = text.replace("    LS1 =", f"    {made}\n    LS1 =")
    built = build(tmp_path, text, turned)
    assert "rows-joined" in [f.code for f in built.errors]
    assert "shared-minus" not in [f.code for f in built.findings]


RATED = """\
from ferrule import *
from ferrule.hardware.generic import *
L, NN = Rail.supply("L", neutral="NN", volts="120vac")
PE = Rail.earth("PE")
with Location("Main"):
    PS1, PS2 = [
        PowerSupply(f"PS{k}", volts_in="120vac", volts_out="24vdc", amps=5).pin(Earth, PE)
        for k in (1, 2)
    ]
    LT1, LT2 = [PilotLight(f"LT{k}", volts="VOLTS", ma=800) for k in (1, 2)]
    FU1 = Fuse("FU1", amps=1)
    X1 = Strip("X1", T=Terminals([1, 2, 3, 4, 5, 6, 7, 8, 9]))
    TB = Strip("TB", M=Bank(6))
"""


@pytest.mark.parametrize("way", WAYS)
def test_the_checks_count_the_loads_of_both_supplies_at_the_bar(tmp_path: Path, way: str) -> None:
    """FU1 carries what both lamps draw back to the place where the outputs meet."""
    place, pin, rows = WAYS[way]
    sheet = f"""\
with power(L, ret=NN):
    load(PS1)
    load(PS2)
{rows}
with power({place}), wire(FU1): feed(X1[5])
with power(PS1.pos, ret=X1[5]): load(LT1)
with power(PS2.pos, ret=X1[5]): load(LT2)
"""
    body = "".join(f"    {line}\n" for line in sheet.splitlines())
    text = f'{RATED}{pin}\nwith Sheet("S"):\n{body}'
    said = [f.message for f in build(tmp_path, text.replace("VOLTS", "24vdc")).errors]
    assert said == ["FU1 carries 1.6 A for LT1 and LT2, over its rating of 1 A"]
    said = [f.message for f in build(tmp_path, text.replace("VOLTS", "12vdc")).errors]
    assert [m for m in said if "built for" in m] == [
        f"LT{k} is built for 12 VDC but is wired across 24 VDC from PS{k}" for k in (1, 2)
    ]


# A `.pin()` that names {far}, the 0 V of PS1, beside a row that puts its pin on the 0 V of PS2.
WRONG = {
    "a contact": (
        'LS1.pin("13", {far})',
        "with power(PS2.neg), wire(LS1.no): feed(X1[5])",
        "LS1:13 is already on PS2:-",
    ),
    "a fuse": (
        'FU1.pin("1", {far})',
        "with power(PS2.neg), wire(FU1): feed(X1[5])",
        "FU1:1 is already on PS2:-",
    ),
    "a coil": (
        'CR1.pin("A1", {far})',
        "with power(PS2.neg, ret=PS2.pos): load(CR1)",
        "CR1:A1 is already on PS2:-",
    ),
}


def wrong_pin(tmp_path: Path, pins: str, row: str) -> BuiltProject:
    rows = f"""\
with power(PS1.pos, ret=PS1.neg): load(LT1)
with power(PS2.pos, ret=PS2.neg): load(LT2)
with power(PS1.neg): feed(TB.M)
{row}
"""
    more = '    LS1 = LimitSwitch("LS1")\n    CR1 = ControlRelay("CR1").spare("contact")\n'
    body = "".join(f"    {line}\n" for line in rows.splitlines())
    text = f'{RATED}{more}{pins}\nwith Sheet("S"):\n{body}'
    return build(tmp_path, text.replace("VOLTS", "24vdc"))


@pytest.mark.parametrize("far", ["PS1.neg", "TB.M"])
@pytest.mark.parametrize("name", WRONG)
def test_a_pin_of_a_part_on_the_wrong_minus_ties_nothing(
    tmp_path: Path, name: str, far: str
) -> None:
    pin, row, message = WRONG[name]
    built = wrong_pin(tmp_path, pin.format(far=far), row)
    assert [f.message for f in built.errors if f.code == "pin-two-points"] == [message]
    assert "shared-minus" not in [f.code for f in built.findings]


@pytest.mark.parametrize("name", WRONG)
def test_a_pin_of_a_part_may_name_either_of_two_tied_minus_outputs(
    tmp_path: Path, name: str
) -> None:
    pin, row, _ = WRONG[name]
    pins = f'PS2.pin("-", PS1.neg)\n{pin.format(far="PS1.neg")}'
    built = wrong_pin(tmp_path, pins, row)
    assert "pin-two-points" not in [f.code for f in built.errors]
    assert "shared-minus" in [f.code for f in built.findings]


def test_a_plain_second_screw_on_a_coil_is_an_error_beside_a_tie(tmp_path: Path) -> None:
    """`-2` is a `Pin` and no `Source`, so the coil and the tie put it on two points."""
    pins = ['PS1.pin("-2", R1["A1"])', 'PS2.pin("-", PS1["-"])']
    text = drawing(pins, []).replace("[Supply(", "[Plain(")
    assert [f.code for f in build(tmp_path, text).errors] == ["linked-apart"]
