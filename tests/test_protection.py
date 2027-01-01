"""What protects each point, what each protective part carries, and the checks on both.

The NEC numbers come from the data file nec.toml. Every draw and rating in these drawings is made up.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from test_build import caret_text
from texts import printed, without_ratings

import ferrule
from ferrule.built import BuiltCurrent, BuiltProject, BuiltProtection
from ferrule.data import awg_order, protection_max, standard_ratings
from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.protection import covered_sizes, needed_gauge, standard_rating
from ferrule.quantities import Unusable

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

TYPES = """
from ferrule.device import Device
from ferrule.parts import Load, Through
from ferrule.quantities import HP
class Lamp(Device):
    takes = {"fla": ("draw", "lamp")}
    lamp = Load("1", Return("2"))
"""

# FU1 feeds SV1 and SV2 from 24 VDC. SV2 is after a contact of R1.
FUSED = """
with power(DC_24V, ret=DC_0V):
    with wire(FU1("5")):
        load(SV1)
        with wire(R1("6")):
            load(SV2)
    load(R1)
"""


def drawing(devices: str, sheet: str) -> str:
    """Return a drawing with a 24 VDC supply, *devices* in Main and *sheet* in S."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        f"{TYPES}\n"
        'MAIN = Location("Main")\n'
        'PE = Rail.earth("PE")\n'
        "with MAIN:\n"
        '    PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")\n'
        '    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        + "".join(f"    {line}\n" for line in devices.splitlines())
        + 'with Sheet("S"):\n'
        + "".join(f"    {line}\n" for line in sheet.splitlines())
    )


def devices(fuse: str = "", sv1: float = 0.5, sv2: float = 0.3) -> str:
    """Return FU1, SV1, SV2 and R1, with *fuse* as FU1's keywords, such as "amps=2"."""
    return (
        f'FU1 = Fuse("FU1"{", " + fuse if fuse else ""})\n'
        f'SV1 = Lamp("SV1", fla={sv1})\n'
        f'SV2 = Lamp("SV2", fla={sv2})\n'
        'R1 = ControlRelay("R1")'
    )


def build(
    tmp_path: Path, devices: str, sheet: str = FUSED, lock: str | None = None
) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(drawing(devices, sheet), encoding="utf-8")
    if lock is not None:
        (tmp_path / "panel.ferrule.lock").write_text(lock, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def sized(five: str = "", six: str = "") -> str:
    """Return the rows of `FUSED` with a gauge on wire 5 and on wire 6, where it is not empty."""
    rows = FUSED.replace('FU1("5"', f'FU1("5", gauge="{five}"' if five else 'FU1("5"')
    return rows.replace('R1("6"', f'R1("6", gauge="{six}"' if six else 'R1("6"')


def gauges(built: BuiltProject) -> dict[str | None, set[str | None]]:
    """Return the sizes of the wires of each number that has one."""
    found: dict[str | None, set[str | None]] = {}
    for wire in built.wires:
        if wire.gauge is not None:
            found.setdefault(wire.number, set()).add(wire.gauge)
    return found


def fuse(built: BuiltProject, device: str = "FU1") -> BuiltProtection:
    return next(p for p in built.protections if p.device == device)


def found(built: BuiltProject, *codes: str) -> list[tuple[str, str, str, str]]:
    """Return each finding with one of *codes* as (code, level, message, hint)."""
    return [(f.code, f.level, f.message, f.hint) for f in built.findings if f.code in codes]


CHECKED = (
    "protection-current",
    "wire-gauge",
    "gauge-unchecked",
    "thin-gauge",
    "two-gauges",
    "gauge-unknown",
    "gauge-unused",
    "rating-value",
)


# ── The data ────────────────────────────────────────────────────────────


def test_the_sizes_run_from_the_thinnest_wire_to_the_thickest() -> None:
    sizes = ["1/0", "4/0", "1", "18", "30", "16", "3/0", "28"]
    assert sorted(sizes, key=awg_order, reverse=True) == [
        "30", "28", "18", "16", "1", "1/0", "3/0", "4/0"
    ]  # fmt: skip


def test_240_4_d_covers_its_copper_sizes_from_the_thinnest_up() -> None:
    # Its aluminum and copper-clad aluminum rows don't count, because the checks assume copper.
    assert covered_sizes() == ("18", "16", "14", "12", "10")


def test_240_4_d_limits_the_protection_of_small_copper_wire() -> None:
    limits = {size: protection_max(size) for size in ("18", "16", "14", "12", "10", "8", "22")}
    assert {size: row[0] if row else None for size, row in limits.items()} == {
        "18": 7.0,
        "16": 10.0,
        "14": 15.0,
        "12": 20.0,
        "10": 30.0,
        "8": None,
        "22": None,
    }
    row = limits["18"]
    assert row is not None
    assert row[1].cite == (
        "NFPA, NFPA 70, National Electrical Code, 2026 edition, "
        "240.4(D)(1) to (8), viewer page 125, printed page 70-122"
    )


def test_the_standard_ratings_list_the_fuse_only_ratings() -> None:
    ratings = standard_ratings()
    assert [amps for amps, only, _ in ratings if only] == [1.0, 3.0, 6.0, 601.0]
    assert ratings[3][0] == 10.0
    assert ratings[-1][0] == 6000.0


@pytest.mark.parametrize(
    ("minimum", "fuse", "rating"),
    [
        (0.5, True, 1.0),
        (0.5, False, 10.0),
        (3.0, True, 3.0),
        (3.0000000001, True, 3.0),
        (6.1, True, 10.0),
        (16.0, False, 20.0),
        (6001.0, True, None),
    ],
)
def test_the_next_standard_rating_skips_fuse_only_ratings_for_a_breaker(
    minimum: float, fuse: bool, rating: float | None
) -> None:
    assert standard_rating(minimum, fuse) == rating


@pytest.mark.parametrize(
    ("amps", "gauge"),
    [(1, "18"), (7, "18"), (7.5, "16"), (10, "16"), (15, "14"), (20, "12"), (25, "10"), (30, "10")],
)
def test_the_gauge_is_the_thinnest_wire_from_18_awg_that_240_4_d_allows(
    amps: float, gauge: str
) -> None:
    assert needed_gauge(amps) == gauge


def test_no_gauge_above_what_240_4_d_covers() -> None:
    assert needed_gauge(35) == Unusable(
        "NEC 240.4(D) sizes copper wire for protection up to 30 A only"
    )


# ── What a protective part protects and carries ─────────────────────────


def test_a_fuse_protects_each_point_after_it_and_carries_its_loads(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=2"))
    assert fuse(built) == BuiltProtection(
        device="FU1",
        part="poles",
        rating=2.0,
        source=f"{tmp_path / 'panel.py'}:16",
        poles=(BuiltCurrent("2", 0.8, ("SV1.lamp", "SV2.lamp"), ()),),
        points=(PinId("FU1", "2"), PinId("R1", "14")),
        minimum=1.0,
        fuse_rating=1.0,
        breaker_rating=10.0,
        gauge="18",
    )
    protected = {p.name: p.protection for p in built.points}
    assert protected == {"24vdc": (), "0vdc": (), "PE": (), "5": ("FU1",), "6": ("FU1",)}
    assert found(built, *CHECKED) == []


def test_a_fuse_with_no_rating_protects_its_points_and_needs_no_gauge(tmp_path: Path) -> None:
    built = build(tmp_path, devices())
    guard = fuse(built)
    assert (guard.rating, guard.source, guard.gauge) == (None, None, None)
    assert printed(guard.points) == ("FU1:2", "R1:14")
    assert guard.minimum == 1.0
    assert found(built, *CHECKED) == []


def test_a_fuse_further_down_takes_over_the_protection(tmp_path: Path) -> None:
    # CB1 protects 5. FU2 protects 6, so CB1 does not, and CB1 still carries SV2.
    sheet = """
with power(DC_24V, ret=DC_0V):
    with wire(CB1("5")):
        load(SV1)
        with wire(FU2("6")):
            load(SV2)
"""
    parts = (
        'CB1 = Breaker("CB1", poles=1, amps=10)\n'
        'FU2 = Fuse("FU2", amps=1)\n'
        'SV1 = Lamp("SV1", fla=0.5)\n'
        'SV2 = Lamp("SV2", fla=0.3)'
    )
    built = build(tmp_path, parts, sheet)
    assert {p.name: p.protection for p in built.points if p.protection} == {
        "5": ("CB1",),
        "6": ("FU2",),
    }
    assert fuse(built, "CB1").poles[0].amps == pytest.approx(0.8)
    assert fuse(built, "FU2").poles[0].amps == pytest.approx(0.3)
    assert fuse(built, "CB1").breaker_rating == 10.0
    assert fuse(built, "CB1").gauge == "16"


def test_a_breaker_does_not_protect_the_output_of_the_supply_it_feeds() -> None:
    tumbler = ferrule.build(ferrule.record(TUMBLER))
    protected = {p.name: p.protection for p in tumbler.points if p.protection}
    # CB1 feeds PWS1 and T1. Their outputs have no protection, and FU1 protects 20, 1 and 2.
    assert protected == {
        "L10": ("CB1",),
        "L11": ("CB1",),
        "L12": ("CB1",),
        "20": ("FU1",),
        "1": ("FU1",),
        "2": ("FU1",),
    }


def test_tumbler_states_the_rating_of_its_breaker_and_gets_no_finding() -> None:
    # The label of CB1 in the box of the 480 V machine gives 1 A. The PDF gives no rating.
    tumbler = ferrule.build(ferrule.record(TUMBLER))
    assert [(p.device, p.rating, p.gauge) for p in tumbler.protections] == [
        ("CB1", 1.0, "18"),
        ("FU1", None, None),
    ]
    assert found(tumbler, *CHECKED) == []


def test_a_pole_that_no_row_passes_carries_nothing_and_protects_nothing(tmp_path: Path) -> None:
    parts = devices("amps=2") + '\nFU1.pin("2", DC_0V)'
    sheet = 'with power(DC_24V, ret=DC_0V):\n    load(SV1)\nFU1.pin("1", DC_24V)'
    built = build(tmp_path, parts, sheet)
    guard = fuse(built)
    assert guard.poles == (BuiltCurrent("2", 0.0, (), ("FU1.poles: no row passes it",)),)
    assert guard.points == ()


THREE_LINES = 'L1, L2, L3 = Rail.supply("L1", "L2", "L3")\n'


def test_each_pole_of_a_three_pole_breaker_carries_the_motor(tmp_path: Path) -> None:
    parts = (
        THREE_LINES + 'CB1 = Breaker("CB1", poles=3, amps=10)\n'
        'MTR1 = Motor("MTR1", fla=4).pin(Earth, PE)'
    )
    sheet = "with power(L1, L2, L3):\n    with wire(CB1): load(MTR1)"
    guard = fuse(build(tmp_path, parts, sheet), "CB1")
    assert [(p.part, p.amps, p.counted) for p in guard.poles] == [
        ("2", 4.0, ("MTR1.windings",)),
        ("4", 4.0, ("MTR1.windings",)),
        ("6", 4.0, ("MTR1.windings",)),
    ]
    assert printed(guard.points) == ("CB1:2", "CB1:4", "CB1:6")
    assert (guard.minimum, guard.breaker_rating, guard.gauge) == (5.0, 10.0, "16")


def test_each_pole_of_a_two_pole_breaker_carries_its_own_line(tmp_path: Path) -> None:
    parts = (
        THREE_LINES + 'CB1 = Breaker("CB1", poles=2, amps=2)\n'
        'SV1 = Lamp("SV1", fla=0.5)\nSV2 = Lamp("SV2", fla=1.8)'
    )
    sheet = (
        "with power(L1, L2):\n    with wire(CB1) as (A, B): ...\n"
        "with power(A, ret=L3): load(SV1)\n"
        "with power(B, ret=L3): load(SV2)"
    )
    built = build(tmp_path, parts, sheet)
    guard = fuse(built, "CB1")
    assert [(p.part, p.amps, p.counted) for p in guard.poles] == [
        ("2", 0.5, ("SV1.lamp",)),
        ("4", 1.8, ("SV2.lamp",)),
    ]
    assert found(built, *CHECKED) == [
        (
            "protection-current",
            "warning",
            "CB1 carries 1.8 A for SV2, 90% of its rating of 2 A",
            "use a CB1 rated 2.25 A or more, which is 125% of its load, or move loads off CB1",
        )
    ]


def test_a_fuse_protects_what_a_feed_and_a_power_reach(tmp_path: Path) -> None:
    sheet = (
        "with power(DC_24V, ret=DC_0V): feed(FU1)\n"
        "with power(FU1, ret=DC_0V):\n    load(SV1)\n    with wire(R1): load(SV2)\n"
        "with power(DC_24V, ret=DC_0V): load(R1)"
    )
    built = build(tmp_path, devices("amps=2"), sheet)
    guard = fuse(built)
    assert guard.poles == (BuiltCurrent("2", 0.8, ("SV1.lamp", "SV2.lamp"), ()),)
    assert {p.name: p.protection for p in built.points if p.protection} == {
        "1": ("FU1",),
        "2": ("FU1",),
    }


def test_a_row_that_passes_a_pole_from_2_to_1_protects_the_1_side(tmp_path: Path) -> None:
    # The fuse's pole is symmetric, so its .pin() decides which side is fed.
    parts = (
        "class TwoWayFuse(Fuse):\n"
        "    def define(self):\n"
        '        pole = Through("1", "2", symbol="fuse", protects="fuse", symmetric=True)\n'
        '        return {**super().define(), "poles": pole}\n'
        + devices().replace('Fuse("FU1")', 'TwoWayFuse("FU1", amps=2).pin("2", DC_24V)')
    )
    sheet = (
        "with power(DC_24V, ret=DC_0V): feed(FU1)\n"
        "with power(FU1, ret=DC_0V): load(SV1)\n"
        "with power(DC_24V, ret=DC_0V): load(R1)"
    )
    built = build(tmp_path, parts.replace("\nSV2 = ", "\n# SV2 = "), sheet)
    guard = fuse(built)
    assert guard.poles == (BuiltCurrent("1", 0.5, ("SV1.lamp",), ()),)
    assert printed(guard.points) == ("FU1:1",)


def test_a_rating_above_what_240_4_d_covers_needs_no_listed_gauge(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=40"))
    assert fuse(built).gauge == Unusable(
        "NEC 240.4(D) sizes copper wire for protection up to 30 A only"
    )


# ── protection-current ──────────────────────────────────────────────────


FIX = "use a FU1 rated 1 A or more, which is 125% of its load, or move loads off FU1"
UNSURE = (
    "the build can't tell whether SV1 and SV2 are on at the same time. Check the current by hand. "
    f"If it is too high, {FIX}. If FU1 never carries that much, leave it as it is"
)
BOTH = "with power(DC_24V, ret=DC_0V):\n    with wire(FU1):\n        load(SV1)\n        load(SV2)\n"


@pytest.mark.parametrize(
    ("sheet", "amps", "level", "message", "hint"),
    [
        (
            BOTH,
            "0.7",
            "error",
            "FU1 carries 0.8 A for SV1 and SV2, over its rating of 0.7 A",
            FIX,
        ),
        (
            BOTH,
            "0.9",
            "warning",
            "FU1 carries 0.8 A for SV1 and SV2, 89% of its rating of 0.9 A",
            FIX,
        ),
        # A contact of R1 is before SV2.
        (
            FUSED,
            "0.7",
            "warning",
            "FU1 may carry 0.8 A for SV1 and SV2, over its rating of 0.7 A",
            UNSURE,
        ),
        (
            FUSED,
            "0.9",
            "warning",
            "FU1 may carry 0.8 A for SV1 and SV2, 89% of its rating of 0.9 A",
            UNSURE,
        ),
        (
            FUSED,
            "0.4",
            "error",
            "FU1 may carry 0.8 A for SV1 and SV2, over its rating of 0.4 A",
            f"FU1 carries 0.5 A for SV1 alone, so {FIX}",
        ),
    ],
    ids=["over", "near", "over with a contact", "near with a contact", "one load is over"],
)
def test_a_fuse_with_less_than_125_percent_of_its_load_is_a_finding(
    tmp_path: Path, sheet: str, amps: str, level: str, message: str, hint: str
) -> None:
    more = "with power(DC_24V, ret=DC_0V):\n    load(R1)\n" if sheet == BOTH else ""
    built = build(tmp_path, devices(f"amps={amps}"), sheet + more)
    assert found(built, *CHECKED) == [("protection-current", level, message, hint)]
    (finding,) = [f for f in built.findings if f.code == "protection-current"]
    assert finding.frames[0].where.line == 16
    assert "amps=" in finding.frames[0].lines[0]


def test_a_fuse_at_125_percent_of_its_load_is_not_a_finding(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=1"))
    assert found(built, *CHECKED) == []


def test_a_protection_rating_in_horsepower_is_a_rating_value_error(tmp_path: Path) -> None:
    parts = devices() + '\nFU3 = Fuse("FU3")'
    sheet = FUSED + "\nwith power(DC_24V, ret=DC_0V):\n    with wire(FU3):\n        load(SV1)"
    types_line = (
        "class HPFuse(Fuse):\n    def define(self):\n"
        '        pole = Through("1L1", "2T1", protects="fuse", rating=HP(1))\n'
        '        return {**super().define(), "poles": pole}\n'
    )
    built = build(tmp_path, types_line + parts.replace('Fuse("FU3")', 'HPFuse("FU3")'), sheet)
    assert found(built, "rating-value") == [
        (
            "rating-value",
            "error",
            "the build can't check FU3's rating against its load: HP gives no current",
            "state FU3's rating in amps, such as amps=10",
        )
    ]


# ── wire-gauge ──────────────────────────────────────────────────────────


def test_a_gauge_too_thin_for_its_protection_is_an_error(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=10"), sized(six="18 AWG"))
    assert found(built, *CHECKED) == [
        (
            "wire-gauge",
            "error",
            "FU1 protects 18 AWG wire at 10 A, and NEC 240.4(D) allows 7 A at most "
            "on 18 AWG copper.",
            'write gauge="16 AWG", or use a FU1 rated 7 A or less',
        )
    ]
    (finding,) = built.findings
    assert [(caret_text(finding, i), f.label) for i, f in enumerate(finding.frames)] == [
        ('gauge="18 AWG"', "18 AWG"),
        ("amps=10", "FU1 is rated 10 A"),
    ]
    assert gauges(built) == {"6": {"18 AWG"}}


def test_a_gauge_that_its_protection_allows_is_not_a_finding(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=10"), sized("16 AWG", "16 AWG"))
    assert found(built, *CHECKED) == []
    assert gauges(built) == {"5": {"16 AWG"}, "6": {"16 AWG"}}


def test_the_hint_leaves_out_a_rating_under_125_percent_of_the_load(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=10", sv1=6, sv2=1), sized("18 AWG"))
    (gauge,) = found(built, "wire-gauge")
    assert gauge[3] == 'write gauge="16 AWG"'


def test_a_gauge_thicker_than_240_4_d_covers_is_a_note(tmp_path: Path) -> None:
    built = build(tmp_path, devices("amps=10"), sized(six="8 AWG"))
    assert found(built, *CHECKED) == [
        (
            "gauge-unchecked",
            "info",
            "FU1 protects 8 AWG wire at 10 A. The build checks a wire against its protection "
            "only for 18, 16, 14, 12 and 10 AWG copper, under NEC 240.4(D), so it did not check "
            "this wire.",
            "check by hand that 8 AWG wire may be protected at 10 A",
        )
    ]
    (finding,) = without_ratings(built.findings)
    assert (caret_text(finding), finding.frames[0].label) == ('gauge="8 AWG"', "8 AWG")


def test_a_gauge_thinner_than_18_awg_is_a_warning_wherever_it_is(tmp_path: Path) -> None:
    # FU1 protects wire 5. Nothing protects the wire from R1 to 0vdc.
    rows = sized("22 AWG") + 'R1.pin("A2", DC_0V, gauge="28 AWG")\n'
    built = build(tmp_path, devices("amps=10"), rows)
    assert found(built, *CHECKED) == [
        (
            "thin-gauge",
            "warning",
            "22 AWG is thinner than 18 AWG",
            'write gauge="18 AWG" (NFPA 79 2024 12.6.3, control wire in an '
            "enclosure), or keep 22 AWG only on electronic I/O, which 12.6.4.2 "
            "allows down to 26 AWG",
        ),
        (
            "thin-gauge",
            "warning",
            "28 AWG is thinner than 18 AWG",
            'write gauge="18 AWG" (NFPA 79 2024 12.6.3, control wire in an enclosure)',
        ),
    ]
    carets = [caret_text(f) for f in without_ratings(built.findings)]
    assert carets == ['gauge="22 AWG"', 'gauge="28 AWG"']


def test_a_gauge_on_a_wire_with_no_protection_is_not_checked(tmp_path: Path) -> None:
    rows = FUSED + 'R1.pin("A2", DC_0V, gauge="18 AWG")\n'
    built = build(tmp_path, devices("amps=10"), rows)
    assert found(built, *CHECKED) == []
    assert [w.gauge for w in built.wires if "R1:A2" in (str(w.start), str(w.end))] == ["18 AWG"]


def test_a_gauge_of_a_supply_is_checked_at_the_supply(tmp_path: Path) -> None:
    text = drawing(devices("amps=10"), FUSED).replace(
        'pos("24vdc")', 'pos("24vdc", gauge="18 AWG")'
    )
    (tmp_path / "panel.py").write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(tmp_path / "panel.py"))
    # FU1 protects the wires 5 and 6, and one place states their gauge.
    assert [f[0] for f in found(built, *CHECKED)] == ["wire-gauge"]
    assert built.findings[0].frames[0].lines[0].startswith("DC_24V, DC_0V = ")
    assert gauges(built) == {"24vdc": {"18 AWG"}, "5": {"18 AWG"}, "6": {"18 AWG"}}


# Two contacts feed wire 6, and each row states its gauge.
PARALLEL = """
with power(DC_24V, ret=DC_0V):
    with wire(FU1("5")):
        load(SV1)
        with wire(R1("6", gauge="18 AWG")): load(SV2)
        with wire(R2("6", gauge="{}")): load(SV2)
    load(R1)
    load(R2)
"""


def parallel(tmp_path: Path, gauge: str) -> BuiltProject:
    relay = '\nR2 = ControlRelay("R2")'
    return build(tmp_path, devices("amps=15") + relay, PARALLEL.format(gauge))


def test_two_places_that_state_one_gauge_give_one_wire_gauge_error(tmp_path: Path) -> None:
    built = parallel(tmp_path, "18awg")
    assert found(built, *CHECKED) == [
        (
            "wire-gauge",
            "error",
            "FU1 protects 18 AWG wire at 15 A, and NEC 240.4(D) allows 7 A at most "
            "on 18 AWG copper.",
            'write gauge="14 AWG", or use a FU1 rated 7 A or less',
        )
    ]
    gauge = next(f for f in built.findings if f.code == "wire-gauge")
    assert gauge.frames[0].lines == ('with wire(R1("6", gauge="18 AWG")): load(SV2)',)


def test_pins_on_one_point_with_one_gauge_give_one_wire_gauge_error(tmp_path: Path) -> None:
    relays = "\nR2, R3, R4 = (ControlRelay(f'R{i}') for i in (2, 3, 4))"
    rows = """
with power(DC_24V, ret=DC_0V):
    with wire(FU1("5")) as FIVE: load(SV1)
""" + "".join(
        f'R{i}.pin("A1", FIVE, gauge="{size} AWG")\n' for i, size in enumerate((18, 18, 16, 18), 1)
    )
    built = build(tmp_path, devices("amps=15") + relays, rows)
    # One for each size.
    assert [f[0] for f in found(built, *CHECKED)] == ["wire-gauge", "wire-gauge"]
    lines = [f.frames[0].lines[0] for f in built.findings if f.code == "wire-gauge"]
    assert lines == ['R1.pin("A1", FIVE, gauge="18 AWG")', 'R3.pin("A1", FIVE, gauge="16 AWG")']


def test_two_gauges_for_one_number_are_an_error_and_the_wire_has_none(tmp_path: Path) -> None:
    built = parallel(tmp_path, "14 AWG")
    assert found(built, *CHECKED) == [
        (
            "two-gauges",
            "error",
            "Wire 6 is 14 AWG at one place and 18 AWG at another.",
            'keep one gauge: write gauge="18 AWG" at both places, or remove one',
        )
    ]
    assert gauges(built) == {}


HOLDERS = """\
from ferrule import *
from ferrule.hardware.generic import *
with Location("Main"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    FU1 = Fuse("FU1", poles=2, amps=1)
    FU2 = Fuse("FU2", poles=3, amps={amps})
    T1 = Transformer("T1", primary="480vac", secondary="120vac", va=100).spare("X1", "X2")
    M1 = Motor("M1", fla=4.8).pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2), wire(FU1): load(T1)
    with power(L1, L2, L3), wire(FU2): load(M1)
"""


def holders(tmp_path: Path, amps: int) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(HOLDERS.format(amps=amps), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


@pytest.mark.parametrize(("amps", "over"), [(10, []), (3, ["protection-current"])])
def test_each_pole_of_a_fuse_holder_carries_its_own_current(
    tmp_path: Path, amps: int, over: list[str]
) -> None:
    built = holders(tmp_path, amps)
    assert [f.code for f in built.findings if f.level != "info"] == over
    small, large = fuse(built), fuse(built, "FU2")
    # The transformer's secondary feeds nothing here, so its primary draws nothing.
    assert [(p.part, p.amps) for p in small.poles] == [("2", 0.0), ("4", 0.0)]
    assert [(p.part, p.amps) for p in large.poles] == [("2", 4.8), ("4", 4.8), ("6", 4.8)]


def test_a_fuse_holder_has_one_tag_and_one_rating_and_no_line_between_its_poles(
    tmp_path: Path,
) -> None:
    (page,) = package(holders(tmp_path, 10)).pages
    texts = Counter(text.text for put in page.placed.puts for text in put.texts)
    assert (texts["FU1"], texts["FU2"], texts["1 A"], texts["10 A"]) == (1, 1, 1, 1)
    assert "link" not in {
        getattr(shape, "role", None) for glyph in page.placed.glyphs for shape in glyph.shapes
    }
