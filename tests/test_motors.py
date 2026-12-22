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
from test_resolve import reverse, shuffle
from texts import without_ratings

import ferrule
from ferrule.built import BuiltMotor, BuiltProject
from ferrule.data import hp_value, motor_columns, motor_current, overload_max, problems
from ferrule.device import Device
from ferrule.quantities import Unusable, Voltage

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

TYPES = """
from ferrule.device import Device
from ferrule.parts import Load, Through
from ferrule.quantities import HP

class OnePhase(Device):
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings"), "volts": ("volts", "windings")}
    windings = Load("1", Return("2"))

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


def test_a_single_phase_motor_reads_its_current_from_table_430_248(tmp_path: Path) -> None:
    devices = 'MTR1 = OnePhase("MTR1", hp=1/2, volts="115vac")'
    built = build(tmp_path, devices, "with power(UL, ret=UN): load(MTR1)")
    found_motor = motor(built)
    assert (found_motor.phases, found_motor.flc) == (1, 9.8)
    assert found_motor.source == (
        "NFPA, NFPA 70, National Electrical Code, 2026 edition, "
        "Table 430.248, viewer page 414, printed page 70-411"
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


def test_a_motor_whose_voltage_the_build_cant_tell_has_no_phases(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", hp=5, volts="460vac").pin(Earth, PE).spare("T1", "T2", "T3")'
    found_motor = motor(build(tmp_path, devices, ""))
    assert found_motor.phases is None
    assert found_motor.flc == Unusable(
        "the build can't tell the voltage across the motor, so it can't tell its phases"
    )


def test_a_motor_with_no_voltage_anywhere_gets_the_reason(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", hp=5).pin(Earth, PE).spare("T1", "T2", "T3")'
    found_motor = motor(build(tmp_path, devices, ""))
    assert (found_motor.volts, found_motor.phases) == (None, None)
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
        ("MTR1", None, None, ("C1",), ()),
        ("MTR2", None, None, ("C2",), ()),
    ]
    codes = ("contactor-hp", "contactor-unchecked", "overload-range", "overload-unchecked")
    assert [f for f in built.findings if f.code in codes] == []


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
        'M1 = OnePhase("M1", hp=7.5, volts="230vdc")'
    )
    sheet = "with power(P, ret=N):\n    with wire(C1): load(M1)"
    built = build(tmp_path, devices, sheet, rated=rated)
    assert [f.code for f in without_ratings(built.findings)] == codes
    assert [m.phases for m in built.motors] == [1]


def test_a_motor_for_ac_and_dc_is_not_compared_with_an_ac_rating(tmp_path: Path) -> None:
    devices = (
        'P, N = Rail.supply("P", "N", volts="230vdc")\n'
        'C1 = OnePole("C1")\n'
        'M1 = OnePhase("M1", hp=7.5, volts="230vac/dc")'
    )
    sheet = "with power(P, ret=N):\n    with wire(C1): load(M1)"
    built = build(tmp_path, devices, sheet, rated="230vac")
    assert [f.code for f in without_ratings(built.findings)] == ["contactor-unchecked"]


def test_a_dc_motor_with_four_fed_leads_is_not_three_phase(tmp_path: Path) -> None:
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
    assert [m.phases for m in built.motors] == [1]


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


def test_a_setting_of_a_part_that_is_not_through_is_a_type_error(tmp_path: Path) -> None:
    devices = (
        "class Heater(Device):\n"
        '    takes = {"amps": ("setting", "coil")}\n'
        '    coil = Load("1", Return("2"))\n'
        'H1 = Heater("H1", amps=(1, 2))'
    )
    with pytest.raises(TypeError, match=re.escape("a setting describes a Through part")):
        build(tmp_path, devices, "")
