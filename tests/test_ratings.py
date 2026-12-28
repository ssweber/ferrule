"""Draws, ratings and voltages that a drawing states, and the line that states each one.

Every number in these tests is made up except those of Tumbler. Its drawing prints the 480 VAC of
its incoming lines, and its part classes state the ratings of its parts.
"""

from __future__ import annotations

import reprlib
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest
from refused import class_mistake, refused
from test_build import caret_text
from test_strips import build_any

import ferrule
from ferrule import Return
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.findings import Finding
from ferrule.parts import Load, Through
from ferrule.quantities import (
    HP,
    VA,
    AmpRange,
    Amps,
    Quantity,
    Tolerance,
    Voltage,
    Watts,
    number,
    shown,
    voltage,
)

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"
# How a finding shows 10**400, a whole number too large to be a float.
BIG = reprlib.repr(10**400)
# A whole number too long for Python to turn into text, and how a finding shows it.
HUGE = "10**5000"
HUGE_SHOWN = "<int too long to show>"
# The import of a part class with taps, for the types of a drawing.
TAPPED = "from ferrule.hardware.automationdirect import PH50MLI"


def drawing(devices: str, types: str = "", rails: str = 'P, N = Rail.supply("P", "N")') -> str:
    """Return a drawing with *types*, the rails, and *devices* in Main. The first device is on line 8."""
    return (
        "from dataclasses import dataclass\n"
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        f"{types}\n"
        'MAIN = Location("Main")\n'
        f"{rails}\n"
        "with MAIN:\n" + "".join(f"    {line}\n" for line in (devices or "pass").splitlines())
    )


def values(built: BuiltProject, tag: str) -> list[tuple[tuple[str, ...], str, Quantity, int]]:
    """Return each value of device *tag* as (parts, kind, quantity, line)."""
    device = next(d for d in built.devices if d.tag == tag)
    return [(v.parts, v.kind, v.quantity, v.line) for v in device.values]


def ac(volts: float) -> Voltage:
    """Return one AC voltage, as the parse of "24vac" gives it."""
    return Voltage(volts, volts, ac=True, dc=False)


def dc(volts: float) -> Voltage:
    """Return one DC voltage, as the parse of "24vdc" gives it."""
    return Voltage(volts, volts, ac=False, dc=True)


def rating_findings(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code.startswith("rating")]


def option_error(tmp_path: Path, devices: str, types: str = "") -> Finding:
    """Return the `option-value` finding that recording *devices* after *types* gives."""
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, types), encoding="utf-8")
    return refused(ferrule.record(path))


# ── Keywords on the declaration ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("declaration", "parts", "kind", "quantity"),
    [
        ('SolenoidValve("D1", watts=12)', ("coil",), "draw", Watts(12)),
        ('SolenoidValve("D1", volts="24vdc")', ("coil",), "volts", dc(24)),
        ('GasValve("D1", watts=12)', ("coil",), "draw", Watts(12)),
        ('Horn("D1", va=12)', ("horn",), "draw", VA(12)),
        ('HMI("D1", ma=12)', ("power",), "draw", Amps(0.012)),
        ('ControlRelay("D1", va=12)', ("coil",), "draw", VA(12)),
        ('Contactor("D1", va=12)', ("coil",), "draw", VA(12)),
        ('IgnitionControl("D1", va=12)', ("call",), "draw", VA(12)),
        ('Sensor("D1", ma=12)', ("power",), "draw", Amps(0.012)),
        ('Motor("D1", hp=12)', ("windings",), "size", HP(12)),
        ('Motor("D1", fla=12)', ("windings",), "draw", Amps(12)),
        (
            'PowerSupply("D1", volts_out="24vdc", amps=12, phases=3)',
            ("pos", "neg"),
            "rating",
            Amps(12),
        ),
        ('Breaker("D1", poles=3, amps=12)', ("poles",), "rating", Amps(12)),
        ('Fuse("D1", amps=12)', ("poles",), "rating", Amps(12)),
        (
            'Transformer("D1", primary="480vac", secondary="24vac", va=12)',
            ("x1", "x2"),
            "rating",
            VA(12),
        ),
        ('GasValve("D1", volts="24vac")', ("coil",), "volts", ac(24)),
        ('Horn("D1", volts="24vac")', ("horn",), "volts", ac(24)),
        ('HMI("D1", volts="24vdc")', ("power",), "volts", dc(24)),
        ('ControlRelay("D1", volts="24vac/dc")', ("coil",), "volts", Voltage(24, 24, True, True)),
        ('IgnitionControl("D1", volts="24vac")', ("call",), "volts", ac(24)),
        ('Sensor("D1", volts="10..30vdc")', ("power",), "volts", Voltage(10, 30, False, True)),
        ('Motor("D1", volts="480vac")', ("windings",), "volts", ac(480)),
        ('Contactor("D1", volts="24vac")', ("coil",), "volts", ac(24)),
    ],
)
def test_a_keyword_is_a_quantity_on_the_part_that_the_type_names(
    tmp_path: Path, declaration: str, parts: tuple[str, ...], kind: str, quantity: Quantity
) -> None:
    _, built = build_any(tmp_path, drawing(f"D1 = {declaration}"))
    assert rating_findings(built) == []
    assert (parts, kind, quantity, 8) in values(built, "D1")


def test_a_keyword_gives_the_same_quantity_as_the_part_would(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing('D1 = GasValve("D1", va=10)'))
    (value,) = next(d for d in built.devices if d.tag == "D1").values
    assert (value.quantity, value.keyword) == (VA(sealed=10), "va")
    assert isinstance(value.quantity, VA) and isinstance(value.quantity.sealed, float)


def test_the_kind_of_a_keyword_comes_from_takes(tmp_path: Path) -> None:
    types = (
        "from ferrule.device import Device\nfrom ferrule.parts import Source\n"
        "@dataclass(kw_only=True)\nclass Own(Device):\n"
        '    takes = {"va": ("draw", "out")}\n'
        '    out = Source("1")\n'
    )
    _, built = build_any(tmp_path, drawing('D1 = Own("D1", va=10)', types=types))
    assert values(built, "D1") == [(("out",), "draw", VA(10), 14)]


def test_a_keyword_may_go_with_a_part_number(tmp_path: Path) -> None:
    types = 'class Valve(GasValve): part = "X-1"'
    _, built = build_any(tmp_path, drawing('D1 = Valve("D1", va=10)', types=types))
    assert rating_findings(built) == []
    assert values(built, "D1") == [(("coil",), "draw", VA(10), 8)]


def test_a_device_with_no_keyword_lists_no_value(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing('D1 = GasValve("D1")'))
    assert values(built, "D1") == []


def test_a_keyword_that_does_not_fit_lists_the_ones_that_do(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing('D1 = GasValve("D1", va=10, hp=3)'))
    (found,) = rating_findings(built)
    assert (found.code, found.level, found.where.line) == ("rating-keyword", "error", 8)
    assert found.message == "GasValve takes no hp="
    assert found.hint == "write watts=, va=, ma= or volts="
    assert caret_text(found) == "hp=3"
    assert values(built, "D1") == [(("coil",), "draw", VA(10), 8)]


def test_a_type_with_no_keyword_says_to_remove_it(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, drawing('D1 = LimitSwitch("D1", amps=2)'))
    (found,) = rating_findings(built)
    assert (found.code, found.message) == ("rating-keyword", "LimitSwitch takes no amps=")
    assert found.hint == "remove amps="
    assert values(built, "D1") == []


VALVE = """\
from ferrule.device import Device
from ferrule.parts import Load
class Valve(Device):
    coil = Load("1", Return("2"))
"""
BOTH = 'takes = {"volts": ("volts", "coil"), "watts": ("draw", "coil")}'


@pytest.mark.parametrize("stated", ["", '    takes = {"volts": ("volts", "coil")}\n'])
def test_the_hint_for_a_type_of_your_own_gives_its_takes(tmp_path: Path, stated: str) -> None:
    device = 'D1 = Valve("D1", volts="24vdc", watts=4)'
    _, built = build_any(tmp_path, drawing(device, types=VALVE + stated))
    missing = ["watts"] if stated else ["watts", "volts"]
    assert [(f.message, f.hint) for f in rating_findings(built)] == [
        (f"Valve takes no {name}=", f"write {BOTH} in the class Valve, or remove {name}=")
        for name in missing
    ]
    # The drawing is right once the class has the line of the hint.
    _, built = build_any(tmp_path, drawing(device, types=f"{VALVE}    {BOTH}\n"))
    assert rating_findings(built) == []


@pytest.mark.parametrize(
    ("base", "hint"),
    [
        # The watts of a motor are what its shaft gives, and not what it draws.
        ("Motor", "write hp=, fla= or volts="),
        # The watts of a suppressor are those of a pulse.
        ("Suppressor", "write volts="),
    ],
)
def test_a_type_of_your_own_keeps_the_keywords_of_the_type_under_it(
    tmp_path: Path, base: str, hint: str
) -> None:
    types = f"class Own({base}):\n    pass\n"
    _, built = build_any(tmp_path, drawing('D1 = Own("D1", watts=2200)', types=types))
    (found,) = rating_findings(built)
    assert found.hint == hint


def test_a_part_of_ferrule_gets_no_line_for_its_class(tmp_path: Path) -> None:
    types = "from ferrule.hardware.automationdirect import GCX3221_24\n"
    _, built = build_any(tmp_path, drawing('D1 = GCX3221_24("D1", watts=4)', types=types))
    (found,) = rating_findings(built)
    assert found.hint == "remove watts="


@pytest.mark.parametrize(
    ("more", "given"),
    [
        # A horsepower describes a motor, and not a plain load.
        ("", "hp=2"),
        # Nothing says which of the two loads draws the watts.
        ('    lamp = Load("3", Return("4"))\n', "watts=4"),
    ],
)
def test_the_hint_gives_no_takes_that_it_would_have_to_guess(
    tmp_path: Path, more: str, given: str
) -> None:
    _, built = build_any(tmp_path, drawing(f'D1 = Valve("D1", {given})', types=VALVE + more))
    (found,) = rating_findings(built)
    assert found.hint == f"remove {given.partition('=')[0]}="


@pytest.mark.parametrize(
    ("wrong", "problem"),
    [
        ("-5", "-5 is not above 0"),
        ("0", "0 is not above 0"),
        ('"10"', "'10' is not a number"),
        ("True", "True is not a number"),
        ('float("inf")', "inf is not a finite number"),
        ('float("nan")', "nan is not a finite number"),
        ("10**400", f"{BIG} is too large"),
    ],
)
def test_a_wrong_number_is_a_finding(tmp_path: Path, wrong: str, problem: str) -> None:
    _, built = build_any(tmp_path, drawing(f'D1 = GasValve("D1", va={wrong})'))
    (found,) = rating_findings(built)
    assert (found.code, found.level, found.where.line) == ("rating-value", "error", 8)
    assert found.message == f"va={problem}"
    assert found.hint == "give va= a number above 0"
    assert caret_text(found) == f"va={wrong}"
    assert values(built, "D1") == []


@pytest.mark.parametrize("given", [Decimal("2.5"), Fraction(5, 2), 2.5])
def test_any_real_number_parses_to_a_float(given: object) -> None:
    parsed = number("watts", given)
    assert parsed == 2.5 and type(parsed) is float


def test_milliamps_are_checked_after_they_become_amps(tmp_path: Path) -> None:
    # 1e-321 is above 0, but 1e-321 / 1000 is 0.0 as a float.
    _, built = build_any(tmp_path, drawing('D1 = GasValve("D1", ma=1e-321)'))
    (found,) = rating_findings(built)
    assert (found.code, found.message) == ("rating-value", "ma=1e-321 is too small")
    assert found.hint == "give ma= a number above 0"
    assert values(built, "D1") == []


@pytest.mark.parametrize(
    ("devices", "rails", "message"),
    [
        ("", f'(P,) = Rail.supply("P", volts={HUGE})', f"volts={HUGE_SHOWN} is not a voltage"),
        (f'D1 = GasValve("D1", va={HUGE})', "", f"va={HUGE_SHOWN} is too large"),
        (f'D1 = GasValve("D1", volts={HUGE})', "", f"volts={HUGE_SHOWN} is not a voltage"),
        (
            f'D1 = PowerSupply("D1", volts_out={HUGE}, phases=3)',
            "",
            f"volts_out={HUGE_SHOWN} is not a voltage",
        ),
    ],
)
def test_a_huge_whole_number_is_a_finding(
    tmp_path: Path, devices: str, rails: str, message: str
) -> None:
    _, built = build_any(tmp_path, drawing(devices, rails=rails))
    (found,) = rating_findings(built)
    assert (found.code, found.message) == ("rating-value", message)


def test_a_huge_whole_number_on_a_tap_or_a_literal_option_is_a_finding(tmp_path: Path) -> None:
    tap = option_error(tmp_path, f'T1 = PH50MLI("T1", primary={HUGE}, secondary="24vac")', TAPPED)
    assert tap.message == f"primary={HUGE_SHOWN} is not a voltage"
    poles = option_error(tmp_path, f'CB1 = Breaker("CB1", poles={HUGE})')
    assert poles.message == f"poles={HUGE_SHOWN} is not allowed"


def test_shown_never_raises() -> None:
    class Broken:
        def __repr__(self) -> str:
            raise RuntimeError

    assert shown(10**5000) == HUGE_SHOWN
    assert shown([10**5000]) == f"[{HUGE_SHOWN}]"
    assert shown(10**400) == BIG
    assert shown(Broken()) == "<Broken>"
    assert shown(Fraction(10**5000, 1)) == "<Fraction>"


# ── Quantities on the parts of a type ──────────────────────────────────

OWN = """\
from ferrule.device import Device
from ferrule.parts import Load, Through
from ferrule.quantities import HP, VA, Amps, Watts
@dataclass(kw_only=True)
class Own(Device):
    coil = Load("A1", Return("A2"), draw={draw}, default=True)
    poles = Through("1", "2", rating={rating}, default=True)
"""


def own(draw: str = "None", rating: str = "None") -> str:
    """Return a drawing that declares the type Own, with its coil on line 9 and its poles on 10."""
    return drawing('D1 = Own("D1")', types=OWN.format(draw=draw, rating=rating))


def test_draw_and_rating_are_listed_with_the_lines_that_write_them(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, own("VA(sealed=7, inrush=70)", "HP(5, volts='480vac')"))
    assert rating_findings(built) == []
    assert values(built, "D1") == [
        (("coil",), "draw", VA(7, inrush=70), 9),
        (("poles",), "rating", HP(5, volts=ac(480)), 10),
    ]
    (_, _, coil, _), _ = values(built, "D1")
    assert isinstance(coil, VA) and type(coil.sealed) is float


@pytest.mark.parametrize(
    ("draw", "rating", "listed"),
    [
        ("Watts(1.5)", "None", [(("coil",), "draw", Watts(1.5))]),
        ("Amps(0.05)", "None", [(("coil",), "draw", Amps(0.05))]),
        ("HP(2)", "None", [(("coil",), "draw", HP(2))]),
        ("None", "Amps(10)", [(("poles",), "rating", Amps(10))]),
    ],
)
def test_each_kind_of_quantity(
    tmp_path: Path, draw: str, rating: str, listed: list[tuple[tuple[str, ...], str, Quantity]]
) -> None:
    _, built = build_any(tmp_path, own(draw, rating))
    assert [v[:3] for v in values(built, "D1")] == listed


@pytest.mark.parametrize(
    ("draw", "rating", "message"),
    [
        ("None", "VA(7)", "rating=VA(sealed=7, inrush=None) is not Amps or HP"),
        ("7", "None", "draw=7 is not Watts, VA, Amps or HP"),
        ("VA(sealed=-7)", "None", "sealed=-7 is not above 0"),
        ("VA(sealed=10**400)", "None", f"sealed={BIG} is too large"),
        (f"VA({HUGE})", "None", f"sealed={HUGE_SHOWN} is too large"),
        (HUGE, "None", f"draw={HUGE_SHOWN} is not Watts, VA, Amps or HP"),
        ("Amps()", "None", "Amps() has no current"),
        ("None", "HP(5, volts=480)", "volts=480 is not a voltage"),
    ],
)
def test_a_wrong_quantity_in_a_drawing_is_a_finding(
    tmp_path: Path, draw: str, rating: str, message: str
) -> None:
    _, built = build_any(tmp_path, own(draw, rating))
    (found,) = rating_findings(built)
    assert (found.code, found.message) == ("rating-value", message)
    assert values(built, "D1") == []


def test_a_wrong_quantity_outside_a_recording_raises() -> None:
    with pytest.raises(TypeError, match="draw=HP"):
        Through("1", "2", draw=HP(5))  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="rating=Watts"):
        Through("1", "2", rating=Watts(5))  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="sealed=-1 is not above 0"):
        Load("A1", Return("A2"), draw=VA(sealed=-1))
    with pytest.raises(TypeError, match=r"Amps\(\) has no current"):
        Through("1", "2", rating=Amps())
    with pytest.raises(TypeError, match="draw=1.5 is not Watts, VA, Amps or HP"):
        Load("A1", Return("A2"), draw=1.5)  # ty: ignore[invalid-argument-type]


# ── Mistakes in a device type ───────────────────────────────────────────


def test_takes_must_name_a_keyword_or_an_option() -> None:
    with pytest.raises(TypeError, match="Bad.takes: 'vols' is not a keyword or an option"):

        class Bad(Device):
            takes = {"vols": ("volts", "coil")}  # noqa: RUF012


def test_a_subclass_that_changes_an_option_type_is_checked() -> None:
    from ferrule.hardware.generic import PowerSupply

    with pytest.raises(TypeError, match=f"'volts_in' {NOT_AN_OPTION}"):

        class Odd(PowerSupply):
            volts_in: int | None = None  # ty: ignore[incompatible-attribute-override]


NOT_AN_OPTION = "is not a keyword or an option annotated as str"
WRITE_A_NUMBER = "write 'va' as ('draw', 'rating' or 'size', \"part\", ...)"


@pytest.mark.parametrize(
    ("takes", "message"),
    [
        ('{"va": ("draw", "coill")}', "'va' names 'coill', which is not a part of Own"),
        ('{"part": ("volts", "coil")}', f"'part' {NOT_AN_OPTION}"),
        ('{"poles": ("volts", "coil")}', f"'poles' {NOT_AN_OPTION}"),
        ('{"turns": ("volts", "coil")}', f"'turns' {NOT_AN_OPTION}"),
        ('{"va": "coil"}', WRITE_A_NUMBER),
        ('{"va": {"coil"}}', WRITE_A_NUMBER),
        ('{"va": ("draw",)}', WRITE_A_NUMBER),
        ('{"va": ("volts", "coil")}', WRITE_A_NUMBER),
        ('{"volts": ("draw", "coil")}', "write 'volts' as ('volts', \"part\", ...)"),
        (
            '{"label": ("draw", "coil")}',
            "write 'label' as ('volts', 'signal' or 'ratio', \"part\", ...)",
        ),
    ],
)
def test_a_mistake_in_takes_is_a_finding(tmp_path: Path, takes: str, message: str) -> None:
    types = (
        "from typing import Literal\n"
        "from ferrule.device import Device, PartOption\nfrom ferrule.parts import Load\n"
        "@dataclass(kw_only=True)\nclass Own(Device):\n"
        f"    takes = {takes}\n"
        "    poles: PartOption[Literal[1, 2]] = PartOption(1)\n"
        "    turns: int = 1\n"
        "    label: str | None = None\n"
        '    coil = Load("A1", Return("A2"))\n'
    )
    assert message in class_mistake(build_any(tmp_path, drawing('D1 = Own("D1")', types=types)))


@pytest.mark.parametrize(
    ("takes", "message"),
    [
        (
            '{"ma": ("draw", "a", "b")}',
            "a draw describes one part, and ma= names a and b. "
            "Hint: write 'ma' as ('draw', \"part\").",
        ),
        (
            '{"ma": ("draw", "a"), "va": ("draw", "a", "b")}',
            "a draw describes one part, and va= names a and b. "
            "Hint: write 'va' as ('draw', \"part\").",
        ),
        (
            '{"hp": ("size", "a", "b")}',
            "a size describes one part, and hp= names a and b. "
            "Hint: write 'hp' as ('size', \"part\").",
        ),
    ],
    ids=["one-draw-on-two-parts", "two-draws-that-overlap", "one-size-on-two-parts"],
)
def test_a_draw_or_a_size_on_more_than_one_part_is_a_finding(
    tmp_path: Path, takes: str, message: str
) -> None:
    # The build can't split one draw among two parts, so a type can't ask it to.
    types = (
        "from ferrule.device import Device\nfrom ferrule.parts import Load\n"
        "class Twin(Device):\n"
        f"    takes = {takes}\n"
        '    a = Load("1", Return("2"))\n'
        '    b = Load("3", Return("4"))\n'
    )
    assert class_mistake(build_any(tmp_path, drawing('T1 = Twin("T1")', types=types))) == message


# ── Voltages ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("24vac", ac(24)),
        ("24 VAC", ac(24)),
        ("13.8vdc", dc(13.8)),
        ("100..240vac", Voltage(100, 240, ac=True, dc=False)),
        ("24vac/dc", Voltage(24, 24, ac=True, dc=True)),
    ],
)
def test_a_voltage_is_parsed_once_from_its_text(text: str, parsed: Voltage) -> None:
    assert voltage("volts", text) == parsed


def test_a_rail_keeps_its_voltage(tmp_path: Path) -> None:
    rails = '(P,) = Rail.supply("P", volts="480vac")\n(N,) = Rail.supply("N")'
    _, built = build_any(tmp_path, drawing("", rails=rails))
    shown = {(r.name, r.voltage, r.line) for r in built.rails}
    assert shown == {("P", ac(480), 6), ("N", None, 7)}


@pytest.mark.parametrize(
    ("given", "message", "hint"),
    [
        ('"24v"', "volts='24v' is not a voltage", 'write "24vac" or "24vdc"'),
        ("24", "volts=24 is not a voltage", 'write "24vac" or "24vdc"'),
        ('"13.8 V"', "volts='13.8 V' is not a voltage", 'write "13.8vac" or "13.8vdc"'),
        ('"hot"', "volts='hot' is not a voltage", 'write a voltage such as "24vac" or "24vdc"'),
        (
            '"240..100vac"',
            "volts='240..100vac' is not a voltage",
            'write the low end first: "100..240vac"',
        ),
        ('"0vdc"', "volts='0vdc' is not a voltage", "write each voltage above 0"),
        (
            "10**400",
            f"volts={BIG} is not a voltage",
            'write a voltage such as "24vac" or "24vdc"',
        ),
        # The hint doesn't build on a number with an exponent.
        (
            '"1e3vac"',
            "volts='1e3vac' is not a voltage",
            'write a voltage such as "24vac" or "24vdc"',
        ),
        ("1e308", "volts=1e+308 is not a voltage", 'write a voltage such as "24vac" or "24vdc"'),
    ],
)
def test_a_wrong_rail_voltage_is_a_finding(
    tmp_path: Path, given: str, message: str, hint: str
) -> None:
    _, built = build_any(tmp_path, drawing("", rails=f'(P,) = Rail.supply("P", volts={given})'))
    (found,) = rating_findings(built)
    assert (found.code, found.message, found.hint) == ("rating-value", message, hint)
    assert caret_text(found) == f"volts={given}"
    (rail,) = built.rails
    assert rail.voltage is None


def test_a_supply_gives_one_voltage_for_each_output_pair(tmp_path: Path) -> None:
    devices = (
        'PWS1 = PowerSupply("PWS1", volts_in="100..240vac", volts_out="24vdc", phases=3)\n'
        'T1 = Transformer("T1", primary="480vac", secondary="115vac")'
    )
    _, built = build_any(tmp_path, drawing(devices))
    assert values(built, "PWS1") == [
        (("input",), "volts", Voltage(100, 240, ac=True, dc=False), 8),
        (("pos", "neg"), "volts", dc(24), 8),
    ]
    assert values(built, "T1") == [
        (("primary",), "volts", ac(480), 9),
        (("x1", "x2"), "volts", ac(115), 9),
    ]


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ('"24"', "volts_out='24' is not a voltage"),
        ("24", "volts_out=24 is not a voltage"),
    ],
)
def test_a_wrong_supply_voltage_is_one_finding(tmp_path: Path, given: str, message: str) -> None:
    _, built = build_any(
        tmp_path, drawing(f'PWS1 = PowerSupply("PWS1", volts_out={given}, phases=3)')
    )
    (found,) = rating_findings(built)
    assert (found.code, found.message) == ("rating-value", message)
    assert found.hint == 'write "24vac" or "24vdc"'
    assert values(built, "PWS1") == []


def test_a_transformer_tap_may_be_written_any_way_a_voltage_reads(tmp_path: Path) -> None:
    devices = 'T1 = PH50MLI("T1", primary="480 VAC", secondary=" 24VAC")'
    _, built = build_any(tmp_path, drawing(devices, TAPPED))
    assert rating_findings(built) == []
    assert [v for v in values(built, "T1") if v[1] == "volts"] == [
        (("primary",), "volts", ac(480), 8),
        (("x1", "x2"), "volts", ac(24), 8),
    ]


PRIMARY = 'give primary "480vac" or "460vac" or "440vac" or "240vac" or "230vac" or "220vac" or "208vac" or "200vac"'


@pytest.mark.parametrize(
    ("wrong", "message", "hint"),
    [
        ('primary="600vac"', "primary='600vac' fits no tap of PH50MLI", PRIMARY),
        ('primary="480vdc"', "primary='480vdc' fits no tap of PH50MLI", PRIMARY),
        ("primary=480", "primary=480 is not a voltage", PRIMARY),
        ('primary="hot"', "primary='hot' is not a voltage", PRIMARY),
        (
            'secondary="24"',
            "secondary='24' is not a voltage",
            'give secondary "120vac" or "115vac" or "110vac" or "25vac" or "24vac" or "23vac"',
        ),
    ],
)
def test_a_transformer_voltage_that_no_tap_fits_lists_the_taps(
    tmp_path: Path, wrong: str, message: str, hint: str
) -> None:
    right = {"primary": 'primary="480vac"', "secondary": 'secondary="24vac"'}
    right[wrong.split("=")[0]] = wrong
    taps = ", ".join(right.values())
    finding = option_error(tmp_path, f'T1 = PH50MLI("T1", {taps})', TAPPED)
    assert (finding.code, finding.where.line) == ("option-value", 8)
    assert (finding.message, finding.hint) == (message, hint)
    assert caret_text(finding) == wrong


def test_the_record_keeps_only_the_parsed_voltage_of_an_option(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = drawing('PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3)')
    path.write_text(text, encoding="utf-8")
    (rec,) = ferrule.record(path).devices
    assert rec.options == {"phases": 3}
    assert [v.keyword for v in rec.values] == ["volts_in", "volts_out"]


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_lists_its_incoming_voltage_and_its_supply_outputs() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    assert {(r.name, r.voltage, r.line) for r in built.rails} == {
        ("L1", ac(480), 83),
        ("L2", ac(480), 83),
        ("L3", ac(480), 83),
        ("PE", None, 84),
    }
    listed = {d.tag: [(v.parts, v.kind, v.quantity) for v in d.values] for d in built.devices}
    # R5-8 states nothing itself. Each relay in it is a device of its own.
    (r5_8,) = [d for d in built.devices if d.tag == "R5-8"]
    relays = [[(v.parts, v.kind, v.quantity) for v in d.values] for d in r5_8.fitted]
    # The generic Contactor and Motor give each coil and winding the tolerance of its data row.
    # The part classes C0_10DD2E_D, C0_04THM and RB105_DE state draws, the voltage of the PLC's
    # inputs and the coil voltage.
    # The part classes of tumbler.py state the ratings of CB1, OL1, OL2, C1, C2, R4 and HMI1.
    contactor = [
        (("coil",), "volts", ac(24)),
        (("poles",), "rating", HP(10)),
        (("coil",), "draw", VA(9, inrush=95)),
        (("coil",), "tolerance", Tolerance(0.15, 0.10)),
    ]
    windings = [(("windings",), "tolerance", Tolerance(0.10, 0.10))]
    inputs = Voltage(21.6, 26.4, ac=False, dc=True)
    assert {tag: shown for tag, shown in listed.items() if shown} == {
        "PWS1": [
            (("pos", "neg"), "rating", Amps(5)),
            (("input",), "volts", ac(480)),
            (("pos", "neg"), "volts", dc(24)),
        ],
        "T1": [
            (("x1", "x2"), "rating", VA(50)),
            (("primary",), "volts", ac(480)),
            (("x1", "x2"), "volts", ac(24)),
            (("x1", "x2"), "inrush", VA(259)),
        ],
        "CB1": [(("poles",), "rating", Amps(1))],
        "OL1": [(("poles",), "setting", AmpRange(5, 7.5))],
        "OL2": [(("poles",), "setting", AmpRange(1.7, 2.6))],
        "C1": contactor,
        "C2": contactor,
        "R4": [
            (("coil",), "draw", VA(0.2)),
            (("coil",), "volts", Voltage(24, 24, ac=True, dc=True)),
        ],
        "HMI1": [
            (("power",), "draw", Watts(8)),
            (("power",), "volts", Voltage(10.2, 26.4, ac=False, dc=True)),
        ],
        "MTR1": windings,
        "MTR2": windings,
        "PLC1": [
            *(((f"x[{n}]",), "volts", inputs) for n in range(1, 9)),
            (("logic",), "draw", Amps(0.12)),
        ],
        "AI2": [(("logic",), "draw", Amps(0.025))],
    }
    assert relays == [[(("coil",), "draw", Watts(0.2)), (("coil",), "volts", dc(24))]] * 4
    data = built.as_dict()
    assert data["rails"][0]["voltage"] == {"low": 480, "high": 480, "ac": True, "dc": False}
    pws1 = next(d for d in data["devices"] if d["tag"] == "PWS1")
    assert list(pws1["values"])[2] == {
        "parts": ("pos", "neg"),
        "kind": "volts",
        "quantity": {"low": 24, "high": 24, "ac": False, "dc": True},
        "file": str(TUMBLER),
        "line": 94,
        "keyword": "volts_out",
        "part_class": None,
    }
