"""The colors of the circuits that stay live when the main switch is off."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from test_wire_circuits import built_with, listed
from test_wire_colors import HEAD, colors, ends, page_texts

import ferrule
from ferrule.built import BuiltProject
from ferrule.hardware import generic
from ferrule.parts import Through

BOTH_WAYS = pytest.mark.parametrize("backwards", [False, True], ids=["forwards", "backwards"])


def asked(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the problem and the hint of each question about what stays live."""
    each = [f for f in built.findings if f.code == "outside-unknown"]
    assert {f.level for f in each} <= {"info"}
    return [(f.problem, f.hint) for f in each]


def shown(built: BuiltProject, numbers: Iterable[str]) -> dict[str, str]:
    """Return the color of the wires of each of *numbers*, or its colors with "+" between them."""
    each = colors(built)
    return {number: "+".join(sorted(each[number])) for number in numbers}


@dataclass(frozen=True)
class Drawing:
    """The parts of a drawing file. The file can have those of each kind in either order.

    A sheet that hands points to another one is in the same item as that sheet.
    """

    supplies: tuple[str, ...]
    devices: tuple[str, ...]
    sheets: tuple[str, ...]

    def text(self, backwards: bool = False) -> str:
        """Return the drawing file without its head."""
        step = -1 if backwards else 1
        parts = (*self.supplies[::step], *self.devices[::step], *self.sheets[::step])
        places = 'MCC1, MCC2, MCC3 = Location("MCC1"), Location("MCC2"), Location("MCC3")\n'
        return places + "".join(parts)

    def edited(self, *changes: tuple[str, str]) -> Drawing:
        """Return the drawing with each old text replaced by its new text."""
        found = self
        for old, new in changes:
            assert old in "".join((*found.supplies, *found.devices, *found.sheets)), old
            found = Drawing(
                tuple(each.replace(old, new) for each in found.supplies),
                tuple(each.replace(old, new) for each in found.devices),
                tuple(each.replace(old, new) for each in found.sheets),
            )
        return found

    def plus(self, supply: str = "", device: str = "", sheet: str = "") -> Drawing:
        """Return the drawing with one more part of each kind."""
        return Drawing((*self.supplies, supply), (*self.devices, device), (*self.sheets, sheet))


# ── A main feed, and a feed from another panel ─────────────────────────

# F1 comes from another panel, and feeds a relay, a power supply and a transformer.
MAIN_FEED = 'with MAIN: L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
OTHER_FEED = 'with MCC2: F1, FN = Rail.supply("F1", neutral="FN", volts="120vac")\n'
PANEL = """\
with MAIN:
    C1 = Contactor("C1").pin("A2", FN)
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    T2 = Transformer("T2", primary="120vac", secondary="24vac").pin("X2", PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    F_24V, F_0V = PS2.pos("F24"), PS2.neg("F0")
    X1, X2 = T2.x1("X1"), T2.x2("X2")
    R1, R2, R3 = (ControlRelay(f"R{i}") for i in (1, 2, 3))
    FU1 = Fuse("FU1")
with FIELD:
    M1 = Motor("M1").pin(Earth, PE)
    LS1, LS2, LS3, LS4 = (LimitSwitch(f"LS{i}") for i in (1, 2, 3, 4))
"""
DISC1 = 'with MAIN: DISC1 = Disconnect("DISC1", main=True)\n'
SWITCHED = 'with power(L1, L2, L3), wire(DISC1("1L1,1L2,1L3")) as (A, B, C): ...'
# The rows of the main feed start at A, B and C.
LOADS = f"""\
with Sheet("Main"):
    {SWITCHED}
with Sheet("Loads"):
    with power(A, B, C), wire(C1("11,12,13")): load(M1)
    with power(A, B, C): load(PS1)
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1")): load(R1)
"""
OTHER_LOADS = """\
with Sheet("From the other panel"):
    with power(F1, ret=FN):
        with wire(FU1("20")): load(PS2)
        with wire(LS2.no("21")): load(C1)
    with power(F1, FN): load(T2)
    with power(F_24V, ret=F_0V), wire(LS3.no("22")): load(R2)
    with power(X1, ret=X2), wire(LS4.no("23")): load(R3)
"""
PLACED = Drawing((MAIN_FEED, OTHER_FEED), (PANEL, DISC1), (LOADS, OTHER_LOADS))
"""The example of the docs: the main feed goes through DISC1, and the other feed doesn't."""

BARE = PLACED.edited(("with MAIN: L1", "L1"), ("with MCC2: F1", "F1"))
"""The same drawing when it doesn't say where the supplies come from."""

MAIN_COLORS = {
    **{"L1": "BLK", "1L1": "BLK", "11": "BLK"},
    **{"24vdc": "BLU", "1": "BLU", "0vdc": "BLU"},
}
OTHER_COLORS = {
    **{"F1": "ORG", "20": "ORG", "21": "ORG", "FN": "WHT/ORG"},
    **{"F24": "ORG/BLU", "F0": "ORG/BLU", "22": "ORG/BLU"},
    **{"X1": "ORG", "23": "ORG", "X2": "WHT/ORG"},
}
RIGHT = MAIN_COLORS | OTHER_COLORS
ORDINARY = MAIN_COLORS | {
    **{"F1": "BLK", "20": "BLK", "21": "RED", "FN": "WHT"},
    **{"F24": "BLU", "F0": "BLU", "22": "BLU"},
    **{"X1": "RED", "23": "RED", "X2": "WHT"},
}
EMPTY = dict.fromkeys(RIGHT, "")

NO_SWITCH = [(DISC1, ""), (SWITCHED, "A, B, C = L1, L2, L3")]
NOT_SAID = (", main=True", "")
BREAKER = ('Disconnect("DISC1"', 'Breaker("DISC1", poles=3')
AHEAD = ("with power(A, B, C): load(PS1)", "with power(L1, L2, L3): load(PS1)")
# PS1 is ahead of the switch, and the wire from L1 to the switch is not.
TAPPED = {"L1": "BLK+ORG", "24vdc": "ORG/BLU", "1": "ORG/BLU", "0vdc": "ORG/BLU"}
SAYS_ORANGE = (
    'neutral="FN", volts="120vac"',
    'neutral="FN", volts="120vac", color="ORG,WHT/ORG"',
)
SAYS_USUAL = (
    'neutral="FN", volts="120vac"',
    'neutral="FN", volts="120vac", color="RED,WHT"',
)
IN_THE_PANEL = ("with MCC2: F1", "with MAIN: F1")
# The switch that the other feed has of its own. T2 is ahead of it.
ON_OTHER = ("with power(F1, ret=FN):", 'with power(F1, ret=FN), wire(CB9("19")):')
CB9 = 'with MAIN: CB9 = Breaker("CB9", poles=1)\n'
CB9_MAIN = CB9.replace("poles=1", "poles=1, main=True")
ONE_POLE = """\
from ferrule.parts import Through
class OnePole(Disconnect):
    poles = Through("1", "2", symbol="disconnect")
def MainPole(tag): return OnePole(tag, main=True)
def MainBreaker(tag): return Breaker(tag, poles=1, main=True)
"""
DISC9 = ONE_POLE + 'with MAIN: CB9 = OnePole("CB9")\n'
LOCAL = ('wire(C1("11,12,13"))', 'wire(C1("11,12,13"), DISC2("14,15,16"))')
DISC2 = 'with MAIN: DISC2 = Disconnect("DISC2")\n'
THREE_ROWS = (
    SWITCHED,
    'with power(L1), wire(S7("1L1")) as A: ...\n'
    '    with power(L2), wire(S8("1L2")) as B: ...\n'
    '    with power(L3), wire(S9("1L3")) as C: ...',
)


def of_one_pole(kind: str) -> list[tuple[str, str]]:
    """Return the changes that put three devices of the type *kind* in the place of DISC1."""
    return [
        (DISC1, f"{ONE_POLE}with MAIN: S7, S8, S9 = ({kind}(f'S{{i}}') for i in (7, 8, 9))\n"),
        THREE_ROWS,
    ]


# A shop's own type that has no class of ferrule's as its base.
THREE_PARTS = """\
from dataclasses import dataclass
from ferrule.device import Device
from ferrule.parts import Main, Through
@dataclass(kw_only=True)
class ThreeParts(Device):
    main: bool = Main()
    p7 = Through("1", "2", symbol="breaker", protects="breaker")
    p8 = Through("3", "4", symbol="breaker", protects="breaker")
    p9 = Through("5", "6", symbol="breaker", protects="breaker")
"""

# Each drawing has the colors that it must have, and whether the build asks.
CASES: dict[str, tuple[Drawing, dict[str, str], bool]] = {
    # ── With a main switch, the build opens it and follows the wires ────
    "the example": (PLACED, RIGHT, False),
    "a main breaker": (PLACED.edited(BREAKER), RIGHT, False),
    "a main switch, and a breaker on the other feed": (
        PLACED.edited(ON_OTHER).plus(device=CB9),
        RIGHT,
        False,
    ),
    "a main breaker, and a disconnect on the other feed": (
        PLACED.edited(BREAKER, ON_OTHER).plus(device=DISC9),
        RIGHT,
        False,
    ),
    "a main breaker, and a disconnect at one motor": (
        PLACED.edited(BREAKER, LOCAL).plus(device=DISC2),
        RIGHT,
        False,
    ),
    "a load ahead of the main switch": (PLACED.edited(AHEAD), RIGHT | TAPPED, False),
    "a load ahead of a main breaker": (PLACED.edited(BREAKER, AHEAD), RIGHT | TAPPED, False),
    "three main switches of one pole": (PLACED.edited(*of_one_pole("MainPole")), RIGHT, False),
    "three main breakers of one pole": (PLACED.edited(*of_one_pole("MainBreaker")), RIGHT, False),
    "a main breaker with three Through parts": (
        PLACED.edited(
            (DISC1, THREE_PARTS + DISC1.replace("Disconnect(", "ThreeParts(")),
            (THREE_ROWS[0], re.sub(r"S(\d)\(", lambda m: f"DISC1.p{m[1]}(", THREE_ROWS[1])),
        ),
        RIGHT,
        False,
    ),
    "two main switches in series": (
        PLACED.edited(
            ('wire(DISC1("1L1,1L2,1L3"))', 'wire(CB1("0L1,0L2,0L3"), DISC1("1L1,1L2,1L3"))')
        ).plus(device='with MAIN: CB1 = Breaker("CB1", poles=3, main=True)\n'),
        RIGHT | {"0L1": "BLK"},
        False,
    ),
    "a main switch for each of two feeds": (
        PLACED.edited(ON_OTHER).plus(device=CB9_MAIN),
        MAIN_COLORS
        | {"F1": "BLK+ORG", "19": "BLK", "20": "BLK", "21": "RED", "FN": "WHT+WHT/ORG"}
        | {"F24": "BLU", "F0": "BLU", "22": "BLU"}
        # T2 is ahead of CB9.
        | {"X1": "ORG", "23": "ORG", "X2": "WHT/ORG"},
        False,
    ),
    "a main switch in the field": (
        PLACED.edited(("with MAIN: DISC1", "with FIELD: DISC1")),
        RIGHT,
        False,
    ),
    "a main switch, and both supplies in the panel": (PLACED.edited(IN_THE_PANEL), RIGHT, False),
    "a main switch, and no location at the supplies": (BARE, RIGHT, False),
    "a main switch, and a switch in the other panel": (
        PLACED.edited(ON_OTHER).plus(device=CB9.replace("MAIN", "MCC2")),
        RIGHT,
        False,
    ),
    "a main switch, and a supply that nothing uses": (
        PLACED.plus(supply='U1, UN = Rail.supply("U1", neutral="UN", volts="120vac")\n'),
        RIGHT,
        False,
    ),
    # ── Without one, only a supply from another panel is orange ─────────
    "a switch that doesn't say that it is the main one": (PLACED.edited(NOT_SAID), RIGHT, False),
    "no switch": (PLACED.edited(*NO_SWITCH), RIGHT, False),
    "no main switch, and a disconnect on the other feed": (
        PLACED.edited(*NO_SWITCH, ON_OTHER).plus(device=DISC9),
        RIGHT,
        False,
    ),
    "fuses only": (PLACED.edited(*of_one_pole("Fuse")), RIGHT, False),
    "a load ahead of a switch that doesn't say it": (PLACED.edited(NOT_SAID, AHEAD), RIGHT, False),
    "both supplies in the panel": (PLACED.edited(NOT_SAID, IN_THE_PANEL), ORDINARY, False),
    "both supplies in one other panel": (
        PLACED.edited(NOT_SAID, ("with MAIN: L1", "with MCC2: L1")),
        ORDINARY,
        False,
    ),
    "both supplies in the panel, each with a disconnect": (
        PLACED.edited(NOT_SAID, IN_THE_PANEL, ON_OTHER).plus(device=DISC9),
        ORDINARY | {"19": "BLK"},
        False,
    ),
    "two feeds from other panels, and a color on one": (
        PLACED.edited(*NO_SWITCH, SAYS_ORANGE, ("with MAIN: L1", "with MCC1: L1")),
        RIGHT,
        False,
    ),
    "a color on the other feed, and no location": (
        BARE.edited(NOT_SAID, SAYS_ORANGE),
        RIGHT,
        False,
    ),
    "a color on the other feed, which is in the panel": (
        PLACED.edited(NOT_SAID, IN_THE_PANEL, SAYS_ORANGE),
        RIGHT,
        False,
    ),
    # ── The drawing doesn't say it ──────────────────────────────────────
    "no location at the supplies": (BARE.edited(NOT_SAID), EMPTY, True),
    "no location at the supplies, and a switch in the field": (
        BARE.edited(NOT_SAID, ("with MAIN: DISC1", "with FIELD: DISC1")),
        EMPTY,
        True,
    ),
    "no location at the supplies, and a disconnect on the other feed only": (
        BARE.edited(NOT_SAID, BREAKER, ON_OTHER).plus(device=DISC9),
        EMPTY | {"19": ""},
        True,
    ),
    "no location at one supply": (
        PLACED.edited(NOT_SAID, ("with MCC2: F1", "F1")),
        MAIN_COLORS | dict.fromkeys(OTHER_COLORS, ""),
        True,
    ),
    "no location at one supply, and nothing at the location of the other one": (
        PLACED.edited(NOT_SAID, ("with MAIN: L1", "L1")),
        EMPTY,
        True,
    ),
    "two feeds from other panels": (
        PLACED.edited(NOT_SAID, ("with MAIN: L1", "with MCC1: L1")),
        EMPTY,
        True,
    ),
    "devices in each of the two panels": (
        PLACED.edited(NOT_SAID, ON_OTHER).plus(device=CB9.replace("MAIN", "MCC2")),
        EMPTY,
        True,
    ),
}


@BOTH_WAYS
@pytest.mark.parametrize("case", CASES)
def test_a_live_wire_is_orange_and_a_dead_one_is_not(
    tmp_path: Path, case: str, backwards: bool
) -> None:
    drawing, wanted, asks = CASES[case]
    text = drawing.text(backwards)
    wanted = {number: color for number, color in wanted.items() if number != "1L1" or "1L1" in text}
    built = built_with(tmp_path, text)
    assert shown(built, wanted) == wanted
    assert colors(built)["PE"] == {"GRN"}
    assert len(asked(built)) == asks


# ── A tap ahead of the main switch, on a panel with one supply ─────────

ONE_SUPPLY = Drawing(
    ('with MAIN: L1, N = Rail.supply("L1", neutral="N", volts="120vac")\n',),
    (
        ONE_POLE + 'with MAIN: DISC1 = OnePole("DISC1", main=True)\n',
        """\
from ferrule.device import Device
from ferrule.parts import Load, Return
class Receptacle(Device):
    outlet = Load("L", Return("N"), symbol="box")
with MAIN:
    R1, R2 = (ControlRelay(f"R{i}").spare("13", "14") for i in (1, 2))
    LT1, REC1 = PilotLight("LT1"), Receptacle("REC1")
    FU1, FU9 = Fuse("FU1"), Fuse("FU9")
    TB1 = Strip("TB1", T=Terminals(4, wires=3))
""",
    ),
    (
        """\
with Sheet("Panel"):
    with power(L1, ret=N), wire(DISC1("1")):
        load(R1)
        load(R2)
""",
        """\
with Sheet("Service"):
    with power(L1, ret=N):
        with wire(FU9("90")):
            load(LT1)
            load(REC1)
""",
    ),
)
NO_FUSE = (
    '        with wire(FU9("90")):\n            load(LT1)\n            load(REC1)\n',
    "        load(LT1)\n        load(REC1)\n",
)


def by_ends(built: BuiltProject) -> dict[str, str]:
    """Return the color of each wire by its two ends, in the order of their names."""
    return {" ".join(sorted(pins)): color for pins, color in ends(built).items()}


@BOTH_WAYS
@pytest.mark.parametrize("bare", [False, True], ids=["in the panel", "no location"])
def test_a_tap_ahead_of_the_main_switch_is_orange_from_the_line_to_the_neutral(
    tmp_path: Path, bare: bool, backwards: bool
) -> None:
    drawing = ONE_SUPPLY.edited(("with MAIN: L1", "L1")) if bare else ONE_SUPPLY
    built = built_with(tmp_path, drawing.text(backwards))
    assert by_ends(built) == {
        # The main feed, and the wires that DISC1 cuts off.
        "DISC1:1 L1": "RED",
        "DISC1:2 R1:A1": "RED",
        "DISC1:2 R2:A1": "RED",
        "N R1:A2": "WHT",
        "N R2:A2": "WHT",
        # The tap. Its first wire is on the point L1, as the main feed is.
        "FU9:1 L1": "ORG",
        "FU9:2 LT1:X1": "ORG",
        "FU9:2 REC1:L": "ORG",
        "LT1:X2 N": "WHT/ORG",
        "N REC1:N": "WHT/ORG",
    }
    assert asked(built) == []


@BOTH_WAYS
def test_a_tap_with_no_fuse(tmp_path: Path, backwards: bool) -> None:
    built = built_with(tmp_path, ONE_SUPPLY.edited(NO_FUSE).text(backwards))
    each = by_ends(built)
    assert [each["DISC1:1 L1"], each["L1 LT1:X1"], each["L1 REC1:L"]] == ["RED", "ORG", "ORG"]
    assert [each["N R1:A2"], each["LT1:X2 N"], each["N REC1:N"]] == ["WHT", "WHT/ORG", "WHT/ORG"]


@BOTH_WAYS
def test_a_tap_on_a_terminal_of_the_main_feed(tmp_path: Path, backwards: bool) -> None:
    # The main feed goes through a fuse and a terminal to DISC1, and the tap starts at the terminal.
    rows = [
        '    with power(S, ret=N), wire(DISC1("1")): load(R1)\n',
        '    with power(S, ret=N), wire(FU9("90")): load(LT1)\n',
    ]
    feed = 'with Sheet("S"):\n    with power(L1), wire(FU1("5"), TB1[1]) as S: ...\n'
    sheet = feed + "".join(reversed(rows) if backwards else rows)
    drawing = Drawing(ONE_SUPPLY.supplies, ONE_SUPPLY.devices, (sheet,))
    each = by_ends(built_with(tmp_path, drawing.text(backwards)))
    assert each == {
        "FU1:1 L1": "RED",
        "FU1:2 TB1:1": "RED",
        "DISC1:1 TB1:1": "RED",
        "DISC1:2 R1:A1": "RED",
        "N R1:A2": "WHT",
        "FU9:1 TB1:1": "ORG",
        "FU9:2 LT1:X1": "ORG",
        "LT1:X2 N": "WHT/ORG",
    }


@BOTH_WAYS
def test_a_power_supply_ahead_of_the_main_switch(tmp_path: Path, backwards: bool) -> None:
    drawing = ONE_SUPPLY.plus(
        device="""\
with MAIN:
    PS9 = PowerSupply("PS9", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    R8, R9 = (ControlRelay(f"R{i}").spare("13", "14") for i in (8, 9))
P_24V, P_0V = PS9.pos("P24"), PS9.neg("P0")
DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
""",
        sheet="""\
with Sheet("24 V"):
    with power(L1, ret=N): load(PS9)
    with power(P_24V, ret=P_0V): load(R9)
    with power(DC_24V, ret=DC_0V): load(R8)
""",
    ).edited(("        load(R2)\n", "        load(R2)\n        load(PS1)\n"))
    built = built_with(tmp_path, drawing.text(backwards))
    wanted = {"P24": "ORG/BLU", "P0": "ORG/BLU", "24vdc": "BLU", "0vdc": "BLU"}
    assert shown(built, wanted) == wanted
    each = by_ends(built)
    assert [each["L1 PS9:L"], each["N PS9:N"], each["N PS1:N"]] == ["ORG", "WHT/ORG", "WHT"]


def test_a_wire_that_carries_the_main_feed_and_the_tap_is_on_the_main_feed(tmp_path: Path) -> None:
    # The drawing has no terminal behind FU1, so both wires start at the screw of FU1.
    drawing = Drawing(
        ONE_SUPPLY.supplies,
        ONE_SUPPLY.devices,
        (
            'with Sheet("S"):\n'
            '    with power(L1), wire(FU1("5")) as S: ...\n'
            '    with power(S, ret=N), wire(DISC1("1")): load(R1)\n'
            '    with power(S, ret=N), wire(FU9("90")): load(LT1)\n',
        ),
    )
    each = by_ends(built_with(tmp_path, drawing.text()))
    assert each["FU1:1 L1"] == "RED"
    assert {pins: color for pins, color in each.items() if "FU1:2" in pins} == {
        "DISC1:1 FU1:2": "RED",
        "FU1:2 FU9:1": "ORG",
    }


@pytest.mark.parametrize(
    ("loads", "color"), [(["LT1"], "WHT/ORG"), (["R1"], "WHT"), (["LT1", "R1"], "WHT")]
)
def test_the_neutral_of_a_tap_through_a_contact(
    tmp_path: Path, loads: list[str], color: str
) -> None:
    # The contact SS1 is between the neutral and the loads. Its wire to N has the color of the tap
    # only when no other load is behind it.
    ret = {name: "M" if name in loads else "N" for name in ("LT1", "R1")}
    drawing = Drawing(
        ONE_SUPPLY.supplies,
        (*ONE_SUPPLY.devices, 'with MAIN: SS1 = Pushbutton("SS1", contacts="NO")\n'),
        (
            'with Sheet("S"):\n'
            '    with power(N), wire(SS1("70")) as M: ...\n'
            f'    with power(L1, ret={ret["R1"]}), wire(DISC1("1")): load(R1)\n'
            f'    with power(L1, ret={ret["LT1"]}), wire(FU9("90")): load(LT1)\n',
        ),
    )
    built = built_with(tmp_path, drawing.text())
    (ground,) = [c for pins, c in by_ends(built).items() if pins.startswith("N SS1:")]
    assert ground == color
    behind = {
        pins: c for pins, c in by_ends(built).items() if "SS1:" in pins and "N" not in pins.split()
    }
    wanted = {"LT1": "WHT/ORG", "R1": "WHT"}
    assert sorted(behind.values()) == sorted(wanted[name] for name in loads)


def test_a_stated_color_covers_the_color_of_a_tap(tmp_path: Path) -> None:
    stated = ('volts="120vac")', 'volts="120vac", color="BRN,TAN")')
    built = built_with(tmp_path, ONE_SUPPLY.edited(stated).text())
    assert shown(built, ["L1", "90", "N"]) == {"L1": "BRN", "90": "BRN", "N": "TAN"}
    exception = built_with(
        tmp_path, ONE_SUPPLY.edited(('FU9("90")', 'FU9("90", color="VIO")')).text()
    )
    assert shown(exception, ["90"]) == {"90": "VIO"}


@BOTH_WAYS
@pytest.mark.parametrize(
    "extra", ["", 'U1, UN = Rail.supply("U1", neutral="UN", volts="120vac")\n']
)
@pytest.mark.parametrize("changes", [[], NO_SWITCH], ids=["a disconnect", "no switch"])
def test_a_panel_with_one_supply_and_no_tap_has_no_outside_circuit(
    tmp_path: Path, changes: list[tuple[str, str]], extra: str, backwards: bool
) -> None:
    # F1 is the output of a transformer behind the switch. A supply that nothing uses changes nothing.
    transformer = """\
with MAIN: T1 = Transformer("T1", primary="480vac", secondary="120vac").pin("X2", PE)
F1, FN = T1.x1("F1"), T1.x2("FN")
"""
    drawing = PLACED.edited(*changes, (OTHER_FEED, extra), (PANEL, transformer + PANEL))
    drawing = drawing.edited(
        (
            'with Sheet("Loads"):',
            'with Sheet("T1"):\n    with power(A, B): load(T1)\nwith Sheet("Loads"):',
        )
    )
    built = built_with(tmp_path, drawing.text(backwards))
    wanted = {number: color for number, color in ORDINARY.items() if number in colors(built)}
    assert len(wanted) >= len(ORDINARY) - 1
    assert shown(built, wanted) == wanted
    assert asked(built) == []


# ── Two panels with the same wiring can have different main switches ────


@dataclass(frozen=True)
class Panel:
    """A drawing in which `{main}` marks the main switch, and the wires that are outside.

    `live` has them with `main=True` on that switch, and `without` when no switch
    says it.
    """

    devices: tuple[str, ...]
    rows: tuple[str, ...]
    live: dict[str, str]
    without: dict[str, str] = field(default_factory=dict)
    supplies: tuple[str, ...] = (
        'with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',
    )

    def built(self, folder: Path, main: str, backwards: bool = False) -> BuiltProject:
        """Return the build with *main* in the place of the mark."""
        sheets = tuple(f'with Sheet("S{i}"):\n    {row}\n' for i, row in enumerate(self.rows, 1))
        devices = tuple(each.replace("{main}", main) + "\n" for each in self.devices)
        loads = "with MAIN: LT1 = PilotLight('LT1')\n"
        loads += (
            "with MAIN: R1, R2, R3 = (ControlRelay(f'R{i}').spare('13', '14') for i in (1, 2, 3))\n"
        )
        drawing = Drawing(self.supplies, (ONE_POLE, loads, *devices), sheets)
        # The types come first in either order.
        text = drawing.text(backwards)
        return built_with(folder, ONE_POLE + text.replace(ONE_POLE, ""))


THREE_LINES = 'with MAIN: L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
PUMP = (
    'with MAIN: DISC2, CB2 = Disconnect("DISC2"), Breaker("CB2", poles=3)',
    "with MAIN:\n"
    '    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)\n'
    'DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")',
    'with FIELD: M1 = Motor("M1").pin(Earth, PE)',
)
PUMP_ROWS = (
    "with power(L1, L2, L3), wire(DISC2): load(M1)",
    "with power(L1, L2, L3), wire(CB2): load(PS1)",
    "with power(DC_24V, ret=DC_0V): load(R1)",
)
LIGHT = {"LT1:X2 N": "WHT/ORG"}
# Two supplies can reach these wires, and the one that stays live keeps them live.
BACK_FED = {"DISC1:2 KU:13": "ORG", "KU:14 R1:A1": "ORG", "KG:14 R1:A1": "ORG"}

PANELS = {
    "a main breaker, and a tap with a disconnect of its own": Panel(
        (
            'with MAIN: CB1 = Breaker("CB1", "Main", poles=1{main})',
            'with MAIN: DS9 = OnePole("DS9", "Service light")',
        ),
        (
            'with power(L, ret=N), wire(CB1("1")): load(R1)',
            'with power(L, ret=N), wire(DS9("90")): load(LT1)',
        ),
        {"DS9:1 L": "ORG", "DS9:2 LT1:X1": "ORG"} | LIGHT,
    ),
    "the same wiring, and the disconnect is the main switch": Panel(
        (
            'with MAIN: CB1 = Breaker("CB1", "Service light", poles=1)',
            'with MAIN: DS9 = OnePole("DS9", "Main"{main})',
        ),
        (
            'with power(L, ret=N), wire(CB1("90")): load(LT1)',
            'with power(L, ret=N), wire(DS9("1")): load(R1)',
        ),
        {"CB1:1 L": "ORG", "CB1:2 LT1:X1": "ORG"} | LIGHT,
    ),
    "a disconnect on the branch of the pump": Panel(PUMP, PUMP_ROWS, {}, {}, (THREE_LINES,)),
    "the same, with the main breaker drawn": Panel(
        (*PUMP, 'with MAIN: CB0 = Breaker("CB0", poles=3{main})'),
        (
            "with power(L1, L2, L3), wire(CB0) as (A, B, C):\n"
            "        with wire(DISC2): load(M1)\n"
            "        with wire(CB2): load(PS1)",
            PUMP_ROWS[2],
        ),
        {},
        {},
        (THREE_LINES,),
    ),
    "the same, and a supply from another panel": Panel(
        PUMP,
        (*PUMP_ROWS, "with power(F, ret=FN): load(R2)"),
        {"F R2:A1": "ORG", "FN R2:A2": "WHT/ORG"},
        {"F R2:A1": "ORG", "FN R2:A2": "WHT/ORG"},
        (
            THREE_LINES,
            'with MCC2: F, FN = Rail.supply("F", neutral="FN", volts="120vac")\n',
        ),
    ),
    "a fuse ahead of everything, and a disconnect on one branch": Panel(
        ('with MAIN: FU1, TB1 = Fuse("FU1"), Strip("TB1", P=Bank(4))',)
        + ('with MAIN: DS9 = OnePole("DS9")',),
        (
            "with power(L), wire(FU1): feed(TB1.P)",
            "with power(TB1.P, ret=N), wire(DS9): load(R1)",
            "with power(TB1.P, ret=N): load(R2)",
        ),
        {},
    ),
    "a load ahead of the main breaker, and a disconnect behind it": Panel(
        (
            'with MAIN: CB0, CB2 = Breaker("CB0", poles=1{main}), Breaker("CB2", poles=1)',
            'with MAIN: DS1, TB1 = OnePole("DS1"), Strip("TB1", P=Bank(4))',
        ),
        (
            "with power(L), wire(CB0): feed(TB1.P)",
            "with power(TB1.P, ret=N), wire(DS1): load(R1)",
            "with power(TB1.P, ret=N), wire(CB2): load(R2)",
            "with power(L, ret=N): load(R3)",
        ),
        {"L R3:A1": "ORG", "N R3:A2": "WHT/ORG"},
    ),
    "two disconnects side by side": Panel(
        (
            'with MAIN: DISC1 = OnePole("DISC1"{main})',
            'with MAIN: DS9 = OnePole("DS9")',
        ),
        (
            "with power(L, ret=N), wire(DISC1): load(R1)",
            "with power(L, ret=N), wire(DS9): load(LT1)",
        ),
        {"DS9:1 L": "ORG", "DS9:2 LT1:X1": "ORG"} | LIGHT,
    ),
    # ── Locations play no part ──────────────────────────────────────────
    "a contact in the field on the tap": Panel(
        (
            'with MAIN: DISC1 = OnePole("DISC1"{main})',
            'with FIELD: LS1 = LimitSwitch("LS1", "Door")',
        ),
        (
            'with power(L, ret=N), wire(DISC1("1")): load(R1)',
            'with power(L, ret=N), wire(LS1.no("90")): load(LT1)',
        ),
        {"L LS1:13": "ORG", "LS1:14 LT1:X1": "ORG"} | LIGHT,
        {},
        ('L, N = Rail.supply("L", neutral="N", volts="120vac")\n',),
    ),
    "a main switch on the door, and the fuse of the tap in the panel": Panel(
        (
            'with Location("Door"): DISC1 = OnePole("DISC1"{main})',
            'with MAIN: FU9 = Fuse("FU9")',
        ),
        (
            "with power(L, ret=N), wire(DISC1): load(R1)",
            "with power(L, ret=N), wire(FU9): load(LT1)",
        ),
        {"FU9:1 L": "ORG", "FU9:2 LT1:X1": "ORG"} | LIGHT,
    ),
    "a main feed from another panel, through a fuse in the field": Panel(
        (
            'with FIELD: FU0 = Fuse("FU0")',
            'with MAIN: DISC1, TB1 = OnePole("DISC1"{main}), Strip("TB1", T=Terminals(1, wires=3))',
        ),
        (
            "with power(L), wire(FU0): feed(TB1[1])",
            "with power(TB1[1], ret=N), wire(DISC1): load(R1)",
            "with power(TB1[1], ret=N): load(LT1)",
        ),
        {"LT1:X1 TB1:1": "ORG"} | LIGHT,
        {},
        ('with MCC2: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',),
    ),
    # ── Other ways to the main switch ───────────────────────────────────
    "a relay in a socket on the tap": Panel(
        (
            'with MAIN: DISC1 = OnePole("DISC1"{main})',
            "from ferrule.hardware.automationdirect import RS4N_DE\n"
            'with MAIN: RM = RS4N_DE("RM", relays="K1..K4")\n'
            "K1, *_ = RM.relays",
        ),
        (
            "with power(L, ret=N), wire(DISC1): load(R1)",
            "with power(L, ret=N), wire(K1): load(LT1)",
        ),
        {"L RM:13": "ORG", "LT1:X1 RM:9": "ORG"} | LIGHT,
    ),
    "a neutral that a supply from another panel shares": Panel(
        ('with MAIN: DISC1 = OnePole("DISC1"{main})',),
        (
            "with power(L, ret=N), wire(DISC1): load(R1)",
            "with power(F, ret=N): load(R2)",
        ),
        {"F R2:A1": "ORG", "N R2:A2": "WHT/ORG"},
        {"F R2:A1": "ORG", "N R2:A2": "WHT/ORG"},
        (
            'with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',
            'with MCC2: F, FN = Rail.supply("F", neutral="FN", volts="120vac")\n',
        ),
    ),
    "a main switch behind a control transformer": Panel(
        (
            'with MAIN: T1 = Transformer("T1", primary="480vac", secondary="120vac")\n'
            'X1, X2 = T1.x1("X1"), T1.x2("X2")',
            'with MAIN: DISC1 = OnePole("DISC1"{main})',
        ),
        (
            "with power(L1, L2): load(T1)",
            "with power(X1, ret=X2), wire(DISC1): load(R1)",
            "with power(X1, ret=X2): load(R2)",
        ),
        {"R2:A1 X1": "ORG", "R2:A2 X2": "ORG"},
        {},
        ('with MAIN: L1, L2 = Rail.supply("L1", "L2", volts="480vac")\n',),
    ),
    "a generator behind the main switch": Panel(
        (
            'with MAIN: FU1, DISC1 = Fuse("FU1"), OnePole("DISC1"{main})',
            'with MAIN: KU, KG = (ControlRelay(t).spare("A1", "A2") for t in ("KU", "KG"))',
        ),
        (
            "with power(L), wire(FU1, DISC1, KU): load(R1)",
            "with power(G, ret=GN), wire(KG): load(R1)",
        ),
        {"G KG:13": "ORG", "GN R1:A2": "WHT/ORG"} | BACK_FED,
        # The generator can reach the fuse too when nothing says that DISC1 opens.
        {"G KG:13": "ORG", "GN R1:A2": "WHT/ORG", "DISC1:1 FU1:2": "ORG"} | BACK_FED,
        (
            'with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',
            'with MCC2: G, GN = Rail.supply("G", neutral="GN", volts="120vac")\n',
        ),
    ),
}


@BOTH_WAYS
@pytest.mark.parametrize("main", ["", ", main=True"], ids=["not said", "said"])
@pytest.mark.parametrize("case", PANELS)
def test_only_the_user_says_which_switch_is_the_main_one(
    tmp_path: Path, case: str, main: str, backwards: bool
) -> None:
    panel = PANELS[case]
    built = panel.built(tmp_path, main, backwards)
    each = by_ends(built)
    live = panel.live if main else panel.without
    assert {pins: each.get(pins) for pins in live} == live
    rest = {pins: color for pins, color in each.items() if pins not in live}
    assert {*rest.values()} <= {"BLK", "RED", "BLU", "WHT", "GRN"}, rest
    assert asked(built) == []


def test_a_transformer_with_a_grounded_output_ahead_of_the_main_switch(tmp_path: Path) -> None:
    panel = PANELS["a main switch behind a control transformer"]
    grounded = panel.devices[0].replace('secondary="120vac")', 'secondary="120vac").pin("X2", PE)')
    built = replace(panel, devices=(grounded, *panel.devices[1:])).built(tmp_path, ", main=True")
    each = by_ends(built)
    assert [each["R2:A1 X1"], each["R2:A2 X2"]] == ["ORG", "WHT/ORG"]
    # The main feed goes through T1 to DISC1.
    assert [each["L1 T1:H1"], each["DISC1:1 X1"], each["R1:A2 X2"]] == ["BLK", "RED", "WHT"]


# ── The line side and the load side of the main switch ─────────────────

# The generator G is behind the main switch.
GENERATOR = Drawing(
    (
        'with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',
        'with MCC3: G, GN = Rail.supply("G", neutral="GN", volts="120vac")\n',
    ),
    (
        ONE_POLE + 'with MAIN: DISC1 = OnePole("DISC1", main=True)\n',
        'with MAIN: FU1, FU2 = Fuse("FU1"), Fuse("FU2")\n',
        """\
with MAIN:
    TB = Strip("TB", A=Bank(6))
    R1, K2, LT1 = ControlRelay("R1"), ControlRelay("K2"), PilotLight("LT1")
""",
    ),
    (
        'with Sheet("S1"):\n    with power(L), wire(FU1("2")): feed(TB.A)\n',
        'with Sheet("S2"):\n    with power(TB.A, ret=N), wire(DISC1("3")): load(R1)\n',
        'with Sheet("S3"):\n    with power(G, ret=N), wire(K2("3")): load(R1)\n',
        'with Sheet("S4"):\n    with power(TB.A, ret=N), wire(FU2("90")): load(LT1)\n',
    ),
)
NO_TAP = (GENERATOR.sheets[3], "")
FUSE_IS_A_BREAKER = ('Fuse("FU1")', 'Breaker("FU1", poles=1)')
L_BARE, G_BARE = ("with MAIN: L,", "L,"), ("with MCC3: G,", "G,")
G_ORANGE = ('neutral="GN", volts="120vac"', 'neutral="GN", volts="120vac", color="ORG,WHT/ORG"')
G_HERE = ("with MCC3: G,", "with MAIN: G,")
G_LIVE = {"L": "RED", "2": "RED", "3": "ORG", "G": "ORG", "90": "ORG"}

PLACES: dict[str, list[tuple[str, str]]] = {
    "locations": [],
    "a color": [L_BARE, G_BARE, G_ORANGE],
    "a color, and both supplies in the panel": [G_HERE, G_ORANGE],
    "no locations": [L_BARE, G_BARE],
    "a location at the generator only": [L_BARE],
    "a location at the main feed only": [G_BARE],
    "both supplies in the panel": [G_HERE],
    "both supplies from other panels": [("with MAIN: L,", "with MCC2: L,")],
    "a device in each location": [("with MAIN: FU1, FU2 =", "with MCC3: FU1, FU2 =")],
}


@BOTH_WAYS
@pytest.mark.parametrize("tap", [True, False], ids=["a tap", "no tap"])
@pytest.mark.parametrize("breaker", [False, True], ids=["fuse", "breaker"])
@pytest.mark.parametrize("case", PLACES)
def test_the_main_feed_is_what_comes_in_on_the_line_side(
    tmp_path: Path, case: str, breaker: bool, tap: bool, backwards: bool
) -> None:
    # Where the supplies are declared changes nothing.
    changes = PLACES[case] + [FUSE_IS_A_BREAKER] * breaker + [NO_TAP] * (not tap)
    built = built_with(tmp_path, GENERATOR.edited(*changes).text(backwards))
    # One wire of 2 goes to the tap.
    wanted = G_LIVE | {"2": "ORG+RED"} if tap else {n: G_LIVE[n] for n in G_LIVE if n != "90"}
    assert shown(built, wanted) == wanted
    assert asked(built) == []
    # G feeds R1 behind the switch, so R1 stays live.
    each = by_ends(built)
    assert each["N R1:A2"] == "WHT/ORG"
    assert not tap or each["LT1:X2 N"] == "WHT/ORG"


@BOTH_WAYS
@pytest.mark.parametrize("ahead", ["FU1", "FU1, CB0"], ids=["a fuse", "a fuse and a breaker"])
def test_a_bypass_that_starts_ahead_of_other_devices_is_orange(
    tmp_path: Path, ahead: str, backwards: bool
) -> None:
    # The bypass passes fewer devices than the main feed does.
    drawing = GENERATOR.edited(
        NO_TAP, (GENERATOR.supplies[1], ""), ("power(G,", "power(L,"), ('FU1("2")', ahead)
    ).plus(device='with MAIN: CB0 = Breaker("CB0", poles=1)\n')
    each = by_ends(built_with(tmp_path, drawing.text(backwards)))
    main_feed = {"FU1:1 L", "DISC1:1 TB:1"}
    bypass = {"K2:13 L", "K2:14 R1:A1", "DISC1:2 R1:A1"}
    assert {pins: each[pins] for pins in main_feed | bypass} == {
        **dict.fromkeys(main_feed, "RED"),
        **dict.fromkeys(bypass, "ORG"),
    }
    assert each["N R1:A2"] == "WHT/ORG"


@BOTH_WAYS
@pytest.mark.parametrize("source", ["G", "L"], ids=["a generator", "a bypass of both"])
def test_what_comes_in_behind_two_main_switches_in_series_is_orange(
    tmp_path: Path, source: str, backwards: bool
) -> None:
    # The open CB1 cuts off the line side of DISC1, so only CB1 has a main feed.
    drawing = Drawing(
        GENERATOR.supplies if source == "G" else GENERATOR.supplies[:1],
        (
            """\
with MAIN:
    CB1, DISC1 = Breaker("CB1", poles=1, main=True), OnePole("DISC1", main=True)
""",
            """\
with MAIN:
    TB = Strip("TB", A=Bank(6))
    R1, R2, K2 = (ControlRelay(tag) for tag in ("R1", "R2", "K2"))
""",
        ),
        (
            'with Sheet("S1"):\n    with power(L), wire(CB1): feed(TB.A)\n',
            'with Sheet("S2"):\n    with power(TB.A, ret=N), wire(DISC1): load(R1)\n',
            f'with Sheet("S3"):\n    with power({source}, ret=N), wire(K2): load(R1)\n',
            # R2 is between the two switches, so it is dead.
            'with Sheet("S4"):\n    with power(TB.A, ret=N): load(R2)\n',
        ),
    )
    built = built_with(tmp_path, ONE_POLE + drawing.text(backwards))
    # The order of the sheets decides which wires share a terminal of TB.
    each = {pins.replace("TB:2", "TB:1"): color for pins, color in by_ends(built).items()}
    # The neutral of R1 is live as its line is, and that of R2 is dead as its line is.
    assert each == {
        "CB1:1 L": "RED",
        "CB1:2 TB:1": "RED",
        "DISC1:1 TB:1": "RED",
        "R2:A1 TB:1": "RED",
        "N R2:A2": "WHT",
        " ".join(sorted((source, "K2:13"))): "ORG",
        "K2:14 R1:A1": "ORG",
        "DISC1:2 R1:A1": "ORG",
        "N R1:A2": "WHT/ORG",
    }
    assert asked(built) == []


@BOTH_WAYS
def test_a_tapped_transformer_that_feeds_in_behind_the_main_switch_is_orange(
    tmp_path: Path, backwards: bool
) -> None:
    transformer = """\
with MAIN: T1 = Transformer("T1", primary="120vac", secondary="120vac")
G, GN = T1.x1("G"), T1.x2("GN")
"""
    drawing = GENERATOR.edited((GENERATOR.supplies[1], "")).plus(
        device=transformer, sheet='with Sheet("S5"):\n    with power(L, N): load(T1)\n'
    )
    built = built_with(tmp_path, drawing.text(backwards))
    assert shown(built, ["L", "3", "G", "90"]) == {
        "L": "BLK+ORG",
        "3": "ORG",
        "G": "ORG",
        "90": "ORG",
    }
    each = by_ends(built)
    assert [each["FU1:1 L"], each["L T1:H1"], each["N T1:H2"]] == ["BLK", "ORG", "WHT/ORG"]
    assert asked(built) == []


@BOTH_WAYS
def test_a_contact_beside_the_main_switch_keeps_the_wires_behind_it_live(
    tmp_path: Path, backwards: bool
) -> None:
    bypass = ('wire(DISC1("1"))', 'wire(Or(DISC1("1"), R9("1")))')
    drawing = ONE_SUPPLY.edited(bypass).plus(device='with MAIN: R9 = ControlRelay("R9")\n')
    built = built_with(tmp_path, drawing.text(backwards))
    each = by_ends(built)
    # L reaches both sides of the open switch, and what comes in on the line side is the main feed.
    assert [each["DISC1:1 L1"], each["L1 R9:13"]] == ["RED", "ORG"]
    assert shown(built, ["1", "90", "N"]) == {"1": "ORG", "90": "ORG", "N": "WHT/ORG"}
    assert asked(built) == []


# ── Devices behind the main switch ─────────────────────────────────────

# The main switch feeds TB, and a contact passes by the drive or the transformer behind it.
DRIVE_BYPASS = Drawing(
    (MAIN_FEED,),
    (
        DISC1,
        """\
with MAIN:
    V1 = Drive("V1", volts_in="480vac", volts_out="480vac").pin(Earth, PE)
    C1, C2 = Contactor("C1"), Contactor("C2")
    TB = Strip("TB", T=Terminals(3, wires=4))
with FIELD: M1 = Motor("M1").pin(Earth, PE)
""",
    ),
    (
        'with Sheet("S1"):\n    with power(L1, L2, L3), wire(DISC1): feed(TB["1..3"])\n',
        'with Sheet("S2"):\n    with power(TB["1..3"]): load(V1)\n',
        'with Sheet("S3"):\n    with power(V1.output), wire(C1): load(M1)\n',
        'with Sheet("S4"):\n    with power(TB["1..3"]), wire(C2): load(M1)\n',
    ),
)
TRANSFORMER_BYPASS = Drawing(
    ('with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n',),
    (
        ONE_POLE + 'with MAIN: DISC1 = OnePole("DISC1", main=True)\n',
        """\
with MAIN:
    T1 = Transformer("T1", primary="120vac", secondary="120vac").pin("X2", PE)
    TB = Strip("TB", A=Bank(6))
    K1, K2, R1, R2 = (ControlRelay(tag) for tag in ("K1", "K2", "R1", "R2"))
X = T1.x1("X")
""",
    ),
    (
        'with Sheet("S1"):\n    with power(L), wire(DISC1): feed(TB.A)\n',
        'with Sheet("S2"):\n    with power(TB.A, N): load(T1)\n',
        'with Sheet("S3"):\n    with power(X, ret=N), wire(K1): load(R1)\n',
        'with Sheet("S4"):\n    with power(TB.A, ret=N), wire(K2): load(R1)\n',
        'with Sheet("S5"):\n    with power(TB.A, ret=N): load(R2)\n',
    ),
)


@BOTH_WAYS
@pytest.mark.parametrize("changes", [[], [NOT_SAID]], ids=["a main switch", "none"])
@pytest.mark.parametrize(
    ("drawing", "wanted"),
    [(DRIVE_BYPASS, {"BLK", "GRN"}), (TRANSFORMER_BYPASS, {"BLK", "WHT", "GRN"})],
    ids=["drive", "transformer"],
)
def test_a_device_with_a_bypass_behind_the_main_switch_is_dead(
    tmp_path: Path,
    drawing: Drawing,
    wanted: set[str],
    changes: list[tuple[str, str]],
    backwards: bool,
) -> None:
    built = built_with(tmp_path, drawing.edited(*changes).text(backwards))
    assert {*ends(built).values()} == wanted
    assert asked(built) == []


@BOTH_WAYS
def test_a_generator_behind_one_main_switch_changes_nothing_at_the_other(
    tmp_path: Path, backwards: bool
) -> None:
    # The main feed of DISC2 goes through FU1 and T1. G comes in behind DISC1.
    second = """\
with MAIN:
    DISC2 = OnePole("DISC2", main=True)
    T1 = Transformer("T1", primary="120vac", secondary="24vac")
    R2 = ControlRelay("R2").spare("13", "14")
X, Y = T1.x1("X"), T1.x2("Y")
"""
    sheet = """\
with Sheet("S5"):
    with power(TB.A, N): load(T1)
    with power(X, ret=Y), wire(DISC2("5")): load(R2)
"""
    drawing = GENERATOR.edited(NO_TAP).plus(device=second, sheet=sheet)
    # The types come first in either order.
    text = ONE_POLE + drawing.text(backwards).replace(ONE_POLE, "")
    built = built_with(tmp_path, text)
    wanted = {"L": "BLK", "2": "BLK", "X": "RED", "5": "RED", "Y": "RED", "3": "ORG", "G": "ORG"}
    assert shown(built, wanted) == wanted
    each = by_ends(built)
    assert [each["N T1:H2"], each["N R1:A2"]] == ["WHT", "WHT/ORG"]
    assert asked(built) == []


@BOTH_WAYS
def test_the_neutral_of_a_dead_load_is_white_when_its_supply_goes_to_no_main_switch(
    tmp_path: Path, backwards: bool
) -> None:
    # R1 returns on FN, and only the main switch of L1 feeds it.
    drawing = Drawing(
        (ONE_SUPPLY.supplies[0], OTHER_FEED),
        ONE_SUPPLY.devices,
        (
            'with Sheet("S1"):\n    with power(L1, ret=FN), wire(DISC1("1")): load(R1)\n',
            'with Sheet("S2"):\n    with power(F1, ret=FN): load(R2)\n',
        ),
    )
    each = by_ends(built_with(tmp_path, drawing.text(backwards)))
    assert [each["FN R1:A2"], each["FN R2:A2"]] == ["WHT", "WHT/ORG"]


@BOTH_WAYS
def test_a_supply_that_no_row_uses_yet_counts(tmp_path: Path, backwards: bool) -> None:
    sheet = 'with Sheet("S"):\n    with power(F1, ret=FN): load(R8)\n'
    device = 'with MAIN: R8 = ControlRelay("R8").spare("13", "14")\n'
    built = built_with(
        tmp_path, Drawing((MAIN_FEED, OTHER_FEED), (device,), (sheet,)).text(backwards)
    )
    assert shown(built, ["F1", "FN"]) == {"F1": "ORG", "FN": "WHT/ORG"}
    # A supply with no location says nothing about the panel until a row uses it.
    for others in ((), (MAIN_FEED.replace("with MAIN: ", ""),)):
        drawing = Drawing((*others, OTHER_FEED), (device,), (sheet,))
        alone = built_with(tmp_path, drawing.text(backwards))
        assert shown(alone, ["F1", "FN"]) == {"F1": "RED", "FN": "WHT"}
        assert asked(alone) == []


# ── The keyword ────────────────────────────────────────────────────────


def test_only_a_switch_takes_main() -> None:
    with pytest.raises(TypeError, match="unexpected keyword argument 'main'"):
        generic.LimitSwitch("LS1", main=True)  # ty: ignore[unknown-argument]


def test_a_class_never_says_that_it_is_the_main_switch() -> None:
    wanted = r'write MainBreaker\("DISC1", main=True\) where you declare the switch'
    with pytest.raises(TypeError, match=wanted):
        type("MainBreaker", (generic.Breaker,), {}, main=True)
    with pytest.raises(TypeError, match=wanted):
        type("MainBreaker", (generic.Breaker,), {"main": True})
    with pytest.raises(TypeError, match="give the part another name"):
        type("MainBreaker", (generic.Breaker,), {"main": Through("1", "2")})


def test_a_value_of_main_that_is_no_bool_is_a_finding(tmp_path: Path) -> None:
    text = PLACED.edited(("main=True", 'main="yes"')).text()
    path = tmp_path / "panel.py"
    path.write_text(HEAD + text, encoding="utf-8")
    (finding,) = [f for f in ferrule.record(path).findings if f.code == "option-value"]
    assert (finding.message, finding.hint) == (
        "main='yes' is not allowed",
        "give main one of True, False",
    )


def test_the_default_of_a_bool_option_is_never_a_finding(tmp_path: Path) -> None:
    text = """\
from dataclasses import dataclass
from ferrule.device import Device
from ferrule.parts import Load, Return
with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")
@dataclass(kw_only=True)
class Lamp(Device):
    dimmed: bool = None
    element = Load("1", Return("2"), symbol="light")
with MAIN: X1 = Lamp("X1")
with Sheet("S"):
    with power(L, ret=N): load(X1)
"""
    assert len(by_ends(built_with(tmp_path, text))) == 2
    path = tmp_path / "panel.py"
    path.write_text(HEAD + text.replace('Lamp("X1")', 'Lamp("X1", dimmed=1)'), encoding="utf-8")
    assert "option-value" in {f.code for f in ferrule.record(path).findings}


def test_a_main_switch_with_no_wire_changes_no_color(tmp_path: Path) -> None:
    switch = ONE_POLE + 'with MAIN: DISC9 = OnePole("DISC9", main=True)\n'
    drawing = PLACED.edited(*NO_SWITCH)
    before = by_ends(built_with(tmp_path, drawing.text()))
    after = built_with(tmp_path, drawing.plus(device=switch).text())
    assert "device-unused" in {f.code for f in after.findings}
    assert by_ends(after) == before
    # The hint doesn't tell the user to write what the switch says already.
    ((_, hint),) = asked(built_with(tmp_path, BARE.edited(*NO_SWITCH).plus(device=switch).text()))
    assert "main=True" not in hint


# ── What the user writes when the build asks ───────────────────────────

ORANGE = 'color="ORG,WHT/ORG" on F1/FN'
DECLARE = (
    "declare the supply of this panel under the location that has the devices, and a supply from "
    "another panel under a location that has none"
)
USUAL = "On a supply that doesn't stay live, write its usual color"


def test_the_question_names_the_supplies_with_no_panel(tmp_path: Path) -> None:
    built = built_with(tmp_path, BARE.edited(NOT_SAID).text())
    assert asked(built) == [
        (
            "ferrule can't tell whether F1/FN or L1/L2/L3 stays live when the main switch is "
            "off, because the drawing doesn't say which panel F1/FN or L1/L2/L3 comes from. "
            "The wire colors that depend on it are empty.",
            f"{DECLARE}, or write main=True on the main switch, or write "
            f'{ORANGE} or color="ORG" on L1/L2/L3 if it stays live. {USUAL}',
        )
    ]
    # A drawing with no switch can't have the keyword.
    ((_, hint),) = asked(built_with(tmp_path, BARE.edited(*NO_SWITCH).text()))
    assert (
        hint == f'{DECLARE}, or write {ORANGE} or color="ORG" on L1/L2/L3 if it stays live. {USUAL}'
    )


def test_the_question_names_the_locations_that_say_nothing(tmp_path: Path) -> None:
    drawing, _, _ = CASES["devices in each of the two panels"]
    ((problem, hint),) = asked(built_with(tmp_path, drawing.text()))
    assert "because the drawing doesn't say which of MCC2 and Main is another panel." in problem
    assert hint == (
        f'write main=True on the main switch, or write {ORANGE} or color="ORG" on L1/L2/L3 if it '
        f"stays live. {USUAL}"
    )


L1_USUAL = ('"L3", volts="480vac"', '"L3", volts="480vac", color="BLK"')
# Each way that the hint names, with the colors that the drawing then has.
WAYS_OUT: dict[str, tuple[list[tuple[str, str]], dict[str, str]]] = {
    "the main switch": ([('"DISC1"', '"DISC1", main=True')], RIGHT),
    "the other feed stays live": ([SAYS_ORANGE], RIGHT),
    "no supply stays live": ([L1_USUAL, SAYS_USUAL], MAIN_COLORS | {"F24": "BLU", "X2": "WHT"}),
}


@BOTH_WAYS
@pytest.mark.parametrize("way", WAYS_OUT)
@pytest.mark.parametrize("case", [case for case, (_, _, asks) in CASES.items() if asks])
def test_each_way_that_the_hint_names_removes_the_question(
    tmp_path: Path, case: str, way: str, backwards: bool
) -> None:
    drawing, _, _ = CASES[case]
    changes, wanted = WAYS_OUT[way]
    built = built_with(tmp_path, drawing.edited(*changes).text(backwards))
    assert asked(built) == []
    assert shown(built, wanted) == wanted


@pytest.mark.parametrize(
    ("other", "wanted"), [("MCC2", RIGHT), ("MAIN", ORDINARY)], ids=["another", "the same"]
)
@pytest.mark.parametrize("case", [case for case in CASES if case.startswith("no location at the")])
def test_the_location_of_each_supply_removes_the_question(
    tmp_path: Path, case: str, other: str, wanted: dict[str, str]
) -> None:
    placed = (
        ("L1, L2, L3 = Rail", "with MAIN: L1, L2, L3 = Rail"),
        ("F1, FN = Rail", f"with {other}: F1, FN = Rail"),
    )
    built = built_with(tmp_path, CASES[case][0].edited(*placed).text())
    assert asked(built) == []
    assert shown(built, wanted) == wanted


def test_an_error_in_the_drawing_does_not_hide_the_question(tmp_path: Path) -> None:
    drawing = BARE.edited(NOT_SAID).plus(device='with MAIN: R9 = ControlRelay("R9")\n')
    built = built_with(tmp_path, drawing.text())
    assert [f.code for f in built.findings if f.level == "error"] == ["device-unused"]
    assert len(asked(built)) == 1


def test_an_outside_color_with_no_neutral_covers_the_neutral(tmp_path: Path) -> None:
    stated = ('neutral="FN", volts="120vac"', 'neutral="FN", volts="120vac", color="ORG"')
    built = built_with(tmp_path, BARE.edited(*NO_SWITCH, stated).text())
    assert listed(built, "F1", "FN", "F24", "L1") == ["ORG", "WHT/ORG", "ORG/BLU", "BLK"]
    assert asked(built) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # An orange phase is no outside color.
        ('"L3", volts="480vac"', '"L3", volts="480vac", color="BRN,ORG,YEL"'),
        # This says that F1 doesn't stay live, and L1 can still stay live.
        ('neutral="FN", volts="120vac"', 'neutral="FN", volts="120vac", color="BRN,TAN"'),
    ],
)
def test_any_other_color_on_one_supply_leaves_the_question(
    tmp_path: Path, old: str, new: str
) -> None:
    built = built_with(tmp_path, BARE.edited(NOT_SAID, (old, new)).text())
    assert len(asked(built)) == 1


@pytest.mark.parametrize("changes", [[], [NOT_SAID]], ids=["a main switch", "none"])
def test_the_place_of_a_supply_counts_for_what_it_feeds_when_it_has_a_color_of_its_own(
    tmp_path: Path, changes: list[tuple[str, str]]
) -> None:
    stated = ('neutral="FN", volts="120vac"', 'neutral="FN", volts="120vac", color="BRN,TAN"')
    built = built_with(tmp_path, PLACED.edited(*changes, stated).text())
    assert listed(built, "F1", "21", "FN", "F24") == ["BRN", "BRN", "TAN", "ORG/BLU"]
    assert asked(built) == []


THIRD = {
    "supply": 'with MCC3: G1, GN = Rail.supply("G1", neutral="GN", volts="120vac")\n',
    "device": 'with MAIN: R8 = ControlRelay("R8").spare("13", "14")\n',
    "sheet": 'with Sheet("Third"):\n    with power(G1, ret=GN): load(R8)\n',
}


def test_two_feeds_from_other_panels_beside_the_main_one(tmp_path: Path) -> None:
    built = built_with(tmp_path, PLACED.plus(**THIRD).text())
    assert shown(built, RIGHT) == RIGHT
    assert listed(built, "G1", "GN") == ["ORG", "WHT/ORG"]
    assert asked(built) == []


def test_the_colors_that_the_hint_names_settle_three_supplies(tmp_path: Path) -> None:
    third = THIRD | {"supply": THIRD["supply"].removeprefix("with MCC3: ")}
    drawing = BARE.edited(*NO_SWITCH).plus(**third)
    ((problem, hint),) = asked(built_with(tmp_path, drawing.text()))
    assert "whether F1/FN or G1/GN or L1/L2/L3 stays live" in problem
    assert hint.endswith(". On a supply that doesn't stay live, write its usual color")
    stated = drawing.edited(
        SAYS_ORANGE,
        ('"L3", volts="480vac"', '"L3", volts="480vac", color="BLK"'),
        ('neutral="GN", volts="120vac"', 'neutral="GN", volts="120vac", color="RED"'),
    )
    built = built_with(tmp_path, stated.text())
    wanted = {"L1": "BLK", "24vdc": "BLU", "F1": "ORG", "F24": "ORG/BLU", "G1": "RED"}
    assert shown(built, wanted) == wanted
    assert asked(built) == []


SAME = """\
[wire_colors]
outside_ac = "BLK"
outside_dc = "BLU"
outside_neutral = "WHT"
ac_control = "BLK"
"""


def test_a_drawing_whose_colors_depend_on_no_answer_gets_no_question(tmp_path: Path) -> None:
    built = built_with(tmp_path, BARE.edited(NOT_SAID).text(), SAME)
    wanted = {"L1": "BLK", "24vdc": "BLU", "F1": "BLK", "21": "BLK", "FN": "WHT", "F24": "BLU"}
    assert shown(built, wanted) == wanted
    assert asked(built) == []


def test_a_color_that_an_ordinary_circuit_has_too_settles_nothing(tmp_path: Path) -> None:
    table = '[wire_colors]\noutside_ac = "BLK"\n'
    stated = ('volts="120vac")\n', 'volts="120vac", color="BLK")\n')
    drawing = PLACED.edited(*NO_SWITCH, ("with MCC2: F1", "F1"), ("with MAIN: L1", "L1"))
    supplies = drawing.supplies[0], drawing.supplies[1].replace(*stated)
    text = Drawing(supplies, drawing.devices, drawing.sheets).text()
    built = built_with(tmp_path, text, table)
    assert listed(built, "24vdc", "F24") == ["", ""]
    # The hint suggests no color that settles nothing.
    ((_, hint),) = asked(built)
    assert hint == (
        f"{DECLARE}, or write the outside color on it if it stays live. "
        f"Give `outside_ac` a color of its own in `wire_colors` first. {USUAL}"
    )


def test_a_supply_with_no_voltage_needs_one_before_its_color(tmp_path: Path) -> None:
    drawing = BARE.edited(*NO_SWITCH, ('neutral="FN", volts="120vac")', 'neutral="FN")'))
    ((_, hint),) = asked(built_with(tmp_path, drawing.text()))
    assert hint == (
        f'{DECLARE}, or write color="ORG" on L1/L2/L3 if it stays live. '
        f"State the voltage of F1/FN first, with volts=. {USUAL}"
    )


# ── The table, the page and the exceptions ─────────────────────────────


@pytest.mark.parametrize(
    "switch",
    [
        'FusedDisconnect("DISC1", amps=30, main=True)',
        # A part of a catalog, and a class of the shop that is made from it.
        'QO360("DISC1", main=True)',
        'Labeled("DISC1", main=True)',
    ],
)
def test_other_kinds_of_main_switch(tmp_path: Path, switch: str) -> None:
    parts = (
        'class QO360(Breaker, poles=3): part, amps = "QO360", 60\n'
        'class Labeled(QO360): labels = {"1": "L1"}\n'
    )
    old = 'Disconnect("DISC1", main=True)'
    text = PLACED.edited((old, switch), (PANEL, parts + PANEL)).text()
    built = built_with(tmp_path, text)
    assert shown(built, RIGHT) == RIGHT
    # The table's colors are no exceptions, so no page prints them.
    assert not any("ORG" in page for page in page_texts(built, "us"))


def test_the_shop_table_sets_the_outside_colors(tmp_path: Path) -> None:
    table = '[wire_colors]\noutside_ac = "YEL"\noutside_dc = "PNK"\noutside_neutral = "GRY"\n'
    built = built_with(tmp_path, PLACED.text(), table)
    assert listed(built, "F1", "FN", "F24", "X2") == ["YEL", "GRY", "PNK", "GRY"]


def test_an_exception_on_an_outside_wire_prints_on_the_page(tmp_path: Path) -> None:
    text = PLACED.edited(('LS2.no("21")', 'LS2.no("21", color="BRN")')).text()
    built = built_with(tmp_path, text)
    assert listed(built, "21", "20") == ["BRN", "ORG"]
    assert any("BRN" in page for page in page_texts(built, "us"))


def test_a_grounded_dc_side_outside_is_white_and_orange(tmp_path: Path) -> None:
    built = built_with(tmp_path, PLACED.text() + 'PS2.pin("-", PE)\n')
    assert listed(built, "F24", "F0") == ["ORG/BLU", "WHT/ORG"]


def test_a_named_circuit_of_a_device_on_an_outside_feed_has_the_color_of_its_name(
    tmp_path: Path,
) -> None:
    text = PLACED.text() + (
        'with MAIN: SR1 = SafetyRelay("SR1", volts="24vdc").pin("A1", F_24V).pin("A2", F_0V)\n'
        'with Sheet("Stop"):\n    with power(SR1.s11): sense(SR1.s12)\n'
    )
    built = built_with(tmp_path, text, '[wire_colors]\nsafety_signal = "YEL"\n')
    assert {color for pins, color in ends(built).items() if "SR1:S11" in pins} == {"YEL"}


# ── One switch for two supplies ────────────────────────────────────────

BOTH = Drawing(
    (
        'with MAIN: L1, L2 = Rail.supply("L1", "L2", volts="480vac")\n',
        OTHER_FEED,
    ),
    (
        DISC1,
        """\
with MAIN:
    T1 = Transformer("T1", primary="480vac", secondary="120vac").pin("X2", PE)
    X1, X2 = T1.x1("X1"), T1.x2("X2")
    R1, R2 = ControlRelay("R1").spare("13", "14"), ControlRelay("R2").spare("13", "14")
""",
    ),
    (
        """\
with Sheet("S"):
    with power(L1, L2, F1), wire(DISC1("1L1,1L2,1F1")) as (A, B, C): ...
    with power(A, B): load(T1)
    with power(X1, ret=X2): load(R1)
    with power(C, ret=FN): load(R2)
""",
    ),
)


@BOTH_WAYS
@pytest.mark.parametrize("place", ["placed", "bare", "from two other panels"])
@pytest.mark.parametrize("switch", [("", ""), BREAKER], ids=["disconnect", "breaker"])
def test_one_switch_for_both_supplies_leaves_no_outside_circuit(
    tmp_path: Path, place: str, switch: tuple[str, str], backwards: bool
) -> None:
    changes = {
        "placed": [],
        "bare": [("with MAIN: L1", "L1"), ("with MCC2: F1", "F1")],
        "from two other panels": [("with MAIN: L1", "with MCC1: L1")],
    }
    drawing = BOTH.edited(switch, *changes[place])
    wanted = {"L1": "BLK", "1L1": "BLK", "X1": "RED", "F1": "RED", "1F1": "RED", "FN": "WHT"}
    built = built_with(tmp_path, drawing.text(backwards))
    assert shown(built, wanted) == wanted
    assert asked(built) == []


def test_the_main_disconnect_cuts_off_a_part_of_the_other_supply(tmp_path: Path) -> None:
    drawing = BOTH.plus(
        device='with MAIN: R3 = ControlRelay("R3").spare("13", "14")\n',
        sheet='with Sheet("T"):\n    with power(F1, ret=FN): load(R3)\n',
    )
    built = built_with(tmp_path, drawing.text())
    # 1F1 is dead with DISC1 off, and F1 still feeds R3.
    wanted = {"L1": "BLK", "1L1": "BLK", "F1": "ORG+RED", "1F1": "RED", "FN": "WHT+WHT/ORG"}
    assert shown(built, wanted) == wanted
    each = by_ends(built)
    assert [each["DISC1:5 F1"], each["F1 R3:A1"], each["FN R3:A2"]] == ["RED", "ORG", "WHT/ORG"]
    assert asked(built) == []


# ── DC supplies ────────────────────────────────────────────────────────

CABINET = Drawing(
    (MAIN_FEED, 'with MCC2: D24, D0 = Rail.supply("D24", neutral="D0", volts="24vdc")\n'),
    (
        DISC1,
        """\
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    R1, R2 = ControlRelay("R1").spare("13", "14"), ControlRelay("R2").spare("13", "14")
with FIELD: LS1 = LimitSwitch("LS1")
""",
    ),
    (
        'with Sheet("S"):\n'
        '    with power(L1, L2, L3), wire(DISC1("1L1,1L2,1L3")): load(PS1)\n'
        "    with power(DC_24V, ret=DC_0V): load(R1)\n",
        'with Sheet("T"):\n    with power(D24, ret=D0), wire(LS1.no("2")): load(R2)\n',
    ),
)
CABINET_COLORS = {"L1": "BLK", "1L1": "BLK", "24vdc": "BLU"}


@BOTH_WAYS
def test_a_dc_supply_from_another_panel_is_orange_and_blue(tmp_path: Path, backwards: bool) -> None:
    wanted = CABINET_COLORS | {"D24": "ORG/BLU", "2": "ORG/BLU", "D0": "WHT/ORG"}
    built = built_with(tmp_path, CABINET.text(backwards))
    assert shown(built, wanted) == wanted
    assert asked(built) == []


@BOTH_WAYS
def test_a_24_v_rail_in_the_panel_of_the_480_v_supply_has_its_normal_color(
    tmp_path: Path, backwards: bool
) -> None:
    drawing = CABINET.edited(NOT_SAID, ("with MCC2", "with MAIN"))
    built = built_with(tmp_path, drawing.text(backwards))
    wanted = CABINET_COLORS | {"D24": "BLU", "2": "BLU", "D0": "WHT/BLU"}
    assert shown(built, wanted) == wanted
    assert asked(built) == []


def test_a_line_of_a_dc_supply_can_have_the_color_of_a_grounded_conductor(tmp_path: Path) -> None:
    drawing = CABINET.edited(
        NOT_SAID,
        ("with MCC2: ", ""),
        ("with MAIN: L1", "L1"),
        ('"D24", neutral="D0"', '"D24", "D0"'),
    )
    ((_, hint),) = asked(built_with(tmp_path, drawing.text()))
    assert 'color="ORG/BLU" on D0/D24 or ' in hint or 'color="ORG/BLU" on D24/D0 or ' in hint
    # The 0 V rail can be bonded in the other panel, and its color then says so.
    stated = drawing.edited(('volts="24vdc")\n', 'volts="24vdc", color="ORG/BLU,WHT/ORG")\n'))
    fixed = built_with(tmp_path, stated.text())
    assert listed(fixed, "L1", "D24", "D0") == ["BLK", "ORG/BLU", "WHT/ORG"]
    assert asked(fixed) == []


def test_a_disconnect_on_one_rail_of_a_dc_supply(tmp_path: Path) -> None:
    # The 0 V rail feeds nothing, so R1 is dead when DISC1 opens only the 24 V rail.
    text = (
        ONE_POLE
        + """\
with MAIN:
    P, M = Rail.supply("P", "M", volts="24vdc")
    DISC1 = OnePole("DISC1", main=True)
    R1, R2 = (ControlRelay(f"R{i}").spare("13", "14") for i in (1, 2))
with Sheet("S"):
    with power(P, ret=M), wire(DISC1("1")): load(R1)
"""
    )
    built = built_with(tmp_path, text)
    assert shown(built, ["P", "1", "M"]) == {"P": "BLU", "1": "BLU", "M": "BLU"}
    tapped = built_with(tmp_path, text + "    with power(P, ret=M): load(R2)\n")
    each = by_ends(tapped)
    assert [each["DISC1:1 P"], each["P R2:A1"]] == ["BLU", "ORG/BLU"]
    assert [each["M R1:A2"], each["DISC1:2 R1:A1"]] == ["BLU", "BLU"]


# ── Supplies with two lines ────────────────────────────────────────────


@BOTH_WAYS
@pytest.mark.parametrize("second", [False, True], ids=["one main switch", "two"])
def test_a_power_supply_on_two_lines_ahead_of_the_main_switch(
    tmp_path: Path, second: bool, backwards: bool
) -> None:
    # The pin N of PS1 is on the line L2, so that wire belongs to the main feed too.
    drawing = Drawing(
        ('with MAIN: L1, L2 = Rail.supply("L1", "L2", volts="240vac")\n',),
        (
            """\
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="240vac", volts_out="24vdc").pin(Earth, PE)
P, M = PS1.pos("P"), PS1.neg("M")
""",
            """\
with MAIN:
    CB1 = Breaker("CB1", poles=2)
    DISC1 = OnePole("DISC1", main=True)
    R1, R2 = ControlRelay("R1"), ControlRelay("R2")
""",
            'with MAIN: CB9, R9 = Breaker("CB9", poles=2, main=True), ControlRelay("R9")\n'
            if second
            else "",
        ),
        (
            """\
with Sheet("S1"):
    with power(L1, L2), wire(CB1) as (A, B): ...
    with power(A, ret=B): load(PS1)
""",
            """\
with Sheet("S2"):
    with power(P, ret=M), wire(DISC1): load(R1)
    with power(P, ret=M): load(R2)
""",
            """\
with Sheet("S3"):
    with power(L1, L2), wire(CB9) as (C, D): ...
    with power(C, ret=D): load(R9)
"""
            if second
            else "",
        ),
    )
    each = by_ends(built_with(tmp_path, ONE_POLE + drawing.text(backwards)))
    live = {pins for pins, color in each.items() if "ORG" in color}
    assert live == {"P R2:A1", "M R2:A2"}


T2 = """\
with MAIN: T2 = Transformer("T2", primary="120vac", secondary="24vac")
A, B = T2.x1("A"), T2.x2("B")
"""
PS2 = """\
with MAIN: PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
A, B = PS2.pos("A"), PS2.neg("B")
"""


@BOTH_WAYS
@pytest.mark.parametrize(
    ("unit", "row"),
    [(T2, "power(X, Y): load(T2)"), (PS2, "power(X, ret=Y): load(PS2)")],
    ids=["transformer", "power supply"],
)
def test_the_return_of_a_dead_load_when_its_supply_feeds_a_second_main_switch(
    tmp_path: Path, unit: str, row: str, backwards: bool
) -> None:
    # DISC1 opens X, so Y takes back the current of R1. The unit is on X and Y, ahead of DISC2.
    drawing = Drawing(
        GENERATOR.supplies[:1],
        (
            """\
with MAIN: T1 = Transformer("T1", primary="120vac", secondary="120vac")
X, Y = T1.x1("X"), T1.x2("Y")
""",
            unit,
            """\
with MAIN:
    DISC1, DISC2 = OnePole("DISC1", main=True), OnePole("DISC2", main=True)
    R1, R2 = ControlRelay("R1"), ControlRelay("R2")
""",
        ),
        (
            """\
with Sheet("S1"):
    with power(L, N): load(T1)
    with power(X, ret=Y), wire(DISC1): load(R1)
""",
            f"""\
with Sheet("S2"):
    with {row}
    with power(A, ret=B), wire(DISC2): load(R2)
""",
        ),
    )
    each = by_ends(built_with(tmp_path, ONE_POLE + drawing.text(backwards)))
    assert not [pins for pins, color in each.items() if "ORG" in color]


@BOTH_WAYS
def test_a_terminal_that_contacts_connect_to_both_lines_has_one_color(
    tmp_path: Path, backwards: bool
) -> None:
    # K1 to K4 turn the current through SV1 around. All of it is on a tap.
    drawing = Drawing(
        ('with MAIN: P, M = Rail.supply("P", "M", volts="24vdc")\n',),
        (
            """\
with MAIN:
    DISC1, R1 = OnePole("DISC1", main=True), ControlRelay("R1")
    K1, K2, K3, K4 = (ControlRelay(f"K{i}") for i in (1, 2, 3, 4))
""",
            """\
with MAIN: TB = Strip("TB", T=Terminals(2, wires=4))
with FIELD: SV1 = GasValve("SV1", volts="24vdc")
""",
        ),
        (
            'with Sheet("S1"):\n    with power(P, ret=M), wire(DISC1): load(R1)\n',
            """\
with Sheet("S2"):
    with power(P), wire(K1): feed(TB[1])
    with power(P), wire(K2): feed(TB[2])
    with power(TB[1], ret=TB[2]): load(SV1)
K3.pin("13", M).pin("14", TB[1])
K4.pin("13", M).pin("14", TB[2])
""",
        ),
    )
    each = by_ends(built_with(tmp_path, ONE_POLE + drawing.text(backwards)))
    dead = {"DISC1:1 P", "DISC1:2 R1:A1", "M R1:A2"}
    assert {pins: each[pins] for pins in each if pins not in dead} == dict.fromkeys(
        each.keys() - dead, "ORG/BLU"
    )
    assert {each[pins] for pins in dead} == {"BLU"}


# ── Devices that several circuits feed ─────────────────────────────────

# A drive with a 24 V input for its control circuit, beside its three phases.
DUAL = """\
from dataclasses import dataclass
from ferrule.parts import Input, Load, Return, Source, Supply
@dataclass(kw_only=True)
class Dual(Drive):
    takes = {**Drive.takes, "volts_dc": ("volts", "plus", "common")}
    volts_dc: str | None = None
    common, plus = Source("DCM", minus=True), Source("+24V")
    forward = Input("FWD")
    AUX
    west = "R/L1 S/L2 T/L3 PE DCM +24V FWD 24E"
with MAIN: V1 = Dual("V1", volts_in="480vac", volts_out="480vac", volts_dc="24vdc").pin(Earth, PE)
with FIELD: LS8 = LimitSwitch("LS8")
with Sheet("Drive"):
    with power(A, B, C): load(V1)
    with power(V1.plus), wire(LS8.no("80")): sense(V1.forward)
V1.pin("24E", FROM)
"""


@BOTH_WAYS
@pytest.mark.parametrize("aux", ['aux = Load("24E", symbol="box")', 'aux = Input(Supply("24E"))'])
@pytest.mark.parametrize(
    ("source", "color"), [("F_24V", "ORG/BLU"), ("DC_24V", "BLU")], ids=["other feed", "same feed"]
)
def test_a_device_with_two_power_inputs_is_fed_by_both(
    tmp_path: Path, aux: str, source: str, color: str, backwards: bool
) -> None:
    text = DUAL.replace("AUX", aux).replace("FROM", source)
    built = built_with(tmp_path, PLACED.text(backwards) + text)
    assert listed(built, "80") == [color]


TRANSFER = """\
with MAIN:
    T1 = Transformer("T1", primary="480vac", secondary="120vac").pin("X2", PE)
    PS3 = PowerSupply("PS3", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    R4 = ControlRelay("R4").spare("13", "14")
S1, S2 = T1.x1("S1"), T1.x2("S2")
P_24V, P_0V = PS3.pos("P24"), PS3.neg("P0")
with Sheet("Transfer"):
    with power(A, B): load(T1)
    with power(S1), wire(R1("30")): load(PS3)
    with power(F1, ret=FN), wire(R2): load(PS3)
    with power(P_24V, ret=P_0V): load(R4)
"""


@pytest.mark.parametrize("changes", [[], [NOT_SAID]], ids=["a main switch", "none"])
def test_a_wire_that_a_live_and_a_dead_feed_can_reach_is_live(
    tmp_path: Path, changes: list[tuple[str, str]]
) -> None:
    # R1 and R2 each bring one feed to wire 30, and PS3 is behind it. F1 stays live.
    built = built_with(tmp_path, PLACED.edited(*changes).text() + TRANSFER)
    assert listed(built, "30", "P24", "P0") == ["ORG", "ORG/BLU", "ORG/BLU"]
    assert listed(built, "S1", "1L1", "F1", "20") == ["BLK", "BLK", "ORG", "ORG"]


def test_a_feed_that_can_reach_back_to_the_main_switch_keeps_the_wires_after_it_live(
    tmp_path: Path,
) -> None:
    text = """\
MCC2 = Location("MCC2")
with MAIN: L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MCC2: F1, FN = Rail.supply("F1", neutral="FN", volts="120vac")
with MAIN:
    CB9 = OnePole("CB9", main=True)
    R1, R2, R3 = (ControlRelay(f"R{i}") for i in (1, 2, 3))
with Sheet("S"):
    with power(L1), wire(CB9("1")) as A: ...
    with power(A), wire(R1("30")): load(R3)
    with power(F1, ret=FN), wire(R2): load(R3)
"""
    built = built_with(tmp_path, ONE_POLE + text)
    # F1 stays live with the disconnect off, and it can reach wire 1.
    assert listed(built, "L1", "1", "30", "F1", "FN") == ["RED", "ORG", "ORG", "ORG", "WHT/ORG"]


def behind(unit: str) -> str:
    """Return a power supply PS3 that *unit*, another power supply, feeds."""
    return f"""\
with MAIN:
    PS3 = PowerSupply("PS3", volts_in="24vdc", volts_out="12vdc").pin(Earth, PE)
    R4 = ControlRelay("R4").spare("13", "14")
P_12V, P_0V = PS3.pos("P12"), PS3.neg("P0")
with Sheet("12 V"):
    with power({unit}.pos, ret={unit}.neg): load(PS3)
    with power(P_12V, ret=P_0V): load(R4)
"""


@pytest.mark.parametrize(("unit", "color"), [("PS1", "BLU"), ("PS2", "ORG/BLU")])
def test_a_second_power_supply_behind_the_first_is_on_the_same_feed(
    tmp_path: Path, unit: str, color: str
) -> None:
    assert listed(built_with(tmp_path, PLACED.text() + behind(unit)), "P12", "P0") == [color, color]


@BOTH_WAYS
def test_a_shared_0_v_says_nothing_about_the_supply_behind_it(
    tmp_path: Path, backwards: bool
) -> None:
    # The 0 V of PS1 and PS2 is one point, and PS3 is on the 24 V of PS1.
    shared = PLACED.edited(('PS2.neg("F0")', "DC_0V")).plus(
        device='with MAIN: TB2 = Strip("TB2", T=Terminals(2, wires=3))\nPS2.pin("-", TB2[1])\n',
        sheet='with Sheet("0 V"):\n    with power(DC_0V): feed(TB2[1])\n',
    )
    if backwards:
        shared = Drawing(shared.supplies, shared.devices, shared.sheets[::-1])
    shared = shared.text()
    built = built_with(tmp_path, shared + behind("PS1"))
    # The 24 V feeds a power supply here, so it is a power circuit. PS2 keeps the shared 0 V live.
    wanted = {"P12": "BLU", "P0": "BLU", "24vdc": "BLK", "F24": "ORG/BLU", "0vdc": "ORG/BLU"}
    assert shown(built, wanted) == wanted
    assert asked(built) == []


LEADS_ONLY = """\
with MAIN:
    FU1, R1 = Fuse("FU1"), ControlRelay("R1").spare("13", "14")
with FIELD: LT1 = PilotLight("LT1", leads={"X1": "BK", "X2": "BK"})
with Sheet("S"):
    with power(L1, ret=N), wire(FU1("1")): load(R1)
    with power(F1, ret=FN): load(LT1)
"""


def test_the_color_of_a_supply_that_feeds_only_leads_answers_for_the_other_supply(
    tmp_path: Path,
) -> None:
    # No wire takes the color of F1, and the wires of L1 depend on it.
    def drawn(color: str, of_main: str = "", placed: bool = False, table: str = "") -> BuiltProject:
        main, other = ("with MAIN: ", "with MCC2: ") if placed else ("", "")
        supplies = (
            f'{main}L1, N = Rail.supply("L1", neutral="N", volts="120vac"{of_main})\n',
            f'{other}F1, FN = Rail.supply("F1", neutral="FN", volts="120vac"{color})\n',
        )
        return built_with(tmp_path, Drawing(supplies, (LEADS_ONLY,), ()).text(), table)

    ((_, hint),) = asked(drawn(""))
    assert 'color="ORG,WHT/ORG" on F1/FN' in hint
    built = drawn(', color="ORG,WHT/ORG"')
    assert shown(built, ["L1", "1", "N"]) == {"L1": "RED", "1": "RED", "N": "WHT"}
    assert not {"outside-unknown", "color-unused"} & {f.code for f in built.findings}
    # The outside color is right also when L1 states its own color, or when the locations answer.
    for built in (
        drawn(', color="ORG,WHT/ORG"', ', color="BLK,WHT"'),
        drawn(', color="ORG,WHT/ORG"', placed=True),
    ):
        assert [f.code for f in built.findings if f.level == "warning"] == []
        assert asked(built) == []
    # Any other color has no effect, and neither has one that the shop gives to an ordinary circuit.
    same = '[wire_colors]\noutside_ac = "RED"\n'
    for built in (
        drawn(', color="VIO,WHT"', placed=True),
        drawn(', color="RED,WHT"', placed=True, table=same),
    ):
        assert [f.code for f in built.findings if f.level == "warning"] == ["color-unused"]


BATTERY = """\
from dataclasses import dataclass
from ferrule.device import Device
from ferrule.parts import Source
@dataclass(kw_only=True)
class Battery(Device):
    takes = {"volts": ("volts", "pos", "neg")}
    volts: str | None = None
    pos, neg = Source("+"), Source("-", minus=True)
with MAIN:
    BAT1 = Battery("BAT1", volts="24vdc")
    R4 = ControlRelay("R4").spare("13", "14")
with FIELD: LS5 = LimitSwitch("LS5")
with Sheet("Battery"):
    with power(BAT1.pos), wire(LS5.no("40")): load(R4)
R4.pin("A2", BAT1.neg)
"""


@pytest.mark.parametrize(
    "drawing", [ONE_SUPPLY, PLACED, PLACED.edited(NOT_SAID)], ids=["one feed", "two", "no main"]
)
def test_a_source_with_no_feed_in_the_drawing_has_its_normal_color(
    tmp_path: Path, drawing: Drawing
) -> None:
    assert listed(built_with(tmp_path, drawing.text() + BATTERY), "40") == ["BLU"]
