"""The voltage at each point, the voltage across each load, its current, and `volts-mismatch`.

Every voltage and draw in these drawings is made up, except Tumbler's, which its drawing prints.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from pathlib import Path

import pytest
from refused import refused
from test_resolve import reverse
from texts import printed

import ferrule
from ferrule.built import BuiltLoad, BuiltProject
from ferrule.data import nameplate_volts
from ferrule.findings import Finding
from ferrule.ids import PinId, RailId, SupplyId
from ferrule.parts import Load, Source, replaces
from ferrule.quantities import (
    Ambiguous,
    Amps,
    RailVoltage,
    TableTolerance,
    Tolerance,
    Unusable,
    Voltage,
    Watts,
    rail_voltage,
    tolerance,
    tolerance_of,
    voltage,
)

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"
# The amps of a load that states VA or watts when the build can't tell its voltage.
NO_VOLTS = Unusable("the build can't tell the voltage")

RAILS = 'L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="480y/277vac")'
DC = (
    'PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3)\n'
    'DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")'
)
AC = (
    'T1 = Transformer("T1", primary="480vac", secondary="24vac")\n'
    'AC_A, AC_B = T1.x1("24vac-A"), T1.x2("24vac-B")'
)


def panel(devices: str, sheet: str, rails: str = RAILS) -> str:
    """Return a drawing with *rails*, *devices* in Main, and *sheet* in S."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'MAIN = Location("Main")\n'
        f"{rails}\n"
        "with MAIN:\n"
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


def build(tmp_path: Path, text: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def load(built: BuiltProject, device: str) -> BuiltLoad:
    return next(x for x in built.loads if x.device == device)


def seen(
    built: BuiltProject, device: str
) -> tuple[Voltage | None, tuple[str, ...], float | Unusable | None]:
    """Return the voltage across *device*'s load, where it comes from, and its amps."""
    found = load(built, device)
    return found.volts, found.supplies, found.amps


def mismatches(built: BuiltProject) -> list[tuple[int, str, str]]:
    """Return each `volts-mismatch` as (line, message, hint)."""
    return [(f.where.line, f.message, f.hint) for f in built.findings if f.code == "volts-mismatch"]


def ac(volts: float) -> Voltage:
    return Voltage(volts, volts, ac=True, dc=False)


def dc(volts: float) -> Voltage:
    return Voltage(volts, volts, ac=False, dc=True)


# ── The voltage across a load, and its current ──────────────────────────


def test_a_dc_load_between_plus_and_minus_has_the_supply_voltage(tmp_path: Path) -> None:
    devices = f'{DC}\nSV1 = GasValve("SV1", watts=12, volts="24vdc")'
    built = build(tmp_path, panel(devices, "with power(DC_24V, ret=DC_0V): load(SV1)"))
    assert load(built, "SV1") == BuiltLoad(
        "SV1",
        "coil",
        {"1": PinId("PWS1", "+"), "2": PinId("PWS1", "-")},
        dc(24),
        ("PWS1",),
        Watts(12),
        0.5,
    )
    # The minus side traces to the supply too.
    assert {p.name: (p.volts, p.supplies) for p in built.points if p.name in ("24vdc", "0vdc")} == {
        "24vdc": (dc(24), ("PWS1",)),
        "0vdc": (dc(24), ("PWS1",)),
    }
    assert mismatches(built) == []


DC_RAILS = 'P, N = Rail.supply("P", "N", volts="24vdc")'


@pytest.mark.parametrize(
    "sheet", ["with power(P, ret=N): load(SV1)", "with power(N, ret=P): load(SV1)"]
)
def test_a_load_between_the_two_lines_of_a_dc_supply_has_its_voltage(
    tmp_path: Path, sheet: str
) -> None:
    # The build does not say which line is positive, and either way round gives 24 VDC.
    devices = 'SV1 = GasValve("SV1", watts=12, volts="24vdc")'
    built = build(tmp_path, panel(devices, sheet, DC_RAILS))
    assert seen(built, "SV1") == (dc(24), ("N", "P"), 0.5)
    assert built.findings == []


def test_a_load_between_two_of_three_dc_lines_has_no_known_voltage(tmp_path: Path) -> None:
    # The lines can be +24 V, 0 V and -24 V, which give 24 V or 48 V.
    rails = 'P, M, N = Rail.supply("P", "M", "N", volts="24vdc")'
    devices = 'SV1 = GasValve("SV1", watts=12, volts="48vdc")'
    built = build(tmp_path, panel(devices, "with power(P, ret=N): load(SV1)", rails))
    assert seen(built, "SV1") == (None, (), NO_VOLTS)
    assert mismatches(built) == []


@pytest.mark.parametrize(
    "rails",
    [
        'P, M, N = Rail.supply("P", "M", "N", volts="24vdc")',
        'P, M, N = Rail.supply("P", "M", neutral="N", volts="24vdc")',
    ],
    ids=["three", "neutral"],
)
def test_a_dc_supply_of_three_rails_is_one_info_that_its_loads_go_unchecked(
    tmp_path: Path, rails: str
) -> None:
    text = panel('H1 = Horn("H1", volts="120vac")', "with power(P, ret=N): load(H1)", "\n" + rails)
    built = build(tmp_path, text)
    assert [(f.code, f.level, f.where.line, f.message) for f in built.findings] == [
        (
            "volts-missing",
            "info",
            5,
            "P, M and N are 3 rails of one DC supply, and the build can't tell the voltage "
            "between two of them, so nothing checks the loads on them.",
        )
    ]
    # With the declaration in the hint, the build checks the horn.
    example = built.findings[0].hint.partition("such as ")[2].partition("; if they ")[0]
    again = build(tmp_path, text.replace(rails, example))
    assert [m for _, m, _ in mismatches(again)] == [
        "H1 is built for 120 VAC but is wired across 24 VDC from N and P"
    ]


@pytest.mark.parametrize(
    "rails",
    [DC_RAILS, 'P, N = Rail.supply("P", neutral="N", volts="24vdc")'],
    ids=["two", "neutral"],
)
def test_a_load_with_the_wrong_voltage_on_a_dc_supply_is_an_error(
    tmp_path: Path, rails: str
) -> None:
    # 12 is half of 24, and a DC rail still gets no advice about split phase.
    devices = 'SV1 = GasValve("SV1", volts="12vac")'
    built = build(tmp_path, panel(devices, "with power(P, ret=N): load(SV1)", rails))
    ((_, message, hint),) = mismatches(built)
    assert message == "SV1 is built for 12 VAC but is wired across 24 VDC from N and P"
    assert hint == 'change volts= to "24vdc", or wire SV1 across 12 VAC'


def test_an_ac_load_between_two_phases_has_the_line_to_line_voltage(tmp_path: Path) -> None:
    devices = 'SV1 = GasValve("SV1", va=48, volts="480vac")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=L2): load(SV1)"))
    found = load(built, "SV1")
    assert (found.volts, found.supplies) == (ac(480), ("L1", "L2"))
    assert found.amps == pytest.approx(0.1)
    assert mismatches(built) == []


def test_a_three_phase_load_has_the_line_to_line_voltage(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", fla=7.6, volts="480vac")'
    built = build(tmp_path, panel(devices, "with power(L1, L2, L3): load(MTR1)"))
    assert seen(built, "MTR1") == (ac(480), ("L1", "L2", "L3"), 7.6)


@pytest.mark.parametrize(
    ("motor", "draw", "amps"),
    [("hp=5, fla=7.6", Amps(7.6), 7.6), ("hp=5", None, None)],
    ids=["hp-and-fla", "hp-alone"],
)
def test_a_motor_draws_its_fla_and_its_hp_is_no_draw(
    tmp_path: Path, motor: str, draw: Amps | None, amps: float | None
) -> None:
    devices = f'MTR1 = Motor("MTR1", {motor}, volts="480vac")'
    built = build(tmp_path, panel(devices, "with power(L1, L2, L3): load(MTR1)"))
    assert (load(built, "MTR1").draw, load(built, "MTR1").amps) == (draw, amps)
    assert [f.message for f in built.findings if f.code == "rating-value"] == []


def test_a_coil_across_two_reversing_motor_leads_is_single_phase(tmp_path: Path) -> None:
    # C1 runs the motor forward and C2 in reverse, so lead U carries L1 or L3.
    devices = (
        'C1 = Contactor("C1").spare("coil")\n'
        'C2 = Contactor("C2").spare("coil")\n'
        'MTR1 = Motor("MTR1", fla=7.6, volts="480vac")\n'
        'BK1 = ControlRelay("BK1", va=48, volts="480vac").spare("contact")'
    )
    sheet = (
        "with power(L1, L2, L3):\n"
        "    with wire(C1) as (U, V, W): load(MTR1)\n"
        "with power(L3, L2, L1):\n"
        "    with wire(C2): load(MTR1)\n"
        "with power(U, ret=V): load(BK1)"
    )
    built = build(tmp_path, panel(devices, sheet))
    found = load(built, "BK1")
    assert found.volts == ac(480)
    assert found.amps == pytest.approx(48 / 480)
    assert seen(built, "MTR1") == (ac(480), ("L1", "L2", "L3"), 7.6)
    assert mismatches(built) == []


THREE_PIN = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Load\n"
    "@dataclass(kw_only=True)\n"
    "class Heater(Device):\n"
    '    takes = {"va": ("draw", "elements"), "volts": ("volts", "elements")}\n'
    '    elements = Load("1", "2", "3")\n'
)


def test_a_three_phase_load_draws_va_over_v_times_root_3(tmp_path: Path) -> None:
    devices = 'HTR1 = Heater("HTR1", va=4800, volts="480vac")'
    text = panel(devices, "with power(L1, L2, L3): load(HTR1)", f"{THREE_PIN}{RAILS}")
    found = load(build(tmp_path, text), "HTR1")
    assert (found.volts, found.supplies) == (ac(480), ("L1", "L2", "L3"))
    assert found.amps == pytest.approx(4800 / (480 * 3**0.5))


HEATER_CLASS = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Load\n"
    "@dataclass(kw_only=True)\n"
    "class Heater(Device):\n"
    "    takes = {\n"
    '        "va": ("draw", "elements"),\n'
    '        "ma": ("draw", "elements"),\n'
    '        "volts": ("volts", "elements"),\n'
    "    }\n"
    '    elements = Load("1", "2", "3")\n'
    "class H1(Heater):\n"
    '    part = "H-1"\n'
    "    va = 1000\n"
)


def test_a_three_phase_draw_in_another_unit_is_compared_with_root_3(tmp_path: Path) -> None:
    # 1000 VA across 480 VAC on three phases is 1000 / (480 × √3) A, which HT1 writes
    # rounded to 1202.8 mA. HT2 draws more.
    devices = 'HT1 = H1("HT1", ma=1202.8, volts="480vac")\nHT2 = H1("HT2", ma=1500, volts="480vac")'
    sheet = "with power(L1, L2, L3):\n    load(HT1)\n    load(HT2)"
    built = build(tmp_path, panel(devices, sheet, f"{HEATER_CLASS}{RAILS}"))
    assert [f.message for f in built.findings if f.code == "rating-differs"] == [
        "HT2's ma= gives 1.5 A for elements, but H1 states 1000 VA (1.2028 A at 480 VAC)"
    ]


@pytest.mark.parametrize(
    ("lines", "line", "volts", "across"),
    [
        # The long form states the voltage to neutral, even with three lines.
        (("L1", "L2", "L3"), "480y/277vac", "277vac", ac(277)),
        # One short-form line gives the voltage as written.
        (("L1",), "120vac", "120vac", ac(120)),
    ],
)
def test_a_load_between_a_phase_and_the_neutral_has_the_voltage_to_neutral(
    tmp_path: Path, lines: tuple[str, ...], line: str, volts: str, across: Voltage
) -> None:
    names = ", ".join(f'"{n}"' for n in lines)
    rails = f'{", ".join(lines)}, N = Rail.supply({names}, neutral="N", volts="{line}")'
    devices = f'SV1 = GasValve("SV1", va=12, volts="{volts}")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)", rails))
    assert seen(built, "SV1") == (across, ("L1", "N"), pytest.approx(12 / across.low))
    assert (built.point("N").volts, built.point("N").supplies) == (None, ("N",))
    assert mismatches(built) == []


# The utility gives L and N. A UPS gives UL and UN. Nothing ties the two together.
TWO_SOURCES = (
    'with MAIN: L, N = Rail.supply("L", neutral="N", volts="120vac")\n'
    'with MAIN: UL, UN = Rail.supply("UL", neutral="UN", volts="120vac")'
)
TWO_SOURCES_DEVICES = (
    'SV1 = GasValve("SV1", va=12, volts="120vac")\nSV2 = GasValve("SV2", va=24, volts="120vac")'
)
TWO_SOURCES_SHEET = "with power(L, ret=N): load(SV1)\nwith power(UL, ret=UN): load(SV2)"


def test_two_separate_120v_sources_each_give_their_valve_120v(tmp_path: Path) -> None:
    built = build(tmp_path, panel(TWO_SOURCES_DEVICES, TWO_SOURCES_SHEET, TWO_SOURCES))
    assert seen(built, "SV1") == (ac(120), ("L", "N"), pytest.approx(0.1))
    assert seen(built, "SV2") == (ac(120), ("UL", "UN"), pytest.approx(0.2))
    assert built.findings == []


@pytest.mark.parametrize(
    ("line", "ret"),
    [("L", "UL"), ("L", "UN"), ("UL", "N")],
    ids=["line-to-line", "line-to-other-neutral", "ups-line-to-utility-neutral"],
)
def test_rails_of_two_supplies_give_no_voltage_between_them(
    tmp_path: Path, line: str, ret: str
) -> None:
    # Both supplies state 120 V, but nothing says that the utility and the UPS are in phase.
    devices = 'SV3 = GasValve("SV3", va=12, volts="240vac")'
    sheet = f"with power({line}, ret={ret}): load(SV3)"
    built = build(tmp_path, panel(devices, sheet, TWO_SOURCES))
    assert seen(built, "SV3") == (None, (), NO_VOLTS)
    assert [(f.code, f.level) for f in built.findings] == [("supplies-apart", "warning")]


def test_the_order_of_two_supplies_changes_no_voltage(tmp_path: Path) -> None:
    devices = (
        f"{TWO_SOURCES_DEVICES}\n"
        'SV3 = GasValve("SV3", va=12, volts="120vac")\n'
        'SV4 = GasValve("SV4", va=12, volts="240vac")'
    )
    sheet = (
        f"{TWO_SOURCES_SHEET}\nwith power(L, ret=UN): load(SV3)\nwith power(L, ret=UL): load(SV4)"
    )

    def facts(rails: str) -> list[tuple[str, str, tuple[str, ...], float | Unusable | None]]:
        built = build(tmp_path, panel(devices, sheet, rails))
        return sorted((x.device, str(x.volts), x.supplies, x.amps) for x in built.loads)

    swapped = "\n".join(TWO_SOURCES.splitlines()[::-1])
    assert facts(TWO_SOURCES) == facts(swapped)
    assert facts(TWO_SOURCES)[2:] == [("SV3", "None", (), NO_VOLTS), ("SV4", "None", (), NO_VOLTS)]


@pytest.mark.parametrize(
    ("line", "load", "advice"),
    [
        # 347 × √3 is about 600, so the load's own number fits a wye.
        ("600vac", "347vac", 'if L1 is one phase of a wye, write volts="600y/347vac" {in_l1}; '),
        ("480vac", "277vac", 'if L1 is one phase of a wye, write volts="480y/277vac" {in_l1}; '),
        # 120 × 2 is 240, so it fits split phase.
        ("240vac", "120vac", 'if L1 is split phase, write volts="120/240vac" {in_l1}; '),
        # A part for AC and DC gets the same advice as a part for AC.
        ("240vac", "120vac/dc", 'if L1 is split phase, write volts="120/240vac" {in_l1}; '),
        # 24 V fits neither, so the hint gives no advice on the rail.
        ("480vac", "24vac", ""),
    ],
)
def test_a_mismatch_from_a_short_form_line_to_neutral_puts_the_rail_advice_first(
    tmp_path: Path, line: str, load: str, advice: str
) -> None:
    # A short form gives its own number from L1 to N.
    rails = f'L1, N = Rail.supply("L1", neutral="N", volts="{line}")'
    devices = f'SV1 = GasValve("SV1", volts="{load}")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)", rails))
    otherwise = "otherwise " if advice else ""
    advice = advice.format(in_l1="in the Rail.supply() line that declares L1")
    own, across = voltage("volts", load), voltage("volts", line)
    assert mismatches(built) == [
        (
            6,
            f"SV1 is built for {own} but is wired across {across} from L1 and N",
            f'{advice}{otherwise}change volts= to "{line}", or wire SV1 across {own}',
        )
    ]


def test_a_load_wired_to_the_neutral_with_the_wrong_voltage_is_an_error(tmp_path: Path) -> None:
    rails = 'L1, N = Rail.supply("L1", neutral="N", volts="480y/277vac")'
    devices = 'SV1 = GasValve("SV1", volts="480vac")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)", rails))
    assert [m for _, m, _ in mismatches(built)] == [
        "SV1 is built for 480 VAC but is wired across 277 VAC from L1 and N"
    ]


def test_a_rail_that_is_not_the_supply_neutral_gives_no_voltage_to_a_line(tmp_path: Path) -> None:
    rails = '(L1,) = Rail.supply("L1", volts="480y/277vac")\n(N,) = Rail.supply("N")'
    devices = 'SV1 = GasValve("SV1", va=48, volts="120vac")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)", rails))
    assert seen(built, "SV1") == (None, (), NO_VOLTS)
    assert mismatches(built) == []


def test_a_supply_lists_its_rails_lines_first(tmp_path: Path) -> None:
    built = build(tmp_path, panel("pass", "pass"))
    supply = ("L1", "L2", "L3", "N")
    assert [(r.name, r.neutral, r.voltage, r.to_neutral, r.supply) for r in built.rails] == [
        ("L1", False, ac(480), ac(277), supply),
        ("L2", False, ac(480), ac(277), supply),
        ("L3", False, ac(480), ac(277), supply),
        ("N", True, None, None, supply),
    ]
    assert built.findings == []


# ── Findings on rails and supplies ──────────────────────────────────────


KIND_HINT = (
    "declare the lines of one supply in one call, such as "
    'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"), '
    'and earth with PE = Rail.earth("PE")'
)


@pytest.mark.parametrize(
    "rail",
    [
        'L1 = Rail("L1")',
        'PE = Rail("PE", earth=True)',
        'L1 = Rail("L1", volts="480vac")',
        'N = Rail("N", neutral=True)',
        'V0 = Rail("0V")',
        "X = Rail(1)",
        'X = Rail("")',
        "X = Rail()",
        'X = Rail("X", "Y", colour="red")',
    ],
    ids=[
        "line",
        "earth",
        "volts",
        "neutral",
        "digit",
        "int",
        "empty",
        "no-name",
        "wrong-arguments",
    ],
)
def test_the_plain_call_is_one_rail_kind_error_with_a_fixed_hint(tmp_path: Path, rail: str) -> None:
    built = build(tmp_path, panel("pass", "pass", rail))
    (found,) = built.findings
    assert (found.code, found.level, found.where.line) == ("rail-kind", "error", 4)
    assert found.frames[0].label == "Rail() does not say whether the rail is a supply or earth"
    assert found.hint == KIND_HINT
    # The rail is left out, so the built project has none.
    assert built.rails == []


def test_the_declarations_in_the_rail_kind_hint_paste_and_build(tmp_path: Path) -> None:
    plain = build(
        tmp_path, panel("pass", "pass", 'L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")')
    )
    assert {f.hint for f in plain.findings} == {KIND_HINT}
    supply, earth = KIND_HINT.removeprefix(
        "declare the lines of one supply in one call, such as "
    ).split(", and earth with ")
    built = build(tmp_path, panel("pass", "pass", f"{supply}\n{earth}"))
    assert built.findings == []
    assert [(r.name, r.earth, r.supply) for r in built.rails] == [
        ("L1", False, ("L1", "L2", "L3")),
        ("L2", False, ("L1", "L2", "L3")),
        ("L3", False, ("L1", "L2", "L3")),
        ("PE", True, ()),
    ]


@pytest.mark.parametrize(
    ("rails", "found"),
    [
        (
            'PE = Rail.earth("PE", volts="480vac")',
            [("rating-value", "volts=", "an earth rail has no voltage", "remove volts=")],
        ),
        (
            'PE = Rail.earth("PE", neutral="N")',
            [("rail-kind", "neutral=", "Rail.earth() takes no neutral=", "remove neutral=")],
        ),
        (
            'L1, L2 = Rail.supply("L1", "L2", volts="480vac", earth=True)',
            [
                (
                    "rail-kind",
                    "earth=",
                    "Rail.supply() declares no earth rail",
                    'remove earth=, and declare earth with PE = Rail.earth("PE")',
                )
            ],
        ),
        (
            'L1, L2 = Rail.supply("L1", "L2", volts="480vac", colour="red")',
            [("rail-kind", "colour=", "Rail.supply() takes no colour=", "remove colour=")],
        ),
    ],
    ids=["earth-volts", "earth-neutral", "supply-earth", "supply-colour"],
)
def test_a_keyword_that_the_form_does_not_take_is_a_finding(
    tmp_path: Path, rails: str, found: list[tuple[str, str, str, str]]
) -> None:
    built = build(tmp_path, panel("pass", "pass", rails))
    assert [(f.code, f.frames[0].token, f.frames[0].label, f.hint) for f in built.findings] == found
    # The rail is declared without the keyword, and following the hint builds with no finding.
    assert built.rails
    keyword = found[0][1]
    fixed = re.sub(rf", {keyword}[^,)]*", "", rails)
    assert build(tmp_path, panel("pass", "pass", fixed)).findings == [], fixed


def test_a_second_name_on_rail_earth_is_a_finding(tmp_path: Path) -> None:
    built = build(tmp_path, panel("pass", "pass", 'PE = Rail.earth("PE", "G")'))
    assert [(f.code, f.where.line, f.frames[0].label, f.hint) for f in built.findings] == [
        (
            "rail-kind",
            4,
            "Rail.earth() takes one name",
            'declare each earth rail in a call of its own, such as G = Rail.earth("G")',
        )
    ]
    # The rail keeps the first name.
    assert [(r.name, r.earth) for r in built.rails] == [("PE", True)]


def test_a_row_and_a_pin_that_name_a_plain_rail_report_nothing_more(tmp_path: Path) -> None:
    rails = 'X = Rail("X")\nG = Rail("G", earth=True)\n(N,) = Rail.supply("N")'
    devices = (
        'R1 = ControlRelay("R1").spare("contact")\n'
        'R2 = ControlRelay("R2").spare("contact").pin("A1", X).pin("A2", N)\n'
        'MTR1 = Motor("MTR1").pin(Earth, G).spare("T1", "T2", "T3")'
    )
    built = build(tmp_path, panel(devices, "with power(X, ret=N): load(R1)", rails))
    # Only the two declarations are findings. The row, the .pin() calls and the pins that
    # they leave open report nothing.
    assert [(f.code, f.where.line) for f in built.findings] == [("rail-kind", 4), ("rail-kind", 5)]


def test_an_earth_rail_is_a_rail_that_rail_earth_declares(tmp_path: Path) -> None:
    built = build(tmp_path, panel("pass", "pass", 'PE = Rail.earth("PE")'))
    assert built.findings == []
    (made,) = built.rails
    assert (made.name, made.earth, made.neutral, made.voltage, made.supply) == (
        "PE",
        True,
        False,
        None,
        (),
    )


@pytest.mark.parametrize(
    ("rails", "notes"),
    [
        (
            'L1, L2, L3 = Rail.supply("L1", "L2", "L3")',
            [
                (
                    4,
                    "L1, L2 and L3 state no voltage, so nothing checks the loads on them.",
                    'write the voltage of the supply, such as volts="480vac"',
                )
            ],
        ),
        (
            'L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N")',
            [
                (
                    4,
                    "L1, L2 and L3 state no voltage, so nothing checks the loads on them.",
                    'write the voltage of the supply, such as volts="480y/277vac"',
                )
            ],
        ),
        (
            'L1, N = Rail.supply("L1", neutral="N")',
            [
                (
                    4,
                    "L1 states no voltage, so nothing checks the loads on it.",
                    'write the voltage of the supply, such as volts="120vac"',
                )
            ],
        ),
        (
            'P, N = Rail.supply("P", "N")\nL1, L2, N2 = Rail.supply("L1", "L2", neutral="N2")\n'
            'L3, L4 = Rail.supply("L3", "L4", volts="480vac")',
            [
                (
                    4,
                    "P and N state no voltage, so nothing checks the loads on them.",
                    'write the voltage of the supply, such as volts="480vac"',
                ),
                (
                    5,
                    "L1 and L2 state no voltage, so nothing checks the loads on them.",
                    'write the voltage of the supply, such as volts="120/240vac"',
                ),
            ],
        ),
    ],
    ids=["three-lines", "wye", "one-line", "two-supplies"],
)
def test_a_supply_with_no_voltage_is_one_info_at_its_declaration(
    tmp_path: Path, rails: str, notes: list[tuple[int, str, str]]
) -> None:
    built = build(tmp_path, panel("pass", "pass", rails))
    assert {(f.code, f.level) for f in built.findings} == {("volts-missing", "info")}
    assert [(f.where.line, f.message, f.hint) for f in built.findings] == notes


def test_each_example_in_the_volts_missing_hint_builds_with_no_finding(tmp_path: Path) -> None:
    for rails in (
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3")',
        'L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N")',
        'L1, N = Rail.supply("L1", neutral="N")',
        'L1, L2, N = Rail.supply("L1", "L2", neutral="N")',
    ):
        (found,) = build(tmp_path, panel("pass", "pass", rails)).findings
        volts = found.hint.partition("such as ")[2]
        again = build(tmp_path, panel("pass", "pass", rails.replace(")", f", {volts})")))
        assert again.findings == [], volts


def test_a_build_with_an_error_does_not_note_a_supply_with_no_voltage(tmp_path: Path) -> None:
    rails = 'L1, L2 = Rail.supply("L1", "L2")\n(X,) = Rail.supply("X")\nY = Rail("Y")'
    built = build(tmp_path, panel("pass", "pass", rails))
    assert [f.code for f in built.findings] == ["rail-kind"]


ONE_LINE_HINT = (
    'declare the return in the same call, such as X, N = Rail.supply("X", neutral="N", '
    'volts="24vdc")'
)


@pytest.mark.parametrize(
    "rails", ['(X,) = Rail.supply("X")', '(X,) = Rail.supply("X", volts="24vdc")']
)
def test_a_supply_of_one_line_and_no_neutral_is_one_info(tmp_path: Path, rails: str) -> None:
    # The build measures a voltage only between two rails of one supply, so a stated
    # voltage on a lone line checks nothing either.
    built = build(tmp_path, panel("pass", "pass", rails))
    assert [(f.code, f.level, f.where.line, f.message, f.hint) for f in built.findings] == [
        (
            "supply-one-line",
            "info",
            4,
            "X is the only rail of its supply, so nothing checks the loads on it.",
            ONE_LINE_HINT,
        )
    ]


def test_the_declaration_in_the_supply_one_line_hint_builds_with_no_finding(
    tmp_path: Path,
) -> None:
    example = ONE_LINE_HINT.partition("such as ")[2]
    built = build(tmp_path, panel("pass", "pass", example))
    assert built.findings == []
    assert [(r.name, r.neutral) for r in built.rails] == [("X", False), ("N", True)]


LINE_HINT = 'give each line a name in quotes, such as Rail.supply("L1", "L2", volts="480vac")'
EARTH_HINT = 'give the rail a name in quotes, such as Rail.earth("PE")'


@pytest.mark.parametrize(
    ("rails", "row", "token", "hint"),
    [
        ("(X,) = Rail.supply(True)", "with power(X): load(SV1)", "True", LINE_HINT),
        ("(X,) = Rail.supply(1)", "with power(X): load(SV1)", "1", LINE_HINT),
        ('(X,) = Rail.supply("")', "with power(X): load(SV1)", '""', LINE_HINT),
        ("X = Rail.earth(True)", "with power(X): load(SV1)", "True", EARTH_HINT),
        (
            'L1, L2 = Rail.supply("L1", 2, volts="480vac")',
            "with power(L1, ret=L2): load(SV1)",
            "2",
            LINE_HINT,
        ),
        (
            'L1, N = Rail.supply("L1", neutral=True, volts="120vac")',
            "with power(L1, ret=N): load(SV1)",
            "neutral=",
            'give the neutral a name in quotes, such as neutral="N"',
        ),
        (
            'PE = Rail.earth("PE")\n(L1,) = Rail.supply(PE, volts="480vac")',
            "with power(L1): load(SV1)",
            "<Rail 'PE'>",
            LINE_HINT,
        ),
    ],
    ids=["bool", "int", "empty", "earth", "line", "neutral", "rail"],
)
def test_a_rail_name_that_is_not_text_is_a_finding(
    tmp_path: Path, rails: str, row: str, token: str, hint: str
) -> None:
    devices = 'SV1 = GasValve("SV1", va=12, volts="120vac")'
    built = build(tmp_path, panel(devices, row, rails))
    (found,) = [f for f in built.findings if f.code == "rail-name"]
    assert (found.frames[0].token, found.hint) == (token, hint)
    assert all(isinstance(r.name, str) and r.name for r in built.rails)


@pytest.mark.parametrize(
    ("rails", "row", "example"),
    [
        (
            'X = Rail.earth("SV1:2")\n(L1,) = Rail.supply("L1")',
            "with power(L1): load(SV1)",
            'Rail.earth("PE")',
        ),
        (
            'L1, X = Rail.supply("L1", "SV1:2", volts="480vac")',
            "with power(L1, ret=X): load(SV1)",
            'Rail.supply("L1", "L2", volts="480vac")',
        ),
        (
            'L1, X = Rail.supply("L1", neutral="SV1:2", volts="120vac")',
            "with power(L1, ret=X): load(SV1)",
            'neutral="N"',
        ),
    ],
    ids=["earth", "line", "neutral"],
)
def test_a_rail_name_with_a_colon_is_a_warning_and_the_rail_keeps_it(
    tmp_path: Path, rails: str, row: str, example: str
) -> None:
    # SV1:2 is the text of a pin of SV1. The rail prints like the pin, but its id is apart.
    devices = 'SV1 = GasValve("SV1", va=12, volts="120vac")'
    built = build(tmp_path, panel(devices, row, rails))
    (found,) = [f for f in built.findings if f.code == "name-colon"]
    assert found.level == "warning"
    assert (found.frames[0].token, found.frames[0].label) == (
        '"SV1:2"',
        "a colon makes 'SV1:2' read like a pin",
    )
    assert found.hint == (
        f"write the name without a colon, such as {example}. "
        "The wire list and the pages print a pin as tag:pin, such as R1:A1"
    )
    assert "SV1:2" in {r.name for r in built.rails}
    # rail-name is only for a rail name that is not text.
    assert "rail-name" not in {f.code for f in built.findings}
    ids = [p.id for p in built.points]
    assert len(set(ids)) == len(ids)


# Two relays, each fed by a rail of its own. The file declares both rails A and B with one name.
TWO_RAILS = (
    'R1 = ControlRelay("R1").spare("contact")\nR2 = ControlRelay("R2").spare("contact")',
    "with power(A, ret=N): load(R1)\nwith power(B, ret=N): load(R2)",
)


@pytest.mark.parametrize("swap", [False, True], ids=["A first", "B first"])
@pytest.mark.parametrize(
    ("name", "shown", "twice"),
    [("L1", "L1", True), ("X:1", "X:1", True), (1, "<1>", False)],
    ids=["text", "colon", "not text"],
)
def test_two_rails_with_one_name_are_two_points_with_two_ids(
    tmp_path: Path, name: object, shown: str, twice: bool, swap: bool
) -> None:
    declared = [f"(A,) = Rail.supply({name!r})", f"(B,) = Rail.supply({name!r})"]
    rails = "\n".join([*(reversed(declared) if swap else declared), '(N,) = Rail.supply("N")'])
    built = build(tmp_path, panel(*TWO_RAILS, rails))
    # Both rails show the name, or share the stand-in of a name that is not text, in either
    # order. Two points have the name, so neither takes it as its id.
    assert {str(p.id): p.name for p in built.points if str(p.id) != "N"} == {
        "R1:A1": shown,
        "R2:A1": shown,
    }
    codes = {f.code for f in built.findings}
    assert "number-two-points" in codes
    # A name that is not text is a rail-name finding only.
    assert ("duplicate-tag" in codes) is twice


def test_a_rail_named_like_a_supply_output_keeps_its_name_as_its_id(
    tmp_path: Path,
) -> None:
    devices = (
        'PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3").pin(Earth, PE)\n'
        'DC, OV = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        'R1 = ControlRelay("R1").spare("contact")\n'
        'R2 = ControlRelay("R2").spare("contact")'
    )
    sheet = "with power(X, ret=N): load(R1)\nwith power(DC, ret=OV): load(R2)"
    rails = 'X, N = Rail.supply("24vdc", "N")\nPE = Rail.earth("PE")'
    built = build(tmp_path, panel(devices, sheet, rails))
    # The rail's id is RailId, and the supply output's id is its Source pin. Two points
    # have the name, and number-two-points reports it.
    ids = {p.id for p in built.points if p.name == "24vdc"}
    assert ids == {RailId("24vdc"), PinId("PWS1", "+")}
    assert "number-two-points" in {f.code for f in built.findings}


def test_a_supply_name_with_a_colon_is_a_warning_and_the_output_keeps_it(tmp_path: Path) -> None:
    devices = (
        'PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3)\n'
        'DC, OV = PWS1.pos("R2:A1"), PWS1.neg("0vdc")\n'
        'R1 = ControlRelay("R1").spare("contact")\n'
        'R2 = ControlRelay("R2").spare("contact")'
    )
    # Two rows use the name, and the finding is reported once, at its declaration.
    sheet = "with power(DC, ret=OV):\n    load(R1)\n    load(R2)\nwith power(DC, ret=OV): ..."
    built = build(tmp_path, panel(devices, sheet, ""))
    (found,) = [f for f in built.findings if f.code == "name-colon"]
    assert found.level == "warning"
    assert (found.frames[0].token, found.frames[0].label) == (
        '"R2:A1"',
        "a colon makes 'R2:A1' read like a pin",
    )
    assert found.where is not None and found.where.line == 7
    assert found.hint.startswith('write the name without a colon, such as PWS1.pos("R2A1"). ')
    # The output's wire to R1 starts at the supply's name, which prints like the pin R2:A1.
    assert {w.start for w in built.wires if w.end == PinId("R1", "A1")} == {SupplyId("R2:A1")}
    assert {p.name for p in built.points if PinId("PWS1", "+") in p.pins} == {"R2:A1"}


@pytest.mark.parametrize(
    ("tag", "pinned", "ret", "line"),
    [
        # The name is written only in ret=, on line 9.
        ("PWS1", "", ', ret=PWS1.neg("M:1")', 9),
        # The name is written only as the target of a .pin(), on line 7.
        ("PWS1", '.pin("A2", PWS1.neg("M:1"))', "", 7),
        # The hint has the name in the file, also when no name can be the tag.
        ("PWS:1", "", ', ret=PWS1.neg("M:1")', 9),
    ],
    ids=["ret", "pin", "tag with a colon"],
)
def test_a_supply_name_with_a_colon_is_a_warning_in_ret_and_in_a_pin(
    tmp_path: Path, tag: str, pinned: str, ret: str, line: int
) -> None:
    devices = (
        f'PWS1 = PowerSupply("{tag}", volts_out="24vdc", phases=3)\n'
        f'R1 = ControlRelay("R1").spare("contact"){pinned}'
    )
    sheet = f'with power(PWS1.pos("DC"){ret}): load(R1)'
    built = build(tmp_path, panel(devices, sheet, ""))
    (found,) = [
        f for f in built.findings if f.code == "name-colon" and f.frames[0].token == '"M:1"'
    ]
    assert found.level == "warning"
    assert found.where is not None and found.where.line == line
    assert found.hint.startswith('write the name without a colon, such as PWS1.neg("M1"). ')
    assert SupplyId("M:1") in {w.start for w in built.wires} | {w.end for w in built.wires}


SUPPLY_TYPE = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Attach, Source, Transform\n"
    'L1, N = Rail.supply("L1", neutral="N", volts="120vac")\n'
    "@dataclass(kw_only=True)\n"
    "class Supply(Device):\n"
    '    input = Transform("L1", "L2")\n'
    '    out = Source("+", default=True)\n'
    '    neg = Source("-", minus=True)\n'
    "@dataclass(kw_only=True)\n"
    "class Base(Device):\n"
    '    socket = Attach(kind="supply")\n'
    "@dataclass(kw_only=True)\n"
    "class SupplyBlock(Supply):\n"
    "    parts_on_host = True\n"
    '    plug = Attach(kind="supply", plug=True)'
)


@pytest.mark.parametrize(
    ("declared", "output"),
    [
        # A bare name means the default part, the Source out.
        ('PS = Supply("PS")', 'PS("R1:A2")'),
        # The block's parts and pins are named on the host that it fits, so its + is PS:+.
        ('BLK = SupplyBlock("BLK")\nPS = Base("PS").mount(BLK)', 'PS.out("R1:A2")'),
    ],
    ids=["default part", "block part"],
)
def test_a_supply_name_with_a_colon_on_any_source_part_is_a_warning(
    tmp_path: Path, declared: str, output: str
) -> None:
    devices = (
        f'{declared}\nR1 = ControlRelay("R1").spare("contact")\nDC, OV = {output}, PS.neg("0v")'
    )
    sheet = "with power(L1, ret=N): load(PS.input)\nwith power(DC, ret=OV): load(R1)"
    text = panel(devices, sheet, SUPPLY_TYPE)
    built = build(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "name-colon"]
    assert found.level == "warning"
    assert (found.frames[0].token, found.frames[0].label) == (
        '"R1:A2"',
        "a colon makes 'R1:A2' read like a pin",
    )
    assert found.where is not None
    assert text.splitlines()[found.where.line - 1].strip().startswith("DC, OV =")
    # The hint names the Source part, also where the file wrote a bare name.
    assert found.hint.startswith('write the name without a colon, such as PS.out("R1A2"). ')
    # The output's point keeps the name, and its id is the + pin, not the coil's pin R1:A2.
    (point,) = [p for p in built.points if "PS:+" in printed(p.pins)]
    assert (point.name, point.id) == ("R1:A2", PinId("PS", "+"))
    assert {w.start for w in built.wires if w.end == PinId("R1", "A1")} == {SupplyId("R1:A2")}


# A supply type that marks a default part for load() and another for power().
TWO_DEFAULTS = SUPPLY_TYPE.replace(
    'input = Transform("L1", "L2")', 'input = Transform("L1", "L2", default=True)'
)


def test_a_bare_supply_name_with_a_colon_is_a_warning_only_where_it_names_an_output(
    tmp_path: Path,
) -> None:
    # In load(), PS means the Transform. Its "W:1" is a wire number, so no name-colon.
    devices = 'PS = Supply("PS")\nR1 = ControlRelay("R1").spare("contact")'
    sheet = 'with power(L1, ret=N): load(PS("W:1"))'
    built = build(tmp_path, panel(devices, sheet, TWO_DEFAULTS))
    assert "name-colon" not in {f.code for f in built.findings}
    # In power(), PS means the Source out, and "W:1" names the output.
    sheet = 'with power(L1, ret=N): load(PS.input)\nwith power(PS("W:1"), ret=PS.neg): load(R1)'
    built = build(tmp_path, panel(devices, sheet, TWO_DEFAULTS))
    (found,) = [f for f in built.findings if f.code == "name-colon"]
    assert (found.level, found.frames[0].token) == ("warning", '"W:1"')
    assert found.hint.startswith('write the name without a colon, such as PS.out("W1"). ')


@pytest.mark.parametrize(
    "rails",
    [
        'L1, N = Rail.supply("L1", neutral="L1", volts="120vac")',
        'N, N0, X = Rail.supply("N", "N0", neutral="N0", volts="208y/120vac")',
    ],
)
def test_a_neutral_named_like_a_line_of_its_supply_needs_its_own_name(
    tmp_path: Path, rails: str
) -> None:
    built = build(tmp_path, panel("pass", "pass", rails))
    (found,) = built.findings
    assert (found.code, found.frames[0].token, found.hint) == (
        "duplicate-tag",
        "neutral=",
        "give the neutral a name that no line of its supply has",
    )


def supply(lines: str, neutral: bool, volts: str | None) -> str:
    """Return a `Rail.supply` line for the rails named in *lines*, such as "L1 L2"."""
    names = lines.split()
    targets = ", ".join(names + ["N"] * neutral)
    args = [f'"{n}"' for n in names] + ['neutral="N"'] * neutral
    args += [] if volts is None else [f'volts="{volts}"']
    return f"{targets} = Rail.supply({', '.join(args)})"


@pytest.mark.parametrize(
    ("lines", "neutral", "volts", "message", "hint", "fixes"),
    [
        (
            "L1 L2",
            True,
            "208vac",
            "volts='208vac' doesn't give the voltage from a line to the neutral",
            'write "208y/120vac" for a wye, or "104/208vac" for split phase',
            [("208y/120vac", True), ("104/208vac", True)],
        ),
        (
            "L1 L2",
            True,
            "240vac",
            "volts='240vac' doesn't give the voltage from a line to the neutral",
            'write "240y/139vac" for a wye, or "120/240vac" for split phase',
            [("240y/139vac", True), ("120/240vac", True)],
        ),
        # Three lines are never split phase, so the hint gives the wye alone.
        (
            "L1 L2 L3",
            True,
            "480vac",
            "volts='480vac' doesn't give the voltage from a line to the neutral",
            'write "480y/277vac"',
            [("480y/277vac", True)],
        ),
        # The voltage to neutral keeps a decimal where a whole number would not agree.
        (
            "L1 L2 L3",
            True,
            "24vac",
            "volts='24vac' doesn't give the voltage from a line to the neutral",
            'write "24y/13.9vac"',
            [("24y/13.9vac", True)],
        ),
        (
            "L1 L2 L3",
            True,
            "120/240vac",
            "volts='120/240vac' is split phase, which has two lines, not 3",
            'a high-leg delta isn\'t supported yet; write "240vac" and declare no neutral',
            [("240vac", False)],
        ),
        (
            "L1 L2 L3",
            False,
            "120/240vac",
            "volts='120/240vac' is split phase, which has two lines, not 3",
            'a high-leg delta isn\'t supported yet; write "240vac" and declare no neutral',
            [("240vac", False)],
        ),
        (
            "L1",
            True,
            "100..240vac",
            "volts='100..240vac' is a range, and a supply gives one voltage",
            'write the voltage that the supply gives, such as "240vac"',
            [("240vac", True)],
        ),
        (
            "L1",
            True,
            "24vac/dc",
            "volts='24vac/dc' gives AC and DC, and a supply gives one of them",
            'write "24vac" or "24vdc"',
            [("24vac", True), ("24vdc", True)],
        ),
    ],
)
def test_a_voltage_that_does_not_fit_the_supply_is_a_rating_value(
    tmp_path: Path,
    lines: str,
    neutral: bool,
    volts: str | None,
    message: str,
    hint: str,
    fixes: list[tuple[str, bool]],
) -> None:
    built = build(tmp_path, panel("pass", "pass", supply(lines, neutral, volts)))
    (found,) = built.findings
    assert (found.code, found.message, found.hint) == ("rating-value", message, hint)
    assert all(r.voltage is None and r.to_neutral is None for r in built.rails)
    # Each voltage that the hint names is one that the supply accepts.
    for fixed, keep in fixes:
        assert f'"{fixed}"' in hint
        again = build(tmp_path, panel("pass", "pass", supply(lines, keep, fixed)))
        assert again.findings == [], fixed


@pytest.mark.parametrize(
    ("rails", "code"),
    [
        ('(N,) = Rail.supply(neutral="N", volts="120vac")', "rail-supply"),
        ('L1, L1b = Rail.supply("L1", "L1", volts="480vac")', "duplicate-tag"),
        (
            'L1, N = Rail.supply("L1", neutral="N", volts="120vac")\n'
            'L2, N2 = Rail.supply("L2", neutral="N", volts="120vac")',
            "duplicate-tag",
        ),
    ],
    ids=["no-lines", "line-twice", "neutral-in-two-supplies"],
)
def test_a_supply_with_no_lines_or_a_name_used_twice_is_a_finding(
    tmp_path: Path, rails: str, code: str
) -> None:
    built = build(tmp_path, panel("pass", "pass", rails))
    assert [f.code for f in built.findings] == [code]
    if code == "rail-supply":
        assert built.findings[0].hint == (
            'name each line before neutral=, as in Rail.supply("L", neutral="N", volts="120vac")'
        )


def test_a_load_beyond_a_contact_and_a_terminal_gets_the_voltage_of_its_source(
    tmp_path: Path,
) -> None:
    devices = (
        f"{DC}\n"
        'LS1 = LimitSwitch("LS1")\n'
        'TB = Strip("TB", T=Terminals(2))\n'
        'SV1 = GasValve("SV1", watts=6, volts="24vdc")'
    )
    sheet = 'with power(DC_24V, ret=DC_0V):\n    with wire(LS1.no("1"), TB[1]): load(SV1)'
    built = build(tmp_path, panel(devices, sheet))
    assert built.point("1").volts == dc(24)
    assert built.point("1").supplies == ("PWS1",)
    assert seen(built, "SV1") == (dc(24), ("PWS1",), 0.25)


def test_a_sensor_counts_its_return_pin(tmp_path: Path) -> None:
    devices = (
        f"{DC}\n"
        'PRS1 = Sensor("PRS1", ma=15, volts="10..30vdc").pin(Return, DC_0V)\n'
        'R9 = ControlRelay("R9").spare("contact")'
    )
    sheet = "with power(DC_24V, ret=DC_0V):\n    with wire(PRS1): load(R9)"
    built = build(tmp_path, panel(devices, sheet))
    assert seen(built, "PRS1") == (dc(24), ("PWS1",), 0.015)
    # The voltage is measured across the sensor's own power, from BN to BU.
    assert printed(load(built, "PRS1").points) == {"BN": "PWS1:+", "BU": "PWS1:-"}
    assert mismatches(built) == []


@pytest.mark.parametrize("keywords", ["va=10, ma=50", "ma=50, va=10"])
def test_two_draws_for_one_part_are_a_finding(tmp_path: Path, keywords: str) -> None:
    devices = f'SV1 = GasValve("SV1", {keywords})'
    built = build(tmp_path, panel(devices, "with power(L1, ret=L2): load(SV1)"))
    found = [(f.message, f.hint) for f in built.findings if f.code == "rating-value"]
    assert found == [
        (
            "SV1 states the draw of coil more than once, with va= and ma=, "
            "and the build can't tell which one you mean",
            "keep one of va= and ma=",
        )
    ]
    # The part keeps both keywords as one stated draw, which gives no current.
    reason = "states two draws, va= and ma="
    assert (load(built, "SV1").draw, load(built, "SV1").amps) == (
        Ambiguous(("va", "ma"), reason),
        Unusable(reason),
    )


def test_watts_on_ac_give_no_current(tmp_path: Path) -> None:
    devices = 'SV1 = GasValve("SV1", watts=48, volts="480vac")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=L2): load(SV1)"))
    assert load(built, "SV1").amps == Unusable("watts on AC give no current, so state VA or amps")


def test_the_output_of_a_device_that_is_not_a_supply_has_no_voltage(tmp_path: Path) -> None:
    devices = (
        f'{AC}\nR3 = IgnitionControl("R3").spare("call")\nSV1 = GasValve("SV1", volts="24vdc")'
    )
    built = build(tmp_path, panel(devices, 'with power(R3.valve("8"), ret=AC_B): load(SV1)'))
    assert built.point("8").volts is None
    assert load(built, "SV1").volts is None
    assert mismatches(built) == []


# ── volts-mismatch ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("supply", "sheet", "volts", "message", "hint"),
    [
        (
            DC,
            "with power(DC_24V, ret=DC_0V): load(SV1)",
            "24vac",
            "SV1 is built for 24 VAC but is wired across 24 VDC from PWS1",
            'change volts= to "24vdc", or wire SV1 across 24 VAC',
        ),
        (
            AC,
            "with power(AC_A, ret=AC_B): load(SV1)",
            "120vac",
            "SV1 is built for 120 VAC but is wired across 24 VAC from T1",
            'change volts= to "24vac", or wire SV1 across 120 VAC',
        ),
        (
            "",
            "with power(L1, ret=L3): load(SV1)",
            "100..240vac",
            "SV1 is built for 100..240 VAC but is wired across 480 VAC from L1 and L3",
            'change volts= to "480vac", or wire SV1 across 100..240 VAC',
        ),
    ],
    ids=["ac-on-dc", "number", "outside-range"],
)
def test_a_load_built_for_another_voltage_is_an_error(
    tmp_path: Path, supply: str, sheet: str, volts: str, message: str, hint: str
) -> None:
    devices = f'{supply}\nSV1 = GasValve("SV1", volts="{volts}")'
    built = build(tmp_path, panel(devices, sheet))
    # Main's first line is line 6, and an empty supply leaves an empty line.
    line = 6 + len(f"{supply}\n".splitlines())
    assert mismatches(built) == [(line, message, hint)]
    (found,) = [f for f in built.findings if f.code == "volts-mismatch"]
    assert found.level == "error"


@pytest.mark.parametrize(
    ("supply", "sheet", "volts"),
    [
        (DC, "with power(DC_24V, ret=DC_0V): load(R9)", "20..30vdc"),
        (DC, "with power(DC_24V, ret=DC_0V): load(R9)", "24vac/dc"),
        (AC, "with power(AC_A, ret=AC_B): load(R9)", "24vac/dc"),
    ],
    ids=["inside-range", "vac/dc-on-dc", "vac/dc-on-ac"],
)
def test_a_load_whose_voltage_holds_the_supply_is_not_reported(
    tmp_path: Path, supply: str, sheet: str, volts: str
) -> None:
    devices = f'{supply}\nR9 = ControlRelay("R9", volts="{volts}").spare("contact")'
    built = build(tmp_path, panel(devices, sheet))
    assert load(built, "R9").volts is not None
    assert mismatches(built) == []


def test_a_supply_input_is_checked_like_a_load(tmp_path: Path) -> None:
    devices = 'PWS1 = PowerSupply("PWS1", volts_in="100..240vac", phases=3).spare("pos", "neg")'
    built = build(tmp_path, panel(devices, "with power(L1, L2, L3): load(PWS1)"))
    assert mismatches(built) == [
        (
            6,
            "PWS1 is built for 100..240 VAC but is wired across 480 VAC from L1, L2 and L3",
            'change volts_in= to "480vac", or wire PWS1 across 100..240 VAC',
        )
    ]


# ── A load that can get several voltages ────────────────────────────────

SOURCES = (
    'P, N = Rail.supply("P", neutral="N", volts="120vac")\n'
    'Q, Z = Rail.supply("Q", neutral="Z", volts="{second}")'
)
CONTACTS = "\n".join(f'S{n} = LimitSwitch("S{n}")' for n in range(1, 5))
# Either supply can feed the load between A and B.
EITHER = (
    "with power(P):\n    with wire(S1.no) as A: ...\n"
    "with power(N):\n    with wire(S2.no) as B: ...\n"
    "with power(A, ret=B): load(H1)\n"
    'S3.pin("13", Q).pin("14", A)\n'
    'S4.pin("13", Z).pin("14", B)'
)


def either(tmp_path: Path, horn: str, second: str = "24vac", sheet: str = EITHER) -> BuiltProject:
    """Build a drawing where 120 VAC or *second* can feed H1, declared with *horn*."""
    rails = SOURCES.format(second=second)
    return build(tmp_path, panel(f"{CONTACTS}\nH1 = Horn({horn})", sheet, rails))


def levels(built: BuiltProject) -> list[str]:
    """Return the level of each `volts-mismatch`."""
    return [f.level for f in built.findings if f.code == "volts-mismatch"]


def test_a_load_that_holds_none_of_the_voltages_it_can_get_is_one_error(tmp_path: Path) -> None:
    built = either(tmp_path, '"H1", volts="48vdc"')
    assert levels(built) == ["error"]
    assert [(m, h) for _, m, h in mismatches(built)] == [
        (
            "H1 is built for 48 VDC but can get 24 VAC from Q and Z, and 120 VAC from N and P",
            'change volts= to "24vac", or change volts= to "120vac", or wire H1 across 48 VDC',
        )
    ]
    # Each voltage in the hint clears the error. The other one is left as a warning.
    for volts in ("24vac", "120vac"):
        assert levels(either(tmp_path, f'"H1", volts="{volts}"')) == ["warning"]


CHOICE = (
    "if contacts switch it to that voltage on purpose, leave it as it is; if H1 must take both, "
    "{both}; otherwise change the wiring so that H1 gets only 120 VAC"
)


@pytest.mark.parametrize(
    ("horn", "second", "message"),
    [
        (
            '"H1", volts="120vac"',
            "24vac",
            "H1 is built for 120 VAC, but it can also get 24 VAC from Q and Z",
        ),
        (
            '"H1", volts="120vac", tolerance=0.1',
            "24vac",
            "H1 is built for 120 VAC ±10% (108..132 V), but it can also get "
            "24 VAC ±5% (22.8..25.2 V) from Q and Z",
        ),
        (
            '"H1", volts="120vac"',
            "24vdc",
            "H1 is built for 120 VAC, but it can also get 24 VDC from Q and Z",
        ),
    ],
    ids=["ac", "tolerance", "dc"],
)
def test_a_load_that_holds_one_of_the_voltages_it_can_get_is_a_warning(
    tmp_path: Path, horn: str, second: str, message: str
) -> None:
    built = either(tmp_path, horn, second)
    assert levels(built) == ["warning"]
    assert built.errors == []
    assert [(m, h) for _, m, h in mismatches(built)] == [
        (message, CHOICE.format(both="write its range in volts="))
    ]


@pytest.mark.parametrize(
    ("volts", "level", "message", "hint"),
    [
        (
            "120vac",
            "warning",
            "Loud says that H1 is built for 120 VAC, but it can also get 24 VAC from Q and Z",
            CHOICE.format(both="use a part that is built for both"),
        ),
        (
            "48vdc",
            "error",
            "Loud says that H1 is built for 48 VDC, but H1 can get 24 VAC from Q and Z, "
            "and 120 VAC from N and P",
            "wire H1 across 48 VDC, or use a part that is built for 24 VAC, "
            "or use a part that is built for 120 VAC",
        ),
    ],
)
def test_the_voltage_of_a_part_class_is_checked_against_each_voltage(
    tmp_path: Path, volts: str, level: str, message: str, hint: str
) -> None:
    klass = f'class Loud(Horn):\n    part = "LOUD"\n    volts = "{volts}"\n\n\n'
    devices = f'{CONTACTS}\nH1 = Loud("H1")'
    built = build(tmp_path, panel(devices, EITHER, klass + SOURCES.format(second="24vac")))
    assert levels(built) == [level]
    assert [(m, h) for _, m, h in mismatches(built)] == [(message, hint)]


def test_the_order_of_the_rows_does_not_change_the_voltages_a_load_can_get(tmp_path: Path) -> None:
    either(tmp_path, '"H1", volts="48vdc"')
    path = tmp_path / "panel.py"
    forward = ferrule.build(ferrule.record(path))
    backward = ferrule.build(reverse(ferrule.record(path)))
    assert mismatches(forward) == mismatches(backward) != []


def test_a_load_that_can_get_two_voltages_has_no_one_voltage_and_no_current(tmp_path: Path) -> None:
    built = either(tmp_path, '"H1", volts="24..120vac", va=12')
    assert seen(built, "H1") == (None, (), NO_VOLTS)
    assert mismatches(built) == []


HEATER = (
    "from ferrule.device import Device\n"
    "from ferrule.parts import Load, Return\n\n\n"
    "class Heater(Device):\n"
    '    takes = {"volts": ("volts", "element")}\n'
    '    element = Load("1", "2", Return("3"))\n\n\n'
)


S1_S2 = 'S1, S2 = LimitSwitch("S1"), LimitSwitch("S2")'
# Drawings that are right, where contacts put a load across a voltage that it isn't built for.
# Each has its devices, its sheet, and the message of the warning.
RIGHT = {
    "DC injection brake": (
        'PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3)\n'
        'PWS1.pin(Earth, PE).spare("L1", "L2", "L3")\n'
        'DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        'C1 = Contactor("C1").spare("coil")\n'
        f'MTR1 = Motor("MTR1", volts="480vac").pin(Earth, PE)\n{S1_S2}',
        "with power(L1, L2, L3):\n    with wire(C1): load(MTR1)\n"
        'S1.pin("13", DC_24V).pin("14", MTR1["T1"])\nS2.pin("13", DC_0V).pin("14", MTR1["T2"])',
        "MTR1 is built for 480 VAC ±10% (432..528 V), but it can also get 24 VDC from PWS1",
    ),
    # T1 stands for one phase of the autotransformer, on its 65 % tap. M1 is that phase's load.
    "autotransformer start": (
        'T1 = Transformer("T1", primary="480vac", secondary="312vac")\n'
        f'{CONTACTS}\nM1 = Horn("M1", volts="480vac")',
        "with power(L1, L2): load(T1)\n"
        "with power(L1):\n    with wire(S1.no) as A: ...\n"
        "with power(L2):\n    with wire(S2.no) as B: ...\n"
        "with power(A, ret=B): load(M1)\n"
        'S3.pin("13", T1.x1("x1")).pin("14", A)\nS4.pin("13", T1.x2("x2")).pin("14", B)',
        "M1 is built for 480 VAC, but it can also get 312 VAC from T1",
    ),
    "high and low heat": (
        f'{S1_S2}\nH1 = Horn("H1", volts="480vac")',
        "with power(L2):\n    with wire(S1.no) as B: ...\n"
        "with power(L1, ret=B): load(H1)\n"
        'S2.pin("13", N).pin("14", B)',
        "H1 is built for 480 VAC, but it can also get 277 VAC from L1 and N",
    ),
}


@pytest.mark.parametrize(("devices", "sheet", "message"), RIGHT.values(), ids=RIGHT)
def test_a_right_drawing_that_switches_the_voltage_of_a_load_gets_only_a_warning(
    tmp_path: Path, devices: str, sheet: str, message: str
) -> None:
    rails = f'{RAILS}\nPE = Rail.earth("PE")\nY1, Y2 = Rail.supply("Y1", "Y2")'
    built = build(tmp_path, panel(devices, sheet, rails))
    assert built.errors == []
    assert levels(built) == ["warning"]
    assert [m for _, m, _ in mismatches(built)] == [message]
    # The checks that advise still run. Y1 and Y2 state no voltage.
    assert "volts-missing" in {f.code for f in built.findings}


def test_the_warning_names_only_the_supply_that_is_wrong(tmp_path: Path) -> None:
    # L1, L2 and N also put 120 VAC across two of the pins, and the heater is right there.
    rails = (
        'L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")\n'
        'Q, Z = Rail.supply("Q", neutral="Z", volts="120vac")'
    )
    devices = f'{CONTACTS}\nS5 = LimitSwitch("S5")\nH1 = Heater("H1", volts="240vac")'
    sheet = "\n".join(
        f'S{n}.pin("13", {rail}).pin("14", H1["{pin}"])'
        for n, (rail, pin) in enumerate(
            [("L1", "1"), ("L2", "2"), ("N", "3"), ("Q", "1"), ("Z", "2")], 1
        )
    )
    built = build(tmp_path, panel(devices, sheet, HEATER + rails))
    assert levels(built) == ["warning"]
    assert [m for _, m, _ in mismatches(built)] == [
        "H1 is built for 240 VAC, but it can also get 120 VAC from Q and Z"
    ]


# A supply that can feed H1 between A and B through S3 and S4, and whose voltage the build can't
# tell. Each has its rails, its device, its two outputs, how a finding names it, and the advice.
UNTOLD = {
    "three DC rails": (
        'Q, M, Z = Rail.supply("Q", "M", "Z", volts="24vdc")',
        "",
        ("Q", "Z"),
        "Q and Z",
        "",
    ),
    "a supply that states no voltage": (
        'Q, Z = Rail.supply("Q", neutral="Z")',
        "",
        ("Q", "Z"),
        "Q and Z",
        "write volts= in the Rail.supply() that declares Q; ",
    ),
    "a device that states no voltage": (
        'PE = Rail.earth("PE")',
        'PWS1 = PowerSupply("PWS1").pin(Earth, PE).spare("L1", "L2")',
        ("PWS1.pos", "PWS1.neg"),
        "PWS1",
        "write volts_out= on PWS1; ",
    ),
}


def beside_120(
    tmp_path: Path, supply: str, device: str, two: tuple[str, str], volts: str
) -> BuiltProject:
    """Build a drawing where 120 VAC or *supply* can feed H1, built for *volts*."""
    rails = f'{supply}\nP, N = Rail.supply("P", neutral="N", volts="120vac")'
    devices = f'{CONTACTS}\n{device}\nH1 = Horn("H1", volts="{volts}")'
    sheet = EITHER.replace("Q", two[0]).replace("Z", two[1])
    return build(tmp_path, panel(devices, sheet, rails))


@pytest.mark.parametrize(("supply", "device", "two", "names", "fix"), UNTOLD.values(), ids=UNTOLD)
def test_a_supply_whose_voltage_the_build_cannot_tell_may_be_the_right_one(
    tmp_path: Path, supply: str, device: str, two: tuple[str, str], names: str, fix: str
) -> None:
    built = beside_120(tmp_path, supply, device, two, "24vdc")
    assert levels(built) == ["warning"]
    assert [(m, h) for _, m, h in mismatches(built)] == [
        (
            "H1 is built for 24 VDC, but it can get 120 VAC from N and P; the build can't check "
            f"the voltage that it can get from {names}",
            f"{fix}if contacts switch H1 to 120 VAC on purpose, leave it as it is; otherwise "
            "change the wiring so that H1 gets only 24 VDC",
        )
    ]


def test_each_supply_gets_its_advice_once(tmp_path: Path) -> None:
    rails = f'A1, A2, A3 = Rail.supply("A1", "A2", "A3")\n{RAILS}\nPE = Rail.earth("PE")'
    sheet = (
        "with power({power}):\n    with wire(C1): load(MTR1)\n"
        'C2.pin("1L1", L1).pin("3L2", L2).pin("5L3", L3)\n'
        'C2.pin("2T1", MTR1["T1"]).pin("4T2", MTR1["T2"]).pin("6T3", MTR1["T3"])'
    )
    devices = (
        'C1, C2 = Contactor("C1").spare("coil"), Contactor("C2").spare("coil")\n'
        'VFD1 = Drive("VFD1").pin(Earth, PE).spare("L1", "L2", "L3")\n'
        'MTR1 = Motor("MTR1", volts="240vac").pin(Earth, PE)'
    )
    for power, fix in (
        ("A1, A2, A3", "write volts= in the Rail.supply() that declares A1; "),
        ("VFD1.output", "write volts_out= on VFD1; "),
    ):
        built = build(tmp_path, panel(devices, sheet.replace("{power}", power), rails))
        assert levels(built) == ["warning"]
        assert [h for _, _, h in mismatches(built)] == [
            f"{fix}if contacts switch MTR1 to 480 VAC on purpose, leave it as it is; otherwise "
            "change the wiring so that MTR1 gets only 240 VAC"
        ]


def test_the_voltage_that_the_advice_asks_for_settles_the_level(tmp_path: Path) -> None:
    for volts, level in (("24vdc", "warning"), ("48vdc", "error")):
        rail = f'Q, Z = Rail.supply("Q", neutral="Z", volts="{volts}")'
        assert levels(beside_120(tmp_path, rail, "", ("Q", "Z"), "24vdc")) == [level]


TWO_CONTACTS = 'S1, S2 = LimitSwitch("S1"), LimitSwitch("S2")\n'


def taps(pairs: Sequence[tuple[str, str, str]], devices: str, sheet: str) -> str:
    """Return a drawing where T1 states a voltage between each two of its outputs X0 to X3 in *pairs*.

    Each pair is (one output, the other one, the voltage), and `takes`
    lists the pairs in that order. `Card` measures V1 against C1.
    """
    names = [f"volts_{first}{second}" for first, second, _ in pairs]
    entries = ", ".join(
        f'"{name}": ("volts", "{first}", "{second}")'
        for name, (first, second, _) in zip(names, pairs, strict=True)
    )
    given = ", ".join(f'{name}="{pair[2]}"' for name, pair in zip(names, pairs, strict=True))
    types = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import Device\n"
        "from ferrule.parts import Joins, Reference, Source\n\n\n"
        "@dataclass(kw_only=True)\n"
        "class Taps(Device):\n"
        + "".join(f"    {name}: str | None = None\n" for name in names)
        + f"    takes = {{{entries}}}\n"
        '    x0, x1, x2, x3 = Source("X0"), Source("X1"), Source("X2"), Source("X3")\n\n\n'
        "class Card(Device):\n"
        '    measured = Reference("V1", "C1")\n\n\n'
    )
    return types + panel(f'{TWO_CONTACTS}T1 = Taps("T1", {given})\n{devices}', sheet)


# X1 to X0 is 120 VAC, and X2 to X0 is 24 VAC.
SHARED = [("x0", "x1", "120vac"), ("x0", "x2", "24vac")]
# A winding with 12 VAC between each tap and the next one.
CHAIN = [("x0", "x1", "12vac"), ("x1", "x2", "12vac"), ("x2", "x3", "12vac")]
MIXED = [("x0", "x1", "24vac"), ("x0", "x2", "24vdc")]
UNCHECKED = "the build can't check the voltage that it can get from T1"
# S1 puts one output on the wire A of H1, and S2 puts another one there.
SWITCHED = (
    "with power(T1.{}):\n    with wire(S1.no) as A: ...\nwith power(A, ret=T1.{}): load(H1)\n"
    'S2.pin("13", T1.{}).pin("14", A)'
)


@pytest.mark.parametrize(
    ("pairs", "volts", "outputs", "label"),
    [
        (
            SHARED,
            "120vac",
            ("x1", "x0", "x2"),
            "H1 is built for 120 VAC, but it can also get 24 VAC from T1",
        ),
        (
            SHARED,
            "240vac",
            ("x2", "x1", "x0"),
            f"H1 is built for 240 VAC, but it can get 120 VAC from T1; {UNCHECKED}",
        ),
        (
            CHAIN,
            "36vac",
            ("x3", "x0", "x1"),
            f"H1 is built for 36 VAC, but it can get 12 VAC from T1; {UNCHECKED}",
        ),
        (
            MIXED,
            "48vdc",
            ("x2", "x1", "x0"),
            f"H1 is built for 48 VDC, but it can get 24 VAC from T1; {UNCHECKED}",
        ),
    ],
    ids=["either-tap", "across-two-pairs", "across-a-chain", "ac-and-dc"],
)
def test_each_voltage_of_pairs_that_share_an_output_counts(
    tmp_path: Path,
    pairs: list[tuple[str, str, str]],
    volts: str,
    outputs: tuple[str, str, str],
    label: str,
) -> None:
    for order in itertools.permutations(pairs):
        text = taps(order, f'H1 = Horn("H1", volts="{volts}")', SWITCHED.format(*outputs))
        built = build(tmp_path, text)
        assert levels(built) == ["warning"]
        assert [m for _, m, _ in mismatches(built)] == [label]


SPLIT = [("x1", "x0", "24vdc"), ("x0", "x2", "12vdc")]


@pytest.mark.parametrize(("first", "second", "count"), [("x0", "x0", 1), ("x0", "x1", 0)])
def test_a_reference_on_a_shared_output_is_checked(
    tmp_path: Path, first: str, second: str, count: int
) -> None:
    card = f'K1 = Card("K1").pin("V1", T1.{first}).pin("C1", T1.{second})'
    for order in itertools.permutations(SPLIT):
        found = build(tmp_path, taps(order, card, "pass")).findings
        assert [f.code for f in found].count("reference-supply") == count


@pytest.mark.parametrize("common", ["X0", "X3"])
def test_two_joined_outputs_are_one_shared_output(tmp_path: Path, common: str) -> None:
    pairs = [("x1", "x0", "24vdc"), ("x2", "x3", "12vdc")]
    card = f'K1 = Card("K1").pin("V1", T1.x0).pin("C1", T1["{common}"])'
    for order in itertools.permutations(pairs):
        text = taps(order, card, "pass")
        joined = text.replace("    x0, x1", '    zero = Joins("X0", "X3")\n    x0, x1')
        found = build(tmp_path, joined).findings
        assert [f.code for f in found].count("reference-supply") == 1


@pytest.mark.parametrize("part_class", [False, True], ids=["default", "part-class"])
def test_a_voltage_that_the_type_states_stays_beside_another_pair(
    tmp_path: Path, part_class: bool
) -> None:
    sheet = "with power(T1.x1, ret=T1.x0): load(H1)"
    text = taps(SHARED, 'H1 = Horn("H1", volts="24vac")', sheet)
    text = text.replace('Taps("T1", volts_x0x1="120vac", ', 'Taps("T1", ')
    if part_class:
        mine = 'class Mine(Taps):\n    part = "T-1"\n    volts_x0x1 = "120vac"\n\n\n'
        text = text.replace("class Card(", f"{mine}class Card(").replace('Taps("T1"', 'Mine("T1"')
    else:
        text = text.replace("volts_x0x1: str | None = None", 'volts_x0x1: str | None = "120vac"')
    built = build(tmp_path, text)
    assert [m for _, m, _ in mismatches(built)] == [
        "H1 is built for 24 VAC but is wired across 120 VAC from T1"
    ]
    # The declaration's 24 VAC is about another pair, so it doesn't differ from the 120 VAC.
    assert "rating-differs" not in {f.code for f in built.findings}


@pytest.mark.parametrize(
    ("kind", "names", "other", "expected"),
    [
        ("volts", "x0 x2", "x0 x1", False),
        ("rating", "x0 x2", "x0 x1", False),
        ("volts", "x1 x0", "x0 x1", True),
        ("volts", "x0", "x0 x1", True),
        ("rating", "x0 x1", "x1", True),
        ("volts", "x0 x1 x2", "x0 x1", True),
        ("volts", "coil", "coil lamp", True),
        ("volts", "coil fan", "coil lamp", True),
        ("volts", "fan", "coil lamp", False),
        # A signal describes each output that puts it out.
        ("signal", "x0 x2", "x0 x1", True),
    ],
)
def test_a_value_of_two_outputs_leaves_the_value_of_another_pair(
    kind: str, names: str, other: str, expected: bool
) -> None:
    parts = {name: Source(name.upper()) for name in ("x0", "x1", "x2")}
    loads = {name: Load(f"{name}1", f"{name}2") for name in ("coil", "lamp", "fan")}
    assert replaces({**parts, **loads}, kind, names.split(), other.split()) == expected


@pytest.mark.parametrize("pair", ['"x0", "x1"', '"x1", "x0"'])
def test_a_rating_of_another_pair_is_no_rating_of_this_one(tmp_path: Path, pair: str) -> None:
    text = taps(
        SHARED,
        'H1 = Horn("H1", volts="120vac", ma=50)\nH2 = Horn("H2", volts="24vac", ma=50)\n'
        "for each in (S1, S2): each.spare()",
        "with power(T1.x1, ret=T1.x0): load(H1)\nwith power(T1.x2, ret=T1.x0): load(H2)",
    )
    text = text.replace('("volts", "x0", "x1")', f'("volts", {pair})')
    text = text.replace("takes = {", 'takes = {"amps": ("rating", "x0", "x2"), ', 1)
    text = text.replace('Taps("T1", ', 'Taps("T1", amps=1, ')
    text = text.replace(', volts_x0x2="24vac")', ', volts_x0x2="24vac").spare("X3")')
    notes = [f.message for f in build(tmp_path, text).findings if f.code == "rating-missing"]
    assert [note.split(" states")[0] for note in notes] == [
        f"T1's output {pair.replace(', ', '/').replace(chr(34), '')}"
    ]


def test_a_polarity_hint_on_a_shared_output_names_the_outputs(tmp_path: Path) -> None:
    relay = 'K1 = SolidStateRelay("K1", volts="24vdc").pin("3", T1.x0).pin("4", T1.x1)'
    for order in itertools.permutations(SPLIT):
        found = build(tmp_path, taps(order, relay, "pass")).findings
        (hint,) = [f.hint for f in found if f.code == "polarity"]
        assert hint == "wire K1:3 to T1.x1, and K1:4 to T1.x0"


# Two outputs on x1-x2 and x3-x4, and a supply with two screws on each output.
OUTPUTS = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Source\n\n\n"
    "@dataclass(kw_only=True)\n"
    "class Taps(Device):\n"
    "    low: str | None = None\n"
    "    high: str | None = None\n"
    '    takes = {"low": ("volts", "a", "b"), "high": ("volts", "c", "d")}\n'
    '    a, b, c, d = Source("X1"), Source("X2"), Source("X3"), Source("X4")\n\n\n'
    "@dataclass(kw_only=True)\n"
    "class Twin(Device):\n"
    "    volts_out: str | None = None\n"
    '    takes = {"volts_out": ("volts", "pos", "neg")}\n'
    '    pos, neg = Source("+1", "+2"), Source("-1", "-2")\n\n\n'
)
# Each supply can't be the right one for H1, whatever its voltage is.
NEVER_RIGHT = {
    "a DC supply for an AC load": (
        'Q, M, Z = Rail.supply("Q", "M", "Z", volts="24vdc")',
        "",
        ("Q", "Z"),
        "240vac",
    ),
    "one output of each of two pairs": (
        "",
        'T1 = Taps("T1", low="24vac", high="48vac").spare("X2", "X3")',
        ("T1.a", "T1.d"),
        "240vac",
    ),
    "two screws of one output": (
        "",
        'PS1 = Twin("PS1", volts_out="24vdc").spare("neg")',
        ('PS1["+1"]', 'PS1["+2"]'),
        "24vdc",
    ),
    "one output of a device that states no voltage": (
        'PE = Rail.earth("PE")',
        'PWS1 = PowerSupply("PWS1").pin(Earth, PE).spare("L1", "L2", "neg")',
        ("PWS1.pos", "PWS1.pos"),
        "24vdc",
    ),
    "one rail of a supply": (
        'Q, Z = Rail.supply("Q", "Z")',
        "",
        ("Q", "Q"),
        "24vdc",
    ),
}


@pytest.mark.parametrize(
    ("supply", "device", "two", "volts"), NEVER_RIGHT.values(), ids=NEVER_RIGHT
)
def test_a_supply_that_cannot_be_the_right_one_leaves_the_error(
    tmp_path: Path, supply: str, device: str, two: tuple[str, str], volts: str
) -> None:
    assert levels(beside_120(tmp_path, OUTPUTS + supply, device, two, volts)) == ["error"]


@pytest.mark.parametrize(
    ("volts", "messages"),
    [
        ("240vac", []),
        ("120vac", []),
        (
            "480vac",
            [
                "H1 is built for 480 VAC but can get 120 VAC from L1, L2 and N, "
                "and 240 VAC from L1 and L2"
            ],
        ),
    ],
)
def test_a_load_on_two_lines_and_the_neutral_must_hold_one_of_their_voltages(
    tmp_path: Path, volts: str, messages: list[str]
) -> None:
    # The heater has both voltages at the same time, each between two of its three pins.
    rails = 'L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")'
    devices = f'H1 = Heater("H1", volts="{volts}").pin("1", L1).pin("2", L2).pin("3", N)'
    built = build(tmp_path, panel(devices, "pass", HEATER + rails))
    assert [m for _, m, _ in mismatches(built)] == messages
    assert [h for _, _, h in mismatches(built)] == [
        'change volts= to "120vac", or change volts= to "240vac", or wire H1 across 480 VAC'
        for _ in messages
    ]


# ── The long form of a rail's voltage ───────────────────────────────────


@pytest.mark.parametrize(
    ("text", "line", "to_neutral"),
    [
        ("480Y/277 VAC", 480, 277),
        ("208y/120vac", 208, 120),
        ("120/240vac", 240, 120),
        # A slash with two numbers √3 apart is a wye, in either order.
        ("480/277vac", 480, 277),
        ("277/480vac", 480, 277),
        ("120/208vac", 208, 120),
        ("208/120vac", 208, 120),
    ],
)
def test_a_long_form_gives_a_line_voltage_and_a_voltage_to_neutral(
    text: str, line: float, to_neutral: float
) -> None:
    assert rail_voltage("volts", text) == RailVoltage(ac(line), ac(to_neutral))


def test_a_short_form_on_a_rail_gives_one_voltage() -> None:
    assert rail_voltage("volts", "480vac") == RailVoltage(ac(480))


def test_a_long_form_line_and_a_short_form_line_have_the_same_voltage() -> None:
    long, short = rail_voltage("volts", "480y/277vac"), rail_voltage("volts", "480vac")
    assert isinstance(long, RailVoltage) and isinstance(short, RailVoltage)
    assert long.line == short.line


@pytest.mark.parametrize(
    ("volts", "to_neutral"), [("480y/277vac", ac(277)), ("480vac", None)], ids=["wye", "delta"]
)
def test_a_supply_gives_its_line_to_line_voltage_between_two_lines(
    tmp_path: Path, volts: str, to_neutral: Voltage | None
) -> None:
    rails = f'L1, L2 = Rail.supply("L1", "L2", volts="{volts}")'
    devices = 'SV1 = GasValve("SV1", volts="240vac")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=L2): load(SV1)", rails))
    assert load(built, "SV1").volts == ac(480)
    assert built.point("L1").volts == ac(480)
    assert built.rails[0].to_neutral == to_neutral
    assert [m for _, m, _ in mismatches(built)] == [
        "SV1 is built for 240 VAC but is wired across 480 VAC from L1 and L2"
    ]


def test_a_split_phase_rail_gives_240_between_lines_and_120_to_neutral(tmp_path: Path) -> None:
    rails = 'L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")'
    devices = 'SV1 = GasValve("SV1", volts="240vac")\nSV2 = GasValve("SV2", volts="120vac")'
    sheet = "with power(L1, ret=L2): load(SV1)\nwith power(L1, ret=N): load(SV2)"
    built = build(tmp_path, panel(devices, sheet, rails))
    assert seen(built, "SV1") == (ac(240), ("L1", "L2"), None)
    assert seen(built, "SV2") == (ac(120), ("L1", "N"), None)
    assert mismatches(built) == []


def test_every_screw_of_a_supply_output_has_its_voltage(tmp_path: Path) -> None:
    types = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import Device\n"
        "from ferrule.parts import Joins, Source\n"
        "@dataclass(kw_only=True)\n"
        "class Psp(Device):\n"
        '    takes = {"volts_out": ("volts", "pos", "neg")}\n'
        "    volts_out: str | None = None\n"
        '    pos = Source("+V1")\n'
        '    pos2 = Source("+V2")\n'
        '    neg = Source("-V1", minus=True)\n'
        '    plus = Joins("+V1", "+V2")\n'
    )
    devices = 'PS1 = Psp("PS1", volts_out="24vdc")\nSV1 = GasValve("SV1", watts=12, volts="24vdc")'
    sheet = 'with power(PS1["+V2"], ret=PS1.neg): load(SV1)'
    built = build(tmp_path, panel(devices, sheet, f"{types}{RAILS}"))
    assert seen(built, "SV1") == (dc(24), ("PS1",), 0.5)


@pytest.mark.parametrize(
    ("text", "message", "hint"),
    [
        # Each hint keeps one written number, so either choice gives a real voltage.
        (
            "480y/300vac",
            "volts='480y/300vac' does not agree: 300 V times √3 is 520 V, not 480 V",
            'write "480y/277vac" if the lines are 480 V apart, '
            'or "520y/300vac" if each line is 300 V to neutral',
        ),
        (
            "480/300vac",
            "volts='480/300vac' is neither a wye nor split phase: 480 V is not 300 V times √3 "
            "or times 2",
            'write "480y/277vac" if the lines are 480 V apart, '
            'or "520y/300vac" if each line is 300 V to neutral',
        ),
        (
            "120/250vac",
            "volts='120/250vac' is neither a wye nor split phase: 250 V is not 120 V times √3 "
            "or times 2",
            'write "250vac" and declare no neutral, '
            "or write the two voltages that the supply's nameplate gives",
        ),
        # Drawings write a high-leg delta this way, so it is not split phase.
        (
            "240/120vac",
            "volts='240/120vac' puts the higher voltage first, "
            "which is how drawings write a high-leg delta",
            "a high-leg delta isn't supported yet; "
            'write "240vac" and declare no neutral, or "120/240vac" only if this is split phase',
        ),
        ("0/240vac", "volts='0/240vac' is not a voltage", "write each voltage above 0"),
        # The numbers agree in the other order, so the hint swaps them.
        (
            "277y/480vac",
            "volts='277y/480vac' does not agree: 480 V times √3 is 831 V, not 277 V",
            'write "480y/277vac"',
        ),
        (
            "347y/600vac",
            "volts='347y/600vac' does not agree: 600 V times √3 is 1039 V, not 347 V",
            'write "600y/347vac"',
        ),
        (
            "2400y/4160vac",
            "volts='2400y/4160vac' does not agree: 4160 V times √3 is 7205 V, not 2400 V",
            'write "4160y/2400vac"',
        ),
    ],
)
def test_a_long_form_that_does_not_agree_is_a_rating_value(
    tmp_path: Path, text: str, message: str, hint: str
) -> None:
    rails = f'(L1,) = Rail.supply("L1", volts="{text}")'
    built = build(tmp_path, panel("pass", "pass", rails))
    (found,) = [f for f in built.findings if f.code == "rating-value"]
    assert (found.message, found.hint) == (message, hint)
    assert (built.rails[0].voltage, built.rails[0].to_neutral) == (None, None)


@pytest.mark.parametrize(
    ("text", "line", "to_neutral"),
    [
        ("480y/277vac", "480", "277"),
        ("120/240vac", "240", "120"),
        ("277/480vac", "480", "277"),
    ],
)
def test_a_long_form_on_a_part_is_a_rating_value(
    tmp_path: Path, text: str, line: str, to_neutral: str
) -> None:
    devices = f'SV1 = GasValve("SV1", volts="{text}")'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)"))
    (found,) = [f for f in built.findings if f.code == "rating-value"]
    assert found.message == (
        f"volts='{text}' gives a line and a neutral voltage, and only a rail has both"
    )
    assert found.hint == (
        f'write the one voltage that the part is built for: "{line}vac" between lines, '
        f'or "{to_neutral}vac" from a line to neutral'
    )


def test_a_long_form_on_a_transformer_tap_stops_the_run_with_the_long_form_message(
    tmp_path: Path,
) -> None:
    devices = (
        "from ferrule.hardware.automationdirect import PH50MLI\n"
        'T1 = PH50MLI("T1", primary="480y/277vac", secondary="24vac")'
    )
    path = tmp_path / "panel.py"
    path.write_text(panel(devices, "pass"), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert (found.code, found.message) == (
        "option-value",
        "primary='480y/277vac' gives a line and a neutral voltage, and only a rail has both",
    )


def test_a_voltage_with_two_units_is_not_a_split_phase_form() -> None:
    assert voltage("volts", "24vac/dc") == Voltage(24, 24, ac=True, dc=True)


# ── Tolerance ───────────────────────────────────────────────────────────

MOTOR_ROW = "with power(L1, L2, L3): load(MTR1)"
SECONDARY_115 = (
    'T1 = Transformer("T1", primary="480vac", secondary="115vac")\n'
    'X1, X2 = T1.x1("115vac-A"), T1.x2("115vac-B")'
)


def three_phase(volts: str) -> str:
    """Return the rails L1, L2 and L3 at *volts*, such as "208vac"."""
    return f'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="{volts}")'


@pytest.mark.parametrize(
    ("rail", "motor"),
    [
        ("480vac", 'volts="460vac"'),
        ("208vac", 'volts="208..230vac"'),
        ("480vac", 'volts="460vac", tolerance=(0.05, 0.10)'),
    ],
    ids=["460-on-480", "dual-rated-on-208", "drawing-tolerance"],
)
def test_a_motor_within_its_tolerance_is_not_reported(
    tmp_path: Path, rail: str, motor: str
) -> None:
    devices = f'MTR1 = Motor("MTR1", {motor})'
    built = build(tmp_path, panel(devices, MOTOR_ROW, three_phase(rail)))
    assert load(built, "MTR1").volts == ac(float(rail.removesuffix("vac")))
    assert mismatches(built) == []


@pytest.mark.parametrize(
    ("rail", "motor", "message"),
    [
        (
            "208vac",
            'volts="230vac"',
            "MTR1 is built for 230 VAC ±10% (207..253 V) "
            "but is wired across 208 VAC ±5% (197.6..218.4 V) from L1, L2 and L3",
        ),
        (
            "480vac",
            'volts="460vac", tolerance=0',
            "MTR1 is built for 460 VAC but is wired across 480 VAC from L1, L2 and L3",
        ),
        (
            "480vac",
            'volts="460vac", tolerance=0.04',
            "MTR1 is built for 460 VAC ±4% (441.6..478.4 V) "
            "but is wired across 480 VAC ±5% (456..504 V) from L1, L2 and L3",
        ),
    ],
    ids=["230-on-208", "exact", "narrow"],
)
def test_a_motor_outside_its_tolerance_is_an_error(
    tmp_path: Path, rail: str, motor: str, message: str
) -> None:
    devices = f'MTR1 = Motor("MTR1", {motor})'
    built = build(tmp_path, panel(devices, MOTOR_ROW, three_phase(rail)))
    assert [found for _, found, _ in mismatches(built)] == [message]


def three_phase_load(device: str, rail: str, volts: str, band: str | None) -> str:
    """Return a drawing with one *device* load between L1 and L2 of a three-phase *rail*."""
    tag = "MTR1" if device == "Motor" else "SV1"
    given = "" if band is None else f", tolerance={band}"
    row = MOTOR_ROW if device == "Motor" else "with power(L1, ret=L2): load(SV1)"
    return panel(f'{tag} = {device}("{tag}", volts="{volts}"{given})', row, three_phase(rail))


def follow(clause: str, rail: str, volts: str, band: str | None) -> tuple[str, str, str | None]:
    """Return the rail, the load's volts= and its tolerance= after doing what *clause* says."""
    if found := re.fullmatch(r'change volts= to "(.+?)"(?: and write tolerance=(.+))?', clause):
        return rail, found[1], found[2] or band
    if found := re.fullmatch(r"wire \w+ across (.+)", clause):
        return found[1].replace(" ", "").lower(), volts, band
    if found := re.fullmatch(r"write tolerance=(\(.+?\)|[\d.]+) (?:if|to) .+", clause):
        return rail, volts, found[1]
    raise AssertionError(f"no way to follow {clause!r}")


@pytest.mark.parametrize(
    ("device", "rail", "volts", "band", "hint"),
    [
        # The band is too narrow for the ±5% swing, even at the part's own voltage.
        (
            "Motor",
            "480vac",
            "480vac",
            "(0, 0.10)",
            "write tolerance=(0.05, 0.1) if MTR1's datasheet allows it, "
            "or write tolerance=0 to compare the stated voltages only",
        ),
        (
            "GasValve",
            "120vac",
            "120vac",
            "0.02",
            "write tolerance=0.05 if SV1's datasheet allows it, "
            "or write tolerance=0 to compare the stated voltages only",
        ),
        # ±4% can't hold 456..504 V at any voltage, so the new voltage needs a tolerance too.
        (
            "Motor",
            "480vac",
            "460vac",
            "0.04",
            'change volts= to "480vac" and write tolerance=0.05, '
            "or write tolerance=(0.04, 0.1) if MTR1's datasheet allows it",
        ),
        (
            "Motor",
            "208vac",
            "230vac",
            None,
            'change volts= to "208vac", or wire MTR1 across 230 VAC, '
            "or write tolerance=(0.15, 0.1) if MTR1's datasheet allows it",
        ),
        # The hint offers a wide tolerance, because the datasheet decides.
        (
            "GasValve",
            "600vac",
            "347vac",
            "0.02",
            'change volts= to "600vac" and write tolerance=0.05, '
            "or write tolerance=(0.02, 0.82) if SV1's datasheet allows it",
        ),
        # +2000% is more than tolerance= accepts, so the hint offers no tolerance.
        (
            "GasValve",
            "480vac",
            "24vac",
            "0.02",
            'change volts= to "480vac" and write tolerance=0.05',
        ),
    ],
    ids=["480-narrow-minus", "120-narrow", "460-narrow", "230-on-208", "347-on-600", "24-on-480"],
)
def test_each_clause_of_a_tolerance_hint_clears_the_error(
    tmp_path: Path, device: str, rail: str, volts: str, band: str | None, hint: str
) -> None:
    built = build(tmp_path, three_phase_load(device, rail, volts, band))
    assert [found for _, _, found in mismatches(built)] == [hint]
    for clause in hint.split(", or "):
        followed = follow(clause, rail, volts, band)
        # No clause asks for what the drawing already says.
        assert followed != (rail, volts, band), clause
        assert mismatches(build(tmp_path, three_phase_load(device, *followed))) == [], clause


@pytest.mark.parametrize(
    ("band", "advice"),
    [
        (
            "(0.15, 0.10)",
            'if L1 is one phase of a wye, write volts="600y/347vac" in the Rail.supply() line that declares L1; '
            "otherwise ",
        ),
        # 347 V ±2% can't take the swing of 347 V, so the rail advice would not clear the error.
        ("0.02", ""),
    ],
)
def test_the_rail_advice_comes_only_when_the_band_holds_the_load_number(
    tmp_path: Path, band: str, advice: str
) -> None:
    rails = 'L1, N = Rail.supply("L1", neutral="N", volts="600vac")'
    devices = f'SV1 = GasValve("SV1", volts="347vac", tolerance={band})'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)", rails))
    (hint,) = [found for _, _, found in mismatches(built)]
    assert hint.startswith(f'{advice}change volts= to "600vac"')


def test_a_contactor_coil_for_120v_runs_on_a_115v_secondary(tmp_path: Path) -> None:
    devices = f'{SECONDARY_115}\nC1 = Contactor("C1", volts="120vac").spare("poles")'
    built = build(tmp_path, panel(devices, "with power(X1, ret=X2): load(C1)"))
    assert load(built, "C1").volts == ac(115)
    assert mismatches(built) == []


@pytest.mark.parametrize(
    ("given", "found"),
    [
        ("", ["SV1 is built for 120 VAC but is wired across 115 VAC from T1"]),
        (", tolerance=(0.15, 0.10)", []),
    ],
    ids=["exact-by-default", "drawing-tolerance"],
)
def test_a_load_whose_type_gives_no_tolerance_is_exact(
    tmp_path: Path, given: str, found: list[str]
) -> None:
    devices = f'{SECONDARY_115}\nSV1 = GasValve("SV1", volts="120vac"{given})'
    built = build(tmp_path, panel(devices, "with power(X1, ret=X2): load(SV1)"))
    assert [message for _, message, _ in mismatches(built)] == found


def on_lines(tmp_path: Path, system: float, device: str, ends: str = "L1, ret=L2") -> BuiltProject:
    """Build a panel with *device*, tagged X1, on two of the three lines of a *system* of that voltage."""
    rails = f'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="{system:g}vac")'
    return build(tmp_path, panel(device, f"with power({ends}): load(X1)", rails))


@pytest.mark.parametrize("ends", ["L1, ret=L2", "L2, ret=L3", "L1, ret=L3"])
@pytest.mark.parametrize(("system", "rated"), sorted(nameplate_volts() or ()))
def test_a_load_rated_for_its_system_builds_with_no_finding(
    tmp_path: Path, system: float, rated: float, ends: str
) -> None:
    built = on_lines(tmp_path, system, f'X1 = HeatingElement("X1", volts="{rated:g}vac")', ends)
    assert mismatches(built) == []
    assert not [f for f in built.findings if f.level != "info"]


def test_the_power_supply_and_the_two_lines_of_a_heater_take_the_nameplate_voltage(
    tmp_path: Path,
) -> None:
    rails = 'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="240vac")'
    devices = (
        'CB1 = Breaker("CB1", poles=2, amps=15)\n'
        'HTR1 = HeatingElement("HTR1", volts="230vac")\n'
        'PWS1 = PowerSupply("PWS1", volts_in="230vac", volts_out="24vdc")'
    )
    sheet = "with power(L1, L2), wire(CB1): load(HTR1)\nwith power(L2, ret=L3): load(PWS1)"
    built = build(tmp_path, panel(devices, sheet, rails))
    assert {f.code for f in built.findings}.isdisjoint({"volts-mismatch", "rating-keyword"})
    # The build reads the voltage of the supply too.
    built = build(tmp_path, panel(devices.replace('volts_in="230', 'volts_in="120'), sheet, rails))
    (message,) = [message for _, message, _ in mismatches(built)]
    assert message.startswith("PWS1 is built for 120 VAC")


@pytest.mark.parametrize(
    ("system", "rated"),
    [(240, "208..230vac"), (240, "200..230vac"), (480, "380..460vac"), (208, "208..230vac")],
)
def test_the_top_of_a_range_takes_the_voltage_of_its_system(
    tmp_path: Path, system: float, rated: str
) -> None:
    """A nameplate often prints "208-230V"."""
    built = on_lines(tmp_path, system, f'X1 = HeatingElement("X1", volts="{rated}")')
    assert [f.concise() for f in built.findings if f.level != "info"] == []


@pytest.mark.parametrize(
    ("volts", "draw", "amps"),
    [
        ('volts="230vac"', "watts=1150", 5.0),
        ('volts="240vac"', "watts=1200", 5.0),
        # A range and a load with no voltage count at the voltage of the supply.
        ('volts="208..230vac"', "watts=1200", 5.0),
        ("", "watts=1200", 5.0),
        ('volts="230vac"', "amps=4", 4.0),
    ],
)
def test_a_load_draws_the_current_of_its_nameplate(
    tmp_path: Path, volts: str, draw: str, amps: float
) -> None:
    given = ", ".join(filter(None, [volts, draw]))
    built = on_lines(tmp_path, 240, f'X1 = HeatingElement("X1", {given})')
    found = load(built, "X1")
    assert found.volts == ac(240)
    assert found.amps == pytest.approx(amps)


def test_the_va_of_a_coil_count_at_its_nameplate_voltage(tmp_path: Path) -> None:
    device = 'X1 = Contactor("X1", volts="230vac", va=23).spare("poles")'
    built = on_lines(tmp_path, 240, device)
    assert load(built, "X1").amps == pytest.approx(0.1)


@pytest.mark.parametrize(
    ("system", "rated", "option"),
    [
        (240, "208vac", ""),
        (208, "230vac", ""),
        # The voltage of the system and the one of the nameplate are not interchangeable.
        (230, "240vac", ""),
        (240, "220vac", ""),
        # Only the top of a range takes the voltage of its system. A stated tolerance stays as it is.
        (208, "230..277vac", ""),
        (240, "200..220vac", ""),
        (240, "208..230vac", ", tolerance=0"),
        (240, "230vac", ", tolerance=0"),
        (240, "230vac", ", tolerance=0.05"),
        # The pairs are AC.
        (240, "230vdc", ""),
    ],
)
def test_any_other_voltage_than_the_nameplate_one_is_an_error(
    tmp_path: Path, system: float, rated: str, option: str
) -> None:
    built = on_lines(tmp_path, system, f'X1 = HeatingElement("X1", volts="{rated}"{option})')
    assert [f.level for f in built.findings if f.code == "volts-mismatch"] == ["error"]
    # The hint never offers tolerance=0, because that is no way out.
    assert "tolerance=0 to" not in mismatches(built)[0][2]


@pytest.mark.parametrize(
    ("volts", "found"),
    [
        ("25vdc", []),
        (
            "26vdc",
            ["SV1 is built for 26 VDC ±5% (24.7..27.3 V) but is wired across 24 VDC from PWS1"],
        ),
    ],
)
def test_a_dc_supply_does_not_swing(tmp_path: Path, volts: str, found: list[str]) -> None:
    devices = f'{DC}\nSV1 = GasValve("SV1", volts="{volts}", tolerance=0.05)'
    built = build(tmp_path, panel(devices, "with power(DC_24V, ret=DC_0V): load(SV1)"))
    assert [message for _, message, _ in mismatches(built)] == found


def test_the_drawing_tolerance_replaces_the_type_tolerance(tmp_path: Path) -> None:
    devices = 'MTR1 = Motor("MTR1", volts="460vac", tolerance=(0.2, 0.05))'
    built = build(tmp_path, panel(devices, MOTOR_ROW))
    (device,) = [d for d in built.devices if d.tag == "MTR1"]
    assert [(v.parts, v.quantity, v.keyword) for v in device.values if v.kind == "tolerance"] == [
        (("windings",), Tolerance(0.2, 0.05), "tolerance")
    ]


@pytest.mark.parametrize(
    ("given", "read"),
    [
        (0.10, Tolerance(0.10, 0.10)),
        ((0.15, 0.10), Tolerance(0.15, 0.10)),
        (0, Tolerance(0, 0)),
        ((0, 1), Tolerance(0, 1)),
    ],
)
def test_a_tolerance_reads_into_minus_and_plus(given: object, read: Tolerance) -> None:
    assert tolerance("tolerance", given) == read


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("-0.1", "-0.1"),
        ("1.5", "1.5"),
        ('"0.1"', "'0.1'"),
        ("(0.1,)", "(0.1,)"),
        ("[0.1, 0.1]", "[0.1, 0.1]"),
        ("True", "True"),
        ("(0.1, 0.2, 0.3)", "(0.1, 0.2, 0.3)"),
        ("(0.1, -1)", "(0.1, -1)"),
    ],
)
def test_a_wrong_tolerance_is_a_rating_value(tmp_path: Path, given: str, shown: str) -> None:
    devices = f'SV1 = GasValve("SV1", volts="24vac", tolerance={given})'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)"))
    (found,) = [f for f in built.findings if f.code == "rating-value"]
    assert (found.message, found.hint) == (
        f"tolerance={shown} is not a tolerance",
        "write a fraction from 0 to 1, such as tolerance=0.10 for ±10%, "
        "or tolerance=(0.15, 0.10) for -15% and +10%",
    )
    (device,) = built.devices
    assert [v for v in device.values if v.kind == "tolerance"] == []


def test_a_tolerance_on_a_type_that_takes_no_volts_is_a_rating_keyword(tmp_path: Path) -> None:
    built = build(tmp_path, panel('LS1 = LimitSwitch("LS1", tolerance=0.1).spare()', "pass"))
    (found,) = [f for f in built.findings if f.code == "rating-keyword"]
    assert (found.message, found.hint) == ("LimitSwitch takes no tolerance=", "remove tolerance=")


def test_tolerance_of_names_a_row_and_reads_no_number() -> None:
    assert tolerance_of("motor") == TableTolerance("motor")
    assert tolerance("tolerance", tolerance_of("motor")) == TableTolerance("motor")
    with pytest.raises(TypeError, match="name the row of a tolerances table in quotes"):
        tolerance_of(5)  # ty: ignore[invalid-argument-type]


def test_a_drawing_tolerance_may_name_a_row_of_the_tolerances_table(tmp_path: Path) -> None:
    devices = 'SV1 = GasValve("SV1", volts="277vac", tolerance=tolerance_of("contactor-coil"))'
    built = build(tmp_path, panel(devices, "with power(L1, ret=N): load(SV1)"))
    (device,) = built.devices
    assert [v.quantity for v in device.values if v.kind == "tolerance"] == [Tolerance(0.15, 0.10)]


LAMP = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Load\n"
    "@dataclass(kw_only=True)\n"
    "class Lamp(Device):\n"
    '    takes = {"volts": ("volts", "lamp")}\n'
    '    lamp = Load("X1", Return("X2"), tolerance=tolerance_of("lamp"))\n'
)


def test_a_tolerance_that_no_table_lists_is_a_rating_value(tmp_path: Path) -> None:
    devices = 'PL1 = Lamp("PL1", volts="277vac")\nPL2 = Lamp("PL2", volts="277vac")'
    sheet = "with power(L1, ret=N):\n    load(PL1)\n    load(PL2)"
    text = panel(devices, sheet, f"{LAMP}{RAILS}")
    built = build(tmp_path, text)
    # One finding for the line of the type, though two devices use it.
    (found,) = [f for f in built.findings if f.code == "rating-value"]
    line = text.splitlines().index(
        '    lamp = Load("X1", Return("X2"), tolerance=tolerance_of("lamp"))'
    )
    assert (found.where.line, found.message, found.hint, found.frames[0].token) == (
        line + 1,
        'no tolerances table lists the kind "lamp"',
        'add a row for "lamp" to a tolerances table, or write the tolerance as a number, '
        "such as tolerance=0.10",
        '"lamp"',
    )
    # The build lists no tolerance for either lamp.
    assert all(v.kind != "tolerance" for d in built.devices for v in d.values)


@pytest.mark.parametrize(
    ("given", "code"),
    [
        ('tolerance_of("motr")', "rating-value"),
        ("1.5", "rating-value"),
        ("(0.1, -1)", "rating-value"),
        ("0", "volts-mismatch"),
    ],
    ids=["unlisted-kind", "over-1", "below-0", "exact"],
)
def test_a_tolerance_that_does_not_read_leaves_the_band_unknown(
    tmp_path: Path, given: str, code: str
) -> None:
    # A 460 V motor on 480 V holds the swing only with a tolerance. Motor's own ±10 % would hold it.
    devices = f'MTR1 = Motor("MTR1", volts="460vac", tolerance={given})'
    built = build(tmp_path, panel(devices, MOTOR_ROW, three_phase("480vac")))
    # The type's tolerance doesn't stand in, and the part isn't taken as exact.
    assert [f.code for f in built.findings if f.code in ("rating-value", "volts-mismatch")] == [
        code
    ]
    (device,) = [d for d in built.devices if d.tag == "MTR1"]
    expected = [Tolerance(0, 0)] if given == "0" else []
    assert [v.quantity for v in device.values if v.kind == "tolerance"] == expected


@pytest.mark.parametrize("given", ['tolerance_of("motr")', "1.5"], ids=["unlisted-kind", "over-1"])
def test_a_part_that_no_band_could_hold_is_reported_with_no_band(
    tmp_path: Path, given: str
) -> None:
    # No tolerance lets a 24 VDC motor run on 480 VAC, so the unknown band changes nothing.
    devices = f'MTR1 = Motor("MTR1", volts="24vdc", tolerance={given})'
    built = build(tmp_path, panel(devices, MOTOR_ROW, three_phase("480vac")))
    assert [f.code for f in built.findings if f.code in ("rating-value", "volts-mismatch")] == [
        "rating-value",
        "volts-mismatch",
    ]
    assert [(message, hint) for _, message, hint in mismatches(built)] == [
        (
            "MTR1 is built for 24 VDC but is wired across 480 VAC from L1, L2 and L3",
            'change volts= to "480vac", or wire MTR1 across 24 VDC',
        )
    ]


@pytest.mark.parametrize(
    ("volts", "found"),
    [
        ("277vac", []),
        ("120vac", ["PL1 is built for 120 VAC but is wired across 277 VAC from L1 and N"]),
    ],
    ids=["holds", "never-holds"],
)
def test_a_type_tolerance_that_no_table_lists_leaves_the_band_unknown(
    tmp_path: Path, volts: str, found: list[str]
) -> None:
    text = panel(
        f'PL1 = Lamp("PL1", volts="{volts}")', "with power(L1, ret=N): load(PL1)", LAMP + RAILS
    )
    built = build(tmp_path, text)
    assert [f.code for f in built.findings if f.code == "rating-value"] == ["rating-value"]
    assert [message for _, message, _ in mismatches(built)] == found


# ── Order ───────────────────────────────────────────────────────────────


def test_the_order_of_rows_and_declarations_changes_no_voltage(tmp_path: Path) -> None:
    devices = [
        DC,
        AC,
        'LS1 = LimitSwitch("LS1")',
        'SV1 = GasValve("SV1", watts=12, volts="24vac")',
        'R9 = ControlRelay("R9", va=6, volts="24vac").spare("contact")',
    ]
    rows = [
        "with power(DC_24V, ret=DC_0V):\n    with wire(LS1.no): load(SV1)",
        "with power(AC_A, ret=AC_B): load(R9)",
        "with power(L1, L2): load(T1)",
    ]

    def facts(built: BuiltProject) -> tuple[object, ...]:
        # A point's id is its first pin in declaration order, so its pins name it here.
        points = sorted((sorted(p.pins), p.supplies, str(p.volts)) for p in built.points)
        loads = sorted((x.device, x.part, str(x.volts), x.supplies, x.amps) for x in built.loads)
        return (
            points,
            loads,
            sorted(f.message for f in built.findings if f.code == "volts-mismatch"),
        )

    forward = build(tmp_path, panel("\n".join(devices), "\n".join(rows)))
    backward = build(tmp_path, panel("\n".join([AC, DC, *devices[:1:-1]]), "\n".join(rows[::-1])))
    path = tmp_path / "panel.py"
    reversed_rows = ferrule.build(reverse(ferrule.record(path)))
    assert facts(forward) == facts(backward) == facts(reversed_rows)
    assert (
        mismatches(forward)[0][1] == "SV1 is built for 24 VAC but is wired across 24 VDC from PWS1"
    )
    assert load(forward, "R9").amps == pytest.approx(0.25)


# ── A voltage from a part class ─────────────────────────────────────────

# RB105_DE states volts = "24vdc", and RS4N_DE ships four of them. Each coil n lands on terminal
# 4+n, with its return on n.
LINE_120 = 'L, N = Rail.supply("L", neutral="N", volts="120vac")'
RS4N = "from ferrule.hardware.automationdirect import RB105_DE, RS4N_DE"
CLASS_SAYS = "RB105_DE says that R5.coil[{n}] is built for 24 VDC, "


def own_relays(volts: str, count: int = 4) -> str:
    """Return a relay module that holds *count* relays of the drawing, each with `volts=`*volts*."""
    relays = ", ".join([f'RB105_DE(volts="{volts}")'] * count)
    return f'R5 = RelayModule("R5").mount({relays})'


def coil_mismatches(built: BuiltProject) -> list[tuple[int, str, str]]:
    """Return each `volts-mismatch` of a coil of R5, as `mismatches()` does."""
    return [m for m in mismatches(built) if "R5.coil[" in m[1]]


def caret(found: Finding) -> tuple[int, str]:
    """Return the line of *found*'s first site and the text that its caret underlines."""
    frame = found.frames[0]
    assert frame.caret is not None
    row, col, length = frame.caret
    return frame.where.line, frame.lines[row][col : col + length]


def with_type(text: str, cls: str) -> str:
    """Return the drawing *text* with the class *cls* declared before Main."""
    return text.replace("with MAIN:", f"{cls}\nwith MAIN:")


def relays(devices: str, sheet: str, rails: str = RAILS) -> str:
    """Return `panel()` with the RS4N_DE part class imported on the line before Main."""
    return with_type(panel(devices, sheet, rails), RS4N)


@pytest.mark.parametrize(
    "module", ['R5 = RS4N_DE("R5")', own_relays("24vdc")], ids=["part-class", "drawing"]
)
def test_a_relay_module_coil_on_24vdc_is_clean(tmp_path: Path, module: str) -> None:
    # Writing the class's own voltage changes nothing, so the class only saves typing.
    devices = f"{DC}\n{module}"
    built = build(tmp_path, relays(devices, "with power(DC_24V, ret=DC_0V): load(R5.coil[1])"))
    assert next(x for x in built.loads if x.device == "R5" and x.part == "coil[1]").volts == dc(24)
    assert mismatches(built) == []


@pytest.mark.parametrize(
    ("rails", "supply", "sheet", "volts", "sources"),
    [
        (RAILS, AC, "with power(AC_A, ret=AC_B): load(R5.coil[1])", "24 VAC", "T1"),
        (LINE_120, "", "with power(L, ret=N): load(R5.coil[1])", "120 VAC", "L and N"),
    ],
    ids=["24vac", "120vac"],
)
def test_a_relay_module_coil_on_ac_is_a_volts_mismatch_at_its_part(
    tmp_path: Path, rails: str, supply: str, sheet: str, volts: str, sources: str
) -> None:
    devices = f'{supply}\nR5 = RS4N_DE("R5")'
    built = build(tmp_path, relays(devices, sheet, rails))
    line = 7 + len(f"{supply}\n".splitlines())
    assert mismatches(built) == [
        (
            line,
            CLASS_SAYS.format(n=1) + f"but R5.coil[1] is wired across {volts} from {sources}",
            # The 24 VDC is a fact about the part, so the hint offers another part.
            f"wire R5.coil[1] across 24 VDC, or use a part that is built for {volts}",
        )
    ]
    (found,) = [f for f in built.findings if f.code == "volts-mismatch"]
    assert found.level == "error"
    # The module's declaration makes the relays that it ships, so the caret marks the module.
    assert caret(found) == (line, "RS4N_DE")


ON_AC = "with power(AC_A, ret=AC_B):\n    load(R5.coil[1])\n    load(R5.coil[2])"


@pytest.mark.parametrize(
    ("volts", "found"),
    [
        # The drawing's 24 VAC replaces the class's 24 VDC and holds 24 VAC.
        ("24vac", []),
        # The drawing's 24 VDC is reported at volts= on line 9, once for each coil, and the class
        # adds nothing.
        (
            "24vdc",
            [
                (
                    9,
                    f"R5.coil[{n}] is built for 24 VDC but is wired across 24 VAC from T1",
                    f'change volts= to "24vac", or wire R5.coil[{n}] across 24 VDC',
                )
                for n in (1, 2)
            ],
        ),
    ],
)
def test_a_voltage_that_the_drawing_states_for_a_relay_replaces_the_part_class(
    tmp_path: Path, volts: str, found: list[tuple[int, str, str]]
) -> None:
    devices = f"{AC}\n{own_relays(volts, 2)}"
    built = build(tmp_path, relays(devices, ON_AC))
    assert coil_mismatches(built) == found


def test_one_coil_on_24vac_with_a_24vdc_drawing_voltage_is_one_finding(tmp_path: Path) -> None:
    devices = f"{AC}\n{own_relays('24vdc')}"
    built = build(tmp_path, relays(devices, "with power(AC_A, ret=AC_B): load(R5.coil[1])"))
    (found,) = [f for f in built.findings if f.code == "volts-mismatch"]
    assert caret(found) == (9, 'volts="24vdc"')


@pytest.mark.parametrize(
    ("tolerance", "found"),
    [
        ("", ["R5.coil[1] is built for 26 VDC but is wired across 24 VDC from PWS1"]),
        (", tolerance=0.1", []),
    ],
    ids=["exact", "within-tolerance"],
)
def test_a_tolerance_on_a_relay_describes_its_coil(
    tmp_path: Path, tolerance: str, found: list[str]
) -> None:
    module = own_relays("26vdc").replace('"26vdc"', f'"26vdc"{tolerance}')
    devices = f"{DC}\n{module}"
    built = build(tmp_path, relays(devices, "with power(DC_24V, ret=DC_0V): load(R5.coil[1])"))
    assert [m for _, m, _ in coil_mismatches(built)] == found


def test_a_volts_that_does_not_parse_leaves_the_part_class_unread(tmp_path: Path) -> None:
    devices = f"{AC}\n{own_relays('24vxc', 2)}"
    built = build(tmp_path, relays(devices, "with power(AC_A, ret=AC_B): load(R5.coil[1])"))
    # One rating-value for the volts= of each relay, and no volts-mismatch from the class.
    assert [f.code for f in built.findings if f.code in ("rating-value", "volts-mismatch")] == [
        "rating-value"
    ] * 2


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_shows_the_voltage_of_each_supply_on_its_points() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    volts = {p.name: (str(p.volts), p.supplies) for p in built.points if p.name}
    pws1 = ("24 VDC", ("PWS1",))
    t1 = ("24 VAC", ("T1",))
    for name in ("24vdc", "0vdc", "20", "1", "2", "3", "4", "5", "6", "9", "10", "11", "12", "16"):
        assert volts[name] == pws1, name
    for name in ("24vac-A", "24vac-B", "13", "14", "15", "17", "18", "24", "25", "26", "27"):
        assert volts[name] == t1, name
    # The PDF feeds C2 with L1, L3 and L2. The transcription feeds it with L1, L2 and L3, as the
    # box of the 480 V machine does.
    for n, line in enumerate(("L1", "L2", "L3") * 3, start=4):
        assert volts[f"L{n}"] == ("480 VAC", (line,)), n
    # R3's valve output is not a supply with a stated voltage, nor is the thermocouple.
    assert volts["8"] == volts["21"] == volts["22"] == volts["PE"] == ("None", ())
    assert {x.device: str(x.volts) for x in built.loads if x.device in ("C1", "HMI1", "SV1")} == {
        "C1": "24 VAC",
        "HMI1": "24 VDC",
        "SV1": "None",
    }
    # Each relay coil of R5-8 is on the 24 VDC that RB105_DE states.
    # The base's diode and LED across each coil, suppressor[n], are on the same 24 VDC.
    relays = {x.part: str(x.volts) for x in built.loads if x.device == "R5-8"}
    assert relays == {
        **{f"coil[{n}]": "24 VDC" for n in range(1, 5)},
        **{f"suppressor[{n}]": "24 VDC" for n in range(1, 5)},
    }
    assert mismatches(built) == []
