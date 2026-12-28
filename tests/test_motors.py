"""Each motor's table current, and the checks on the contactors and overloads of motors.

The NEC numbers come from the data file nec.toml. Every horsepower, current
and range in these drawings is made up.
"""

from __future__ import annotations

import re
import tomllib
from fractions import Fraction
from pathlib import Path

import pytest
from refused import class_mistake
from test_resolve import reverse, shuffle
from texts import without_ratings

import ferrule
from ferrule.built import BuiltMotor, BuiltProject
from ferrule.data import hp_value, motor_columns, motor_current, overload_max, problems
from ferrule.device import Device
from ferrule.grid.page import package
from ferrule.quantities import Unusable, Voltage
from ferrule.scene import Text
from ferrule.style import STYLE

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

TYPES = """
from ferrule.device import Device
from ferrule.parts import Load, Through
from ferrule.quantities import HP

class OnePhase(Device):
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings"), "volts": ("volts", "windings")}
    windings = Load("1", Return("2"), symbol="motor_1ph")

class DCMotor(OnePhase):
    windings = Load("1", Return("2"), symbol="motor")

class Fan(Motor, phases=1):
    part = "FAN-1"

class OwnFan(Motor, phases=1):
    windings = Load("L", Return("N"), symbol="motor_1ph")

class OnePhaseMotor(Motor):
    windings = Load("L", Return("N"), symbol="motor_1ph")

class WrongFan(Motor, phases=1):
    windings = Load("U", "V", "W", symbol="motor_3ph")

class Brushed(Motor):
    windings = Load("A1", Return("A2"), symbol="motor")

class SixLead(Motor):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class FixedSixLead(Motor, phases=3):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class Rated(Contactor):
    poles = Through(
        ("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True,
        rating=HP(5, volts="RATED"),
    )

class Shunt(Device):
    takes = {"hp": ("size", "windings"), "volts": ("volts", "windings")}
    windings = Load("A1", "F1", Return("A2"), Return("F2"))

class OnePole(Device):
    contactor = True
    poles = Through(("1", "2"), default=True, rating=HP(5, volts="RATED"))
"""

STARTER = "with power(L1, L2, L3):\n    with wire(C1, OL1): load(MTR1)"


def drawing(devices: str, sheet: str, rated: str = "480vac") -> str:
    """Return a drawing with a 480 VAC supply and a 120 VAC one, *devices* in Main and *sheet* in S."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        f"{TYPES.replace('RATED', rated)}\n"
        'MAIN = Location("Main")\n'
        'PE = Rail.earth("PE")\n'
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
        'UL, UN = Rail.supply("UL", neutral="UN", volts="120vac")\n'
        "with MAIN:\n"
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in (sheet or "pass").splitlines())
    )


def starter(motor: str, overload: str = "", contactor: str = "", kind: str = "Contactor") -> str:
    """Return OL1 fitted to C1, and MTR1, with the keywords that each one writes."""
    return (
        f'OL1 = Overload("OL1"{", " + overload if overload else ""})\n'
        f'C1 = {kind}("C1"{", " + contactor if contactor else ""}).mount(OL1)\n'
        f'MTR1 = Motor("MTR1"{", " + motor if motor else ""}).pin(Earth, PE)\n'
        'C1.spare("A1", "A2")\n'
        'OL1.spare("95", "96", "97", "98")'
    )


def build(
    tmp_path: Path, devices: str, sheet: str = STARTER, rated: str = "480vac"
) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet, rated), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def motor(built: BuiltProject, device: str = "MTR1") -> BuiltMotor:
    return next(m for m in built.motors if m.device == device)


def found(built: BuiltProject) -> list[tuple[str, str, str, str]]:
    """Return each finding as (code, level, message, hint), without the notes on parts with no rating."""
    return [(f.code, f.level, f.message, f.hint) for f in without_ratings(built.findings)]


TABLE_430_250 = (
    "NFPA, NFPA 70, National Electrical Code, 2026 edition, "
    "Table 430.250, viewer page 415, printed page 70-412"
)


# ── The data ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "hp"),
    [
        ("1/6", Fraction(1, 6)),
        ("1/2", Fraction(1, 2)),
        ("1-1/2", Fraction(3, 2)),
        ("7-1/2", Fraction(15, 2)),
        ("10", Fraction(10)),
        ("0", None),
        ("1-2", None),
        ("1.5", None),
        (1.5, None),
        ("", None),
    ],
)
def test_a_horsepower_reads_as_the_table_prints_it(text: object, hp: Fraction | None) -> None:
    assert hp_value(text) == hp


def test_an_hp_cell_that_is_not_text_is_reported() -> None:
    text = (
        '[sources.book]\npublisher = "NFPA"\ntitle = "NEC"\nedition = "2026"\npage = "1"\n'
        "retrieved = 2026-12-04\nbook = true\n"
        '[sizes]\ncolumns = ["hp", "source"]\nrows = [[0.5, "book"], ["1/2", "book"]]\n'
    )
    assert problems(tomllib.loads(text)) == [
        'row 1 of sizes: write hp as text, such as "1/2" or "7-1/2"'
    ]


@pytest.mark.parametrize(
    ("phases", "hp", "volts", "amps"),
    [
        (3, 5, 460, 7.6),
        (3, 0.5, 115, 4.4),
        (3, 7.5, 575, 9.0),
        (3, 50, 200, 150.0),
        (1, 1 / 3, 115, 7.2),
        (1, 1 / 6, 230, 2.2),
        (1, 10, 208, 55.0),
    ],
)
def test_the_tables_give_the_full_load_current_of_an_ac_motor(
    phases: int, hp: float, volts: int, amps: float
) -> None:
    row = motor_current(phases, hp, volts)
    assert row is not None
    assert row[0] == amps


def test_a_cell_that_the_table_leaves_blank_gives_no_current() -> None:
    assert motor_current(3, 3, 115) is None
    assert motor_current(3, 4, 460) is None
    assert motor_current(1, 1, 460) is None


def test_each_column_covers_the_rated_voltages_of_its_heading() -> None:
    assert [(v, low, high) for v, low, high, _ in motor_columns(3)] == [
        (115, 110, 120),
        (200, 200, 200),
        (208, 208, 208),
        (230, 220, 240),
        (460, 440, 480),
        (575, 550, 600),
    ]
    assert [v for v, *_ in motor_columns(1)] == [115, 200, 208, 230]


def test_430_32_a_1_allows_125_or_115_percent_of_the_nameplate_current() -> None:
    rows = overload_max()
    assert [(motor, percent) for motor, percent, _ in rows] == [
        ("service factor 1.15 or more", 125.0),
        ("temperature rise 40 °C or less", 125.0),
        ("all others", 115.0),
    ]
    assert rows[0][2].cite == (
        "NFPA, NFPA 70, National Electrical Code, 2026 edition, "
        "430.32(A)(1), viewer page 396, printed page 70-393"
    )


# ── The table current of each motor ─────────────────────────────────────


@pytest.mark.parametrize("volts", ["460vac", "480vac", "440..480vac"])
def test_a_three_phase_motor_reads_its_current_from_table_430_250(
    tmp_path: Path, volts: str
) -> None:
    built = build(tmp_path, starter(f'hp=5, volts="{volts}"'))
    found_motor = motor(built)
    assert (found_motor.hp, found_motor.phases, found_motor.flc) == (5.0, 3, 7.6)
    assert found_motor.source == TABLE_430_250
    assert (found_motor.contactors, found_motor.overloads) == (("C1",), ())
    assert found(built) == []


@pytest.mark.parametrize(
    "declared",
    [
        'OnePhase("MTR1", hp=1/2, volts="115vac")',
        'Motor("MTR1", hp=1/2, volts="115vac", phases=1).pin(Earth, Rail.earth("PE"))',
        'Fan("MTR1", hp=1/2, volts="115vac").pin(Earth, Rail.earth("PE"))',
    ],
)
def test_a_single_phase_motor_reads_its_current_from_table_430_248(
    tmp_path: Path, declared: str
) -> None:
    devices = f"MTR1 = {declared}"
    built = build(tmp_path, devices, "with power(UL, ret=UN): load(MTR1)")
    found_motor = motor(built)
    assert (found_motor.phases, found_motor.flc) == (1, 9.8)
    assert found_motor.source == (
        "NFPA, NFPA 70, National Electrical Code, 2026 edition, "
        "Table 430.248, viewer page 414, printed page 70-411"
    )


WINDINGS = 'phases=1, but the windings of {} have symbol="{}"'


@pytest.mark.parametrize(
    ("declared", "messages"),
    [
        ('SixLead("MTR1", phases=1)', [WINDINGS.format("SixLead", "motor_3ph")]),
        ('Brushed("MTR1", phases=1)', [WINDINGS.format("Brushed", "motor")]),
        ('FixedSixLead("MTR1", phases=1)', ["phases=1 is not allowed: FixedSixLead allows 3"]),
        ('Fan("MTR1", phases=3)', ["phases=3 is not allowed: Fan allows 1"]),
        (
            'OnePhaseMotor("MTR1", phases=3)',
            ['phases=3, but the windings of OnePhaseMotor have symbol="motor_1ph"'],
        ),
        ('WrongFan("MTR1")', [WINDINGS.format("WrongFan", "motor_3ph")]),
        ('OnePhaseMotor("MTR1")', []),
        ('SixLead("MTR1", phases=3)', []),
        ('OwnFan("MTR1", phases=1)', []),
        ('SixLead("MTR1")', []),
        ('Brushed("MTR1")', []),
    ],
)
def test_a_motor_never_takes_phases_that_its_windings_dont_have(
    tmp_path: Path, declared: str, messages: list[str]
) -> None:
    built = build(tmp_path, f"MTR1 = {declared}", "with power(L1): ...")
    found = [f for f in built.findings if f.code == "option-value"]
    assert [f.message for f in found] == messages
    # The hint names the class line when the class wrote the number.
    if declared.startswith("WrongFan"):
        assert found[0].hint == (
            'remove phases=1 from the class that fixes it, or write symbol="motor_1ph" on these windings'
        )


@pytest.mark.parametrize(
    ("keywords", "reason"),
    [
        ('hp=5, volts="400vac"', "NEC Table 430.250 has no column for 400 VAC"),
        ('hp=5, volts="208..230vac"', "NEC Table 430.250 has no column for 208..230 VAC"),
        ('hp=3, volts="115vac"', "NEC Table 430.250 gives no current for 3 hp at 115 V"),
        ('hp=4, volts="460vac"', "NEC Table 430.250 gives no current for 4 hp at 460 V"),
        ('hp=60, volts="460vac"', "NEC Table 430.250 gives no current for 60 hp at 460 V"),
        (
            'hp=5, volts="90vdc"',
            "the motor runs on 90 VDC, and the build reads the tables of AC motors only",
        ),
    ],
)
def test_a_motor_that_the_tables_dont_cover_gets_the_reason(
    tmp_path: Path, keywords: str, reason: str
) -> None:
    built = build(tmp_path, starter(keywords))
    found_motor = motor(built)
    assert (found_motor.flc, found_motor.source) == (Unusable(reason), None)


def test_a_motor_that_states_no_voltage_reads_the_voltage_across_it(tmp_path: Path) -> None:
    found_motor = motor(build(tmp_path, starter("hp=5")))
    assert found_motor.volts == Voltage(480, 480, ac=True, dc=False)
    assert (found_motor.phases, found_motor.flc, found_motor.source) == (3, 7.6, TABLE_430_250)


# A single-phase fan with two speeds, the lead of each behind a relay of its own.
FAN = (
    "class Fan(Device):\n"
    '    takes = {"hp": ("size", "run"), "volts": ("volts", "run")}\n'
    '    run = Load("HI", "LO", "COM", symbol="SYMBOL")\n'
    'R1, R2 = ControlRelay("R1").spare("coil"), ControlRelay("R2").spare("coil")\n'
    'E1, E2, E3 = Rail.supply("E1", "E2", "E3", volts="230vac")\n'
)
SPEEDS = (
    "with power(E1):\n    with wire(R1) as hi: ...\nwith power(LOW):\n"
    '    with wire(R2) as lo: ...\nM1.pin({"HI": hi, "LO": lo, "COM": E2})'
)


@pytest.mark.parametrize("low", ["E1", "E3"])
def test_a_fan_with_two_speeds_has_the_phases_that_its_type_states(
    tmp_path: Path, low: str
) -> None:
    """The fan has three leads on two or three lines, and its type says that it is single-phase (#620)."""
    devices = FAN.replace("SYMBOL", "motor_1ph") + 'M1 = Fan("M1", hp=0.5)'
    built = build(tmp_path, devices, SPEEDS.replace("LOW", low))
    assert [f.message for f in built.errors] == []
    fan = motor(built, "M1")
    assert (fan.phases, fan.flc) == (1, 4.9)
    assert "Table 430.248" in str(fan.source)


STATE = 'write symbol="motor_3ph" or symbol="motor_1ph" on '
NO_PHASES = "nothing states whether the motor has one phase or three"
# The words of a note that says how to state the phases.
HOW = ("motor_3ph", "motor_1ph")


def phase_notes(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return the level, the message and the hint of each `motor-phases` note."""
    return [(f.level, f.message, f.hint) for f in built.findings if f.code == "motor-phases"]


def no_phases(name: str, place: str) -> tuple[str, str, str]:
    """Return the note on motor *name*, whose symbol is stated at *place*."""
    problem = (
        f"The symbol of {name} doesn't state whether the motor has one phase or three, "
        "so the build can't look up its full-load current in the NEC tables."
    )
    return "info", problem, STATE + place


@pytest.mark.parametrize("symbol", ["motor", "box"])
def test_a_motor_whose_symbol_states_no_phases_gets_the_reason(tmp_path: Path, symbol: str) -> None:
    devices = FAN.replace("SYMBOL", symbol) + 'M1 = Fan("M1", hp=0.5)\nF1 = Fuse("F1")'
    sheet = SPEEDS.replace("LOW", "E1").replace("power(E1)", "power(E1), wire(F1)", 1)
    built = build(tmp_path, devices, sheet)
    fan = motor(built, "M1")
    assert (fan.phases, fan.flc, fan.source) == (None, Unusable(NO_PHASES), None)
    assert phase_notes(built) == [no_phases("M1", "run in the class Fan")]
    (note,) = [f for f in built.findings if f.message.startswith("F1 states no rating.")]
    assert f"The build can't tell M1's full-load current: {NO_PHASES}." in note.message


# A motor with three leads whose symbol states no phases.
PLAIN = (
    "class Plain(Device):\n"
    '    takes = {"hp": ("size", "coils"), "fla": ("draw", "coils"), "volts": ("volts", "coils")}\n'
    '    coils = Load("T1", "T2", "T3", symbol="motor")\n'
)


@pytest.mark.parametrize(
    ("device", "keywords"),
    [
        ('X1 = Fuse("X1", poles=3)', "hp=5, fla=7"),
        ('X1 = Fuse("X1", poles=3, amps=20)', "hp=5, fla=7"),
        ('X1 = Contactor("X1", hp=5).spare("coil")', "hp=5, fla=7"),
        ('X1 = Contactor("X1").spare("coil")', "hp=5, fla=7"),
        ('X1 = Overload("X1", amps=(6, 9)).spare("trip")', "hp=5, fla=7"),
        ('X1 = Overload("X1").spare("trip")', "hp=5"),
        ("", "hp=5, fla=7"),
    ],
    ids=[
        "a fuse with no rating",
        "a fuse with a rating",
        "a contactor with a rating",
        "a contactor with no rating",
        "an overload with a range",
        "an overload with no range",
        "the rails alone",
    ],
)
def test_a_motor_with_no_phases_gets_one_note_whatever_feeds_it(
    tmp_path: Path, device: str, keywords: str
) -> None:
    devices = f'{PLAIN}{device}\nM1 = Plain("M1", {keywords})'
    row = f"with power(L1, L2, L3){', wire(X1)' if device else ''}: load(M1)"
    built = build(tmp_path, devices, row)
    assert built.errors == []
    assert phase_notes(built) == [no_phases("M1", "coils in the class Plain")]
    (note,) = [f for f in built.findings if f.code == "motor-phases"]
    lines = drawing(devices, row).splitlines()
    assert lines[note.where.line - 1].strip() == f'M1 = Plain("M1", {keywords})'
    # No other finding says what to write.
    others = [f"{f.message} {f.hint}" for f in built.findings if f is not note]
    assert not [each for each in others if any(word in each for word in HOW)]


def test_the_note_on_a_fuse_says_why_it_gives_the_nameplate_current(tmp_path: Path) -> None:
    devices = f'{PLAIN}F1 = Fuse("F1", poles=3)\nM1 = Plain("M1", hp=5, fla=7)'
    built = build(tmp_path, devices, "with power(L1, L2, L3), wire(F1): load(M1)")
    (note,) = [f for f in built.findings if f.code == "rating-missing"]
    assert note.message == (
        "F1 states no rating. It feeds M1. M1's full-load current is 7 A on its nameplate. "
        f"The build can't tell the current in the NEC tables: {NO_PHASES}. "
        "The build sizes no breaker or fuse for a motor."
    )


def test_a_motor_on_a_voltage_that_the_build_cant_tell_gets_the_note(tmp_path: Path) -> None:
    devices = (
        f'{PLAIN}A, B, C = Rail.supply("A", "B", "C")\nM1 = Plain("M1", hp=5)\nM2 = Plain("M2")'
    )
    built = build(tmp_path, devices, "with power(A, B, C):\n    load(M1)\n    load(M2)")
    level, problem, hint = no_phases("M1", "coils in the class Plain")
    # M2 states no hp=, so it needs no table.
    assert phase_notes(built) == [(level, problem, f"{hint}. For a DC motor, state its DC voltage")]


@pytest.mark.parametrize("body", ['part = "1234"', 'labels = {"T1": "U"}'])
def test_the_note_names_the_class_that_declares_the_part(tmp_path: Path, body: str) -> None:
    """A subclass that changes something else has no symbol to correct."""
    devices = f'{PLAIN}class Line(Plain):\n    {body}\nM1 = Line("M1", hp=5)'
    built = build(tmp_path, devices, "with power(L1, L2, L3): load(M1)")
    assert phase_notes(built) == [no_phases("M1", "coils in the class Plain")]


@pytest.mark.parametrize(
    ("contactor", "code", "said", "hint"),
    [
        (
            'OnePole("C1")',
            "contactor-unchecked",
            "nothing states whether M1 has one phase or three, "
            "so the build did not check the rating of C1",
            "check by hand that C1 can switch M1",
        ),
        (
            'NoRating("C1")',
            "rating-missing",
            "C1 states no horsepower rating. It switches M1. "
            "Nothing states whether M1 has one phase or three.",
            "pick C1 by hand. NoRating has no keyword for the rating of poles alone",
        ),
    ],
    ids=["a rating at a voltage", "no rating"],
)
def test_the_note_on_a_contactor_says_that_the_phases_are_missing(
    tmp_path: Path, contactor: str, code: str, said: str, hint: str
) -> None:
    devices = (
        "class NoRating(Device):\n    contactor = True\n"
        '    poles = Through(("1", "2"), default=True)\n'
        "class Fan(OnePhase):\n"
        '    windings = Load("1", Return("2"), symbol="motor")\n'
        f'C1 = {contactor}\nM1 = Fan("M1", hp=1/2)'
    )
    built = build(tmp_path, devices, "with power(UL, ret=UN), wire(C1): load(M1)", rated="115vac")
    assert [(f.level, f.message, f.hint) for f in built.findings if f.code == code] == [
        ("info", said, hint)
    ]
    assert phase_notes(built) == [no_phases("M1", "windings in the class Fan")]


# A block that brings a fan to its host. The family on the host may name a symbol of its own.
BLOCK = (
    "class FanBlock(Device):\n"
    "    parts_on_host = True\n"
    '    takes = {"hp": ("size", "fan"), "volts": ("volts", "fan")}\n'
    '    fan = Load("T1", "T2", "T3", symbol="ON_BLOCK")\n'
    '    plug = Attach(kind="fan", plug=True)\n'
    "class Unit(Device):\n"
    "    fan = Each(ON_HOST)\n"
    "    LABEL\n"
    '    socket = Attach(kind="fan")\n'
    'B1 = FanBlock(TAGhp=5, volts="230vac")\n'
    'U1 = Unit("U1").mount(B1)MORE\n'
)


@pytest.mark.parametrize("clash", [False, True], ids=["", "a label of the host's"])
@pytest.mark.parametrize("tag", ["", '"B1", '], ids=["no tag", "a tag"])
@pytest.mark.parametrize(
    ("on_block", "on_host", "phases", "flc", "place"),
    [
        ("motor_3ph", 'symbol="motor_1ph"', 1, 28, None),
        ("motor_1ph", 'symbol="motor_3ph"', 3, 15.2, None),
        ("motor", 'symbol="motor_3ph"', 3, 15.2, None),
        ("motor_3ph", "", 3, 15.2, None),
        ("motor_3ph", 'symbol="motor"', None, Unusable(NO_PHASES), "fan in the class Unit"),
        ("motor", "", None, Unusable(NO_PHASES), "fan in the class FanBlock"),
    ],
)
def test_a_motor_in_a_block_has_the_phases_that_its_ring_prints(
    tmp_path: Path,
    on_block: str,
    on_host: str,
    phases: int | None,
    flc: object,
    place: str | None,
    tag: str,
    clash: bool,
) -> None:
    devices = "from ferrule.device import Each\nfrom ferrule.parts import Attach\n" + BLOCK
    for word, text in {
        "ON_BLOCK": on_block,
        "ON_HOST": on_host,
        "TAG": tag,
        # A block with a label that its host prints too is drawn under its own tag.
        "LABEL": 'x = Through("T1", "X9")' if clash else "pass",
        "MORE": '.spare("x")' if clash else "",
    }.items():
        devices = devices.replace(word, text)
    devices += 'H1, H2, H3 = Rail.supply("H1", "H2", "H3", volts="230vac")'
    built = build(tmp_path, devices, "with power(H1, H2, H3): load(U1.fan[1])")
    assert [f.code for f in built.errors] == (["label-clash"] if clash else [])
    (fan,) = built.motors
    assert (fan.phases, fan.flc) == (phases, flc)
    name = "B1" if tag else "U1.fan[1]"
    assert phase_notes(built) == ([] if place is None else [no_phases(name, place)])
    drawn = [
        shape.text
        for page in package(built, STYLE).pages
        for glyph, placed in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True)
        if (glyph.part or "").startswith("fan")
        for shape in placed.shapes
        if isinstance(shape, Text)
    ]
    ring = ["M", f"{phases}~"] if phases else ["M"]
    # A label clash on a block with no tag of its own leaves the row undrawn.
    assert drawn == ([] if clash and not tag else ring)


def test_a_block_keeps_the_symbol_that_its_own_type_states(tmp_path: Path) -> None:
    """The family of the block's own type and the color of its lamp count when the host names no symbol."""
    devices = (
        "from ferrule.device import Each\nfrom ferrule.parts import Attach\n"
        "from ferrule.hardware.generic import _Colored\n"
        "class FanBlock(Device):\n"
        "    parts_on_host = True\n"
        '    takes = {"hp": ("size", "fan[1]"), "volts": ("volts", "fan[1]")}\n'
        '    fan = Each(symbol="motor_1ph")\n'
        '    plug = Attach(kind="fan", plug=True)\n'
        "    def define(self):\n"
        '        return super().define() | {"fan[1]": Load("T1", Return("T2"))}\n'
        "class LampBlock(_Colored):\n"
        "    parts_on_host = True\n"
        '    lamp = Load("X1", Return("X2"), symbol="lamp")\n'
        '    plug = Attach(kind="lamp", plug=True)\n'
        "class Unit(Device):\n"
        '    fans = Attach(kind="fan")\n'
        '    lamps = Attach(kind="lamp")\n'
        'U1 = Unit("U1").mount(FanBlock(hp=1/2, volts="120vac"), LampBlock("B1", color="red"))'
    )
    sheet = "with power(UL, ret=UN):\n    load(U1.fan)\n    load(U1.lamp)"
    built = build(tmp_path, devices, sheet)
    assert [f.message for f in built.errors] == []
    (fan,) = built.motors
    assert (fan.phases, fan.flc) == (1, 9.8)
    assert phase_notes(built) == []
    assert "lamp_R" in {part.symbol for d in built.devices for part in d.parts}


def test_nobody_asks_a_dc_motor_for_its_phases(tmp_path: Path) -> None:
    devices = (
        'P, N = Rail.supply("P", "N", volts="90vdc")\n'
        'F1 = Fuse("F1")\nC1 = OnePole("C1")\nM1 = DCMotor("M1", hp=1/2, volts="90vdc")'
    )
    built = build(tmp_path, devices, "with power(P, ret=N), wire(F1, C1): load(M1)")
    found_motor = motor(built, "M1")
    why = "the motor runs on 90 VDC, and the build reads the tables of AC motors only"
    assert (found_motor.phases, found_motor.flc) == (None, Unusable(why))
    said = [f"{f.message} {f.hint}" for f in built.findings]
    assert any(why in each for each in said)
    assert [each for each in said if "phase" in each] == []


# Two motors whose supply the build could misread. Each has a lead or a line that differs from the
# others, and its type states three phases.
SMALL = (
    "class Small(Contactor):\n"
    '    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True,\n'
    '                    rating=HP(2, volts="460vac"))\n'
    'KM = Small("KM").spare("coil")\n'
)


@pytest.mark.parametrize(
    ("devices", "sheet"),
    [
        (
            "from ferrule.parts import Pin\n"
            "class Block(Device):\n"
            '    takes = {"hp": ("size", "w"), "volts": ("volts", "w"), "fla": ("draw", "w")}\n'
            '    w = Load("T1", "T2", "T3", symbol="motor_3ph", default=True)\n'
            '    sensor = Through(("BN", "BK"), symbol="prox")\n'
            '    bu = Pin("BU", function="Return")\n'
            'PS = PowerSupply("PS", volts_out="24vdc").pin(Earth, PE).spare("L", "N")\n'
            'LT = PilotLight("LT", color="green")\n'
            'M = Block("M", hp=5, volts="480vac")',
            "with power(L1, L2, L3), wire(KM): load(M)\n"
            "with power(PS.pos, ret=PS.neg), wire(M.sensor): load(LT)",
        ),
        (
            "class TwoPole(Device):\n    contactor = True\n"
            '    moves = {"coil": ("poles",)}\n'
            '    coil = Load("A1", Return("A2"), symbol="coil")\n'
            '    poles = Through(("1", "2"), ("3", "4"), default=True)\n'
            'KA = TwoPole("KA").spare("coil")\n'
            'M = Motor("M", hp=5, volts="460vac").pin(Earth, PE)',
            "with power(L1, L2, L3), wire(KM) as (a, b, c): ...\n"
            "with power(a, c), wire(KA) as (u, w): ...\n"
            'M.pin({"T1": u, "T2": b, "T3": w})',
        ),
    ],
    ids=["a sensor on DC in the motor", "one line straight past a second contactor"],
)
def test_an_odd_supply_keeps_the_current_and_the_error_of_a_three_phase_motor(
    tmp_path: Path, devices: str, sheet: str
) -> None:
    built = build(tmp_path, SMALL + devices, sheet)
    found_motor = motor(built, "M")
    assert (found_motor.phases, found_motor.flc) == (3, 7.6)
    assert [f.message for f in built.errors] == [
        "KM is rated 2 hp, and it switches M, which is 5 hp."
    ]


@pytest.mark.parametrize(
    ("devices", "sheet"),
    [
        (
            'C1, C2 = (Contactor(f"C{n}").spare("coil") for n in (1, 2))',
            "with power(L1, L2, L3), wire(C1): load(MTR1)\n"
            "with power(L3, L2, L1), wire(C2): load(MTR1)",
        ),
        (
            'C1, C2, C3 = (Contactor(f"C{n}").spare("coil") for n in (1, 2, 3))',
            "with power(L1, L2, L3), wire(C3) as (a, b, c): ...\n"
            "with power(a, b, c), wire(C1): load(MTR1)\n"
            "with power(c, b, a), wire(C2): load(MTR1)",
        ),
        (
            'F1, F2, F3 = (Fuse(f"F{n}", amps=20) for n in (1, 2, 3))\n'
            'C1 = Contactor("C1").spare("coil")',
            "with power(L1), wire(F1) as a: ...\nwith power(L2), wire(F2) as b: ...\n"
            "with power(L3), wire(F3) as c: ...\nwith power(a, b, c), wire(C1): load(MTR1)",
        ),
    ],
    ids=["a reversing pair", "a reversing pair behind a main contactor", "a fuse in each line"],
)
def test_a_motor_that_contactors_put_on_three_lines_is_three_phase(
    tmp_path: Path, devices: str, sheet: str
) -> None:
    devices += '\nMTR1 = Motor("MTR1", hp=5, volts="460vac").pin(Earth, PE)'
    built = build(tmp_path, devices, sheet)
    assert [f.message for f in built.errors] == []
    found_motor = motor(built)
    assert (found_motor.phases, found_motor.flc, found_motor.source) == (3, 7.6, TABLE_430_250)


def test_a_motor_that_no_row_feeds_has_the_current_of_what_it_states(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", hp=5, volts="460vac").pin(Earth, PE).spare("T1", "T2", "T3")'
    found_motor = motor(build(tmp_path, devices, ""))
    assert (found_motor.phases, found_motor.flc, found_motor.source) == (3, 7.6, TABLE_430_250)


def test_a_motor_with_no_voltage_anywhere_gets_the_reason(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", hp=5).pin(Earth, PE).spare("T1", "T2", "T3")'
    found_motor = motor(build(tmp_path, devices, ""))
    assert (found_motor.volts, found_motor.phases) == (None, 3)
    assert found_motor.flc == Unusable(
        "the build can't tell the motor's voltage, so it can't pick a column of the NEC table"
    )


def test_a_motor_with_no_hp_has_no_table_current(tmp_path: Path) -> None:
    built = build(tmp_path, starter('fla=7, volts="460vac"'))
    found_motor = motor(built)
    assert (found_motor.hp, found_motor.flc, found_motor.fla) == (None, None, 7.0)
    assert found_motor.volts == Voltage(460, 460, ac=True, dc=False)


def test_tumbler_lists_its_motors_without_a_table_current() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    assert [(m.device, m.hp, m.flc, m.contactors, m.overloads) for m in built.motors] == [
        ("MTR1", None, None, ("C1",), ("OL1",)),
        ("MTR2", None, None, ("C2",), ("OL2",)),
    ]
    # The part classes state the ratings of C1, C2, OL1 and OL2. The PDF gives no size for the
    # motors, so the build has nothing to compare them with.
    codes = ("contactor-hp", "contactor-unchecked", "overload-range", "overload-unchecked")
    assert sorted(f.code for f in built.findings if f.code in codes) == [
        *["contactor-unchecked"] * 2,
        *["overload-unchecked"] * 2,
    ]


# ── Contactors ──────────────────────────────────────────────────────────


def test_a_contactor_rated_below_its_motor_is_an_error(tmp_path: Path) -> None:
    built = build(tmp_path, starter('hp=5, volts="460vac"', contactor="hp=3"))
    assert found(built) == [
        (
            "contactor-hp",
            "error",
            "C1 is rated 3 hp, and it switches MTR1, which is 5 hp.",
            "use a C1 rated 5 hp or more",
        )
    ]
    (error,) = built.findings
    assert ["hp=3" in frame.lines[0] for frame in error.frames] == [True, False]
    assert ["hp=5" in frame.lines[0] for frame in error.frames] == [False, True]


@pytest.mark.parametrize("hp", ["5", "7.5"])
def test_a_contactor_rated_for_its_motor_is_not_a_finding(tmp_path: Path, hp: str) -> None:
    built = build(tmp_path, starter('hp=5, volts="460vac"', contactor=f"hp={hp}"))
    assert found(built) == []


def test_a_contactor_carries_the_horsepower_of_every_motor_that_it_switches(
    tmp_path: Path,
) -> None:
    devices = (
        'C1 = Contactor("C1", hp=7.5).spare("A1", "A2")\n'
        'MTR1 = Motor("MTR1", hp=5).pin(Earth, PE)\n'
        'MTR2 = Motor("MTR2", hp=3).pin(Earth, PE)'
    )
    sheet = "with power(L1, L2, L3):\n    with wire(C1):\n        load(MTR2)\n        load(MTR1)"
    built = build(tmp_path, devices, sheet)
    assert found(built) == [
        (
            "contactor-hp",
            "error",
            "C1 is rated 7.5 hp, and it switches MTR1 and MTR2, which are 8 hp together.",
            "use a C1 rated 8 hp or more",
        )
    ]


def test_a_contactor_that_switches_a_motor_with_no_hp_is_a_note(tmp_path: Path) -> None:
    built = build(tmp_path, starter("fla=7", contactor="hp=3"))
    assert found(built) == [
        (
            "contactor-unchecked",
            "info",
            "MTR1 states no hp=, so the build did not check the rating of C1",
            "write the horsepower on MTR1's nameplate with hp=",
        )
    ]
    (note,) = without_ratings(built.findings)
    assert "hp=3" in note.frames[0].lines[0]


@pytest.mark.parametrize(
    ("rated", "codes"),
    [
        ("480vac", ["contactor-hp"]),
        ("460vac", ["contactor-hp"]),
        ("230vac", ["contactor-unchecked"]),
    ],
)
def test_a_rating_at_a_voltage_counts_only_in_the_motors_column(
    tmp_path: Path, rated: str, codes: list[str]
) -> None:
    built = build(tmp_path, starter('hp=10, volts="460vac"', kind="Rated"), rated=rated)
    assert [f.code for f in without_ratings(built.findings)] == codes


@pytest.mark.parametrize(
    ("rated", "codes"),
    [
        ("230vac", ["contactor-unchecked"]),
        ("480vac", ["contactor-unchecked"]),
        ("230vdc", ["contactor-hp"]),
    ],
)
def test_a_dc_motor_is_compared_with_a_dc_rating_only(
    tmp_path: Path, rated: str, codes: list[str]
) -> None:
    # The NEC tables, and so the AC ratings, are for AC motors.
    devices = (
        'P, N = Rail.supply("P", "N", volts="230vdc")\n'
        'C1 = OnePole("C1")\n'
        'M1 = DCMotor("M1", hp=7.5, volts="230vdc")'
    )
    sheet = "with power(P, ret=N):\n    with wire(C1): load(M1)"
    built = build(tmp_path, devices, sheet, rated=rated)
    assert [f.code for f in without_ratings(built.findings)] == codes
    assert [m.phases for m in built.motors] == [None]


def test_a_motor_for_ac_and_dc_is_not_compared_with_an_ac_rating(tmp_path: Path) -> None:
    devices = (
        'P, N = Rail.supply("P", "N", volts="230vdc")\n'
        'C1 = OnePole("C1")\n'
        'M1 = DCMotor("M1", hp=7.5, volts="230vac/dc")'
    )
    sheet = "with power(P, ret=N):\n    with wire(C1): load(M1)"
    built = build(tmp_path, devices, sheet, rated="230vac")
    assert [f.code for f in without_ratings(built.findings)] == ["contactor-unchecked"]


def test_a_dc_motor_with_four_fed_leads_has_no_phases(tmp_path: Path) -> None:
    devices = (
        'P, N = Rail.supply("P", "N", volts="230vdc")\n'
        'FU1, FU2 = Fuse("FU1", amps=10), Fuse("FU2", amps=1)\n'
        'M1 = Shunt("M1", hp=2, volts="230vdc").pin(("A2", "F2"), N)'
    )
    sheet = (
        "with power(P):\n    with wire(FU1) as A: ...\n    with wire(FU2) as F: ...\n"
        'M1.pin("A1", A).pin("F1", F)'
    )
    built = build(tmp_path, devices, sheet)
    assert [m.phases for m in built.motors] == [None]


def test_a_contactor_with_no_rating_in_the_motors_column_is_a_note(tmp_path: Path) -> None:
    built = build(tmp_path, starter('hp=10, volts="460vac"', kind="Rated"), rated="230vac")
    assert found(built) == [
        (
            "contactor-unchecked",
            "info",
            "C1 states no rating at 460 V, the column of MTR1 in NEC Table 430.250, "
            "so the build did not check the rating of C1",
            "write hp= with the rating of C1 at 460 V",
        )
    ]


def test_a_rating_applies_when_any_of_the_contactors_ratings_is_in_the_column(
    tmp_path: Path,
) -> None:
    devices = starter('hp=10, volts="460vac"', contactor="hp=7.5", kind="Rated")
    built = build(tmp_path, devices, rated="230vac")
    assert [(f.code, f.message) for f in built.findings] == [
        ("contactor-hp", "C1 is rated 7.5 hp, and it switches MTR1, which is 10 hp.")
    ]


def test_the_motors_of_a_contactor_do_not_follow_the_order_of_the_declarations(
    tmp_path: Path,
) -> None:
    first = 'MTR1 = Motor("MTR1", hp=5).pin(Earth, PE)'
    second = 'MTR2 = Motor("MTR2", hp=3).pin(Earth, PE)'
    sheet = "with power(L1, L2, L3):\n    with wire(C1):\n        load(MTR2)\n        load(MTR1)"
    contactor = 'C1 = Contactor("C1", hp=2).spare("A1", "A2")'

    def report(project: ferrule.RecordedProject) -> list[tuple[str, tuple[str, ...]]]:
        built = ferrule.build(project)
        return [(f.message, tuple(frame.label for frame in f.frames)) for f in built.findings]

    results = []
    for order in ((first, second), (second, first)):
        path = tmp_path / "panel.py"
        path.write_text(drawing("\n".join([contactor, *order]), sheet), encoding="utf-8")
        results.append(report(ferrule.record(path)))
        results.append(report(reverse(ferrule.record(path))))
        results.append(report(shuffle(ferrule.record(path), 1)))
    assert results[0] == [
        (
            "C1 is rated 2 hp, and it switches MTR1 and MTR2, which are 8 hp together.",
            ("rated 2 hp", "5 hp", "3 hp"),
        )
    ]
    assert all(result == results[0] for result in results)


def test_the_contactor_check_does_not_follow_the_order_of_the_declarations(
    tmp_path: Path,
) -> None:
    first = starter('hp=5, volts="460vac"', contactor="hp=3")
    lines = first.splitlines()
    second = "\n".join([lines[0], lines[2], lines[1], *lines[3:]])
    one = build(tmp_path, first)
    other = build(tmp_path, second)
    assert [(f.code, f.message) for f in one.findings] == [
        (f.code, f.message) for f in other.findings
    ]


# ── Overloads ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("amps", ["(2.5, 4)", "(3.4, 5)", "(1.6, 3.4)", "(3.9, 6)", "3.4"])
def test_an_overload_whose_range_suits_its_motor_is_not_a_finding(
    tmp_path: Path, amps: str
) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload=f"amps={amps}"))
    assert motor(built).overloads == ("OL1",)
    assert found(built) == []


def test_an_overload_whose_range_ends_below_the_nameplate_current_is_an_error(
    tmp_path: Path,
) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload="amps=(1.6, 2.5)"))
    assert found(built) == [
        (
            "overload-range",
            "error",
            "OL1 can be set to 2.5 A at most, below MTR1's nameplate current of 3.4 A",
            "use an overload whose range holds 3.4 A",
        )
    ]
    (error,) = built.findings
    assert "amps=" in error.frames[0].lines[0]


def test_an_overload_set_above_115_percent_is_a_warning(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload="amps=(4, 6)"))
    assert found(built) == [
        (
            "overload-range",
            "warning",
            "OL1 can't be set below 4 A. That is 118% of MTR1's nameplate current of 3.4 A.",
            "use an overload whose range holds 3.4 A. NEC 430.32(A)(1) allows 118% only when "
            "MTR1's nameplate gives a service factor of 1.15 or more, or a temperature rise "
            "of 40 °C or less",
        )
    ]


def test_an_overload_set_above_125_percent_is_an_error(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload="amps=(4.5, 6)"))
    assert found(built) == [
        (
            "overload-range",
            "error",
            "OL1 can't be set below 4.5 A. That is 132% of MTR1's nameplate current of 3.4 A, "
            "and NEC 430.32(A)(1) allows 125% at most.",
            "use an overload whose range holds 3.4 A",
        )
    ]


def test_the_percent_does_not_apply_to_a_motor_of_1_hp_or_less(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=1, fla=3.4", overload="amps=(4.5, 6)"))
    assert found(built) == []
    built = build(tmp_path, starter("hp=1, fla=3.4", overload="amps=(1, 2)"))
    assert [f.code for f in built.findings] == ["overload-range"]


def test_an_overload_on_a_motor_with_no_nameplate_current_is_a_note(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=2", overload="amps=(2.5, 4)"))
    assert found(built) == [
        (
            "overload-unchecked",
            "info",
            "MTR1 states no nameplate current, so the build did not check the range of OL1",
            "write the full-load current on MTR1's nameplate with fla=",
        )
    ]


def test_an_overload_that_states_no_range_is_not_checked(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4"))
    assert motor(built).overloads == ()
    assert found(built) == []


@pytest.mark.parametrize(
    ("amps", "message", "hint"),
    [
        (
            "(4, 2.5)",
            "amps=(4, 2.5) gives the higher current first",
            "write the lower current first: amps=(2.5, 4)",
        ),
        (
            "(0, 4)",
            "amps=(0, 4) needs two numbers above 0",
            "write amps= as one current, such as amps=4, or two, such as amps=(2.5, 4)",
        ),
        (
            "(1, 2, 3)",
            "amps=(1, 2, 3) is not one current or a tuple of two",
            "write amps= as one current, such as amps=4, or two, such as amps=(2.5, 4)",
        ),
        (
            "[2.5, 4]",
            "amps=[2.5, 4] is not one current or a tuple of two",
            "write amps= as one current, such as amps=4, or two, such as amps=(2.5, 4)",
        ),
        (
            '"2.5..4"',
            "amps='2.5..4' is not a number",
            "write amps= as one current, such as amps=4, or two, such as amps=(2.5, 4)",
        ),
    ],
)
def test_a_wrong_range_is_a_rating_value_error(
    tmp_path: Path, amps: str, message: str, hint: str
) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload=f"amps={amps}"))
    assert found(built) == [("rating-value", "error", message, hint)]
    assert motor(built).overloads == ()


def test_a_range_on_a_breaker_is_a_rating_value_error(tmp_path: Path) -> None:
    built = build(tmp_path, 'CB1 = Breaker("CB1", poles=3, amps=(2, 4)).spare()', "")
    assert [(f.code, f.message) for f in built.findings] == [
        ("rating-value", "amps=(2, 4) is not a number")
    ]


def test_an_overload_takes_amps_and_no_other_keyword(tmp_path: Path) -> None:
    built = build(tmp_path, starter("hp=2, fla=3.4", overload="hp=2"))
    assert [(f.code, f.message, f.hint) for f in built.findings] == [
        ("rating-keyword", "Overload takes no hp=", "write amps=")
    ]


@pytest.mark.parametrize(
    ("takes", "message"),
    [
        ({"ma": ("setting", "poles")}, "write 'ma' as ('draw', 'rating' or 'size'"),
        ({"amps": ("setting", "a", "b")}, "a setting describes one part"),
    ],
)
def test_only_amps_can_be_a_setting_of_one_part(
    takes: dict[str, tuple[str, ...]], message: str
) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        type("Relay", (Device,), {"takes": takes})


def test_a_setting_of_a_part_that_is_not_through_is_a_finding(tmp_path: Path) -> None:
    devices = (
        "class Heater(Device):\n"
        '    takes = {"amps": ("setting", "coil")}\n'
        '    coil = Load("1", Return("2"))\n'
        'H1 = Heater("H1", amps=(1, 2))'
    )
    assert "a setting describes a Through part" in class_mistake(build(tmp_path, devices, ""))
