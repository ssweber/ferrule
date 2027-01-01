"""The parts of a star-delta starter, against the current that the wires put through them.

The motors here draw 14 A at 10 hp, the current that NEC Table 430.250 gives
for 480 V. In delta, each winding carries 14/√3 = 8.0829 A. Every rating is
made up.
"""

from __future__ import annotations

import cmath
import math
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest
from crossed import cross
from test_resolve import reverse, shuffle

import ferrule
from ferrule import currents
from ferrule.built import BuiltProject
from ferrule.circuit import PoleKey, poles_of
from ferrule.connect import collect
from ferrule.findings import Finding
from ferrule.lock import read_lock
from ferrule.model import Model
from ferrule.parts import Load, Pin, Return
from ferrule.project import RecordedProject
from ferrule.resolve import resolve

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load

class SixLead(Device):
    takes = {"hp": ("size", "windings"), "fla": ("draw", "windings"), "volts": ("volts", "windings")}
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class Listed(SixLead):
    windings = Load("U1", "V1", "W1", "U2", "V2", "W2", symbol="motor_3ph")

class Numbered(SixLead):
    labels = {"U1": "1", "V1": "2", "W1": "3", "U2": "4", "V2": "5", "W2": "6"}

class Amped(Contactor):
    takes = Contactor.takes | {"amps": ("rating", "poles")}

class Heater(Device):
    takes = {"fla": ("draw", "element")}
    element = Load("1", "2")

PE = Rail.earth("PE")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
H1, H2, H3 = Rail.supply("H1", "H2", "H3", volts="240vac")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""
WINDING = 14 / math.sqrt(3)
PARTS = """
F1 = Breaker("F1", poles=3, amps=20)
F2 = Breaker("F2", poles=3, amps=12)
F3 = Breaker("F3", poles=3, amps=12)
KM = Contactor("KM", hp=7.5).spare("coil")
KD = Contactor("KD", hp=7.5).spare("coil")
KS = Contactor("KS", hp=7.5).spare("coil")
OL1 = Overload("OL1", amps=(7, 10)).spare("trip")
"""
PAIR = 'K1 = Contactor("K1", hp=20).spare("coil")\nK2 = Contactor("K2", hp=20).spare("coil")\n'
MOTOR = 'M1 = SixLead("M1", hp=10, fla=14, volts="480vac")\n'
LINE = "with power(L1, L2, L3):\n    with wire(F1) as (a, b, c): ...\n"
MAIN = "with power(a, b, c):\n    with wire(F2, KM, OL1) as (u1, v1, w1): ...\n"
DELTA = "with power(b, c, a):\n    with wire(F3, KD) as (u2, v2, w2): ...\n"
STAR = 'with power(u2, v2, w2): feed(KS.poles)\nKS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])\n'
LEADS = 'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})\n'
ROWS = LINE + MAIN + DELTA + STAR + LEADS

CHECKS = ("contactor-hp", "contactor-unchecked", "overload-range", "overload-unchecked")
CHECKS += ("protection-current", "pole-current", "rating-missing")


def record(tmp_path: Path, devices: str, rows: str) -> RecordedProject:
    lines = [HEAD.rstrip(), *(f"    {x}" for x in devices.strip().splitlines())]
    lines += ['with Sheet("S"):', *(f"    {x}" for x in rows.strip().splitlines())]
    path = tmp_path / "panel.py"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ferrule.record(path)


def build(tmp_path: Path, devices: str, rows: str) -> BuiltProject:
    return ferrule.build(record(tmp_path, devices, rows))


def said(built: BuiltProject) -> list[str]:
    """Return the level and the message of each finding of the checks that this file tests."""
    return sorted(f"{f.level}: {f.message}" for f in built.findings if f.code in CHECKS)


def carried(built: BuiltProject) -> dict[str, list[float]]:
    """Return the amps of each pole of each breaker."""
    return {x.device: [round(p.amps, 4) for p in x.poles] for x in built.protections}


@pytest.mark.parametrize(
    ("place", "group", "message"),
    [
        ("wire(F1", "(CT1, ..., ...)", "14 A for M1 passes through CT1, over its {}"),
        (
            "wire(F2",
            "(CT1, ..., ...)",
            "8.0829 A for a winding of M1 passes through CT1, over its {}",
        ),
        ("wire(F1", "CT1", "all lines of M1 pass through this sensor, so it reads about zero"),
        ("wire(F2", "CT1", "all lines of M1 pass through this sensor, so it reads about zero"),
    ],
)
def test_a_sensor_measures_a_line_or_a_winding_of_a_motor_in_delta(
    tmp_path: Path, place: str, group: str, message: str
) -> None:
    sensor = 'CT1 = CurrentTransformer("CT1", ratio="5:5").spare()\n'
    rows = ROWS.replace(place, place.replace("(", f"({group}, "))
    built = build(tmp_path, PARTS + MOTOR + sensor, rows)
    said = [f.message for f in built.findings if f.code.startswith("sensor-")]
    assert said == [message.format("primary current of 5 A")]


def test_a_starter_that_is_sized_for_the_windings_gets_no_finding(tmp_path: Path) -> None:
    built = build(tmp_path, PARTS + MOTOR, ROWS)
    assert said(built) == []
    assert built.errors == []
    # The breaker ahead of the starter carries the current of the line, once.
    winding = [round(WINDING, 4)] * 3
    assert carried(built) == {"F1": [14] * 3, "F2": winding, "F3": winding}


def test_the_order_of_the_file_changes_no_finding_of_a_starter(tmp_path: Path) -> None:
    devices = PARTS.replace("7.5", "5").replace("(7, 10)", "(5, 8)") + MOTOR
    usual = build(tmp_path, devices, ROWS)
    orders = [reverse(record(tmp_path, devices, ROWS))]
    orders += [shuffle(record(tmp_path, devices, ROWS), seed) for seed in range(6)]
    assert len(said(usual)) == 3
    for order in orders:
        built = ferrule.build(order)
        assert (said(built), carried(built)) == (said(usual), carried(usual))


@pytest.mark.parametrize("kind", ["Listed", "SixLead"])
def test_only_a_part_class_that_pairs_the_leads_gets_the_current_of_a_winding(
    tmp_path: Path, kind: str
) -> None:
    built = build(tmp_path, PARTS + MOTOR.replace("SixLead", kind), ROWS)
    assert carried(built)["F2"] == [14 if kind == "Listed" else round(WINDING, 4)] * 3


def test_the_same_parts_on_a_motor_with_three_leads_get_their_findings(tmp_path: Path) -> None:
    devices = PARTS + 'M1 = Motor("M1", hp=10, fla=14, volts="480vac").pin(Earth, PE)\n'
    built = build(
        tmp_path, devices, LINE + "with power(a, b, c):\n    with wire(KM, OL1): load(M1)"
    )
    assert said(built) == [
        "error: KM is rated 7.5 hp, and it switches M1, which is 10 hp.",
        "error: OL1 can be set to 10 A at most, below M1's nameplate current of 14 A",
    ]


def test_parts_that_are_too_small_for_a_winding_get_findings_that_name_it(tmp_path: Path) -> None:
    devices = PARTS.replace("7.5", "5").replace("(7, 10)", "(5, 8)").replace("amps=12", "amps=8")
    feeds = "In delta, each pole of {0} feeds one winding of M1, which carries 58% of the motor's current."
    problem = "error: {0} is rated 5 hp, and it switches M1, which counts as 5.774 hp. " + feeds
    assert said(build(tmp_path, devices + MOTOR, ROWS)) == [
        "error: F2 carries 8.0829 A for a winding of M1, over its rating of 8 A",
        "error: F3 carries 8.0829 A for a winding of M1, over its rating of 8 A",
        problem.format("KD"),
        problem.format("KM"),
        "error: OL1 can be set to 8 A at most, below the 8.083 A in each winding of M1 in delta",
    ]


@pytest.mark.parametrize(
    ("low", "text"),
    [
        (
            9.5,
            "warning: OL1 can't be set below 9.5 A. That is 118% of the 8.083 A in each "
            "winding of M1 in delta.",
        ),
        (
            14,
            "warning: OL1 can't be set below 14 A. That is 173% of the 8.083 A in each winding "
            "of M1 in delta, and NEC 430.32(A)(1) allows 125% at most.",
        ),
    ],
)
def test_an_overload_that_starts_too_high_for_a_winding_is_a_warning(
    tmp_path: Path, low: float, text: str
) -> None:
    devices = PARTS.replace("(7, 10)", f"({low}, 20)") + MOTOR
    assert said(build(tmp_path, devices, ROWS)) == [text]


def test_a_part_that_follows_the_hint_gets_no_finding(tmp_path: Path) -> None:
    # Four digits of 14/√3 A and of 10/√3 hp, rounded down. The hints round up.
    low = PARTS.replace("(7, 10)", "(5, 8.0829)").replace('"KM", hp=7.5', '"KM", hp=5.7735')
    built = build(tmp_path, low + MOTOR, ROWS)
    assert sorted(f"{f.message.split('.')[0]}: {f.hint}" for f in built.errors) == [
        "KM is rated 5: use a KM rated 5.774 hp or more",
        "OL1 can be set to 8: use an overload whose range holds 8.083 A",
    ]
    enough = low.replace("8.0829", "8.083").replace("5.7735", "5.774")
    assert said(build(tmp_path, enough + MOTOR, ROWS)) == []


def test_the_notes_on_parts_with_no_rating_name_the_current_of_the_winding(tmp_path: Path) -> None:
    devices = PARTS.replace(", hp=7.5", "").replace(", amps=(7, 10)", "").replace(", amps=12", "")
    built = build(tmp_path, devices + MOTOR, ROWS)
    notes = {f.message.split()[0]: f for f in built.findings if f.code == "rating-missing"}
    for tag in ("F2", "KM", "KD", "OL1"):
        assert (
            f"In delta, each pole of {tag} feeds one winding of M1, "
            "which carries 8.0829 A, 58% of the motor's 14 A."
        ) in notes[tag].message
    assert notes["KM"].hint.startswith("pick one rated 5.774 hp or more at 480 VAC")
    assert notes["OL1"].hint.startswith("pick one whose range holds 8.083 A")


def test_a_star_contactor_is_rated_for_a_third_of_the_motor(tmp_path: Path) -> None:
    def with_star(hp: str, rows: str = ROWS) -> list[str]:
        devices = PARTS.replace('"KS", hp=7.5', f'"KS"{hp}') + MOTOR
        return said(build(tmp_path, devices, rows))

    warning = (
        "warning: KS is rated 3.3 hp, and it switches M1, which counts as 3.334 hp. KS joins the "
        "windings of M1 in a star. A start in star draws a third of the current of a start in "
        "delta (ABB 1SBC009500R1002, page 1/5). So the build counts a third of the motor's "
        "current. That suits a motor that starts with little or no load."
    )
    assert with_star(", hp=3.4") == []
    assert with_star(", hp=3.3") == [warning]
    # The star may join the starts of the windings, and two poles are enough for it.
    turned = 'M1.pin({"U1": u2, "V1": v2, "W1": w2, "U2": u1, "V2": v1, "W2": w1})\n'
    assert with_star(", hp=3.3", ROWS.replace(LEADS, turned)) == [warning]
    two = 'KS.pin({"1L1": u2, "2T1": v2, "3L2": v2, "4T2": w2}).spare("5L3", "6T3")\n'
    assert with_star(", hp=3.3", ROWS.replace(STAR, two)) == [warning]
    (note,) = with_star("")
    assert note == (
        "info: KS states no horsepower rating. It switches M1, which is 10 hp. KS joins the "
        "windings of M1 in a star. A start in star draws a third of the current of a start in "
        "delta (ABB 1SBC009500R1002, page 1/5). So the build counts 4.6667 A, a third of the "
        "motor's 14 A. That suits a motor that starts with little or no load."
    )


def test_a_star_contactor_rated_in_amps_carries_a_third_of_the_motor(tmp_path: Path) -> None:
    def with_star(amps: float) -> list[str]:
        star = f'KS = Amped("KS", amps={amps})'
        devices = PARTS.replace('KS = Contactor("KS", hp=7.5)', star) + MOTOR
        return said(build(tmp_path, devices, ROWS))

    assert with_star(4.667) == []
    assert with_star(4.6) == [
        "warning: KS may carry 4.6667 A for a winding of M1, over its rating of 4.6 A"
    ]


def test_a_star_on_another_supply_than_the_delta_gets_no_share(tmp_path: Path) -> None:
    devices = "".join(
        f'{x} = Contactor("{x}", hp={hp}).spare("coil")\n'
        for x, hp in {"KL": 20, "KH": 20, "KD": 20, "KS": 3}.items()
    )
    devices += 'M1 = SixLead("M1", hp=10, fla=28, volts="240vac")\n'
    rows = (
        "with power(H1, H2, H3):\n    with wire(KL) as (u1, v1, w1): ...\n"
        "with power({}): feed(KH.poles)\n"
        'KH.pin({{"2T1": u1, "4T2": v1, "6T3": w1}})\n'
        "with power(H2, H3, H1):\n    with wire(KD) as (u2, v2, w2): ...\n"
    )
    # A third of the current at 240 V says nothing about a star on 480 V.
    each = [rows.format(x) + STAR + LEADS for x in ("H1, H2, H3", "L1, L2, L3")]
    same, other = (said(build(tmp_path, devices, x)) for x in each)
    assert [x[:40] for x in same] == ["warning: KS is rated 3 hp, and it switch"]
    assert other == []


def test_only_the_contactor_that_makes_the_star_is_a_star_contactor(tmp_path: Path) -> None:
    devices = PARTS.replace('"KS", hp=7.5', '"KS", hp=0.5') + MOTOR
    for wrong in WRONG.values():
        assert not any("KS" in x for x in said(build(tmp_path, devices, _wrong(wrong))))
    # With one pole that joins nothing, the star has only two windings.
    two = 'KS.pin({"1L1": u2, "2T1": v2}).spare("3L2", "4T2", "5L3", "6T3")\n'
    assert said(build(tmp_path, devices, ROWS.replace(STAR, two))) == []


def test_a_star_contactor_of_a_motor_with_no_horsepower_gets_the_note(tmp_path: Path) -> None:
    built = build(tmp_path, PARTS + MOTOR.replace("hp=10, ", ""), ROWS)
    assert said(built) == [
        f"info: M1 states no hp=, so the build did not check the rating of {tag}"
        for tag in ("KD", "KM", "KS")
    ]


# ── Soft starters ───────────────────────────────────────────────────────

SOFT = 'S1 = SoftStarter("S1", amps={}).spare("ST", "Run").pin({{"A1": P, "A2": N}})\n'
INSIDE = (
    "with power(L1, L2, L3):\n    with wire(S1) as (u1, v1, w1): ...\n"
    'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": L2, "V2": L3, "W2": L1})\n'
)


@pytest.mark.parametrize(
    ("rated", "found"),
    [(9, []), (8, ["error: S1 carries 8.6603 A for a winding of M1, over its rating of 8 A"])],
)
def test_a_soft_starter_inside_the_delta_carries_the_current_of_a_winding(
    tmp_path: Path, rated: float, found: list[str]
) -> None:
    built = build(tmp_path, SOFT.format(rated) + 'M1 = SixLead("M1", fla=15)', INSIDE)
    assert said(built) == found


def test_a_soft_starter_adds_a_winding_to_a_motor_that_it_feeds_directly(tmp_path: Path) -> None:
    devices = SOFT.format(10) + 'M1 = SixLead("M1", fla=15)\n'
    devices += 'M2 = Motor("M2", fla=9, volts="480vac").pin(Earth, PE)'
    built = build(tmp_path, devices, INSIDE + "with power(u1, v1, w1): load(M2)")
    # The current of the winding is 30° off that of M2, so the two add up to less than 17.66 A.
    assert abs(9 + cmath.rect(15 / math.sqrt(3), math.radians(30))) == pytest.approx(
        17.0587, abs=1e-4
    )
    assert said(built) == [
        "warning: S1 may carry 17.0587 A for M2 and a winding of M1, over its rating of 10 A"
    ]
    (found,) = (f for f in built.findings if f.code == "pole-current")
    assert str(found.hint).startswith("the currents of M2 and M1 are not in phase")
    enough = devices.replace("amps=10", "amps=17.1")
    assert said(build(tmp_path, enough, INSIDE + "with power(u1, v1, w1): load(M2)")) == []


def test_two_motors_with_one_soft_starter_inside_both_deltas_are_an_error(tmp_path: Path) -> None:
    devices = SOFT.format(10) + "".join(f'M{i} = SixLead("M{i}", fla=15)\n' for i in (1, 2))
    rows = INSIDE + INSIDE.splitlines()[2].replace("M1", "M2")
    assert said(build(tmp_path, devices, rows)) == [
        "error: S1 carries 17.3205 A for a winding of M1 and a winding of M2, "
        "over its rating of 10 A"
    ]


REVERSE = "with power(L2, L1, L3):\n    with wire(F1, K2) as (u1, v1, w1): ...\n"


@pytest.mark.parametrize(
    ("beside", "doubt"),
    [
        # K1 and K2 together would short L1 and L2. So only F1 feeds M1 while K2 is closed.
        ('K1.pin({"1L1": L1, "2T1": u1, "3L2": L2, "4T2": v1, "5L3": L3, "6T3": w1})\n', ""),
        # K1 can feed W1 from L3 while K2 is closed.
        (
            'K1.pin({"5L3": L3, "6T3": w1}).spare("1L1", "2T1", "3L2", "4T2")\n',
            " M1 keeps a supply when a pole of F1 opens, so the build can't tell what F1 carries.",
        ),
    ],
    ids=["a reversing contactor", "a contactor on one line"],
)
def test_a_note_names_a_motor_once_when_a_pole_feeds_one_winding_or_two(
    tmp_path: Path, beside: str, doubt: str
) -> None:
    devices = 'F1 = Breaker("F1", poles=3)\n' + PAIR + 'M1 = SixLead("M1", hp=10, fla=14)\n'
    ends = 'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": L2, "V2": L3, "W2": L1})\n'
    assert said(build(tmp_path, devices, REVERSE + beside + ends)) == [
        f"info: F1 states no rating. It feeds M1.{doubt} M1's full-load current is 14 A in NEC "
        "Table 430.250. The build sizes no breaker or fuse for a motor."
    ]


@pytest.mark.parametrize("turn", [lambda project: project, reverse], ids=["as written", "reversed"])
@pytest.mark.parametrize("star", [STAR, ""], ids=["star contactor", "no star contactor"])
def test_the_note_of_a_breaker_ahead_of_the_delta_contactor_gives_the_current_of_a_winding(
    tmp_path: Path, star: str, turn: Callable[[RecordedProject], RecordedProject]
) -> None:
    devices = PARTS.replace('"F3", poles=3, amps=12', '"F3", poles=3') + MOTOR
    if not star:
        devices = devices.replace('KS = Contactor("KS", hp=7.5).spare("coil")\n', "")
    built = ferrule.build(turn(record(tmp_path, devices, ROWS.replace(STAR, star))))
    (note,) = (f for f in built.findings if f.code == "rating-missing")
    assert note.message == (
        "F3 states no rating. It feeds M1. M1's full-load current is 14 A in NEC Table 430.250. "
        "In delta, each pole of F3 feeds one winding of M1, which carries 8.0829 A, 58% of the "
        "motor's 14 A. The build sizes no breaker or fuse for a motor."
    )
    assert note.hint == "size F3 for M1 by NEC 430.52, and write its rating with amps="


def test_a_motor_with_no_current_is_named_once_and_not_by_its_winding(tmp_path: Path) -> None:
    built = build(tmp_path, SOFT.format(10) + 'M1 = SixLead("M1", hp=10)', INSIDE)
    assert said(built) == [
        "info: M1 states no nameplate current, so the build did not check the rating of S1 against it"
    ]


# ── Wires that are a delta, and wires that are none ─────────────────────


@pytest.mark.parametrize("phases", ["b, c, a", "c, a, b"])
def test_both_directions_of_a_delta_count(tmp_path: Path, phases: str) -> None:
    rows = ROWS.replace("b, c, a", phases)
    assert said(build(tmp_path, PARTS + MOTOR, rows)) == []


def test_a_supply_with_no_voltage_and_other_labels_change_nothing(tmp_path: Path) -> None:
    devices = PARTS + MOTOR.replace("SixLead", "Numbered")
    leads = 'M1.pin({"1": u1, "2": v1, "3": w1, "4": u2, "5": v2, "6": w2})\n'
    path = Path(record(tmp_path, devices, ROWS.replace(LEADS, leads)).file or "")
    text = path.read_text(encoding="utf-8").replace('"L3", volts="480vac"', '"L3"')
    path.write_text(text, encoding="utf-8")
    assert said(ferrule.build(ferrule.record(path))) == []


WRONG = {
    "both ends of each winding on one line": ("b, c, a", "a, b, c"),
    "two lines swapped": ("b, c, a", "b, a, c"),
    "one winding turned round": ('"V1": v1', '"V1": v2'),
    "one end on another supply": ("power(b, c, a)", "power(G2, c, a)"),
    "ends on another supply": ("power(b, c, a)", "power(G2, G3, G1)"),
    "one end of a winding open": (', "W2": w2})', '}).spare("W2")'),
}


def _wrong(wrong: tuple[str, str]) -> str:
    """Return the rows of the starter with the mistake *wrong*."""
    rows = ROWS.replace(*wrong)
    if '"V1": v2' in rows:
        rows = rows.replace('"V2": v2', '"V2": v1')
    assert rows != ROWS
    return rows


@pytest.mark.parametrize("wrong", WRONG.values(), ids=WRONG)
def test_a_delta_with_a_mistake_counts_the_whole_motor(
    tmp_path: Path, wrong: tuple[str, str]
) -> None:
    rows = _wrong(wrong)
    found = said(build(tmp_path, PARTS + MOTOR, rows))
    for tag in ("KM", "KD"):
        assert f"error: {tag} is rated 7.5 hp, and it switches M1, which is 10 hp." in found
    assert "error: OL1 can be set to 10 A at most, below M1's nameplate current of 14 A" in found


def test_a_star_that_is_made_at_the_motor_counts_the_whole_motor(tmp_path: Path) -> None:
    devices = "".join(f"{x}\n" for x in PARTS.splitlines() if x[:2] in ("F1", "F2", "KM", "OL"))
    star = 'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": M1["V2"]}).pin("V2", M1["W2"])\n'
    built = build(tmp_path, devices + MOTOR, LINE + MAIN + star)
    assert said(built) == [
        "error: F2 carries 14 A for M1, over its rating of 12 A",
        "error: KM is rated 7.5 hp, and it switches M1, which is 10 hp.",
        "error: OL1 can be set to 10 A at most, below M1's nameplate current of 14 A",
    ]


HEATERS = "".join(f'H{i} = Heater("H{i}", fla={WINDING})\n' for i in (1, 2, 3))
HEATED = 'H1.pin({"1": u1, "2": u2})\nH2.pin({"1": v1, "2": v2})\nH3.pin({"1": w1, "2": w2})\n'
WAYS = {
    "a breaker for each contactor": ROWS,
    "the other direction": ROWS.replace("b, c, a", "c, a, b"),
    "the breaker of the line in the way of the main contactor only": ROWS.replace(
        "power(b, c, a)", "power(L2, L3, L1)"
    ),
    "the delta contactor on the starts": ROWS.replace(
        LEADS, 'M1.pin({"U1": u2, "V1": v2, "W1": w2, "U2": u1, "V2": v1, "W2": w1})\n'
    ),
}


@pytest.mark.parametrize("rows", WAYS.values(), ids=WAYS)
def test_a_motor_in_delta_puts_the_current_of_three_heaters_through_each_breaker(
    tmp_path: Path, rows: str
) -> None:
    # A heater has two pins and no pairs, so this is a second way to work out the same currents.
    motor = carried(build(tmp_path, PARTS + MOTOR, rows))
    leads = next(x for x in rows.splitlines() if x.startswith("M1.pin"))
    heaters = carried(build(tmp_path, PARTS + HEATERS, rows.replace(leads, HEATED.strip())))
    assert motor.keys() == heaters.keys()
    for tag, amps in motor.items():
        assert amps == pytest.approx(heaters[tag], abs=1e-3)


# ── Each starter with each thing that a motor states ────────────────────

SIX = 'M1 = SixLead("M1"{})\n'
JOINED = 'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": v1, "V2": w1, "W2": u1})\n'
TURNED = ROWS.replace(
    LEADS, 'M1.pin({"U1": u2, "V1": v2, "W1": w2, "U2": u1, "V2": v1, "W2": w1})\n'
)
BYPASS = (
    'K1 = SoftStarter("K1", amps=20).spare("ST", "Run").pin({"A1": P, "A2": N})\n'
    + PAIR.splitlines(keepends=True)[1]
)


def ahead(second: str, rows: str = ROWS) -> str:
    """Return *rows* behind K1, and behind K2 from the lines *second*."""
    return (
        "with power(L1, L2, L3):\n    with wire(K1) as (x, y, z): ...\n"
        f"with power({second}): feed(K2.poles)\n"
        'K2.pin({"2T1": x, "4T2": y, "6T3": z})\n'
    ) + rows.replace("power(L1, L2, L3)", "power(x, y, z)")


# Each starter: whether the poles of KM, KD and OL1 feed one winding each, the devices and the rows.
STARTERS = {
    "star-delta": (True, SIX, ROWS),
    "a reversing pair ahead": (True, PAIR + SIX, ahead("L3, L2, L1")),
    "a reversing pair ahead, and the delta contactor on the starts": (
        True,
        PAIR + SIX,
        ahead("L3, L2, L1", TURNED),
    ),
    "two main contactors side by side": (True, PAIR + SIX, ahead("L1, L2, L3")),
    "a soft starter with a bypass ahead": (True, BYPASS + SIX, ahead("L1, L2, L3")),
    "two supplies ahead of a reversing pair": (
        True,
        PAIR + PAIR.replace("K1", "K3").replace("K2", "K4") + SIX,
        "with power(L1, L2, L3):\n    with wire(K3) as (d, e, f): ...\n"
        "with power(G1, G2, G3): feed(K4.poles)\n"
        'K4.pin({"2T1": d, "4T2": e, "6T3": f})\n'
        + ahead("L3, L2, L1").replace("L1, L2, L3", "d, e, f").replace("L3, L2, L1", "f, e, d"),
    ),
    "two contactors for the delta": (
        True,
        PAIR + SIX,
        ROWS.replace(
            "wire(F3, KD)",
            "wire(F3, K1) as (x, y, z): ...\n"
            'with power(F3["2"], F3["4"], F3["6"]): feed(K2.poles)\n'
            'K2.pin({"2T1": x, "4T2": y, "6T3": z})\n'
            "with power(x, y, z):\n    with wire(KD)",
        ),
    ),
    "a contactor inside a delta that is wired to the lines": (
        True,
        SIX,
        LINE + MAIN + LEADS.replace("u2", "b").replace("v2", "c").replace("w2", "a"),
    ),
    "a delta that is made at the motor": (False, SIX, LINE + MAIN + JOINED),
    "leads that no pair joins": (False, SIX.replace("SixLead", "Listed"), ROWS),
    "a motor with three leads": (
        False,
        'M1 = Motor("M1"{}).pin(Earth, PE)\n',
        LINE + MAIN.replace("as (u1, v1, w1): ...", ": load(M1)").replace(") :", "):"),
    ),
}
STATES = {"hp": ", hp=10", "fla": ", fla=14", "both": ", hp=10, fla=14", "nothing": ""}


@pytest.mark.parametrize(
    ("starter", "stated", "rated", "backward"),
    cross(STARTERS, STATES, {"rated": True, "unrated": False}, {"forward": False, "back": True}),
)
def test_each_starter_reads_what_the_motor_states(
    tmp_path: Path, starter: tuple[bool, str, str], stated: str, rated: bool, backward: bool
) -> None:
    winding, devices, rows = starter
    parts = PARTS if rated else PARTS.replace(", hp=7.5", "").replace(", amps=(7, 10)", "")
    if not rated:
        # The build writes no note beside an error, so the breakers are large enough for the motor.
        parts = parts.replace("amps=12", "amps=20")
    # A device that no row uses has findings of its own.
    parts = "".join(f"{x}\n" for x in parts.splitlines() if x and x.split()[0] in rows)
    tags = [x for x in ("KM", "KD", "OL1") if x in rows]
    project = record(tmp_path, parts + devices.replace("{}", stated), rows)
    built = ferrule.build(reverse(project) if backward else project)
    of = {
        tag: [f for f in built.findings if f.code in CHECKS and f.message.startswith(f"{tag} ")]
        for tag in tags
    }
    # A drawing that is wrong elsewhere would hide what this test looks for.
    assert {f.code for f in built.errors} <= {*CHECKS}
    text = {tag: " ".join(f"{f.message} {f.hint}" for f in each) for tag, each in of.items()}
    hp, fla = "hp=" in stated, "fla=" in stated
    if rated:
        # 7.5 hp and 10 A are enough for a winding, and not for the whole motor.
        for tag in tags:
            code, known = ("overload-range", fla) if tag == "OL1" else ("contactor-hp", hp)
            assert [f.code for f in of[tag]] == ([code] if known and not winding else []), tag
        unchecked = {f.code for f in built.findings if f.code.endswith("-unchecked")}
        assert ("contactor-unchecked" in unchecked, "overload-unchecked" in unchecked) == (
            not hp,
            not fla,
        )
    else:
        for tag in tags:
            size = f"rated {'5.774' if winding else '10'} hp"
            if tag == "OL1":
                size = f"holds {'8.083' if winding else '14'} A"
            known = fla if tag == "OL1" else hp
            assert ("In delta" in text[tag]) == (winding and known), tag
            assert (size in text[tag]) == known, tag
    amps = carried(built)
    for tag in amps.keys() - {"F1"}:
        assert amps[tag] == [round(WINDING if winding else 14, 4) if fla else 0] * 3, tag


TWO_FEEDS = [name for name in STARTERS if "ahead" in name or "side by side" in name]


@pytest.mark.parametrize("backward", [False, True], ids=["forward", "back"])
@pytest.mark.parametrize("name", TWO_FEEDS)
def test_two_feeds_ahead_of_a_starter_change_nothing(
    tmp_path: Path, name: str, backward: bool
) -> None:
    _, devices, rows = STARTERS[name]
    project = record(tmp_path, PARTS + devices.replace("{}", STATES["both"]), rows)
    built = ferrule.build(reverse(project) if backward else project)
    assert built.errors == []
    assert said(built) == []
    winding = [round(WINDING, 4)] * 3
    assert carried(built) == {"F1": [14] * 3, "F2": winding, "F3": winding}


MORE = PAIR.replace("K1", "K3").replace("K2", "K4")
SOFT_BYPASS = 'S1 = SoftStarter("S1", amps=200).spare("ST", "Run").pin({"A1": P, "A2": N})\n'
STAGE = ahead("d, e, f", "").replace("L1, L2, L3", "d, e, f")
# The devices and the rows of what feeds the bus x, y, z of several starters.
BUSES = {
    "one contactor": (PAIR.splitlines(keepends=True)[0], ahead("", "").split("with power()")[0]),
    "two contactors side by side": (PAIR, ahead("L1, L2, L3", "")),
    "a reversing pair": (PAIR, ahead("L3, L2, L1", "")),
    "a soft starter with a bypass behind a reversing pair": (
        PAIR + SOFT_BYPASS + MORE.splitlines(keepends=True)[0],
        ahead("L3, L2, L1", "").replace("x", "d").replace("y", "e").replace("z", "f")
        + STAGE.replace("K1", "S1").replace("K2", "K3"),
    ),
    "a reversing pair behind two supplies": (
        PAIR + MORE,
        STARTERS["two supplies ahead of a reversing pair"][2].replace(
            ROWS.replace("power(L1, L2, L3)", "power(x, y, z)"), ""
        ),
    ),
}


def many(count: int, bus: str) -> tuple[str, str]:
    """Return the devices and the rows of *count* starters behind the *bus* of `BUSES`."""
    devices, rows = BUSES[bus]
    devices = devices.replace("hp=20", "hp=200")
    # Each starter has devices and points of its own, such as F1x0 and u1x0.
    own = re.compile(r"\b(F[1-3]|K[MDS]|OL1|M1|[abc]|[uvw][12])\b")
    one = ROWS.replace("power(L1, L2, L3)", "power(x, y, z)")
    for i in range(count):
        devices += own.sub(rf"\1x{i}", PARTS + MOTOR)
        rows += own.sub(rf"\1x{i}", one)
    return devices, rows


def reversing(count: int, bus: str) -> tuple[str, str]:
    """Return the devices and the rows of *count* reversing starters behind the *bus* of `BUSES`."""
    devices, rows = BUSES[bus]
    devices = devices.replace("hp=20", "hp=200")
    for i in range(count):
        devices += f'T{i} = Motor("T{i}", hp=10, fla=14, volts="480vac").pin(Earth, PE)\n'
        devices += f'F{i} = Breaker("F{i}", poles=3, amps=20)\n'
        devices += re.sub(r"K([12])", rf"R\1x{i}", PAIR)
        rows += (
            f"with power(x, y, z):\n    with wire(F{i}) as (a{i}, b{i}, c{i}): ...\n"
            f"with power(a{i}, b{i}, c{i}):\n    with wire(R1x{i}): load(T{i})\n"
            f"with power(c{i}, b{i}, a{i}): feed(R2x{i}.poles)\n"
            + "".join(f'R2x{i}.pin("{a}", R1x{i}["{a}"])\n' for a in ("2T1", "4T2", "6T3"))
        )
    return devices, rows


@pytest.mark.parametrize(
    ("count", "bus"), [(6 if bus == "one contactor" else 4, bus) for bus in BUSES]
)
def test_many_starters_on_one_bus_keep_their_shares(tmp_path: Path, count: int, bus: str) -> None:
    built = build(tmp_path, *many(count, bus))
    assert built.errors == []
    assert said(built) == []
    assert {x.device[:2]: [round(y.amps, 4) for y in x.poles] for x in built.protections} == {
        "F1": [14] * 3,
        "F2": [round(WINDING, 4)] * 3,
        "F3": [round(WINDING, 4)] * 3,
    }


@pytest.mark.parametrize(
    ("starters", "bus", "counts"),
    [
        (many, "a reversing pair", (2, 4, 7)),
        (many, "a soft starter with a bypass behind a reversing pair", (2, 4, 6)),
        (many, "a reversing pair behind two supplies", (2, 4, 6)),
        (reversing, "a reversing pair", (3, 6, 10)),
    ],
)
def test_the_steps_of_the_build_grow_slowly_with_the_number_of_starters(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    starters: Callable[[int, str], tuple[str, str]],
    bus: str,
    counts: tuple[int, ...],
) -> None:
    # Each step of a walk asks for the places in one state of the contacts.
    steps = 0
    places = currents.Net.places

    def counted(net: currents.Net, throws: currents.Throws) -> currents.Places:
        nonlocal steps
        steps += 1
        return places(net, throws)

    monkeypatch.setattr(currents.Net, "places", counted)
    found = {}
    for count in counts:
        steps = 0
        assert build(tmp_path, *starters(count, bus)).errors == []
        found[count] = steps
    # Each pole looks at each starter, and for each load of it at the others again.
    for count, steps in found.items():
        assert steps < 2 * (count / counts[0]) ** 3 * found[counts[0]], found


# ── Too many contactors to try each state ───────────────────────────────


def warned(built: BuiltProject) -> dict[tuple[str, str], int]:
    """Return how many findings of each code and level *built* has, without the infos.

    `screw-full` is left out, because all the starters start at the screws of one contactor.
    """
    found = (f for f in built.findings if f.level != "info" and f.code != "screw-full")
    return dict(Counter((f.code, f.level) for f in found))


def about(built: BuiltProject, start: str) -> list[Finding]:
    """Return each finding of *built* whose message starts with *start*."""
    return [f for f in built.findings if f.message.startswith(start)]


FM = 'FM = Breaker("FM", poles=3, amps=1000)'
UNSETTLED = (
    "so many contactors, relays and switches are wired together around M1x0 that the build did not "
    "work out whether its windings are in delta. It counts the whole current of the motor. In delta, "
    "a pole that feeds one winding carries 58% of that. "
)


def test_too_many_starters_behind_one_contactor_get_warnings(tmp_path: Path) -> None:
    # The star and the delta contactors make 15 contactors in one block with K1.
    built = build(tmp_path, *many(7, "one contactor"))
    # F2, F3, KM, KD and OL1 of each starter are sized for a winding. The build counts the motor.
    assert warned(built) == {
        ("protection-current", "warning"): 14,
        ("contactor-hp", "warning"): 14,
        ("overload-range", "warning"): 7,
    }
    for start in ("F2x0 may carry", "KDx0 is rated", "OL1x0 can be set"):
        (found,) = about(built, start)
        assert found.hint.startswith(UNSETTLED)


def test_a_breaker_with_too_many_starters_gets_an_error_only_for_other_loads(
    tmp_path: Path,
) -> None:
    devices, rows = many(7, "one contactor")
    devices = devices.replace('"F1x0", poles=3, amps=20', '"F1x0", poles=3, amps=10')
    (found,) = about(build(tmp_path, devices, rows), "F1x0 may carry")
    assert (found.level, found.message) == (
        "warning",
        "F1x0 may carry 14 A for M1x0, over its rating of 10 A",
    )
    assert found.hint.startswith(UNSETTLED)
    # The heater is over the rating without the motor.
    devices += 'HT1 = Heater("HT1", fla=30)\n'
    rows += "with power(ax0, bx0): load(HT1)\n"
    (found,) = about(build(tmp_path, devices, rows), "F1x0 may carry")
    assert found.level == "error"
    assert found.hint.startswith("F1x0 carries 30 A for HT1 alone, so ")


@pytest.mark.parametrize(
    ("part", "size", "level"),
    [
        # K1 feeds 70 hp, which is 40.4 hp when each motor counts as one winding.
        ('K1 = Contactor("K1", hp={})', 60, "warning"),
        ('K1 = Contactor("K1", hp={})', 40, "error"),
        ('KMx0 = Contactor("KMx0", hp={})', 7.5, "warning"),
        ('KMx0 = Contactor("KMx0", hp={})', 1, "error"),
        # A winding carries 8.08 A.
        ('OL1x0 = Overload("OL1x0", amps=(2.5, {}))', 8.1, "warning"),
        ('OL1x0 = Overload("OL1x0", amps=(2.5, {}))', 4, "error"),
    ],
)
def test_a_part_that_is_too_small_for_one_winding_of_each_motor_stays_an_error(
    tmp_path: Path, part: str, size: float, level: str
) -> None:
    devices, rows = many(7, "one contactor")
    name = part.split(" ")[0]
    old = next(x for x in devices.splitlines() if x.startswith(f"{name} = "))
    devices = devices.replace(old, part.format(size) + old[old.index(").spare") + 1 :])
    built = build(tmp_path, devices, rows)
    (found,) = [f for x in ("is rated", "can be set") for f in about(built, f"{name} {x}")]
    assert found.level == level
    assert ("windings are in delta" in found.hint) == (level == "warning")
    if (name, level) == ("K1", "warning"):
        assert "around M1x0, M1x1, M1x2, M1x3, M1x4, M1x5 and M1x6 that" in found.hint


def test_another_motor_that_is_too_large_for_a_contactor_is_an_error(tmp_path: Path) -> None:
    devices, rows = many(7, "one contactor")
    devices = devices.replace('"K1", hp=200', '"K1", hp=50')
    devices += 'MX = Motor("MX", hp=60, fla=77, volts="480vac").pin(Earth, PE)\n'
    built = build(tmp_path, devices, rows + "with power(x, y, z): load(MX)\n")
    (found,) = about(built, "K1 is rated 50 hp")
    assert (found.level, found.hint) == ("error", "use a K1 rated 130 hp or more")


@pytest.mark.parametrize("part", ["Breaker", "SoftStarter"])
def test_a_load_with_no_current_beside_too_many_starters_gets_no_warning(
    tmp_path: Path, part: str
) -> None:
    devices, rows = many(7, "one contactor")
    extra = ", poles=3, amps=5)" if part == "Breaker" else ', amps=5).spare("A1", "A2", "ST")'
    devices += f'F9 = {part}("F9"{extra}\n'
    devices += 'MN = Motor("MN", hp=2, volts="480vac").pin(Earth, PE)\n'
    rows += "with power(x, y, z):\n    with wire(F9): load(MN)\n"
    built = build(tmp_path, devices, rows)
    assert not about(built, "F9 may carry") + about(built, "F9 carries")


@pytest.mark.parametrize("count", [12, 40])
def test_a_star_delta_starter_beside_ordinary_motors_keeps_its_shares(
    tmp_path: Path, count: int
) -> None:
    # Closing the contactor of an ordinary motor can short nothing, so it adds no states.
    devices, rows = many(1, "one contactor")
    devices = devices.replace('K1 = Contactor("K1", hp=200).spare("coil")', FM)
    for i in range(count):
        devices += f'T{i} = Motor("T{i}", hp=10, fla=14, volts="480vac").pin(Earth, PE)\n'
        devices += f'Q{i} = Breaker("Q{i}", poles=3, amps=20)\n'
        devices += f'KQ{i} = Contactor("KQ{i}", hp=10).spare("coil")\n'
        rows += f"with power(x, y, z):\n    with wire(Q{i}, KQ{i}): load(T{i})\n"
    built = build(tmp_path, devices, rows.replace("K1", "FM"))
    assert warned(built) == {}
    assert carried(built)["FM"] == [14 * (count + 1)] * 3
    assert carried(built)["F2x0"] == [round(WINDING, 4)] * 3


@pytest.mark.parametrize("count", [7, 12])
def test_reversing_starters_behind_one_contactor_get_no_current_finding(
    tmp_path: Path, count: int
) -> None:
    # 7 starters and the contactor ahead of them have 15 contactors in one block.
    built = build(tmp_path, *reversing(count, "one contactor"))
    assert warned(built) == {("contactors-both-on", "warning"): count}


SWITCHED = "".join(f'CR{i} = ControlRelay("CR{i}").spare("coil")\n' for i in range(70))
HORN = 'F9 = Breaker("F9", poles=1, amps=5)\nH9 = Heater("H9", fla=1)\n' + SWITCHED
# 70 relay contacts in parallel can each turn on the horn H9, so its point has 70 states.
HORN_ROWS = (
    "with power(L1):\n    with wire(F9) as h: ...\n"
    "with power(h):\n    with wire(CR0.contact) as j: ...\n"
    + "".join(f'with power(h): feed(CR{i}.contact)\nCR{i}.pin("14", j)\n' for i in range(1, 70))
    + 'H9.pin({"1": j, "2": L2})\n'
)
OPEN_END = (
    'F8 = Breaker("F8", poles=1, amps=5)\nH8 = Heater("H8", fla=9)\n'
    'CR98 = ControlRelay("CR98").spare("coil")\nCR99 = ControlRelay("CR99").spare("coil")\n',
    "with power(L1):\n    with wire(F8) as k: ...\n"
    'H8.pin({"1": k, "2": CR98["13"]})\nCR98.pin("14", CR99["13"])\nCR99.spare("14")\n',
)


def test_a_point_with_too_many_states_changes_nothing_elsewhere(tmp_path: Path) -> None:
    built = build(tmp_path, PARTS + MOTOR + HORN, ROWS + HORN_ROWS)
    assert said(built) == []
    winding = [round(WINDING, 4)] * 3
    assert carried(built) == {"F1": [14] * 3, "F2": winding, "F3": winding, "F9": [1]}


def test_a_load_with_an_open_end_counts_beside_a_point_with_too_many_states(tmp_path: Path) -> None:
    devices, rows = OPEN_END
    built = build(tmp_path, devices + HORN, rows + HORN_ROWS)
    assert said(built) == ["warning: F8 may carry 9 A for H8, over its rating of 5 A"]


def poles(project: RecordedProject) -> tuple[Model, list[PoleKey]]:
    """Return the model of *project* and each pole of its devices."""
    model = resolve(project, collect(project), read_lock(None))
    return model, [key for rec in model.project.devices for key in poles_of(rec, rec.parts)]


def each_pole(project: RecordedProject) -> dict[tuple[str, str, int], currents.Carries]:
    """Return what each pole of each device in *project* may carry, by the tag of the device."""
    model, found = poles(project)
    return {(pole.rec.tag, *pole[1:]): currents.pole_current(model, pole) for pole in found}


# The drawings of this file: the devices and the rows.
DRAWINGS = {
    name: (PARTS + x.replace("{}", STATES["both"]), y) for name, (_, x, y) in STARTERS.items()
}
DRAWINGS |= {name: (PARTS + MOTOR, _wrong(wrong)) for name, wrong in WRONG.items()}
DRAWINGS |= {f"two starters behind {bus}": many(2, bus) for bus in BUSES}
DRAWINGS["two motors in phase and out of phase"] = (
    SOFT.format(10) + 'M1 = SixLead("M1", fla=15)\nM2 = Motor("M2", fla=9).pin(Earth, PE)\n',
    INSIDE + "with power(u1, v1, w1): load(M2)\n",
)
DRAWINGS["a load with an open end"] = OPEN_END


LIMITS = {str(x): x for x in (1, 2, 9, 40, 200)}


@pytest.mark.parametrize(("name", "limit"), cross({x: x for x in DRAWINGS}, LIMITS))
def test_a_limit_never_lowers_a_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, limit: int
) -> None:
    full = each_pole(record(tmp_path, *DRAWINGS[name]))
    monkeypatch.setattr(currents, "STATES", limit)
    few = each_pole(record(tmp_path, *DRAWINGS[name]))
    back = each_pole(reverse(record(tmp_path, *DRAWINGS[name])))
    for pole, carries in few.items():
        assert carries.most.amps >= full[pole].most.amps - 1e-6, pole
        assert carries.sure.amps <= full[pole].sure.amps + 1e-6, pole
        # The order of the file decides nothing, also at a limit.
        assert carries.most.amps == pytest.approx(back[pole].most.amps), pole
        assert carries.sure.amps == pytest.approx(back[pole].sure.amps), pole


def test_the_build_works_out_the_feeds_of_each_pole_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each contactor asks about each motor, so a second walk for each question makes a panel with
    # many starters slow.
    seen: list[currents.Link] = []
    feeds = currents._find_feeds
    monkeypatch.setattr(
        currents, "_find_feeds", lambda net, link: seen.append(link) or feeds(net, link)
    )
    assert said(build(tmp_path, PARTS + MOTOR, ROWS)) == []
    assert len(seen) == len({id(x) for x in seen}) > 0


# ── The notation ────────────────────────────────────────────────────────


def test_a_load_with_paired_leads_lists_the_starts_first() -> None:
    load = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), confirmed=False)
    assert load.pin_names == ("U1", "V1", "W1", "U2", "V2", "W2")
    assert [(a.name, b.name) for a, b in load.windings] == [
        ("U1", "U2"),
        ("V1", "V2"),
        ("W1", "W2"),
    ]
    assert not any(pin.confirmed for pin in load.pins)
    assert Load("A1", Return("A2")).windings == ()
    assert Load(("A1", Return("A2"))).returns == ("A2",)


def test_a_lead_can_end_one_winding_and_start_the_next() -> None:
    assert Load(("U", "V"), ("V", "W"), ("W", "U")).pin_names == ("U", "V", "W")


def test_a_copy_of_a_load_with_other_pins_keeps_its_pairs() -> None:
    load = Load(("U1", "U2")).with_pins(lambda pin: Pin(pin.name.lower()))
    assert [(a.name, b.name) for a, b in load.windings] == [("u1", "u2")]


@pytest.mark.parametrize("pins", [(("U1", "U2"), "V1"), (("U1",),), (("U1", "U2", "U3"),)])
def test_a_winding_that_is_no_pair_raises(pins: tuple) -> None:
    with pytest.raises(TypeError, match="write each winding as a pair of pins"):
        Load(*pins)


def test_a_winding_with_something_else_than_a_pin_raises() -> None:
    with pytest.raises(TypeError, match=r"Load\(\) accepts pin names, not 5"):
        Load(("U1", 5))  # ty: ignore[invalid-argument-type]
