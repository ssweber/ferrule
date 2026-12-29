"""The ratings that a part class states, and the warnings that compare them.

Every number here is made up, except the ratings of the example part classes, which their
comments cite. Tumbler's totals and group currents are pinned in test_totals.py and
test_capacity.py.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text
from test_interlock import views

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.hardware.automationdirect import (
    C0_04THM,
    C0_10DD2E_D,
    PH50MLI,
    PSR_24_120_3,
    RB105_DE,
    RS4N_DE,
)
from ferrule.hardware.generic import GasValve, Transformer
from ferrule.quantities import HP, VA, AmpRange, Amps, Quantity, Tolerance, Voltage, Watts

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"
DC24 = Voltage(24, 24, ac=False, dc=True)
AD = "ferrule.hardware.automationdirect."

TYPES = """
from ferrule.parts import Group, Load
from ferrule.quantities import Amps, Watts

class X1(GasValve):
    part = "X-1"
    va = 12

class X1Valve(GasValve):
    part = "X-1"

class X1Watts(GasValve):
    part = "X-1"
    coil = Load("1", Return("2"), symbol="valve", draw=Watts(0.5))

class X2(X1):
    part = "X-2"

class X1Tall(X1):
    pass
"""


def drawing(devices: str, sheet: str = "pass", supply: str = 'volts_out="24vdc"') -> str:
    """Return a drawing with the part classes of TYPES, a supply, *devices* and *sheet*."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import *\n"
        f"{TYPES}\n"
        'MAIN = Location("Main")\n'
        'PE = Rail.earth("PE")\n'
        "with MAIN:\n"
        f'    PWS1 = PowerSupply("PWS1", phases=3, {supply}).pin(Earth, PE).spare("L1", "L2", "L3")\n'
        '    P, N = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


def build(tmp_path: Path, devices: str, sheet: str = "pass", **kw: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet, **kw), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def coded(built: BuiltProject, code: str) -> list[Finding]:
    return [f for f in built.findings if f.code == code]


def draws(built: BuiltProject, tag: str) -> list[tuple[str, Quantity | None]]:
    return [(x.part, x.draw) for x in built.loads if x.device == tag]


RELAY = 'K1 = RB105_DE("K1"{}).spare("ch")'
RELAY_ROWS = "with power(P, ret=N): load(K1)"


# ── Class keyword values ────────────────────────────────────────────────


def test_a_class_keyword_value_stands_in_for_the_keyword(tmp_path: Path) -> None:
    built = build(tmp_path, 'SV1 = X1("SV1")', "with power(P, ret=N): load(SV1)")
    assert draws(built, "SV1") == [("coil", VA(12))]
    (value,) = next(d for d in built.devices if d.tag == "SV1").values
    # A part class is known by its module and its name.
    assert (value.keyword, value.part_class) == ("va", "panel.X1")
    # The value points at the class statement.
    assert (tmp_path / "panel.py").read_text().splitlines()[value.line - 1] == "class X1(GasValve):"


def test_a_keyword_of_the_declaration_replaces_the_class_value(tmp_path: Path) -> None:
    built = build(tmp_path, 'SV1 = X1("SV1", ma=50)', "with power(P, ret=N): load(SV1)")
    assert draws(built, "SV1") == [("coil", Amps(0.05))]


def test_a_subclass_that_keeps_the_part_keeps_the_class_values(tmp_path: Path) -> None:
    built = build(tmp_path, 'SV1 = X1Tall("SV1")', "with power(P, ret=N): load(SV1)")
    assert draws(built, "SV1") == [("coil", VA(12))]


def test_a_subclass_with_its_own_part_drops_the_class_values(tmp_path: Path) -> None:
    # X2 is another part than X-1, so the 12 VA of X1 describes no X-2.
    built = build(tmp_path, 'SV1 = X2("SV1")', "with power(P, ret=N): load(SV1)")
    assert draws(built, "SV1") == [("coil", None)]


def test_a_subclass_with_its_own_part_drops_the_ratings_on_its_parts(tmp_path: Path) -> None:
    # The CLICK CPU's 0.1 A per point and 120 mA describe the C0-10DD2E-D, not a variant.
    devices = (
        "class Variant(C0_10DD2E_D):\n"
        '    part = "C0-10DD2E-X"\n'
        'PLC1 = Variant("PLC1").pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, '
        "Earth: PE})"
    )
    built = build(tmp_path, devices)
    outputs = next(g for g in built.groups if g.device == "PLC1" and g.name == "outputs")
    assert (outputs.per_point, outputs.per_common) == (None, None)
    assert draws(built, "PLC1") == [("logic", None)]
    assert next(d for d in built.devices if d.tag == "PLC1").values == ()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('    part = "X-1"\n    hp = 5', "takes no hp="),
        ("    va = 12", "states no part number"),
        ('    part = "X-1"\n    va = "lots"', "va="),
        ('    part = "X-1"\n    va = 12\n    ma = 50', "va and ma each state the draw"),
        ('    part = "X-1"\n    va: float = 12', "with no annotation"),
    ],
    ids=["not-taken", "no-part", "no-parse", "two-draws", "annotated"],
)
def test_a_wrong_class_keyword_value_raises_at_the_class_statement(body: str, message: str) -> None:
    with pytest.raises(TypeError, match=message):
        exec(f"class Bad(GasValve):\n{body}\n", {"GasValve": GasValve})


@pytest.mark.parametrize(
    ("body", "message"),
    [
        # A subclass that keeps the part number describes the same part, so its ratings are
        # those of RB105_DE.
        ('    volts = "12vdc"', "Bad keeps the part number RB105-DE of RB105_DE"),
        (
            '    takes = {**RB105_DE.takes, "volts": ("volts", "ch")}',
            r"Bad.takes: takes maps volts= to other parts",
        ),
        (
            '    takes = {k: v for k, v in RB105_DE.takes.items() if k != "volts"}',
            r"Bad.takes: takes leaves out volts=",
        ),
    ],
    ids=["own-value", "remapped", "left-out"],
)
def test_a_subclass_that_keeps_the_part_keeps_the_ratings_of_its_class(
    body: str, message: str
) -> None:
    with pytest.raises(TypeError, match=message):
        exec(f"class Bad(RB105_DE):\n{body}\n", {"RB105_DE": RB105_DE})


def test_a_keyword_value_on_a_class_that_is_not_a_device_type_raises() -> None:
    class Coil24:
        va = 12

    with pytest.raises(TypeError, match="Coil24 states va = 12, and only a part class states"):

        class Mod(Coil24, GasValve):
            part = "M-1"


def test_a_class_value_for_an_option_that_each_declaration_writes_raises() -> None:
    # Transformer requires primary=, so a value on the class could never stand in for it.
    with pytest.raises(TypeError, match="each declaration must write primary="):

        class T9(Transformer):
            part = "T-9"
            primary = "480vac"


def test_a_device_type_with_slots_raises() -> None:
    # A slotted copy of the class would hide its keyword values and leave its parts owned by
    # the first class, so its ratings would be lost.
    from dataclasses import dataclass

    with pytest.raises(TypeError, match="a device type has no __slots__"):

        @dataclass(kw_only=True, slots=True)
        class Slotted(GasValve):
            part = "V-S"


# ── The example part classes ────────────────────────────────────────────


def test_tumbler_lists_the_ratings_of_its_part_classes() -> None:
    project = ferrule.record(TUMBLER)
    # The four relays of R5-8 take its tag, so the ratings of one tag are those of each of its
    # devices.
    ratings: dict[str, set[tuple[object, ...]]] = {}
    for rec in project.devices:
        for r in rec.ratings:
            ratings.setdefault(rec.tag, set()).add(
                (r.parts, r.kind, r.quantity, r.keyword, r.part_class)
            )
    outputs = tuple(f"y[{n}]" for n in range(1, 7))
    inputs = Voltage(21.6, 26.4, ac=False, dc=True)
    pair = ("pos", "neg")
    # A class that tumbler.py declares itself.
    own = "tumbler."
    contactor = {
        (("poles",), "rating", HP(10), "hp", own + "SC_E04P_24VAC"),
        (("coil",), "volts", Voltage(24, 24, ac=True, dc=False), "volts", own + "SC_E04P_24VAC"),
        (("coil",), "draw", VA(9, inrush=95), None, own + "SC_E04P_24VAC"),
        (("coil",), "tolerance", Tolerance(0.15, 0.10), None, own + "SC_E04P_24VAC"),
    }
    assert ratings == {
        "CB1": {(("poles",), "rating", Amps(1), "amps", own + "GMCB_3D_1")},
        "OL1": {(("poles",), "setting", AmpRange(5, 7.5), "amps", own + "TK26E_005")},
        "OL2": {(("poles",), "setting", AmpRange(1.7, 2.6), "amps", own + "TK26E_1P7")},
        "C1": contactor,
        "C2": contactor,
        "R4": {
            (("coil",), "draw", VA(0.2), "va", own + "KPR_SCE_24"),
            (("coil",), "volts", Voltage(24, 24, ac=True, dc=True), "volts", own + "KPR_SCE_24"),
        },
        "HMI1": {
            (("power",), "draw", Watts(8), "watts", own + "CM5_T4W"),
            (
                ("power",),
                "volts",
                Voltage(10.2, 26.4, ac=False, dc=True),
                "volts",
                own + "CM5_T4W",
            ),
        },
        "AI2": {(("logic",), "draw", Amps(0.025), None, AD + "C0_04THM")},
        "PLC1": {
            (("logic",), "draw", Amps(0.12), None, AD + "C0_10DD2E_D"),
            (outputs, "rating", Amps(0.1), "per_point", AD + "C0_10DD2E_D"),
            (outputs, "rating", Amps(0.6), "per_common", AD + "C0_10DD2E_D"),
            *(((f"x[{n}]",), "volts", inputs, None, AD + "C0_10DD2E_D") for n in range(1, 9)),
        },
        "PWS1": {
            (pair, "rating", Amps(5), "amps", AD + "PSR_24_120_3"),
            (pair, "volts", DC24, "volts_out", AD + "PSR_24_120_3"),
        },
        "R5-8": {
            (("coil",), "volts", DC24, "volts", AD + "RB105_DE"),
            (("coil",), "draw", Watts(0.2), "watts", AD + "RB105_DE"),
        },
        "T1": {
            (("x1", "x2"), "rating", VA(50), "va", AD + "PH50MLI"),
            (("x1", "x2"), "inrush", VA(259), "inrush_va", AD + "PH50MLI"),
        },
    }
    assert sorted((rec.tag, rec.part_class) for rec in project.devices if rec.part) == [
        ("AI2", AD + "C0_04THM"),
        ("C1", own + "SC_E04P_24VAC"),
        ("C2", own + "SC_E04P_24VAC"),
        ("CB1", own + "GMCB_3D_1"),
        ("HMI1", own + "CM5_T4W"),
        ("OL1", own + "TK26E_005"),
        ("OL2", own + "TK26E_1P7"),
        ("PLC1", AD + "C0_10DD2E_D"),
        ("PWS1", AD + "PSR_24_120_3"),
        ("R4", own + "KPR_SCE_24"),
        *[("R5-8", AD + "RB105_DE")] * 4,
        ("R5-8", AD + "RS4N_DE"),
        ("T1", AD + "PH50MLI"),
        ("ZL1", AD + "ZL_C0_CBL20"),
    ]


def test_tumbler_states_the_values_of_its_part_classes_again_with_no_warning() -> None:
    # tumbler.py writes amps=5, volts_out= and va=50 on PWS1 and T1, the same values as their
    # part classes.
    built = ferrule.build(ferrule.record(TUMBLER))
    assert coded(built, "rating-differs") == coded(built, "part-twice") == []


def test_the_example_part_classes_state_their_ratings() -> None:
    assert {name: stated.raw for name, stated in RB105_DE._stated.items()} == {
        "volts": "24vdc",
        "watts": 0.2,
    }
    # The relay module states no rating of its own. Its relays carry them.
    assert RS4N_DE._stated == {}
    assert {name: stated.raw for name, stated in PSR_24_120_3._stated.items()} == {
        "amps": 5,
        "volts_out": "24vdc",
    }
    assert {name: stated.raw for name, stated in PH50MLI._stated.items()} == {
        "va": 50,
        "inrush_va": 259,
    }
    assert C0_10DD2E_D._stated == {} and C0_04THM._stated == {}


def test_a_device_view_lists_the_ratings_of_its_part_class(tmp_path: Path) -> None:
    every = views(tmp_path, drawing(RELAY.format(""), RELAY_ROWS))
    k1 = every["K1"]
    assert {(r.parts, r.kind, r.quantity) for r in k1.ratings} == {
        (("coil",), "volts", DC24),
        (("coil",), "draw", Watts(0.2)),
    }
    assert all(r.part_class == AD + "RB105_DE" for r in k1.ratings)
    assert every["PWS1"].ratings == ()


# ── rating-differs ──────────────────────────────────────────────────────


def test_a_declaration_value_that_differs_from_the_class_warns(tmp_path: Path) -> None:
    built = build(tmp_path, RELAY.format(', volts="12vdc"'), RELAY_ROWS)
    (found,) = coded(built, "rating-differs")
    assert found.level == "warning"
    assert found.message == "K1's volts= gives 12 VDC for coil, but RB105_DE states 24 VDC"
    assert caret_text(found) == 'volts="12vdc"'
    # The second frame points at the line of the class that states the value.
    assert found.frames[1].where.file.endswith("automationdirect.py")
    assert found.frames[1].lines == ('volts = "24vdc"',)
    assert caret_text(found, 1) == "volts"
    assert found.frames[1].label == "RB105_DE states 24 VDC"
    assert "remove volts= to use the value of RB105_DE" in found.hint
    # The build reads the declaration's 12 VDC, so the coil on 24 VDC is wrong.
    assert len(coded(built, "volts-mismatch")) == 1


def test_a_declaration_value_equal_to_the_class_gives_no_warning(tmp_path: Path) -> None:
    built = build(tmp_path, RELAY.format(', volts="24vdc"'), RELAY_ROWS)
    assert coded(built, "rating-differs") == coded(built, "volts-mismatch") == []


@pytest.mark.parametrize(
    ("declaration", "count"),
    [
        ('X1Watts("SV1", ma=50)', 1),
        ('X1Watts("SV1", watts=0.5)', 0),
        # 0.5 W at 24 VDC is the same current as 20.8333 mA.
        ('X1Watts("SV1", ma=0.5 / 24 * 1000)', 0),
        ('X1("SV1", va=12)', 0),
        ('X1("SV1", va=15)', 1),
    ],
)
def test_a_draw_in_another_unit_is_compared_in_amps(
    tmp_path: Path, declaration: str, count: int
) -> None:
    built = build(tmp_path, f"SV1 = {declaration}", "with power(P, ret=N): load(SV1)")
    assert len(coded(built, "rating-differs")) == count


def test_a_draw_is_compared_at_the_voltage_of_the_nameplate(tmp_path: Path) -> None:
    # 23 VA at 230 V is 100 mA. At the 240 V across the coil it is 95.8 mA.
    devices = (
        "class X230(GasValve):\n"
        '    part, volts, va = "X-230", "230vac", 23\n'
        'L1, L2 = Rail.supply("L1", "L2", volts="240vac")\n'
        'H1, SV1 = Horn("H1"), X230("SV1", ma={})'
    )
    for ma, count in ((100, 0), (95.8, 1)):
        rows = "with power(P, ret=N): load(H1)\nwith power(L1, L2): load(SV1)"
        built = build(tmp_path, devices.format(ma), rows)
        assert built.errors == []
        assert len(coded(built, "rating-differs")) == count


def test_a_draw_on_a_part_points_at_the_draw_of_the_class(tmp_path: Path) -> None:
    built = build(tmp_path, 'SV1 = X1Watts("SV1", ma=50)', "with power(P, ret=N): load(SV1)")
    (found,) = coded(built, "rating-differs")
    # The two draws are compared in amps, so the message gives both currents.
    assert found.message == (
        "SV1's ma= gives 0.05 A for coil, but X1Watts states 0.5 W (0.0208 A at 24 VDC)"
    )
    assert found.frames[1].label == "X1Watts states 0.5 W"
    assert caret_text(found, 1) == "draw=Watts(0.5)"
    # The build reads the declaration's 50 mA.
    assert draws(built, "SV1") == [("coil", Amps(0.05))]


def test_a_draw_that_the_build_cant_compare_gives_no_warning(tmp_path: Path) -> None:
    # VA on DC give no current, so the build can't compare the 12 VA with 50 mA.
    built = build(tmp_path, 'SV1 = X1("SV1", ma=50)', "with power(P, ret=N): load(SV1)")
    assert coded(built, "rating-differs") == []


def test_a_generic_type_value_gives_no_warning(tmp_path: Path) -> None:
    # The contactor type writes a coil tolerance. A drawing that writes another one replaces a
    # default, not a fact about a part.
    devices = 'C1 = Contactor("C1", volts="24vdc", tolerance=0.05)'
    built = build(tmp_path, devices, "with power(P, ret=N): load(C1)")
    assert coded(built, "rating-differs") == []


# ── part-twice ──────────────────────────────────────────────────────────


def test_two_part_classes_with_one_part_number_warn(tmp_path: Path) -> None:
    devices = 'SV2 = X1Valve("SV2")\nSV1 = X1("SV1")\nSV3 = X1Tall("SV3")'
    sheet = "with power(P, ret=N):\n    load(SV1)\n    load(SV2)\n    load(SV3)"
    built = build(tmp_path, devices, sheet)
    (found,) = coded(built, "part-twice")
    assert found.level == "warning"
    assert [f.label for f in found.frames] == [
        "X1 states part number X-1",
        "X1Valve states part number X-1",
    ]
    # Each frame points at the line of the class that states the part number.
    assert [found.frames[n].lines for n in range(2)] == [('part = "X-1"',)] * 2
    assert [caret_text(found, n) for n in range(2)] == ["part", "part"]
    assert found.frames[0].where.line != found.frames[1].where.line
    assert "keep one class for X-1" in found.hint


def test_a_class_fact_whose_line_cant_be_found_points_at_the_class_or_the_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ferrule.device.line_of", lambda cls, name: None)
    built = build(tmp_path, RELAY.format(', volts="12vdc"'), RELAY_ROWS)
    (found,) = coded(built, "rating-differs")
    # The class statement has no caret, so its frame has no label to replace the message.
    assert found.frames[1].lines == ('class RB105_DE(ControlRelay, contacts="NO"):',)
    assert (found.frames[1].caret, found.frames[1].label) == (None, "")
    assert found.message.startswith("K1's volts= gives 12 VDC")
    devices = 'SV2 = X1Valve("SV2")\nSV1 = X1("SV1")'
    built = build(tmp_path, devices, "with power(P, ret=N):\n    load(SV1)\n    load(SV2)")
    (found,) = coded(built, "part-twice")
    assert [caret_text(found, n) for n in range(2)] == ["X1", "X1Valve"]


def test_a_subclass_that_keeps_the_part_number_is_not_twice(tmp_path: Path) -> None:
    devices = 'SV1 = X1("SV1")\nSV3 = X1Tall("SV3")'
    built = build(tmp_path, devices, "with power(P, ret=N):\n    load(SV1)\n    load(SV3)")
    assert coded(built, "part-twice") == []


def test_a_class_that_writes_its_parent_part_number_again_is_a_part_class_of_its_own(
    tmp_path: Path,
) -> None:
    # X1Again states X-1 itself, so the 12 VA of X1 is not its value, and two classes now
    # state X-1.
    devices = 'class X1Again(X1):\n    part = "X-1"\nSV1 = X1("SV1")\nSV2 = X1Again("SV2")'
    built = build(tmp_path, devices, "with power(P, ret=N):\n    load(SV1)\n    load(SV2)")
    assert draws(built, "SV2") == [("coil", None)]
    assert len(coded(built, "part-twice")) == 1


def test_two_part_classes_with_one_name_are_told_apart_by_their_module(tmp_path: Path) -> None:
    devices = (
        "from ferrule.hardware import automationdirect\n"
        "class RS4N_DE(RelayModule):\n"
        '    part = "RS4N-DE"\n'
        'R5 = RS4N_DE("R5")\n'
        'R9 = automationdirect.RS4N_DE("R9")'
    )
    built = build(tmp_path, devices)
    (found,) = coded(built, "part-twice")
    assert [f.label for f in found.frames] == [
        f"{AD}RS4N_DE states part number RS4N-DE",
        "panel.RS4N_DE states part number RS4N-DE",
    ]


# ── The class that writes a rating ──────────────────────────────────────

# Four ways to write the 0.5 W draw of ValveP's coil in its define(). ValveQ names another
# part, so it has no draw. The build credits the draw to the class whose define() made the
# coil, which is ValveP each time.
HELPER = """
def coil_part(draw):
    return Load("1", Return("2"), symbol="valve", draw=draw)

class ValveP(GasValve):
    part = "V-1"
    def define(self):
        parts = super().define()
        parts["coil"] = coil_part(Watts(0.5))
        return parts
"""
SUBCLASS = """
class Coil(Load):
    def __init__(self, draw):
        super().__init__("1", Return("2"), symbol="valve", draw=draw)

class ValveP(GasValve):
    part = "V-1"
    def define(self):
        parts = super().define()
        parts["coil"] = Coil(Watts(0.5))
        return parts
"""
DECORATED = """
import functools

def logged(define):
    @functools.wraps(define)
    def inner(self):
        return define(self)
    return inner

class ValveP(GasValve):
    part = "V-1"
    @logged
    def define(self):
        parts = super().define()
        parts["coil"] = Load("1", Return("2"), symbol="valve", draw=Watts(0.5))
        return parts
"""
SHARED = """
def shared(self):
    parts = GasValve.define(self)
    parts["coil"] = Load("1", Return("2"), symbol="valve", draw=Watts(0.5))
    return parts

class ValveP(GasValve):
    part = "V-1"
    define = shared

class ValveR(GasValve):
    part = "V-3"
    define = shared
"""


@pytest.mark.parametrize(
    "types",
    [HELPER, SUBCLASS, DECORATED, SHARED],
    ids=["helper", "part-subclass", "decorated", "shared"],
)
def test_a_rating_belongs_to_the_class_whose_define_makes_the_part(
    tmp_path: Path, types: str
) -> None:
    devices = (
        types
        + 'class ValveQ(ValveP):\n    part = "V-2"\n'
        + 'SV1 = ValveP("SV1", ma=50)\nSV2 = ValveQ("SV2")'
    )
    sheet = "with power(P, ret=N):\n    load(SV1)\n    load(SV2)"
    built = build(tmp_path, devices, sheet)
    # A V-2 is another part, so the 0.5 W of the V-1 does not hold for it.
    assert draws(built, "SV2") == [("coil", None)]
    (found,) = coded(built, "rating-differs")
    assert found.message.startswith("SV1's ma= gives 0.05 A for coil, ")
    every = views(tmp_path, drawing(devices, sheet))
    assert [(r.parts, r.quantity, r.part_class) for r in every["SV1"].ratings] == [
        (("coil",), Watts(0.5), "panel.ValveP")
    ]
    assert every["SV2"].ratings == ()


def test_one_define_shared_by_two_part_classes_credits_each_class(tmp_path: Path) -> None:
    devices = SHARED + 'SV1 = ValveP("SV1")\nSV3 = ValveR("SV3")'
    every = views(tmp_path, drawing(devices))
    assert [r.part_class for r in every["SV1"].ratings] == ["panel.ValveP"]
    assert [r.part_class for r in every["SV3"].ratings] == ["panel.ValveR"]


def test_a_subclass_that_keeps_the_part_number_and_rates_a_part_warns(tmp_path: Path) -> None:
    # Hot keeps V-1 from ValveP, but its own coil draws 2 W, so V-1 has two draws.
    devices = (
        HELPER
        + "class Hot(ValveP):\n"
        + "    def define(self):\n"
        + "        parts = super().define()\n"
        + '        parts["coil"] = Load("1", Return("2"), symbol="valve", draw=Watts(2))\n'
        + "        return parts\n"
        + 'SV1 = Hot("SV1")\nSV2 = Hot("SV2")'
    )
    built = build(tmp_path, devices, "with power(P, ret=N):\n    load(SV1)\n    load(SV2)")
    (found,) = coded(built, "part-twice")
    assert found.level == "warning"
    assert found.message == "Hot keeps part number V-1 from ValveP, but states 2 W for coil"
    assert caret_text(found) == "draw=Watts(2)"
    assert found.frames[1].label == "ValveP states part number V-1"
    assert found.frames[1].lines == ('part = "V-1"',)
    assert "state the rating in ValveP" in found.hint
    # The build reads Hot's draw.
    assert draws(built, "SV1") == [("coil", Watts(2))]


@pytest.mark.parametrize("kind", ["contactor-coil", "lamp"], ids=["listed", "unlisted"])
def test_a_kept_part_number_warns_of_a_tolerance_whether_or_not_a_table_lists_it(
    tmp_path: Path, kind: str
) -> None:
    # The warning is about where Hot writes the tolerance, not about its number.
    devices = (
        HELPER
        + "class Hot(ValveP):\n"
        + "    def define(self):\n"
        + "        parts = super().define()\n"
        + '        parts["coil"] = Load("1", Return("2"), symbol="valve", '
        + f'tolerance=tolerance_of("{kind}"))\n'
        + "        return parts\n"
        + 'SV1 = Hot("SV1")'
    )
    built = build(tmp_path, devices, "with power(P, ret=N):\n    load(SV1)")
    (found,) = coded(built, "part-twice")
    assert found.message == (
        f'Hot keeps part number V-1 from ValveP, but states tolerance_of("{kind}") for coil'
    )


def test_each_limit_of_a_group_in_a_subclass_that_keeps_the_part_number_warns(
    tmp_path: Path,
) -> None:
    # HotCpu keeps the part number of the CLICK CPU, and writes both limits on one line.
    devices = (
        "class HotCpu(C0_10DD2E_D):\n"
        "    def define(self):\n"
        "        parts = super().define()\n"
        '        parts["outputs"] = Group("y", common=("V1", "V2"), '
        "per_point=Amps(0.2), per_common=Amps(1))\n"
        "        return parts\n"
        'PLC1 = HotCpu("PLC1")'
    )
    built = build(tmp_path, devices)
    found = coded(built, "part-twice")
    assert [f.message for f in found] == [
        f"HotCpu keeps part number C0-10DD2E-D from C0_10DD2E_D, but states {limit} "
        "for y[1], y[2], y[3], y[4], y[5] and y[6]"
        for limit in ("per_point=0.2 A", "per_common=1 A")
    ]
    assert [caret_text(f) for f in found] == ["per_point=Amps(0.2)", "per_common=Amps(1)"]
