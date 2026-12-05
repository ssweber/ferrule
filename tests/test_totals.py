"""The total load on each supply and transformer, and the capacity check against its rating.

Every draw and rating in these drawings is made up, except the CLICK's, which come from the data file.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

import pytest
from test_resolve import reverse

import ferrule
import ferrule.data
from ferrule.built import BuiltProject, BuiltSupply
from ferrule.data import Rating, Source
from ferrule.quantities import VA, Unusable, Voltage

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"
DC = Voltage(24, 24, ac=False, dc=True)
AC = Voltage(24, 24, ac=True, dc=False)
TYPES = """
class Lamp(Device):
    takes = {"fla": ("draw", "lamp")}
    lamp = Load("1", Return("2"))
"""
CODES = ("supply-current", "supply-va")


def drawing(devices: str, sheet: str, supply: str = "", xfmr: str = "") -> str:
    """Return a drawing with PWS1 at 24 VDC and T1 at 24 VAC, *devices* in Main and *sheet* in S.

    *supply* and *xfmr* are keywords for PWS1 and T1, such as "amps=1".
    """
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import Click\n"
        f"{TYPES}\n"
        'MAIN = Location("Main")\n'
        'PE = Rail("PE", earth=True)\n'
        "with MAIN:\n"
        f'    PWS1 = PowerSupply("PWS1", volts_out="24vdc", {supply})\n'
        '    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        f'    T1 = Transformer("T1", primary="240vac", secondary="24vac", {xfmr})\n'
        '    AC_A, AC_B = T1.x1("24vac-A"), T1.x2("24vac-B")\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


def build(
    tmp_path: Path, devices: str, sheet: str, supply: str = "", xfmr: str = ""
) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet, supply, xfmr), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def supply(built: BuiltProject, device: str) -> BuiltSupply:
    return next(s for s in built.supplies if s.device == device)


def facts(built: BuiltProject, device: str) -> tuple[float, tuple[str, ...], tuple[str, ...]]:
    """Return *device*'s total, rounded, and what it counts and does not count."""
    found = supply(built, device)
    return round(found.total, 9), found.counted, found.uncounted


def totals(built: BuiltProject) -> list[tuple[str, str, str, str]]:
    """Return each supply finding as (code, level, message, hint)."""
    return [(f.code, f.level, f.message, f.hint) for f in built.findings if f.code in CODES]


VALVES = 'SV1 = GasValve("SV1", ma=300)\nSV2 = GasValve("SV2", ma=500)'
DC_ROWS = "with power(DC_24V, ret=DC_0V):\n    load(SV1)\n    load(SV2)"


def test_a_dc_supply_totals_the_amps_of_its_loads(tmp_path: Path) -> None:
    built = build(tmp_path, VALVES, DC_ROWS, supply="amps=2")
    lines = drawing(VALVES, DC_ROWS, supply="amps=2").splitlines()
    line = next(n for n, text in enumerate(lines, 1) if "PWS1 =" in text)
    found = supply(built, "PWS1")
    assert found == BuiltSupply(
        "PWS1",
        ("pos", "neg"),
        DC,
        "A",
        found.total,
        ("SV1.coil", "SV2.coil"),
        (),
        2.0,
        f"{tmp_path / 'panel.py'}:{line}",
    )
    assert round(found.total, 9) == 0.8
    assert totals(built) == []


@pytest.mark.parametrize(
    ("motor", "counted"),
    [
        ("hp=0.1, fla=2", (2.0, ("MTR1.windings",), ())),
        ("hp=0.1", (0.0, (), ("MTR1.windings: states no draw",))),
    ],
    ids=["hp-and-fla", "hp-alone"],
)
def test_a_dc_motor_counts_its_fla_and_not_its_hp(
    tmp_path: Path, motor: str, counted: tuple[float, tuple[str, ...], tuple[str, ...]]
) -> None:
    # A two-wire motor takes hp= and fla= as Motor does. hp= is the motor's
    # size, so it is no second draw beside fla=.
    devices = (
        "class DCMotor(Device):\n"
        '    takes = {"hp": Motor.takes["hp"], "fla": Motor.takes["fla"]}\n'
        '    windings = Load("A1", Return("A2"))\n'
        f'MTR1 = DCMotor("MTR1", {motor})'
    )
    built = build(tmp_path, devices, "with power(DC_24V, ret=DC_0V): load(MTR1)")
    assert facts(built, "PWS1") == counted
    assert [f.message for f in built.findings if f.code == "rating-value"] == []


@pytest.mark.parametrize(
    ("amps", "level", "message", "hint"),
    [
        (
            "0.9",
            "warning",
            "PWS1 supplies 0.8 A to SV1 and SV2, 89% of its rating of 0.9 A",
            "use a PWS1 with a larger rating, or move loads off PWS1 "
            "to stay under 80% of the rating",
        ),
        (
            "0.5",
            "error",
            "PWS1 supplies 0.8 A to SV1 and SV2, over its rating of 0.5 A",
            "use a PWS1 with a larger rating, or move loads off PWS1",
        ),
    ],
)
def test_a_dc_supply_near_or_over_its_rating_is_a_finding(
    tmp_path: Path, amps: str, level: str, message: str, hint: str
) -> None:
    built = build(tmp_path, VALVES, DC_ROWS, supply=f"amps={amps}")
    assert totals(built) == [("supply-current", level, message, hint)]
    (found,) = [f for f in built.findings if f.code == "supply-current"]
    assert "amps=" in found.frames[0].lines[0]


def test_a_supply_at_80_percent_of_its_rating_is_not_a_finding(tmp_path: Path) -> None:
    built = build(tmp_path, VALVES, DC_ROWS, supply="amps=1")
    assert totals(built) == []


def test_a_supply_with_no_rating_shows_its_total_and_is_not_checked(tmp_path: Path) -> None:
    built = build(tmp_path, VALVES, DC_ROWS)
    found = supply(built, "PWS1")
    assert (round(found.total, 9), found.rating, found.source) == (0.8, None, None)
    assert totals(built) == []


AC_ROWS = "with power(AC_A, ret=AC_B):\n    load(SV1)\n    load(SV2)"


def test_a_transformer_totals_the_sealed_va_of_its_loads(tmp_path: Path) -> None:
    devices = 'SV1 = GasValve("SV1", va=30)\nSV2 = GasValve("SV2", va=50)'
    built = build(tmp_path, devices, AC_ROWS, xfmr="va=75")
    found = supply(built, "T1")
    assert (found.unit, found.volts, found.rating) == ("VA", AC, 75.0)
    assert facts(built, "T1") == (80.0, ("SV1.coil", "SV2.coil"), ())
    assert totals(built) == [
        (
            "supply-va",
            "error",
            "T1 supplies 80 VA to SV1 and SV2, over its rating of 75 VA",
            "use a T1 with a larger rating, or move loads off T1",
        )
    ]


def test_the_hint_names_the_tag_whatever_the_type_is_called(tmp_path: Path) -> None:
    devices = (
        "class ControlXfmr(Transformer): pass\n"
        'T2 = ControlXfmr("T2", primary="240vac", secondary="24vac", va=5)\n'
        'B_A, B_B = T2.x1("24vac-2A"), T2.x2("24vac-2B")\n'
        'SV1 = GasValve("SV1", va=10)'
    )
    built = build(tmp_path, devices, "with power(B_A, ret=B_B): load(SV1)")
    assert totals(built) == [
        (
            "supply-va",
            "error",
            "T2 supplies 10 VA to SV1, over its rating of 5 VA",
            "use a T2 with a larger rating, or move loads off T2",
        )
    ]


def test_a_transformer_counts_a_load_in_amps_as_amps_times_its_voltage(tmp_path: Path) -> None:
    # 0.3 A and 0.5 A at 24 VAC are 7.2 VA and 12 VA.
    built = build(tmp_path, VALVES, AC_ROWS, xfmr="va=20")
    assert facts(built, "T1") == (19.2, ("SV1.coil", "SV2.coil"), ())
    assert [(code, level) for code, level, *_ in totals(built)] == [("supply-va", "warning")]


def test_a_load_with_no_draw_and_watts_on_ac_are_listed(tmp_path: Path) -> None:
    devices = 'SV1 = GasValve("SV1")\nSV2 = GasValve("SV2", watts=10)\nSV3 = GasValve("SV3", va=5)'
    sheet = AC_ROWS + "\n    load(SV3)"
    built = build(tmp_path, devices, sheet, xfmr="va=1")
    assert facts(built, "T1") == (
        5.0,
        ("SV3.coil",),
        (
            "SV1.coil: states no draw",
            "SV2.coil: watts on AC give no VA, so state VA or amps",
        ),
    )


@pytest.mark.parametrize("volts", ["24vdc", "24..28vdc"])
def test_va_on_a_dc_supply_is_listed(tmp_path: Path, volts: str) -> None:
    # On a range, the unit is the reason, not the range.
    devices = 'SV1 = GasValve("SV1", va=10)'
    text = drawing(devices, "with power(DC_24V, ret=DC_0V): load(SV1)").replace("24vdc", volts, 1)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert facts(built, "PWS1") == (
        0.0,
        (),
        ("SV1.coil: VA on DC give no current, so state watts or amps",),
    )


def give_x1_a_va_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give part number X-1 a `coil_draw` row of 12 VA. No data file holds a VA row yet.

    The rows go in as a data file gives them, so the build converts the row
    to `VA` itself.
    """
    source = Source("Maker", "Sheet", "1", "2026-12-04", url="https://example.com")
    rows = {**ferrule.data._ratings(), "X-1": (Rating("coil_draw", 12, "VA", source),)}
    monkeypatch.setattr(ferrule.data, "_ratings", lambda: rows)
    # A cache of its own, so that the real cache never holds X-1.
    monkeypatch.setattr(ferrule.data, "_typed", functools.cache(ferrule.data._typed.__wrapped__))


@pytest.mark.parametrize(
    ("power", "device", "counted", "amps"),
    [
        ("AC_A, ret=AC_B", "T1", (12.0, ("SV1.coil",), ()), 0.5),
        (
            "DC_24V, ret=DC_0V",
            "PWS1",
            (0.0, (), ("SV1.coil: VA on DC give no current, so state watts or amps",)),
            Unusable("VA on DC give no current, so state watts or amps"),
        ),
    ],
    ids=["ac", "dc"],
)
def test_a_data_row_draw_in_va_counts_on_ac_and_is_listed_on_dc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    power: str,
    device: str,
    counted: tuple[float, tuple[str, ...], tuple[str, ...]],
    amps: float | Unusable,
) -> None:
    give_x1_a_va_row(monkeypatch)
    devices = 'SV1 = GasValve("SV1", part="X-1")'
    built = build(tmp_path, devices, f"with power({power}): load(SV1)")
    assert facts(built, device) == counted
    sv1 = next(x for x in built.loads if x.device == "SV1")
    assert (sv1.draw, sv1.amps) == (VA(12.0), amps)
    assert totals(built) == []


def test_a_watts_rating_on_dc_counts_as_watts_over_volts(tmp_path: Path) -> None:
    # 12 W at 24 VDC is 0.5 A. The message keeps the unit that the drawing writes.
    devices = f"{WATT_PSU}\n{VALVES}"
    sheet = "with power(W_24V, ret=W_0V):\n    load(SV1)\n    load(SV2)"
    built = build(tmp_path, devices, sheet)
    assert supply(built, "PWS2").rating == 0.5
    assert totals(built) == [
        (
            "supply-current",
            "error",
            "PWS2 supplies 19.2 W to SV1 and SV2, over its rating of 12 W",
            "use a PWS2 with a larger rating, or move loads off PWS2",
        )
    ]


def test_an_amps_rating_on_an_ac_supply_reads_in_amps(tmp_path: Path) -> None:
    devices = (
        'PWS2 = PowerSupply("PWS2", volts_out="24vac", amps=0.5)\n'
        'A_24V, A_0V = PWS2.pos("24vac-2"), PWS2.neg("0vac-2")\n'
        f"{VALVES}"
    )
    sheet = "with power(A_24V, ret=A_0V):\n    load(SV1)\n    load(SV2)"
    built = build(tmp_path, devices, sheet)
    assert (supply(built, "PWS2").unit, supply(built, "PWS2").rating) == ("VA", 12.0)
    assert totals(built) == [
        (
            "supply-va",
            "error",
            "PWS2 supplies 0.8 A to SV1 and SV2, over its rating of 0.5 A",
            "use a PWS2 with a larger rating, or move loads off PWS2",
        )
    ]


WATT_PSU = (
    "class WattPSU(PowerSupply):\n"
    '    takes = {**PowerSupply.takes, "watts": ("rating", "pos", "neg"), '
    '"va": ("rating", "pos", "neg")}\n'
    'PWS2 = WattPSU("PWS2", volts_out="24vdc", watts=12)\n'
    'W_24V, W_0V = PWS2.pos("24vdc-2"), PWS2.neg("0vdc-2")'
)


@pytest.mark.parametrize(
    ("old", "new", "message", "hint"),
    [
        (
            'volts_out="24vdc", watts=12',
            'volts_out="24vac", watts=12',
            "the build can't check PWS2's rating against its total in VA: "
            "watts on AC give no VA, so state VA or amps",
            "state PWS2's rating in VA or amps",
        ),
        (
            "watts=12",
            "va=12",
            "the build can't check PWS2's rating against its total in A: "
            "VA on DC give no current, so state watts or amps",
            "state PWS2's rating in amps or watts",
        ),
        (
            'volts_out="24vdc", watts=12',
            'volts_out="100..120vac", amps=1',
            "the build can't check PWS2's rating against its total in VA: "
            "the voltage is a range, 100..120 VAC, so the build can't convert it",
            "give PWS2 one voltage",
        ),
    ],
)
def test_a_rating_that_cant_be_given_in_the_unit_of_the_total_is_a_finding(
    tmp_path: Path, old: str, new: str, message: str, hint: str
) -> None:
    built = build(tmp_path, WATT_PSU.replace(old, new), "pass")
    found = supply(built, "PWS2")
    assert (found.rating, found.source) == (None, None)
    wrong = [(f.message, f.hint) for f in built.findings if f.code == "rating-value"]
    assert wrong == [(message, hint)]


def test_two_ratings_for_one_supply_pair_are_a_finding(tmp_path: Path) -> None:
    devices = WATT_PSU.replace("watts=12", "watts=12, amps=1") + '\nSV1 = GasValve("SV1", ma=900)'
    built = build(tmp_path, devices, "with power(W_24V, ret=W_0V): load(SV1)")
    wrong = [(f.message, f.hint) for f in built.findings if f.code == "rating-value"]
    assert wrong == [
        (
            "PWS2 states the rating of pos and neg more than once, with amps= and watts=, "
            "and the build can't tell which one you mean",
            "keep one of amps= and watts=",
        )
    ]
    # Neither rating is checked, so no supply finding stands on one of them.
    assert (supply(built, "PWS2").rating, totals(built)) == (None, [])


@pytest.mark.parametrize(
    ("devices", "listed"),
    [
        (
            'SV1 = GasValve("SV1", part="RS4N-DE", va=10, ma=50)',
            "SV1.coil: states two draws, va= and ma=",
        ),
        (
            "class Typed(Device):\n"
            '    takes = {"ma": ("draw", "coil"), "watts": ("draw", "coil")}\n'
            '    coil = Load("1", Return("2"), draw=Amps(0.3))\n'
            'SV1 = Typed("SV1", ma=50, watts=2)',
            "SV1.coil: states two draws, ma= and watts=",
        ),
    ],
    ids=["over-a-data-row", "over-the-type-draw"],
)
def test_two_draws_for_one_part_fall_back_to_no_other_draw(
    tmp_path: Path, devices: str, listed: str
) -> None:
    # The RS4N-DE has a coil_draw row of 200 mW, and Typed's coil draws 0.3 A.
    # Neither keyword states those, so the total counts neither.
    built = build(tmp_path, devices, "with power(DC_24V, ret=DC_0V): load(SV1)")
    assert facts(built, "PWS1") == (0.0, (), (listed,))


def test_a_supply_rating_with_no_voltage_is_a_finding(tmp_path: Path) -> None:
    devices = (
        'PWS2 = PowerSupply("PWS2", amps=0.5)\n'
        'A2, B2 = PWS2.pos("a2"), PWS2.neg("b2")\n'
        'SV1 = GasValve("SV1", ma=900)'
    )
    built = build(tmp_path, devices, "with power(A2, ret=B2): load(SV1)")
    (wrong,) = [f for f in built.findings if f.code == "rating-value"]
    assert (wrong.message, wrong.hint) == (
        "the build can't check PWS2's amps= without a voltage",
        "write volts_out=",
    )
    assert "amps=" in wrong.frames[0].lines[0]
    assert [s.device for s in built.supplies] == ["PWS1", "T1"]


def test_a_rating_that_didnt_parse_and_has_no_voltage_is_one_finding(tmp_path: Path) -> None:
    devices = (
        'PWS2 = PowerSupply("PWS2", amps=-1)\n'
        'A2, B2 = PWS2.pos("a2"), PWS2.neg("b2")\n'
        'SV1 = GasValve("SV1", ma=900)'
    )
    built = build(tmp_path, devices, "with power(A2, ret=B2): load(SV1)")
    wrong = [f.message for f in built.findings if f.code == "rating-value"]
    assert len(wrong) == 1
    assert "without a voltage" not in wrong[0]


def test_a_two_pole_fuse_rating_needs_no_voltage(tmp_path: Path) -> None:
    devices = (
        "class Fuse2(Device):\n"
        '    takes = {"amps": ("rating", "p1", "p2")}\n'
        '    p1 = Through("1", "2")\n'
        '    p2 = Through("3", "4")\n'
        'F1 = Fuse2("F1", amps=10).unused("1", "2", "3", "4")'
    )
    built = build(tmp_path, devices, "pass")
    assert [f.message for f in built.findings if f.code == "rating-value"] == []
    assert any(v.keyword == "amps" for d in built.devices if d.tag == "F1" for v in d.values)


def test_a_supply_whose_voltage_lists_its_outputs_the_other_way_round_is_checked(
    tmp_path: Path,
) -> None:
    devices = (
        "class Backwards(PowerSupply):\n"
        '    takes = {**PowerSupply.takes, "volts_out": ("volts", "neg", "pos")}\n'
        'PWS2 = Backwards("PWS2", volts_out="24vdc", amps=0.5)\n'
        'A2, B2 = PWS2.pos("a2"), PWS2.neg("b2")\n'
        'SV1 = GasValve("SV1", ma=900)'
    )
    built = build(tmp_path, devices, "with power(A2, ret=B2): load(SV1)")
    assert [f.message for f in built.findings if f.code == "rating-value"] == []
    found = supply(built, "PWS2")
    assert (found.rating, round(found.total, 9)) == (0.5, 0.9)
    assert [code for code, *_ in totals(built)] == ["supply-current"]


def test_a_supply_output_of_ac_and_dc_is_a_finding(tmp_path: Path) -> None:
    devices = 'PWS2 = PowerSupply("PWS2", volts_out="24vac/dc")'
    built = build(tmp_path, devices, "pass")
    wrong = [(f.message, f.hint) for f in built.findings if f.code == "rating-value"]
    assert wrong == [
        (
            "volts_out='24vac/dc' gives AC and DC, and a supply output gives one of them",
            'write "24vac" or "24vdc"',
        )
    ]
    assert [s.device for s in built.supplies] == ["PWS1", "T1"]


def test_a_load_that_one_rail_supply_feeds_names_it(tmp_path: Path) -> None:
    # SV1 is fed from L1 through LS1, or from T1's X1 through LS2. Its voltage comes from L1 and N.
    devices = (
        'SV1 = GasValve("SV1", ma=300)\nSV2 = GasValve("SV2", ma=100)\nFU2 = Fuse("FU2")\n'
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")'
    )
    sheet = (
        "with power(AC_A, ret=AC_B):\n"
        "    with wire(FU2) as F2: load(SV2)\n"
        "with power(L1, ret=N):\n"
        "    with wire(Or(LS1, And(F2, LS2))): load(SV1)"
    )
    text = drawing(devices, sheet).replace(
        'PE = Rail("PE", earth=True)\n',
        'PE = Rail("PE", earth=True)\nL1, N = Rail.supply("L1", neutral="N", volts="24vac")\n',
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert "SV1.coil: its voltage comes from rails L1/N" in supply(built, "T1").uncounted


def test_a_load_between_two_supplies_is_listed_on_each(tmp_path: Path) -> None:
    # SV1 sits between PWS1's + and T1's X2, so the build can't tell its voltage.
    built = build(
        tmp_path, 'SV1 = GasValve("SV1", ma=300)', "with power(DC_24V, ret=AC_B): load(SV1)"
    )
    why = "SV1.coil: the build can't tell the voltage across it"
    assert facts(built, "PWS1") == (0.0, (), (why,))
    assert facts(built, "T1") == (0.0, (), (why,))


PAIR = (
    'PWS2 = PowerSupply("PWS2", volts_out="24vdc").pin("-", DC_0V)\n'
    'DC2_24V = PWS2.pos("24vdc-2")\n'
    'SV1 = GasValve("SV1", ma=300)\n'
    'SV2 = GasValve("SV2", ma=100)\n'
    'FU2 = Fuse("FU2")\n'
    'LS1 = LimitSwitch("LS1")\n'
    'LS2 = LimitSwitch("LS2")'
)


def test_a_load_that_two_supplies_feed_at_once_is_listed_on_each(tmp_path: Path) -> None:
    # PWS1 and PWS2 share 0 V. SV1 is fed from PWS1 through LS1, or from PWS2 through LS2.
    # A contact passes the voltage either way, so PWS1 reaches SV2 through LS2 as well.
    sheet = (
        "with power(DC2_24V, ret=DC_0V):\n"
        "    with wire(FU2) as F2: load(SV2)\n"
        "with power(DC_24V, ret=DC_0V):\n"
        "    with wire(Or(LS1, And(F2, LS2))): load(SV1)"
    )
    built = build(tmp_path, PAIR, sheet, supply="amps=0.1")
    listed = (
        "SV1.coil: PWS1 and PWS2 feed it at once",
        "SV2.coil: PWS1 and PWS2 feed it at once",
    )
    assert facts(built, "PWS1") == (0.0, (), listed)
    assert facts(built, "PWS2") == (0.0, (), listed)
    assert totals(built) == []


def test_a_second_supply_on_the_same_0v_carries_none_of_the_load(tmp_path: Path) -> None:
    sheet = "with power(DC_24V, ret=DC_0V): load(SV1)"
    built = build(tmp_path, PAIR, sheet)
    assert facts(built, "PWS1") == (0.3, ("SV1.coil",), ())
    assert facts(built, "PWS2") == (0.0, (), ())


CLICK = (
    'PLC1 = Click("PLC1", part="C0-10DD2E-D").pin({("C1", "C2", "C0", "0V"): DC_0V, '
    '("V1", "V2", "24vdc"): DC_24V, Earth: PE})'
)


def test_a_click_cpu_draws_its_logic_power_from_its_supply(tmp_path: Path) -> None:
    # The data row logic_draw gives the C0-10DD2E-D 120 mA (tCLP-19).
    built = build(tmp_path, CLICK, "pass", supply="amps=0.1")
    assert facts(built, "PWS1") == (0.12, ("PLC1.logic",), ())
    assert [(code, level) for code, level, *_ in totals(built)] == [("supply-current", "error")]


# ── A module's draw through its CPU's bus ───────────────────────────────

SPARE = '.unused("tc[1]", "tc[2]", "tc[3]", "tc[4]", "Common-1", "Common-2", "Common-3")'
PWS2 = (
    'PWS2 = PowerSupply("PWS2", volts_out="24vdc")\n'
    'DC2_24V, DC2_0V = PWS2.pos("24vdc-2"), PWS2.neg("0vdc-2")'
)
CLICK2 = (
    'PLC2 = Click("PLC2", part="C0-10DD2E-D").pin({("C1", "C2", "C0", "0V"): DC2_0V, '
    '("V1", "V2", "24vdc"): DC2_24V, Earth: PE})'
)


def module(tag: str, cpu: str | None) -> str:
    """Return the declaration of a C0-04THM with *cpu* as its `cpu=`, or with no `cpu=`."""
    keyword = "" if cpu is None else f", cpu={cpu}"
    return f'{tag} = Click("{tag}", part="C0-04THM"{keyword}){SPARE}'


def bus_findings(built: BuiltProject) -> list[tuple[str, str, int]]:
    """Return each `bus-host` finding as (message, hint, line)."""
    return [(f.message, f.hint, f.where.line) for f in built.findings if f.code == "bus-host"]


def line_of(tmp_path: Path, text: str) -> int:
    """Return the number of the first line of the drawing in *tmp_path* that holds *text*."""
    lines = (tmp_path / "panel.py").read_text(encoding="utf-8").splitlines()
    return next(n for n, line in enumerate(lines, 1) if text in line)


def test_a_module_counts_its_logic_draw_on_its_cpus_supply(tmp_path: Path) -> None:
    # The data rows give the C0-10DD2E-D 120 mA (tCLP-19) and the C0-04THM 25 mA (tCLP-20).
    built = build(tmp_path, f"{CLICK}\n{module('AI2', 'PLC1')}", "pass")
    assert facts(built, "PWS1") == (0.145, ("AI2.logic", "PLC1.logic"), ())
    assert facts(built, "T1") == (0.0, (), ())
    ai2 = next(x for x in built.loads if x.device == "AI2")
    assert (ai2.part, ai2.points, ai2.volts, ai2.amps, ai2.bus) == (
        "logic",
        {},
        DC,
        0.025,
        "PLC1.logic",
    )
    assert bus_findings(built) == []


TWO_CPUS = [CLICK, PWS2, CLICK2, module("AI2", "PLC1"), module("AI3", "PLC2")]


def test_each_module_counts_on_the_supply_of_its_own_cpu(tmp_path: Path) -> None:
    built = build(tmp_path, "\n".join(TWO_CPUS), "pass")
    assert facts(built, "PWS1") == (0.145, ("AI2.logic", "PLC1.logic"), ())
    assert facts(built, "PWS2") == (0.145, ("AI3.logic", "PLC2.logic"), ())
    assert bus_findings(built) == []


def test_the_order_of_cpus_and_modules_changes_no_total(tmp_path: Path) -> None:
    def seen(built: BuiltProject) -> tuple[object, ...]:
        return (
            sorted(built.supplies, key=lambda s: s.device),
            sorted((x.device, x.part, x.bus, x.amps) for x in built.loads),
        )

    forward = build(tmp_path, "\n".join(TWO_CPUS), "pass")
    # Python needs each CPU declared before the module that names it.
    order = [PWS2, CLICK2, module("AI3", "PLC2"), CLICK, module("AI2", "PLC1")]
    backward = build(tmp_path, "\n".join(order), "pass")
    reversed_rows = ferrule.build(reverse(ferrule.record(tmp_path / "panel.py")))
    assert seen(forward) == seen(backward) == seen(reversed_rows)


def test_a_module_with_no_cpu_is_an_error_and_its_draw_is_listed(tmp_path: Path) -> None:
    built = build(tmp_path, f"{CLICK}\n{module('AI2', None)}", "pass")
    line = line_of(tmp_path, 'AI2 = Click("AI2"')
    assert bus_findings(built) == [
        (
            "AI2 takes its logic power through another device's bus, and no cpu= names that device",
            "write cpu= with the device that AI2 plugs into",
            line,
        )
    ]
    ai2 = next(x for x in built.loads if x.device == "AI2")
    assert ai2.bus == Unusable("no cpu= names the device whose bus powers it")
    why = "AI2.logic: no cpu= names the device whose bus powers it"
    assert facts(built, "PWS1") == (0.12, ("PLC1.logic",), (why,))
    assert facts(built, "T1") == (0.0, (), (why,))


@pytest.mark.parametrize(
    ("devices", "message", "hint", "reason"),
    [
        (
            module("AI2", '"PLC1"'),
            "cpu= names no declared device",
            "name the device that AI2 plugs into in cpu=",
            "cpu= names no declared device",
        ),
        (
            module("AI2", "DC_24V"),
            "cpu= names no declared device",
            "name the device that AI2 plugs into in cpu=",
            "cpu= names no declared device",
        ),
        (
            module("AI2", "PWS1"),
            "PWS1 has no logic load to power AI2",
            "name the device that AI2 plugs into in cpu=",
            "PWS1 has no logic load",
        ),
        (
            f"{module('AI3', 'PLC1')}\n{module('AI2', 'AI3')}",
            "AI3 has no logic load to power AI2",
            "name the device that AI2 plugs into in cpu=",
            "AI3 has no logic load",
        ),
    ],
    ids=["text", "point", "supply", "module"],
)
def test_a_wrong_cpu_is_an_error_and_its_draw_is_listed(
    tmp_path: Path, devices: str, message: str, hint: str, reason: str
) -> None:
    built = build(tmp_path, f"{CLICK}\n{devices}", "pass")
    line = line_of(tmp_path, 'AI2 = Click("AI2"')
    assert bus_findings(built) == [(message, hint, line)]
    ai2 = next(x for x in built.loads if x.device == "AI2")
    assert ai2.bus == Unusable(reason)
    why = f"AI2.logic: {reason}"
    assert why in supply(built, "PWS1").uncounted
    assert why in supply(built, "T1").uncounted
    assert "AI2.logic" not in supply(built, "PWS1").counted


def test_a_cpu_that_names_a_cpu_is_an_error(tmp_path: Path) -> None:
    devices = f'{CLICK}\nPLC2 = Click("PLC2", part="C0-10DD2E-D", cpu=PLC1).unused()'
    built = build(tmp_path, devices, "pass")
    line = line_of(tmp_path, 'PLC2 = Click("PLC2"')
    assert bus_findings(built) == [
        ("PLC2 takes no power through another device's bus", "remove cpu=", line)
    ]


@pytest.mark.parametrize(
    ("cpu", "listed"),
    [
        (
            'PLC1 = Click("PLC1", part="C0-10DD2E-D").pin({("C1", "C2", "C0"): DC_0V, '
            '"0V": AC_B, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})',
            ("PWS1", "T1"),
        ),
        ('PLC1 = Click("PLC1", part="C0-10DD2E-D")', ("PWS1", "T1")),
    ],
    ids=["two-supplies", "unconnected"],
)
def test_a_module_on_a_cpu_whose_supply_the_build_cant_tell_is_listed(
    tmp_path: Path, cpu: str, listed: tuple[str, ...]
) -> None:
    built = build(tmp_path, f"{cpu}\n{module('AI2', 'PLC1')}", "pass")
    why = "AI2.logic: the build can't tell the voltage across PLC1.logic, which powers it"
    for device in listed:
        found = supply(built, device)
        assert why in found.uncounted
        assert found.counted == ()
    assert bus_findings(built) == []


def test_a_type_of_your_own_takes_power_through_a_bus(tmp_path: Path) -> None:
    devices = (
        "@dataclass(kw_only=True)\n"
        "class Rack(Device):\n"
        '    supply = Load("V+", Return("V-"))\n'
        "@dataclass(kw_only=True)\n"
        "class Card(Device):\n"
        "    rack: Device | None = Host()\n"
        '    power = Bus("rack", "supply", draw=Amps(0.05))\n'
        'R1 = Rack("R1").pin({"V+": DC_24V, "V-": DC_0V})\n'
        'C1 = Card("C1", rack=R1)\n'
        'C2 = Card("C2", rack=R1)'
    )
    built = build(tmp_path, "from dataclasses import dataclass\n" + devices, "pass")
    assert facts(built, "PWS1") == (0.1, ("C1.power", "C2.power"), ("R1.supply: states no draw",))
    assert bus_findings(built) == []


@pytest.mark.parametrize("hint", ["str | None", "Device | None"])
def test_a_bus_that_reads_an_option_not_declared_with_host_raises(
    tmp_path: Path, hint: str
) -> None:
    # An annotation alone never makes an option a host.
    devices = (
        "@dataclass(kw_only=True)\n"
        "class Card(Device):\n"
        f"    rack: {hint} = None\n"
        '    power = Bus("rack", "supply")\n'
        'C1 = Card("C1")'
    )
    with pytest.raises(TypeError, match=re.escape("no option rack declared with Host()")):
        build(tmp_path, "from dataclasses import dataclass\n" + devices, "pass")


@pytest.mark.parametrize(
    ("amps", "level", "message"),
    [
        ("0.17", "warning", "PWS1 supplies 0.145 A to AI2.logic and PLC1.logic, 85% of its rating"),
        ("0.13", "error", "PWS1 supplies 0.145 A to AI2.logic and PLC1.logic, over its rating"),
    ],
)
def test_a_rated_supply_names_a_module_draw_that_it_counts(
    tmp_path: Path, amps: str, level: str, message: str
) -> None:
    built = build(tmp_path, f"{CLICK}\n{module('AI2', 'PLC1')}", "pass", supply=f"amps={amps}")
    ((code, found, text, _),) = totals(built)
    assert (code, found) == ("supply-current", level)
    assert text.startswith(message)


def test_an_output_that_feeds_a_cpu_counts_the_draw_of_its_module(tmp_path: Path) -> None:
    # PLC1's Y1 feeds PLC2's logic, and AI3 draws through PLC2's bus. The 0.1 A per point
    # is the row output_max_per_point (tCLP-97).
    devices = (
        f"{CLICK}\n"
        'PLC2 = Click("PLC2", part="C0-10DD2E-D").pin({("C1", "C2", "C0"): DC_0V, Earth: PE})\n'
        f"{module('AI3', 'PLC2')}"
    )
    sheet = "with power(DC_24V, ret=DC_0V):\n    with wire(PLC1.y[1]): load(PLC2.logic)"
    built = build(tmp_path, devices, sheet)
    outputs = next(g for g in built.groups if g.device == "PLC1" and g.output)
    y1 = next(c for c in outputs.currents if c.part == "y[1]")
    assert (round(y1.amps, 9), y1.counted) == (0.145, ("AI3.logic", "PLC2.logic"))
    found = [(f.level, f.message, f.hint) for f in built.findings if f.code == "point-current"]
    assert found == [
        (
            "error",
            "PLC1.y[1] carries 0.145 A to AI3.logic and PLC2.logic, over its rating of 0.1 A "
            "per point",
            "drive AI3.logic and PLC2.logic through an interposing relay",
        )
    ]


RACK = (
    "@dataclass(kw_only=True)\n"
    "class Rack(Device):\n"
    '    supply = Load("V+", Return("V-"))\n'
    "@dataclass(kw_only=True)\n"
    "class Card(Device):\n"
    "    rack: Device | None = Host()\n"
    '    power = Bus("rack", "supply", draw=Amps(0.05))\n'
)


def test_a_module_on_a_host_that_rails_feed_is_on_no_supply(tmp_path: Path) -> None:
    # A load that only rails feed counts on no supply output pair, and so does its module.
    devices = 'R1 = Rack("R1").pin({"V+": L1, "V-": N})\nC1 = Card("C1", rack=R1)'
    text = drawing(devices, "pass").replace(
        'PE = Rail("PE", earth=True)\n',
        'PE = Rail("PE", earth=True)\nL1, N = Rail.supply("L1", neutral="N", volts="24vac")\n'
        f"from dataclasses import dataclass\n{RACK}",
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert facts(built, "PWS1") == (0.0, (), ())
    assert facts(built, "T1") == (0.0, (), ())
    card = next(x for x in built.loads if x.device == "C1")
    assert (card.bus, card.volts, card.supplies) == ("R1.supply", AC, ("L1", "N"))


def test_an_option_annotated_as_a_device_is_not_a_host(tmp_path: Path) -> None:
    # Only Host() makes a host. Another option that names a device stays an option.
    devices = (
        "@dataclass(kw_only=True)\n"
        "class Lamp2(Device):\n"
        "    partner: Device | None = None\n"
        '    lamp = Load("1", Return("2"))\n'
        'L1 = Lamp2("L1").pin({"1": DC_24V, "2": DC_0V})\n'
        'L2 = Lamp2("L2", partner=L1).pin({"1": DC_24V, "2": DC_0V})'
    )
    path = tmp_path / "panel.py"
    path.write_text(drawing("from dataclasses import dataclass\n" + devices, "pass"), "utf-8")
    recorded = ferrule.record(path)
    built = ferrule.build(recorded)
    assert bus_findings(built) == []
    l2 = next(rec for rec in recorded.devices if rec.tag == "L2")
    assert l2.bus == {}
    assert "partner" in l2.options


def test_a_host_option_needs_no_other_annotation_to_evaluate(tmp_path: Path) -> None:
    # Decimal is imported only for the type checker, so the annotation of gain doesn't
    # evaluate. The build never reads it.
    devices = RACK.replace(
        "    rack: Device | None = Host()\n",
        "    rack: Device | None = Host()\n    gain: Decimal | None = None\n",
    )
    head = (
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from decimal import Decimal\n"
    )
    devices += 'R1 = Rack("R1").pin({"V+": DC_24V, "V-": DC_0V})\nC1 = Card("C1", rack=R1)'
    path = tmp_path / "panel.py"
    path.write_text(head + drawing(devices, "pass"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert facts(built, "PWS1") == (0.05, ("C1.power",), ("R1.supply: states no draw",))
    assert bus_findings(built) == []


def test_a_draw_row_that_no_part_or_bus_takes_is_listed_on_every_pair(tmp_path: Path) -> None:
    # The type drops the Bus that takes the C0-04THM's logic_draw row.
    devices = (
        "@dataclass(kw_only=True)\n"
        "class BareCard(Click):\n"
        "    def define(self):\n"
        "        parts = super().define()\n"
        '        parts.pop("logic", None)\n'
        "        return parts\n"
        f'AI2 = BareCard("AI2", part="C0-04THM"){SPARE}'
    )
    built = build(tmp_path, "from dataclasses import dataclass\n" + devices, "pass")
    why = "AI2.logic: no part of AI2 takes this draw, so the build can't tell which supply feeds it"
    assert facts(built, "PWS1") == (0.0, (), (why,))
    assert facts(built, "T1") == (0.0, (), (why,))


def test_the_order_of_rows_and_devices_changes_no_total(tmp_path: Path) -> None:
    devices = [
        'SV1 = GasValve("SV1", ma=300)',
        'SV2 = GasValve("SV2", va=40)',
        'SV3 = GasValve("SV3")',
        'SV4 = GasValve("SV4", ma=500)',
    ]
    rows = [
        "with power(DC_24V, ret=DC_0V): load(SV1)",
        "with power(AC_A, ret=AC_B): load(SV2)",
        "with power(AC_A, ret=AC_B): load(SV3)",
        "with power(DC_24V, ret=DC_0V): load(SV4)",
    ]

    def seen(built: BuiltProject) -> tuple[object, ...]:
        return sorted(built.supplies, key=lambda s: s.device), sorted(totals(built))

    # PWS1 carries 0.8 A of 0.9 A, and T1 40 VA of 45 VA.
    forward = build(tmp_path, "\n".join(devices), "\n".join(rows), "amps=0.9", "va=45")
    backward = build(tmp_path, "\n".join(devices[::-1]), "\n".join(rows[::-1]), "amps=0.9", "va=45")
    reversed_rows = ferrule.build(reverse(ferrule.record(tmp_path / "panel.py")))
    assert seen(forward) == seen(backward) == seen(reversed_rows)
    assert [(code, level) for code, level, *_ in sorted(totals(forward))] == [
        ("supply-current", "warning"),
        ("supply-va", "warning"),
    ]


def test_tumbler_supplies_carry_the_plc_and_the_relay_coils() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    # 120 mA for the CPU, 25 mA for AI2 through PLC1's bus, and 200 mW at 24 VDC
    # for each relay coil.
    assert facts(built, "PWS1") == (
        round(0.12 + 0.025 + 4 * 0.2 / 24, 9),
        ("AI2.logic", "PLC1.logic", *(f"R5-8.coil[{n}]" for n in range(1, 5))),
        ("AS1.horn: states no draw", "HMI1.power: states no draw"),
    )
    assert round(supply(built, "PWS1").total, 4) == 0.1783
    assert (supply(built, "PWS1").rating, supply(built, "T1").rating) == (5.0, 50.0)
    # 7.5 VA sealed for each contactor coil.
    assert facts(built, "T1") == (
        15.0,
        ("C1.coil", "C2.coil"),
        (
            "R3.call: states no draw",
            "R4.coil: states no draw",
            "SV1.coil: the build can't tell the voltage across it",
        ),
    )
    assert totals(built) == []
