"""A ground line is a row of its own: `with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)`.

`ground_rows.py` holds the drawings. The tests build each one in both
orders of its rows and draw it in every style. `WRONG` lists the forms
that the build reports, with the message, the caret and the fix of each.
"""

from __future__ import annotations

import re
from dataclasses import replace
from itertools import pairwise, permutations
from pathlib import Path

import pytest
from crossed import cross
from ground_rows import (
    CHAINS,
    CIRCUITS,
    EARTHED,
    FED,
    GROUNDED,
    MOTOR,
    PATHS,
    PHASES,
    SPECIAL,
    THROUGH,
    TWO_MOTORS,
    TWO_PINS,
    circuit,
    drawing,
    pump,
)
from test_build import caret_text
from test_resolve import resolved, reverse
from test_shapes import check_grid
from ways import WAYS, reading

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Glyph, Grid
from ferrule.grid.compose import grid
from ferrule.grid.layers import AtSlot
from ferrule.grid.nets import check
from ferrule.grid.page import Page, package
from ferrule.style import Style


def build(tmp_path: Path, text: str) -> BuiltProject:
    """Build *text*. The recorder may report mistakes in it."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def ends_of(built: BuiltProject) -> list[tuple[str, str, str | None, str | None]]:
    """Return the two ends, the number and the color of each wire of *built*."""
    return [(str(w.start), str(w.end), w.number, w.color) for w in built.wires]


def reported(built: BuiltProject) -> list[str]:
    """Return the code of each error and each warning of *built*."""
    return [f.code for f in built.findings if f.level != "info"]


# ── The build ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("ground_first", [False, True], ids=["under", "over"])
@pytest.mark.parametrize("through", THROUGH)
@pytest.mark.parametrize("name", EARTHED)
def test_a_ground_row_connects_the_earth_pin_through_each_place_it_names(
    tmp_path: Path, name: str, through: str, ground_first: bool
) -> None:
    built = build(tmp_path, circuit(name, through, ground_first))
    assert reported(built) == []
    places = ["PE", *THROUGH[through][1], EARTHED[name][3]]
    wires = {(start, end): (number, color) for start, end, number, color in ends_of(built)}
    for start, end in zip(places, places[1:], strict=False):
        # A core of a cable has the color of the core. Any other wire has the color of earth.
        color = "GRN/YEL" if "W1:GNYE" in (start, end) else "GRN"
        assert wires[start, end] == ("PE", color)
    assert built.bonds == []


@pytest.mark.parametrize("ground_first", [False, True], ids=["under", "over"])
@pytest.mark.parametrize("through", THROUGH)
@pytest.mark.parametrize("name", GROUNDED)
def test_a_row_that_ends_on_the_earth_rail_bonds_its_line_to_earth(
    tmp_path: Path, name: str, through: str, ground_first: bool
) -> None:
    built = build(tmp_path, circuit(name, through, ground_first))
    assert reported(built) == []
    line = GROUNDED[name][3]
    assert [f.message for f in built.findings if f.code == "earth-bond"] == [
        f"{line} is bonded to PE"
    ]
    places = [line, *THROUGH[through][1], "PE"]
    wires = {(start, end): number for start, end, number, _ in ends_of(built)}
    numbers = [wires[pair] for pair in zip(places, places[1:], strict=False)]
    # A bond joins no points. So only the wire at the rail has the number of the rail.
    assert numbers[-1] == "PE"
    assert "PE" not in numbers[:-1]
    assert len(built.bonds) == 1


@pytest.mark.parametrize("name", SPECIAL)
def test_the_order_of_the_file_changes_no_wire_of_a_ground_row(tmp_path: Path, name: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SPECIAL[name], encoding="utf-8")
    forward = ferrule.build(ferrule.record(path))
    two = name == "a ground row and a .pin() at one earth pin"
    assert reported(forward) == ["pin-fed-twice"] * two
    assert resolved(ferrule.build(reverse(ferrule.record(path)))) == resolved(forward)


def test_a_row_and_a_pin_at_one_earth_pin_are_two_wires(tmp_path: Path) -> None:
    built = build(tmp_path, SPECIAL["a ground row and a .pin() at one earth pin"])
    at = [(start, end) for start, end, _, _ in ends_of(built) if "MTR1:PE" in (start, end)]
    assert sorted(at) == [("PE", "MTR1:PE"), ("X1:PE", "MTR1:PE")]


def test_a_row_from_the_rail_and_a_pin_that_ask_for_one_wire_make_one(tmp_path: Path) -> None:
    built = build(
        tmp_path, drawing(MOTOR + "\nM1.pin(Earth, PE)", f"{FED}\nwith power(PE): feed(M1.earth)")
    )
    assert reported(built) == []
    assert [w[:2] for w in ends_of(built) if "MTR1:PE" in w[:2]] == [("PE", "MTR1:PE")]


@pytest.mark.parametrize(
    ("devices", "rows"),
    [
        pytest.param(MOTOR, f'{FED}\nwith power(PE): feed(M1["PE"])', id="a row by the label"),
        pytest.param(MOTOR + "\nM1.pin(M1.earth.name, PE)", FED, id="a .pin() by the name"),
        pytest.param(MOTOR + "\nM1.pin({M1.earth: PE})", FED, id="a .pin() by the attribute"),
    ],
)
def test_an_earth_pin_can_be_named_by_its_attribute_its_name_or_its_label(
    tmp_path: Path, devices: str, rows: str
) -> None:
    built = build(tmp_path, drawing(devices, rows))
    assert reported(built) == []
    assert ("PE", "MTR1:PE") in [wire[:2] for wire in ends_of(built)]


@pytest.mark.parametrize(
    ("pinned", "rows"),
    [
        pytest.param('.pin(M1.second, PE).pin("PE", PE)', "", id="a .pin()"),
        pytest.param(
            ".pin(M1.second, PE)", '\nwith power(PE): feed(M1["PE"])', id="a .pin() and a row"
        ),
        pytest.param(
            "", '\nwith power(PE): feed(M1.second)\nwith power(PE): feed(M1["PE"])', id="rows"
        ),
    ],
)
def test_the_attribute_of_a_second_earth_pin_means_that_pin(
    tmp_path: Path, pinned: str, rows: str
) -> None:
    devices = TWO_PINS + (f"\nM1{pinned}" if pinned else "")
    built = build(tmp_path, drawing(devices, FED + rows))
    assert reported(built) == []
    ends = {wire[:2] for wire in ends_of(built)}
    assert {("PE", "MTR1:PE"), ("PE", "MTR1:PE2")} <= ends


def test_only_a_type_that_says_groundable_can_ground_its_output(tmp_path: Path) -> None:
    devices = (
        "from ferrule.device import Device\n"
        "from ferrule.parts import Load, Source\n"
        "class Converter(Device):\n"
        "    supply = Load('+V', Return('0V'))\n"
        "    out = Source('OUT')\n"
        "with MAIN: S5 = Converter('S5')"
    )
    rows = "with power(P, ret=N): load(S5.supply)\nwith power(S5['OUT']): feed(PE)"
    built = build(tmp_path, drawing(devices, rows))
    assert reported(built) == ["two-sources"]
    said = devices.replace("(Device):\n", "(Device):\n    groundable = True\n")
    built = build(tmp_path, drawing(said, rows))
    assert reported(built) == []
    assert [str(bond.point) for bond in built.bonds] == ["S5:OUT"]


T1, T1_ROWS = GROUNDED["transformer"][:2]
GROUNDED_MOTOR = MOTOR + ".pin(Earth, PE)"
DRIVE, DRIVE_ROWS = EARTHED["drive"][:2]
WHAT_TO_GROUND = (
    "ground only the neutral or the 0 V of a supply, which Rail.supply() declares with neutral="
)
NOT_GROUNDABLE = (
    "remove this connection. Only an output of a type that says groundable = True may be "
    "grounded, such as one of a transformer or a power supply"
)
GROUND_ONE = "ground only one of them, and remove the other connection to earth"
ONLY_GROUND = (
    "take {} off PE. A ground line takes only terminals, cores, earth pins and shield pins"
)
ONE_TERMINAL = "These lines come from {} and {}, and X1:PE would connect them."
END_ON_PE = (
    "to ground T1:X2, end its row with feed(PE), and leave X1:PE out of it. "
    "Remove the row to X1:PE if nothing else uses it"
)
ONE_LINE = (
    "ground only one line of a supply: end the row of that line with feed() on the earth rail, "
    "and take the other lines off earth. Remove the row to this terminal if nothing else uses it"
)
ONE_FEED = (
    "feed this terminal from one line only. To ground that line, pass its row through the "
    "terminal, and end the row with feed() on the earth rail"
)
ONLY_FEED = "an earth pin, and only feed() ends a row on one, not {}()"

# The devices and the rows of each wrong form, then the code, the message, the caret and the fix.
WRONG = {
    "a phase into the earth rail": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(L1): feed(PE)",
        ("two-sources", "shorts L1 and PE", "PE", WHAT_TO_GROUND),
    ),
    "a phase through a terminal into the earth rail": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(L1), wire(X1[1]): feed(PE)",
        ("two-sources", "shorts L1 and PE", "PE", WHAT_TO_GROUND),
    ),
    "a rail that is no neutral into the earth rail": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(P): feed(PE)",
        ("two-sources", "shorts P and PE", "PE", WHAT_TO_GROUND),
    ),
    "a phase into an earth pin": (
        MOTOR,
        f"{FED}\nwith power(L1): feed(M1.earth)",
        ("earth-on-supply", "earth pin MTR1:PE on L1", "M1.earth", "start the row from PE"),
    ),
    "the earth rail in the row of the phases": (
        MOTOR,
        "with power(L1, L2, L3, PE): load(M1)",
        (
            "earth-line",
            "earth beside the lines of a supply",
            "PE",
            "write the ground line as a row of its own: with power(PE): feed(M1.earth)",
        ),
    ),
    "the earth rail in the row of the phases, before a breaker": (
        MOTOR + '; Q1 = Breaker("Q1", poles=3)',
        "with power(PE, L1, L2, L3), wire(Q1): load(M1)",
        (
            "earth-line",
            "earth beside the lines of a supply",
            "PE",
            "write the ground line as a row of its own: with power(PE): feed(M1.earth)",
        ),
    ),
    "the earth rail beside a line into terminals": (
        'with MAIN: LT1 = PilotLight("LT1")',
        "with power(P, PE): feed((X1[1], X1.PE))\nwith power(X1[1], ret=N): load(LT1)",
        (
            "earth-line",
            "earth beside the lines of a supply",
            "PE",
            "write the ground line as a row of its own, which starts from PE",
        ),
    ),
    "the earth rail in the parentheses of the phases": (
        MOTOR + ".pin(Earth, PE)",
        "with power((L1, L2, L3, PE)): load(M1)",
        (
            "bad-item",
            "parentheses accept only a core, a terminal, a bank or a screw",
            "(L1, L2, L3, PE)",
            "write power(L1, L2, L3), and the ground line as a row of its own, "
            "which starts from PE",
        ),
    ),
    "an output of a drive into the earth rail": (
        DRIVE + "\nVFD1.pin(Earth, PE)",
        f'{DRIVE_ROWS}\nwith power(VFD1["U/T1"]): feed(PE)',
        ("two-sources", "shorts VFD1:U/T1 and PE", "PE", NOT_GROUNDABLE),
    ),
    "an output of a drive through a terminal into the earth rail": (
        DRIVE + "\nVFD1.pin(Earth, PE)",
        f'{DRIVE_ROWS}\nwith power(VFD1["U/T1"]), wire(X1[1]): feed(PE)',
        ("two-sources", "shorts VFD1:U/T1 and PE", "PE", NOT_GROUNDABLE),
    ),
    "the lead of a motor on a drive into the earth rail": (
        DRIVE + "\nVFD1.pin(Earth, PE)",
        f'{DRIVE_ROWS}\nwith power(M1["T1"]): feed(PE)',
        ("two-sources", "shorts VFD1:U/T1 and PE", "PE", NOT_GROUNDABLE),
    ),
    "an output of a drive that a .pin() puts on the earth rail": (
        'with MAIN: VFD1 = Drive("VFD1").pin(Earth, PE).pin("U/T1", PE).spare("V/T2", "W/T3")',
        "with power(L1, L2, L3): load(VFD1.input)",
        ("two-sources", "shorts VFD1:U/T1 and PE", "PE", NOT_GROUNDABLE),
    ),
    "both ends of a secondary into the earth rail": (
        T1,
        f'{T1_ROWS}\nwith power(T1["X1"]): feed(PE)\nwith power(T1["X2"]), wire(X1[1]): feed(PE)',
        ("two-sources", "shorts T1:X1 and T1:X2 through PE", "PE", GROUND_ONE),
    ),
    "both ends of a secondary that a .pin() puts on the earth rail": (
        T1 + '\nT1.pin("X1", PE).pin("X2", PE)',
        T1_ROWS,
        ("two-sources", "shorts T1:X1 and T1:X2 through PE", "PE", GROUND_ONE),
    ),
    "a row and a .pin() that ground both ends of a secondary": (
        T1 + '\nT1.pin("X1", PE)',
        f'{T1_ROWS}\nwith power(T1["X2"]): feed(PE)',
        ("two-sources", "shorts T1:X1 and T1:X2 through PE", "PE", GROUND_ONE),
    ),
    "both outputs of a power supply on the earth rail": (
        'with MAIN: PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE).pin("+", PE).pin("-", PE)',
        "with power(L1, L2, L3): load(PWS1)",
        ("two-sources", "shorts PWS1:+ and PWS1:- through PE", "PE", GROUND_ONE),
    ),
    "the two ends of a secondary into two earth rails": (
        'with MAIN: SE = Rail.earth("SE")\n' + T1,
        f'{T1_ROWS}\nwith power(T1["X2"]): feed(PE)\nwith power(T1["X1"]): feed(SE)',
        ("two-sources", "shorts T1:X1 and T1:X2 through SE and PE", "SE", GROUND_ONE),
    ),
    "an end of a secondary on the terminal of a ground row": (
        f"{T1}\n{MOTOR}",
        f"{FED}\n{T1_ROWS}\nwith power(PE), wire(X1.PE): feed(M1.earth)\n"
        'with power(T1["X2"]): feed(X1.PE)',
        ("rows-joined", ONE_TERMINAL.format("PE", "T1:X2"), "X1.PE", END_ON_PE),
    ),
    "a phase on the terminal of a ground row": (
        MOTOR,
        f"{FED}\nwith power(PE), wire(X1.PE): feed(M1.earth)\nwith power(L1): feed(X1.PE)",
        (
            "rows-joined",
            ONE_TERMINAL.format("L1", "PE"),
            "X1.PE",
            "start these lines from one point, or land them on terminals or cores that nothing joins",
        ),
    ),
    "an And in the .pin()": (
        MOTOR + ".pin(Earth, And(X1.PE, PE))",
        FED,
        (
            "pin-target",
            "a ground line through other places, and .pin() names one point",
            "And(X1.PE, PE)",
            "write the ground line as a row: with power(PE), wire(X1.PE): feed(M1.earth)",
        ),
    ),
    "three lines into an earth pin": (
        MOTOR,
        f"{FED}\nwith power(L1, L2, L3): feed(M1.earth)",
        (
            "line-count",
            "an earth pin takes 1 line, and the row brings 3",
            "M1.earth",
            "give the ground line a row of its own, which starts from one line",
        ),
    ),
    "three lines into the earth rail": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(L1, L2, L3): feed(PE)",
        (
            "line-count",
            "an earth rail takes 1 line, and the row brings 3",
            "PE",
            "give the ground line a row of its own, which starts from one line",
        ),
    ),
    "an earth pin in load()": (
        MOTOR,
        f"{FED}\nwith power(PE): load(M1.earth)",
        ("bad-item", ONLY_FEED.format("load"), "M1.earth", "end the row on it with feed(M1.earth)"),
    ),
    "an earth pin in sense()": (
        MOTOR,
        f"{FED}\nwith power(PE): sense(M1.earth)",
        (
            "bad-item",
            ONLY_FEED.format("sense"),
            "M1.earth",
            "end the row on it with feed(M1.earth)",
        ),
    ),
    "an earth pin in wire()": (
        MOTOR,
        f"{FED}\nwith power(PE), wire(M1.earth): feed(X1.PE)",
        (
            "bad-item",
            ONLY_FEED.format("wire"),
            "M1.earth",
            "end the row on it with feed(M1.earth), and go on from there with power(M1.earth)",
        ),
    ),
    "the earth rail in load()": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(PE): load(PE)",
        (
            "bad-item",
            "an earth rail, and only feed() ends on one, not load()",
            "PE",
            "end the row on it with feed(PE)",
        ),
    ),
    "the earth rail in wire()": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(N), wire(PE): feed(PE)",
        (
            "point-in-header",
            "a rail, not a device",
            "PE",
            "start from it with power(PE), or end the row on it with feed(PE)",
        ),
    ),
    "a phase in feed()": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(PE): feed(L1)",
        (
            "bad-item",
            "a line of a supply, and feed() accepts only an earth rail",
            "L1",
            "end the row on a terminal, or on a part that passes the power on, "
            "such as feed(C1.poles)",
        ),
    ),
    "a neutral in feed()": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(PE): feed(N)",
        (
            "bad-item",
            "a line of a supply, and feed() accepts only an earth rail",
            "N",
            "for the return of a load, write ret=N in the power() of its row. "
            "To ground the neutral, start a row from it: with power(N): feed(PE)",
        ),
    ),
    "a device with no earth pin": (
        'with FIELD: LS1 = LimitSwitch("LS1").spare()',
        "with power(PE): feed(LS1.earth)",
        (
            "unknown-pin",
            "LimitSwitch has no earth pin",
            "earth",
            'if LS1 has one, add it to its type, such as earth = Earth("PE"). '
            "If not, remove the row",
        ),
    ),
    "a device with two earth pins": (
        TWO_PINS,
        f"{FED}\nwith power(PE): feed(M1.earth)",
        (
            "unknown-pin",
            "MTR1 has 2 earth pins, PE and PE2",
            "earth",
            'name each by its label: M1["PE"] and M1["PE2"]',
        ),
    ),
    "the earth rail into itself": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(PE): feed(PE)",
        (
            "ground-itself",
            "the row starts from PE and ends on it",
            "PE",
            "end the row on the earth pin of a device or on a terminal. "
            "To ground a supply, start the row from the line to ground",
        ),
    ),
    "a terminal that nothing feeds into the earth rail": (
        GROUNDED_MOTOR,
        f"{FED}\nwith power(X1[1]): feed(PE)",
        (
            "not-fed",
            "no row feeds X1[1]",
            "X1[1]",
            "end a row on it with feed(X1[1]), or pass a row through it: with wire(X1[1]): ...",
        ),
    ),
    "a fuse in the ground line": (
        T1 + '; FU1 = Fuse("FU1")',
        f'{T1_ROWS}\nwith power(T1["X2"]), wire(FU1): feed(PE)',
        (
            "earth-rail-circuit",
            "FU1:2 on the earth rail PE",
            "PE",
            ONLY_GROUND.format("FU1:2"),
        ),
    ),
    "a fuse in the row to an earth pin": (
        MOTOR + '; FU1 = Fuse("FU1")',
        f"{FED}\nwith power(PE), wire(FU1): feed(M1.earth)",
        (
            "earth-rail-circuit",
            "FU1:1 fed from the earth rail PE",
            "FU1",
            ONLY_GROUND.format("FU1:1"),
        ),
    ),
    "a motor that rows feed from two earth rails": (
        'with MAIN: SE = Rail.earth("SE")\n' + MOTOR,
        f"{FED}\nwith power(PE): feed(M1.earth)\nwith power(SE): feed(M1.earth)",
        (
            "two-sources",
            "shorts PE and SE",
            "M1.earth",
            "connect the wire to one of them only; each earth rail is a point of its own",
        ),
    ),
    "a ground row in the block of the phases": (
        MOTOR,
        "with power(L1, L2, L3):\n    load(M1)\n    with power(PE): feed(M1.earth)",
        (
            "not-tapped",
            "PE starts a circuit that the block around it doesn't feed",
            "power(PE)",
            "give it a block of its own at the sheet's level: with power(PE): ...",
        ),
    ),
}


@pytest.mark.parametrize("wire", ["", ", wire(X1[1])"])
def test_a_row_between_two_earth_rails_is_a_bond(tmp_path: Path, wire: str) -> None:
    """Both rails keep their name, and the page draws the wire and the motor on SE."""
    devices = 'with MAIN: SE = Rail.earth("SE")\n' + MOTOR + ".pin(Earth, SE)"
    built = build(tmp_path, drawing(devices, f"{FED}\nwith power(SE){wire}: feed(PE)"))
    found = [*built.findings, *package(built, WAYS["us"]).findings]
    found = [f for f in found if f.level != "info" or f.code == "earth-bond"]
    assert [(f.code, f.message) for f in found] == [("earth-bond", "SE is bonded to PE")]
    assert [(str(w.start), w.number) for w in built.wires if str(w.end) == "PE"][-1:] == [
        ("X1:1" if wire else "SE", "PE")
    ]


@pytest.mark.parametrize(("devices", "rows", "wanted"), WRONG.values(), ids=WRONG)
def test_a_wrong_form_says_what_to_write(
    tmp_path: Path, devices: str, rows: str, wanted: tuple[str, str, str, str]
) -> None:
    """The one mistake gives one finding."""
    built = build(tmp_path, drawing(devices, rows))
    found = [f for f in built.findings if f.level != "info"]
    assert [(f.code, f.message, caret_text(f), str(f.hint)) for f in found] == [wanted]


# A device with a shield, the row that feeds it, and the form of its hint.
SHIELDED = """\
from ferrule.device import Device
from ferrule.parts import Load
class Encoder(Device):
    shield = Shield("SH")
    parts = Load("+", Return("-"))
with FIELD: E1 = Encoder("E1")"""
SHIELDED_ROW = "with power(P, ret=N): load(E1)"
PIN_THE_SHIELD = (
    'no row ends on a shield pin: write E1.pin("SH", PE), or name the terminal in place of PE'
)
TO_THE_PIN = (
    "a ground line starts at the earth rail: with power(PE): feed(M1.earth). "
    "Name the terminals and cores that it passes in a wire() header"
)
LAMP = f"{MOTOR}\nwith MAIN: LT1 = PilotLight('LT1')"
# T1 with a bank, and the rows of T1 and its lamp, which returns at the bank.
T1_BANK = f"{T1}\nwith MAIN: B1 = Strip('B1', G=Bank(4))"
T1_LAMP = 'with power(L1, L2): load(T1)\nwith power(T1["X1"], ret=B1.G): load(LT1)'

# The devices and the rows of each ground line that the file writes the wrong way, then the code
# of each finding, the hint of the first one, and the devices and the rows that the hint asks for.
TURNED = {
    "a row from the earth pin to the rail": (
        MOTOR,
        f"{FED}\nwith power(M1.earth): feed(PE)",
        ["not-fed"],
        TO_THE_PIN,
        MOTOR,
        f"{FED}\nwith power(PE): feed(M1.earth)",
    ),
    "a row from the earth pin through a core and a terminal": (
        MOTOR,
        f"{FED}\nwith power(M1.earth), wire(W1.GNYE):\n    with wire(X1.PE): feed(PE)",
        ["not-fed"],
        TO_THE_PIN,
        MOTOR,
        f"{FED}\nwith power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)",
    ),
    "a row from a shield pin to the rail": (
        SHIELDED,
        f'{SHIELDED_ROW}\nwith power(E1["SH"]): feed(PE)',
        ["not-fed"],
        PIN_THE_SHIELD,
        f'{SHIELDED}\nE1.pin("SH", PE)',
        SHIELDED_ROW,
    ),
    "a row to a shield pin": (
        SHIELDED,
        f'{SHIELDED_ROW}\nwith power(PE): feed(E1["SH"])',
        ["bad-item"],
        PIN_THE_SHIELD,
        f'{SHIELDED}\nE1.pin("SH", PE)',
        SHIELDED_ROW,
    ),
    "a row through a terminal to a shield pin": (
        SHIELDED,
        f'{SHIELDED_ROW}\nwith power(PE), wire(X1.PE): feed(E1["SH"])',
        ["bad-item"],
        PIN_THE_SHIELD,
        f'{SHIELDED}\nE1.pin("SH", X1.PE)',
        f"{SHIELDED_ROW}\nwith power(PE): feed(X1.PE)",
    ),
    "a .pin() to a terminal that a row takes to the earth rail": (
        f'{T1}\nT1.pin("X2", X1.PE)',
        f"{T1_ROWS}\nwith power(X1.PE): feed(PE)",
        ["not-fed"],
        'to ground T1:X2, write one row: with power(T1["X2"]), wire(X1.PE): feed(PE). '
        "Remove its .pin()",
        T1,
        f'{T1_ROWS}\nwith power(T1["X2"]), wire(X1.PE): feed(PE)',
    ),
    "an end of a secondary on a terminal that feeds an earth pin": (
        f"{T1}\n{MOTOR}",
        f"{FED}\n{T1_ROWS}\nwith power(PE), wire(X1.PE): feed(M1.earth)\n"
        'with power(T1["X2"]): feed(X1.PE)',
        ["rows-joined"],
        END_ON_PE,
        f"{T1}\n{MOTOR}",
        f"{FED}\n{T1_ROWS}\nwith power(PE), wire(X1.PE): feed(M1.earth)\n"
        'with power(T1["X2"]): feed(PE)',
    ),
    # Nothing starts from the terminal. The one mistake gets no `not-started` as well.
    "an end of a secondary on a terminal that only the earth rail feeds": (
        T1,
        f'{T1_ROWS}\nwith power(PE): feed(X1.PE)\nwith power(T1["X2"]): feed(X1.PE)',
        ["rows-joined"],
        END_ON_PE,
        T1,
        f'{T1_ROWS}\nwith power(T1["X2"]): feed(PE)',
    ),
    "the row that grounds a secondary through the terminal of a ground row": (
        T1,
        f'{T1_ROWS}\nwith power(PE): feed(X1.PE)\nwith power(T1["X2"]), wire(X1.PE): feed(PE)',
        ["rows-joined"],
        END_ON_PE,
        T1,
        f'{T1_ROWS}\nwith power(T1["X2"]): feed(PE)',
    ),
    "both ends of a secondary on the terminal of a ground row": (
        T1,
        f'{T1_ROWS}\nwith power(PE): feed(X1.PE)\nwith power(T1["X1"]): feed(X1.PE)\n'
        'with power(T1["X2"]): feed(X1.PE)',
        ["rows-joined"],
        ONE_LINE,
        T1,
        f'{T1_ROWS}\nwith power(T1["X2"]): feed(PE)',
    ),
    "the end of a secondary on a terminal, and the other end on earth": (
        T1,
        f'{T1_ROWS}\nwith power(T1["X1"]): feed(PE)\nwith power(PE): feed(X1.PE)\n'
        'with power(T1["X2"]): feed(X1.PE)',
        ["rows-joined"],
        ONE_LINE,
        T1,
        f'{T1_ROWS}\nwith power(T1["X1"]): feed(PE)',
    ),
    "a .pin() to a terminal of a ground row, and the other end on earth": (
        f'{T1}\nT1.pin("X2", X1.PE)',
        f'{T1_ROWS}\nwith power(T1["X1"]): feed(PE)\nwith power(PE): feed(X1.PE)',
        ["two-sources"],
        "ground only one of them, and remove the other connection to earth",
        T1,
        f'{T1_ROWS}\nwith power(T1["X1"]): feed(PE)',
    ),
    # A row to earth that leaves the terminal out would put the return of the lamp on earth.
    "an end of a secondary on the bank of a ground row and of a return": (
        T1_BANK,
        f'{T1_LAMP}\nwith power(PE): feed(B1.G)\nwith power(T1["X2"]): feed(B1.G)',
        ["rows-joined"],
        ONE_FEED,
        T1_BANK,
        f'{T1_LAMP}\nwith power(T1["X2"]), wire(B1.G): feed(PE)',
    ),
    "a .pin() to the bank of a ground row and of a return": (
        f'{T1_BANK}\nT1.pin("X2", B1.G)',
        f"{T1_LAMP}\nwith power(PE): feed(B1.G)",
        ["two-sources"],
        ONE_FEED,
        T1_BANK,
        f'{T1_LAMP}\nwith power(T1["X2"]), wire(B1.G): feed(PE)',
    ),
    # The row ends on a terminal of another circuit. That is a second mistake, which stays.
    "a row from the earth pin to a 24 V terminal": (
        LAMP,
        f"{FED}\nwith power(P): feed(X1[1])\nwith power(X1[1], ret=N): load(LT1)\n"
        "with power(M1.earth): feed(X1[1])",
        ["not-fed", "rows-joined"],
        TO_THE_PIN,
        LAMP,
        f"{FED}\nwith power(P): feed(X1[1])\nwith power(X1[1], ret=N): load(LT1)\n"
        "with power(PE): feed(M1.earth)",
    ),
    "a row from the earth pin to a 0 V terminal": (
        LAMP,
        f"{FED}\nwith power(N): feed(X1[1])\nwith power(P, ret=X1[1]): load(LT1)\n"
        "with power(M1.earth): feed(X1[1])",
        ["not-fed", "rows-joined"],
        TO_THE_PIN,
        LAMP,
        f"{FED}\nwith power(N): feed(X1[1])\nwith power(P, ret=X1[1]): load(LT1)\n"
        "with power(PE): feed(M1.earth)",
    ),
    "a row from a shield pin to a 24 V terminal": (
        f"{SHIELDED}\nwith MAIN: LT1 = PilotLight('LT1')",
        f"{SHIELDED_ROW}\nwith power(P): feed(X1[1])\nwith power(X1[1], ret=N): load(LT1)\n"
        'with power(E1["SH"]): feed(X1[1])',
        ["not-fed", "rows-joined"],
        PIN_THE_SHIELD,
        f"{SHIELDED}\nwith MAIN: LT1 = PilotLight('LT1')\nE1.pin(\"SH\", PE)",
        f"{SHIELDED_ROW}\nwith power(P): feed(X1[1])\nwith power(X1[1], ret=N): load(LT1)",
    ),
}


@pytest.mark.parametrize("turned", [False, True], ids=["in order", "reversed"])
@pytest.mark.parametrize("name", TURNED)
def test_a_ground_line_written_the_wrong_way_says_what_to_write(
    tmp_path: Path, name: str, turned: bool
) -> None:
    devices, rows, codes, hint, *right = TURNED[name]
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, rows), encoding="utf-8")
    project = ferrule.record(path)
    built = ferrule.build(reverse(project) if turned else project)
    found = {f.code: str(f.hint) for f in built.findings if f.level != "info"}
    assert sorted(found) == codes and len(reported(built)) == len(codes)
    assert found[codes[0]] == hint
    assert reported(build(tmp_path, drawing(*right))) == []


SUPPLY = (
    "with MAIN: PWS1 = PowerSupply('PWS1', volts_out='24vdc', phases=3)\n"
    "with MAIN: LT1 = PilotLight('LT1')\nwith MAIN: B1 = Strip('B1', G=Bank(4))"
)
SUPPLY_ROWS = (
    "with power(L1, L2, L3): load(PWS1)\nwith power(PWS1.pos('24'), ret=PWS1.neg('0')): load(LT1)"
)


@pytest.mark.parametrize("turned", [False, True], ids=["in order", "reversed"])
@pytest.mark.parametrize(
    ("devices", "rows", "bonds"),
    [
        (
            f'{SUPPLY}\nPWS1.pin("-", B1.G).pin(Earth, B1.G)',
            f"{SUPPLY_ROWS}\nwith power(PE): feed(B1.G)",
            ["0 is bonded to PE"],
        ),
        (
            f'{T1}\nT1.pin("X2", X1.PE)',
            f"{T1_ROWS}\nwith power(PE): feed(X1.PE)",
            ["T1:X2 is bonded to PE"],
        ),
        # The ground terminal also feeds the earth pin of a motor.
        (
            f'{T1_BANK}\n{MOTOR}\nT1.pin("X2", B1.G)',
            f"{FED}\n{T1_ROWS}\nwith power(PE), wire(B1.G): feed(M1.earth)",
            ["T1:X2 is bonded to PE"],
        ),
    ],
    ids=["a supply at a bank", "a terminal", "beside an earth pin"],
)
def test_a_pin_on_a_ground_terminal_bonds_a_supply(
    tmp_path: Path, devices: str, rows: str, bonds: list[str], turned: bool
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, rows), encoding="utf-8")
    project = ferrule.record(path)
    built = ferrule.build(reverse(project) if turned else project)
    assert reported(built) == []
    assert [f.message for f in built.findings if f.code == "earth-bond"] == bonds
    # The bond joins no points, and its wire is a ground wire that lands on the terminal.
    (bond,) = built.bonds
    assert str(bond.earth) == "PE" != str(bond.point)
    pin = re.compile(r"(PWS1:-|T1:X2)")
    wires = [w for w in built.wires if any(pin.fullmatch(str(end)) for end in (w.start, w.end))]
    grounds = [w for w in wires if re.match("(B1|X1):", f"{w.start}")]
    assert [str(w.point) for w in grounds] == ["PE"]


TWO_SUPPLIES = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Panel"):
    TB1 = Strip("TB1", PE=Bank(6))
    PWS1, PWS2 = (
        PowerSupply(f"PWS{n}", volts_in="480vac", volts_out="24vdc", phases=3) for n in (1, 2)
    )
    LT1, LT2 = (PilotLight(f"LT{n}", volts="24vdc") for n in (1, 2))
for p in (PWS1, PWS2):
    p.pin("-", TO).pin(Earth, TB1.PE)
with Sheet("S", show=[TB1]):
    with power(L1, L2, L3): load(PWS1); load(PWS2)
    with power(PWS1["+"], ret=PWS1["-"]): load(LT1)
    with power(PWS2["+"], ret=PWS2["-"]): load(LT2)
    with power(PE): feed(TB1.PE)
"""


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_the_figure_of_a_bonded_supply_prints_the_number_of_the_ground_wire(
    tmp_path: Path, style: Style
) -> None:
    """The text at a terminal has the number that the wire list gives the wire to it.

    It had the number of the supply's minus, so one ground bank seemed to carry two wire numbers.
    """
    built = build(tmp_path, TWO_SUPPLIES.replace("TO", "TB1.PE"))
    assert reported(built) == []
    numbers = {point.id: point.name for point in built.points}
    wires = {
        str(pin): f"{str(at).replace(':', '-')} / {numbers[wire.point]}"
        for wire in built.wires
        for pin, at in permutations((wire.start, wire.end))
        if str(pin) in ("PWS1:-", "PWS2:-") and str(at).startswith("TB1:") and wire.point
    }
    assert {text.partition(" / ")[2] for text in wires.values()} == {"PE"}
    for tag in ("PWS1", "PWS2"):
        (texts,) = _figure_texts(built, tag, style)
        assert texts[texts.index("-") + 1] == wires[f"{tag}:-"]
    # A rail is the end and the number of its wire.
    built = build(tmp_path, TWO_SUPPLIES.replace("TO", "PE"))
    (texts,) = _figure_texts(built, "PWS1", style)
    assert texts[texts.index("-") + 1] == "PE"


def _figure_texts(built: BuiltProject, tag: str, style: Style) -> list[list[str]]:
    """Return the texts of each figure of the device *tag*."""
    figures = [figure for page in package(built, style).pages for figure in page.figures]
    return [[each.text for each in figure.texts] for figure in figures if figure.device == tag]


def test_a_pin_and_a_row_that_ground_one_output_are_one_bond(tmp_path: Path) -> None:
    rows = f'{T1_ROWS}\nwith power(PE): feed(X1.PE)\nwith power(T1["X2"]): feed(PE)'
    built = build(tmp_path, drawing(f'{T1}\nT1.pin("X2", X1.PE)', rows))
    # X2 has a wire to the lamp, one to the terminal and one to the rail.
    assert reported(built) == ["screw-full"]
    assert len(built.bonds) == 1


def test_a_pin_on_the_0_v_bank_stays_on_its_supply(tmp_path: Path) -> None:
    """A load returns to the bank, and a row grounds it. So the bank is no ground terminal."""
    rows = (
        "with power(L1, L2, L3): load(PWS1)\nwith power(PWS1.pos('24'), ret=B1.G): load(LT1)\n"
        "with power(PWS1.neg('0')), wire(B1.G): feed(PE)"
    )
    built = build(tmp_path, drawing(f"{SUPPLY}\nPWS1.pin(Earth, PE)", rows))
    assert reported(built) == []
    (bond,) = built.bonds
    assert str(bond.point) == "PWS1:-"


@pytest.mark.parametrize(
    ("devices", "rows", "code", "hint"),
    [
        (MOTOR, f"{FED}\nwith power(M1.earth): feed(X1.PE)", "not-fed", TO_THE_PIN),
        (
            SHIELDED,
            f'{SHIELDED_ROW}\nwith power(X1.PE): feed(E1["SH"])',
            "bad-item",
            PIN_THE_SHIELD,
        ),
    ],
    ids=["an earth pin", "a shield pin"],
)
def test_the_hint_for_a_ground_line_declares_the_earth_rail_first(
    tmp_path: Path, devices: str, rows: str, code: str, hint: str
) -> None:
    text = drawing(devices, rows).replace('    PE = Rail.earth("PE")\n', "")
    (found,) = [f for f in build(tmp_path, text).findings if f.code == code]
    declare = 'declare an earth rail, such as PE = Rail.earth("PE"). '
    assert found.hint == declare + hint[0].upper() + hint[1:]


def test_the_hint_for_a_ground_line_names_no_rail_when_there_are_two(tmp_path: Path) -> None:
    rows = f"{FED}\nwith power(PE2): feed(X1.PE)\nwith power(M1.earth): feed(X1.PE)"
    built = build(tmp_path, drawing(f'PE2 = Rail.earth("PE2")\n{MOTOR}', rows))
    assert {"rows-joined", "not-fed"} <= set(reported(built))
    (found,) = [f for f in built.findings if f.code == "not-fed"]
    assert "PE" not in found.hint


# ── The page ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", SPECIAL)
def test_a_ground_row_in_another_place_draws_as_a_package_that_checks_clean(
    name: str, way: str
) -> None:
    check_grid(SPECIAL[name], WAYS[way])


@pytest.mark.parametrize(("text", "style"), cross(CIRCUITS, WAYS))
def test_the_ground_row_of_each_circuit_draws_as_a_package_that_checks_clean(
    text: str, style: Style
) -> None:
    check_grid(text, style)


@pytest.mark.parametrize(("text", "style"), cross(CHAINS, WAYS))
def test_a_row_that_goes_on_from_an_earth_pin_draws_as_a_package_that_checks_clean(
    text: str, style: Style
) -> None:
    check_grid(text, style)


@pytest.mark.parametrize(
    ("phases", "path", "style"), cross({each or "nothing": each for each in PHASES}, PATHS, WAYS)
)
def test_a_ground_row_leaves_room_for_the_texts_of_the_phases(
    phases: str, path: str, style: Style
) -> None:
    check_grid(pump(phases, path), style)


def pages(tmp_path: Path, text: str, way: str = "us") -> list[Page]:
    """Return the pages of the ladder sheets of *text*, whose package has no error and no warning."""
    built = build(tmp_path, text)
    found = package(built, WAYS[way])
    assert [str(f) for f in found.findings if f.level != "info"] == []
    return [page for page in found.pages if page.placed.grid.glyphs]


def named(page: Page, kind: str) -> list[Glyph]:
    """Return the glyphs of *kind* on *page*, from the top down."""
    found = [glyph for glyph in page.placed.grid.glyphs if glyph.kind == kind]
    return sorted(found, key=lambda glyph: glyph.track)


def texts(page: Page) -> list[str]:
    """Return each text that *page* prints."""
    return [entry.text for entry in page.placed.entries]


@pytest.mark.parametrize("way", WAYS)
def test_the_line_of_a_ground_row_goes_up_to_the_earth_pin_of_the_motor_above_it(
    tmp_path: Path, way: str
) -> None:
    text = SPECIAL["a ground row through the terminals and the cable of the phases"]
    (page,) = pages(tmp_path, text, way)
    (end,) = named(page, "pin")
    assert end.joins is not None
    assert page.placed.grid.glyphs[end.joins].device == "MTR1"
    # The symbol has no tail, and no name stands at the end of the line.
    assert page.placed.grid.stubs == ()
    assert "MTR1:PE" not in texts(page)


@pytest.mark.parametrize("way", WAYS)
def test_the_terminal_and_the_core_of_a_ground_row_stand_in_line_with_those_of_the_phases(
    tmp_path: Path, way: str
) -> None:
    text = SPECIAL["a ground row through the terminals and the cable of the phases"]
    (page,) = pages(tmp_path, text, way)
    columns = {
        tag: {glyph.column for glyph in page.placed.grid.glyphs if glyph.device == tag}
        for tag in ("X1", "W1")
    }
    assert [len(found) for found in columns.values()] == [1, 1]


def tracks_of(page: Page, tag: str) -> list[int]:
    """Return each track of *page* that a symbol of *tag* stands on."""
    cells = page.placed.grid.cells.items()
    glyphs = page.placed.grid.glyphs
    return sorted(t for (t, _), c in cells if c.glyph is not None and glyphs[c.glyph].device == tag)


@pytest.mark.parametrize("way", WAYS)
def test_a_ground_row_that_joins_the_motor_above_stands_beside_the_phases(
    tmp_path: Path, way: str
) -> None:
    text = SPECIAL["a ground row through the terminals and the cable of the phases"]
    (page,) = pages(tmp_path, text, way)
    tracks = tracks_of(page, "X1")
    assert tracks == list(range(tracks[0], tracks[0] + 4))
    # One capsule holds the four cores, so the page prints the tag of the cable once.
    (capsule,) = [glyph for glyph in page.placed.grid.glyphs if glyph.device == "W1"]
    assert (capsule.symbol, capsule.parts) == ("cable", ("BN", "BK", "GY", "GNYE"))
    # The rail's name stands at the start of the line, on its own track.
    names = [glyph.track for glyph in named(page, "rail") if glyph.text == "PE"]
    assert names == [tracks[-1]]


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
def test_the_ground_line_of_an_upright_page_stands_just_right_of_the_last_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, along: bool
) -> None:
    """The earth pin of the motor stands between the two lines, so they need more room than two phases.

    The phases stand at the least gap of the style, because the marking of a
    core needs no more, turned or level.
    """
    monkeypatch.setitem(WAYS, "iec", reading(WAYS["iec"], pin=along))
    text = SPECIAL["a ground row through the terminals and the cable of the phases"]
    (page,) = pages(tmp_path, text, "iec")
    at = [page.placed.tracks[track].at for track in tracks_of(page, "X1")]
    phases, _, ground = [b - a for a, b in pairwise(at)]
    assert phases == pytest.approx(page.placed.style.line_gap)
    assert ground == pytest.approx(4 * page.placed.style.grid)
    # The motor needs that room, and the cable does not.
    bare = text.replace(", (W1.BN, W1.BK, W1.GY)", "").replace(", W1.GNYE", "")
    (page,) = pages(tmp_path, bare, "iec")
    at = [page.placed.tracks[track].at for track in tracks_of(page, "X1")]
    assert at[-1] - at[-2] == pytest.approx(ground)


@pytest.mark.parametrize("way", WAYS)
def test_a_ground_row_goes_along_when_its_motor_starts_further_down(
    tmp_path: Path, way: str
) -> None:
    """A motor beside a breaker starts after the lines of the breaker (`_Composer._free`)."""
    text = SPECIAL["a ground row under a motor that starts after the lines of a breaker"]
    (page,) = pages(tmp_path, text, way)
    (end,) = named(page, "pin")
    assert end.joins is not None
    motor = page.placed.grid.glyphs[end.joins]
    assert (motor.device, end.track) == ("MTR3", motor.track + motor.lines)


def test_a_ground_row_apart_from_its_motor_is_a_block_of_its_own(tmp_path: Path) -> None:
    text = drawing(
        TWO_MOTORS,
        "with power(L1, L2, L3): load(M1)\nwith power(L1, L2, L3): load(M2)\n"
        "with power(PE): feed(M1.earth)",
    )
    (page,) = pages(tmp_path, text)
    (end,) = named(page, "pin")
    (name,) = [glyph for glyph in named(page, "rail") if glyph.text == "PE"]
    grid_ = page.placed.grid
    assert grid_.tracks[name.track].kind == "head"
    assert end.track == name.track + 1
    assert [r.depth for r in grid_.ranges if r.kind == "block"] == [0, 0, 0]


@pytest.mark.parametrize(("motors", "lamps"), [(0, 8), (2, 5), (3, 4)])
def test_no_page_ends_between_a_motor_and_the_ground_row_under_it(
    tmp_path: Path, motors: int, lamps: int
) -> None:
    """The rows over the motor leave room for it at the foot of the page, and not for its ground row."""
    over = [f"with power(L1, L2, L3): load(M[{n}])\n" for n in range(motors)]
    over += [f"with power(P, ret=N): load(LT[{n}])\n" for n in range(lamps)]
    text = drawing(
        MOTOR
        + f'\nwith FIELD: M = [Motor(f"MTR9{{n}}").pin(Earth, PE) for n in range({motors})]'
        + f'\nwith MAIN: LT = [PilotLight(f"LT{{n}}") for n in range({lamps})]',
        f"{''.join(over)}{FED}\nwith power(PE): feed(M1.earth)",
    )
    found = pages(tmp_path, text)
    assert len(found) == 2
    assert [end.joins is not None for page in found for end in named(page, "pin")] == [True]


@pytest.mark.parametrize(
    ("text", "ends"),
    [
        pytest.param(text, ends, id=name)
        for name, text, ends in (
            (
                "another motor between",
                SPECIAL["a ground row that goes on from the earth pin of a motor to the next"],
                ["MTR1:PE (2-07)", "MTR2:PE (2-17)"],
            ),
            (
                "another sheet",
                SPECIAL["a ground row on another sheet than its motor"],
                ["MTR1:PE (2-07)"],
            ),
            (
                "a tail at the pin",
                SPECIAL["a ground row and a .pin() at one earth pin"],
                ["MTR1:PE (2-07)"],
            ),
            (
                "a tail at another earth pin",
                SPECIAL["a .pin() at one earth pin of a motor and a ground row to the other"],
                ["MTR1:PE2 (2-07)"],
            ),
            # The symbol of a valve has no earth pin that the line could run to.
            ("a valve", circuit("valve", "nothing"), ["SV1:PE (2-08)"]),
        )
    ],
)
def test_a_ground_row_apart_from_its_symbol_ends_in_the_name_and_the_place_of_the_pin(
    tmp_path: Path, text: str, ends: list[str]
) -> None:
    found = []
    for page in pages(tmp_path, text):
        assert all(glyph.joins is None for glyph in named(page, "pin"))
        refs = {e.at: e.text for e in page.placed.entries if e.layer == "references"}
        assert {glyph.text for glyph in named(page, "pin")} <= set(texts(page))
        found += [
            f"{glyph.text} {refs[AtSlot(index, 'refs')]}"
            for index, glyph in enumerate(page.placed.grid.glyphs)
            if glyph.kind == "pin"
        ]
    assert found == ends


def test_the_earth_mark_of_a_row_names_its_rail_only_beside_another_earth_rail(
    tmp_path: Path,
) -> None:
    (page,) = pages(tmp_path, circuit("neutral", "a terminal"))
    assert [glyph.text for glyph in named(page, "ground")] == ["PE"]
    alone = texts(page).count("PE")
    (page,) = pages(
        tmp_path,
        circuit("neutral", "a terminal").replace(
            'PE = Rail.earth("PE")\n', 'PE = Rail.earth("PE")\n    SE = Rail.earth("SE")\n'
        ),
    )
    assert texts(page).count("PE") == alone + 1


def composed(tmp_path: Path, text: str) -> tuple[Grid, BuiltProject]:
    """Return the cells of the one ladder sheet of *text*, and its build."""
    built = build(tmp_path, text)
    (sheet,) = [sheet for sheet in built.sheets if sheet.blocks]
    return grid(built, sheet), built


def joined_to(found: Grid, pin: str, symbol: int | None) -> Grid:
    """Return *found* with the last line to earth pin *pin* running up to glyph *symbol*."""
    last = max(i for i, glyph in enumerate(found.glyphs) if glyph.text == pin)
    glyphs = list(found.glyphs)
    assert glyphs[last].kind == "pin"
    glyphs[last] = replace(glyphs[last], joins=symbol)
    return replace(found, glyphs=tuple(glyphs))


def faults(found: Grid, built: BuiltProject) -> list[tuple[str, str]]:
    """Return the kind and the text of each fault of the page *found*."""
    (sheet,) = [sheet for sheet in built.sheets if sheet.blocks]
    return [(fault.kind, fault.text) for fault in check(found, built, sheet)]


def test_the_check_reports_a_ground_line_that_runs_to_the_wrong_symbol(tmp_path: Path) -> None:
    text = drawing(
        TWO_MOTORS,
        "with power(L1, L2, L3): load(M1)\nwith power(L1, L2, L3): load(M2)\n"
        "with power(PE), wire(X1.PE): feed(M2.earth)",
    )
    found, built = composed(tmp_path, text)
    assert faults(found, built) == []
    symbols = {glyph.device: i for i, glyph in enumerate(found.glyphs) if glyph.stubs}
    wrong = [("misjoined", "the line to MTR2:PE, which runs to the wrong symbol")]
    assert faults(joined_to(found, "MTR2:PE", symbols["MTR1"]), built) == wrong
    # Glyph 0 is the name of a rail.
    assert found.glyphs[0].kind == "rail"
    assert faults(joined_to(found, "MTR2:PE", 0), built) == wrong


def test_the_check_reports_two_ground_lines_that_run_to_one_earth_pin(tmp_path: Path) -> None:
    text = drawing(
        MOTOR,
        f"{FED}\nwith power(PE), wire(X1.PE): feed(M1.earth)\n"
        "with power(PE), wire(X1[1]): feed(M1.earth)",
    )
    found, built = composed(tmp_path, text)
    assert faults(found, built) == []
    (symbol,) = [glyph.joins for glyph in found.glyphs if glyph.joins is not None]
    both = [("misjoined", "the line to MTR1:PE, which runs to the wrong symbol")] * 2
    assert faults(joined_to(found, "MTR1:PE", symbol), built) == both


def test_the_check_reports_a_row_from_an_earth_pin_whose_name_is_missing(tmp_path: Path) -> None:
    """The name at the head of the row says that the row goes on from the pin."""
    found, built = composed(tmp_path, CHAINS["drive, and on from it through nothing"])
    assert faults(found, built) == []
    cells = {
        at: replace(cell, w=replace(cell.w, names=cell.w.names[:1]))
        if cell.w is not None and "VFD1:PE" in map(str, cell.w.names)
        else cell
        for at, cell in found.cells.items()
    }
    assert cells != found.cells
    assert ("loose", "the line at VFD1:PE, which ends in the air") in faults(
        replace(found, cells=cells), built
    )
