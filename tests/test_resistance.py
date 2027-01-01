"""A part that resists, such as a resistor or a capacitor: what it changes in the answers of a build.

It passes current, its voltage drop is unknown, and it never shorts anything. So it hides no
finding about another part, and it causes no false one. Each test builds a drawing without the
part and with it, and compares the currents and the findings.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from crossed import cross
from test_build import build_text

from ferrule import BuiltProject
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Group, Input, Load, Resistance, Source, Through
from ferrule.quantities import Amps


class Shunt(Device):
    takes = {"volts": ("volts", "element")}
    element = Resistance("1", "2", symbol="resistor")


class Card(Device):
    ai1 = Input("AI1", signal="0..10ma")


class Outputs(Device):
    a, b = Through("V", "A"), Through("V", "B")
    outs = Group("a", "b", common="V", per_point=Amps(0.5), per_common=Amps(1))


class Pole(Device):
    takes = {"amps": ("rating", "out")}
    out = Contact(no=("1", "2"), solid_state=True)


class Bank3(Device):
    elements = Resistance(("1", "2"), ("3", "4"), ("5", "6"), symbol="resistor")


class Chopper(Device):
    brake = Source("B1")
    chopper = Load("B2")


class Oven(Device):
    takes = {"va": ("draw", "heater"), "volts": ("volts", "heater")}
    heater = Load("T1", "T2", "T3")


L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    P, N = Rail.supply("P", neutral="N", volts="120vac")
    H, HN = Rail.supply("H", neutral="HN", volts="120vac")
    DC, M = Rail.supply("DC", "M", volts="24vdc")
    TB = Strip("TB", T=Terminals(6, wires=8))
"""
KINDS = {"resistor": "Resistor", "capacitor": "Capacitor", "own class": "Shunt"}
VALVE = 'SV1 = SolenoidValve("SV1", volts="120vac", va=600)\nF1 = Fuse("F1", amps=1)\n'
TO_VALVE = "with power(P, ret=N), wire(F1, LS1.no) as X: load(SV1)\n"
OVERLOAD = "F1 carries 5 A for SV1, over its rating of 1 A"


def build(tmp_path: Path, declared: str, rows: str) -> BuiltProject:
    """Build a drawing with the lines of *declared* in its panel and those of *rows* on its sheet.

    The panel also has each limit switch, LS1 and LS2, that one of them names.
    """
    switches = [x for x in ("LS1", "LS2") if x in declared + rows]
    lines = [f'    {x} = LimitSwitch("{x}")' for x in switches]
    lines += [f"    {line}" for line in declared.splitlines()]
    lines += ['with Sheet("S"):', *(f"    {line}" for line in rows.splitlines())]
    return build_text(tmp_path, HEAD + "\n".join(lines) + "\n", "panel.py")[1]


def told(built: BuiltProject) -> list[Finding]:
    """Return each error and warning but `screw-full`, because a part adds a wire to a screw."""
    return [f for f in built.findings if f.level != "info" and f.code != "screw-full"]


def said(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the message of each finding of `told`."""
    return sorted((f.code, f.message) for f in told(built))


def levels(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the level of each finding of `told`."""
    return sorted((f.code, f.level) for f in told(built))


def amps(built: BuiltProject) -> dict[str, list[float]]:
    """Return the current of each protective pole, each output of a card and its common, and each supply."""
    found = {x.device: [pole.amps for pole in x.poles] for x in built.protections}
    for group in built.groups:
        if group.common is not None:
            found[group.device] = [x.amps for x in (*group.currents, group.common)]
    return found | {x.device: [x.total] for x in built.supplies}


# ── a part across a load or a supply ────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_a_bleeder_across_a_load_leaves_the_overload_of_the_fuse(tmp_path: Path, kind: str) -> None:
    without = build(tmp_path, VALVE, TO_VALVE)
    assert said(without) == [("protection-current", OVERLOAD)]
    declared = f'{VALVE}R1 = {kind}("R1").pin("2", N)'
    built = build(tmp_path, declared, TO_VALVE + "with power(X): feed(R1)")
    assert said(built) == said(without)
    assert amps(built) == amps(without) == {"F1": [5]}
    ((pole,),) = (x.poles for x in built.protections)
    assert [text.partition(".")[0] for text in pole.uncounted] == ["R1"]


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_a_part_between_two_leads_of_a_motor_leaves_its_current(tmp_path: Path, kind: str) -> None:
    declared = """\
CB1 = Breaker("CB1", poles=3, amps=10)
K1 = Contactor("K1").spare("coil")
M1 = Motor("M1", volts="480vac", fla=30).pin(Earth, PE)
"""
    row = "with power(L1, L2, L3), wire(CB1, K1): load(M1)"
    without = build(tmp_path, declared, row)
    assert said(without) == [
        ("protection-current", "CB1 carries 30 A for M1, over its rating of 10 A")
    ]
    more = f'R1 = {kind}("R1").pin({{"1": M1["T1"], "2": M1["T2"]}})'
    built = build(tmp_path, declared + more, row)
    assert said(built) == said(without)
    assert amps(built) == amps(without) == {"CB1": [30, 30, 30]}


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_a_part_straight_across_a_supply_is_a_load_of_unknown_current(
    tmp_path: Path, kind: str
) -> None:
    declared = f'F1 = Fuse("F1", amps=1)\nR1 = {kind}("R1").pin("2", N)'
    built = build(tmp_path, declared, "with power(P), wire(F1): feed(R1)")
    assert said(built) == []
    ((pole,),) = (x.poles for x in built.protections)
    assert pole.amps == 0
    (left,) = pole.uncounted
    assert left.startswith("R1.") and left.endswith(": states no draw")


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
def test_a_short_past_the_part_names_the_contacts_that_make_it(tmp_path: Path, kind: str) -> None:
    rows = TO_VALVE + "with power(X): feed(LS2.no)\n"
    declared = VALVE.replace("amps=1", "amps=10")
    pinned = 'LS2.pin("14", N)\n'
    found = [
        (
            "short-when-closed",
            "LS1.no and LS2.no closed together short P to N, with no load between.",
        )
    ]
    assert said(build(tmp_path, declared + pinned, rows)) == found
    more = f'R1 = {kind}("R1").pin("2", N)'
    assert (
        said(build(tmp_path, declared + pinned + more, rows + "with power(X): feed(R1)")) == found
    )


def test_a_part_across_a_load_leaves_the_same_line_on_two_leads_an_error(tmp_path: Path) -> None:
    declared = 'M1 = Motor("M1", volts="480vac", fla=3).pin(Earth, PE)\n'
    row = "with power(L1, L1, L3): load(M1)"
    found = [("same-supply", "M1 has L1 on both T1 and T2")]
    assert said(build(tmp_path, declared, row)) == found
    more = 'R1 = Resistor("R1").pin({"1": M1["T1"], "2": M1["T3"]})'
    assert said(build(tmp_path, declared + more, row)) == found


def test_a_part_from_a_lead_to_the_neutral_adds_no_voltage_to_the_load(tmp_path: Path) -> None:
    """The neutral reaches the lead only through the part, and L1 reaches it through a contact."""
    declared = """\
with Location("Wye"):
    A1, A2, A3, AN = Rail.supply("A1", "A2", "A3", neutral="AN", volts="480y/277vac")
F1 = Fuse("F1", amps=5)
HTR1 = HeatingElement("HTR1", volts="480vac", watts=4800)
"""
    rows = "with power(A1, ret=A2), wire(F1, LS1.no) as X: load(HTR1)\n"
    without = build(tmp_path, declared, rows)
    assert said(without) == [
        ("protection-current", "F1 carries 10 A for HTR1, over its rating of 5 A")
    ]
    built = build(
        tmp_path, f'{declared}R1 = Resistor("R1").pin("2", AN)', rows + "with power(X): feed(R1)"
    )
    assert said(built) == said(without)
    assert amps(built) == amps(without)


# ── a part beside a contact, a fuse or an output ────────────────────────

BESIDE = {"a resistor": "R1", "a snubber": "And(R1, C1)"}
R1_C1 = '\nR1 = Resistor("R1")\nC1 = Capacitor("C1")'
TWO_VALVES = "".join(f'SV{n} = SolenoidValve("SV{n}", volts="120vac", va=84)\n' for n in (1, 2))
# The devices, the rows with BESIDE where the part goes, and the codes of the findings.
AROUND = {
    "an output that switches the return of two loads": (
        'CD1 = Outputs("CD1").spare("B")\n'
        'SV1 = SolenoidValve("SV1", volts="24vdc", ma=800)\n'
        'SV2 = SolenoidValve("SV2", volts="24vdc", ma=400)',
        "with power(M), wire(Or(CD1.a, BESIDE)) as B: ...\n"
        "with power(DC, ret=B): load(SV1)\nwith power(DC, ret=B): load(SV2)",
        ["common-current", "point-current"],
    ),
    "a fuse": (
        VALVE,
        "with power(P, ret=N), wire(Or(F1, BESIDE)): load(SV1)",
        ["protection-current"],
    ),
    "a solid-state pole": (
        VALVE.replace("amps=1", "amps=10") + 'Q1 = Pole("Q1", amps=1)',
        "with power(P, ret=N), wire(F1, Or(Q1, BESIDE)): load(SV1)",
        ["pole-current"],
    ),
    "the contacts of two loads that may not be on together": (
        TWO_VALVES + 'F1 = Fuse("F1", amps=1)',
        "with power(P), wire(F1) as X: ...\n"
        "with power(X, ret=N), wire(Or(LS1.no, BESIDE)): load(SV1)\n"
        "with power(X, ret=N), wire(LS2.no): load(SV2)",
        ["protection-current"],
    ),
    "one of two contacts that never close together": (
        TWO_VALVES + 'F1 = Fuse("F1", amps=1)\n'
        'CR1 = ControlRelay("CR1", contacts="NO NC").spare("coil")',
        "with power(P), wire(F1) as X: ...\n"
        "with power(X, ret=N), wire(Or(CR1.contact[1], BESIDE)): load(SV1)\n"
        "with power(X, ret=N), wire(CR1.contact[2].nc): load(SV2)",
        [],
    ),
    "the trip contact of an overload": (
        'OL1 = Overload("OL1").spare("97", "98", "2T1", "4T2", "6T3")\n'
        'K1 = Contactor("K1").mount(OL1).spare("1L1", "3L2", "5L3")',
        "with power(P, ret=N), wire(Or(OL1.trip.nc, BESIDE)): load(K1)",
        [],
    ),
}


@pytest.mark.parametrize("beside", BESIDE.values(), ids=BESIDE)
@pytest.mark.parametrize("name", AROUND)
def test_a_part_beside_another_changes_no_finding(tmp_path: Path, name: str, beside: str) -> None:
    declared, rows, codes = AROUND[name]
    without = build(tmp_path, declared, re.sub(r"Or\((.*?), BESIDE\)", r"\1", rows))
    assert [code for code, _ in said(without)] == codes
    more = R1_C1 if "C1" in beside else R1_C1.partition("\nC1")[0]
    built = build(tmp_path, declared + more, rows.replace("BESIDE", beside))
    assert said(built) == said(without)
    assert levels(built) == levels(without)
    assert amps(built) == amps(without)


def test_a_part_across_one_load_leaves_the_error_of_another_fuse(tmp_path: Path) -> None:
    declared = TWO_VALVES + 'F1, F2 = Fuse("F1", amps=0.5), Fuse("F2", amps=0.5)'
    rows = """\
with power(N), wire(LS2.no) as B: ...
with power(P, ret=B), wire(F1): load(SV1)
with power(P, ret=B), wire(F2, LS1.no): load(SV2)"""
    without = build(tmp_path, declared, rows)
    assert levels(without) == [("protection-current", "error")] * 2
    more = '\nR1 = Resistor("R1").pin({"1": SV2["1"], "2": SV2["2"]})'
    built = build(tmp_path, declared + more, rows)
    assert said(built) == said(without)
    assert levels(built) == levels(without)


# ── a part in series with a load ────────────────────────────────────────


def test_a_dropping_resistor_of_one_load_leaves_the_sum_of_a_fuse_an_error(tmp_path: Path) -> None:
    declared = """\
F1 = Fuse("F1", amps=1)
SV1 = SolenoidValve("SV1", volts="120vac", va=100)
PL1 = PilotLight("PL1", volts="6vac", ma=200)
R1 = Resistor("R1")"""
    rows = """\
with power(P), wire(F1) as X: ...
with power(X, ret=N): load(SV1)
with power(X, ret=N), wire(R1): load(PL1)"""
    built = build(tmp_path, declared, rows)
    message = "F1 carries 1.0333 A for PL1 and SV1, over its rating of 1 A"
    assert said(built) == [("protection-current", message)]
    assert levels(built) == [("protection-current", "error")]


@pytest.mark.parametrize("part", ["", ", wire(R1)"], ids=["without", "with"])
def test_a_load_behind_the_part_still_takes_current_away_in_a_neutral(
    tmp_path: Path, part: str
) -> None:
    """The loads are on two lines, so the neutral carries less than the larger one, 1.2 A."""
    declared = """\
A1, A2, A3, AN = Rail.supply("A1", "A2", "A3", neutral="AN", volts="208y/120vac")
Q1 = Pole("Q1", amps=1.1)
SV1 = SolenoidValve("SV1", volts="120vac", va=144)
SV2 = SolenoidValve("SV2", volts="120vac", va=108)
"""
    rows = f"""\
with power(AN), wire(Q1) as B: ...
with power(A1, ret=B): load(SV1)
with power(A2, ret=B){part}: load(SV2)"""
    built = build(tmp_path, declared + 'R1 = Resistor("R1")' * bool(part), rows)
    assert levels(built) == [("pole-current", "warning")]


@pytest.mark.parametrize("part", [False, True], ids=["without", "with"])
def test_a_part_across_one_load_leaves_the_error_with_a_shared_neutral(
    tmp_path: Path, part: bool
) -> None:
    """The path through the part to SV2 takes no sure current away from Q1."""
    declared = """\
A1, A2, A3, AN = Rail.supply("A1", "A2", "A3", neutral="AN", volts="208y/120vac")
Q1 = Pole("Q1", amps=0.5)
SV1 = SolenoidValve("SV1", volts="120vac", va=72)
SV2 = SolenoidValve("SV2", volts="120vac", va=24)
"""
    rows = """\
with power(AN), wire(LS1.no) as B: ...
with power(A1, ret=B), wire(Q1): load(SV1)
with power(A2, ret=B), wire(LS2.no): load(SV2)
"""
    if part:
        declared += 'R1 = Resistor("R1").pin("2", SV1["2"])'
        rows += 'with power(SV1["1"]): feed(R1)'
    assert ("pole-current", "error") in levels(build(tmp_path, declared, rows))


@pytest.mark.parametrize("part", [False, True], ids=["without", "with"])
def test_a_snubber_across_a_load_doesnt_turn_it_on_with_one_that_is_off_then(
    tmp_path: Path, part: bool
) -> None:
    """One contact feeds SV1 and the other SV2, so CD1 never carries the current of both."""
    declared = """\
CR1 = ControlRelay("CR1", contacts="NO NC").spare("coil")
CD1 = Outputs("CD1")
SV1 = SolenoidValve("SV1", volts="24vdc", ma=600)
SV2 = SolenoidValve("SV2", volts="24vdc", ma=600)
"""
    rows = """\
with power(M), wire(CD1.a) as B1: ...
with power(M), wire(CD1.b) as B2: ...
with power(DC, ret=B1), wire(CR1.contact[2].nc): load(SV1)
with power(DC, ret=B2), wire(CR1.contact[1]): load(SV2)
"""
    if part:
        declared += 'R1, C1 = Resistor("R1"), Capacitor("C1").pin("2", SV2["2"])'
        rows += 'with power(SV2["1"]), wire(R1): feed(C1)'
    assert "common-current" not in [code for code, _ in levels(build(tmp_path, declared, rows))]


@pytest.mark.parametrize("part", ["", ", R1"], ids=["without", "with"])
def test_two_fuses_side_by_side_ahead_of_the_part_share_the_current(
    tmp_path: Path, part: str
) -> None:
    declared = VALVE + 'F2 = Fuse("F2", amps=1)' + '\nR1 = Resistor("R1")' * bool(part)
    built = build(tmp_path, declared, f"with power(P, ret=N), wire(Or(F1, F2){part}): load(SV1)")
    assert levels(built) == [("protection-current", "warning")] * 2


def test_a_pole_in_series_with_a_part_beside_a_direct_way_counts_nothing(tmp_path: Path) -> None:
    """HIGH feeds the load past the resistor, so the build counts no current in LOW."""
    declared = VALVE + 'Q1 = Pole("Q1", amps=1)\nR1 = Resistor("R1")\n'
    declared += 'SS1 = Selector("SS1", positions="LOW HIGH", contacts="LOW HIGH")\n'
    rows = "with power(P, ret=N), wire(F1, Or(SS1.high, And(SS1.low, Q1, R1))): load(SV1)"
    assert levels(build(tmp_path, declared, rows)) == [("protection-current", "error")]


@pytest.mark.parametrize(
    "way", ["Or(K2, RB1)", "K1, Or(K2, RB1)", "Or(K2, And(K1, RB1))"], ids=["alone", "K1", "own K1"]
)
def test_a_starting_resistor_with_a_bypass_leaves_the_current(tmp_path: Path, way: str) -> None:
    """The contactor K2 closes around the bank once the motor runs."""

    def drawing(way: str) -> BuiltProject:
        declared = """\
CB1 = Breaker("CB1", poles=3, amps=10)
M1 = Motor("M1", volts="480vac", fla=30).pin(Earth, PE)
"""
        declared += 'RB1 = Bank3("RB1")\n' * ("RB1" in way)
        declared += "".join(
            f'{x} = Contactor("{x}").spare("coil")\n' for x in ("K1", "K2") if x in way
        )
        return build(tmp_path, declared, f"with power(L1, L2, L3), wire(CB1, {way}): load(M1)")

    without, built = drawing(re.sub(r"Or\(K2.*\)", "K2", way)), drawing(way)
    assert said(without) == [
        ("protection-current", "CB1 carries 30 A for M1, over its rating of 10 A")
    ]
    assert said(built) == said(without)
    assert levels(built) == levels(without)
    assert amps(built) == amps(without)


def test_a_braking_resistor_between_two_terminals_of_a_drive_has_no_finding(tmp_path: Path) -> None:
    built = build(
        tmp_path,
        'VFD1 = Chopper("VFD1")\nR1 = Resistor("R1")',
        "with power(VFD1.brake), wire(R1): load(VFD1.chopper)",
    )
    assert said(built) == []


# ── two parts ───────────────────────────────────────────────────────────

RELAY = """\
CR9 = ControlRelay("CR9", volts="24vdc", ma=800).spare("contact")
R1 = Resistor("R1")
C1 = Capacitor("C1").pin({"1": CR9["A1"], "2": CR9["A2"]})
"""


def test_a_relay_with_two_parts_leaves_the_error_of_a_fuse_elsewhere(tmp_path: Path) -> None:
    rows = "with power(DC, ret=M), wire(R1): load(CR9)"
    built = build(tmp_path, VALVE + RELAY, f"{TO_VALVE}{rows}")
    assert said(built) == [("protection-current", OVERLOAD)]
    assert levels(built) == [("protection-current", "error")]


@pytest.mark.parametrize("side", ["feed", "return"])
def test_a_part_across_a_load_behind_another_leaves_its_current(tmp_path: Path, side: str) -> None:
    """The load gets both its sources, whichever side the resistor in series is on."""
    rows = {
        "feed": "with power(M), wire(CD1.a) as B: ...\nwith power(DC, ret=B), wire(LS1.no, R1): load(CR9)",
        "return": "with power(M), wire(CD1.a, R1) as B: ...\nwith power(DC, ret=B): load(CR9)",
    }[side]
    built = build(tmp_path, f'CD1 = Outputs("CD1").spare("B")\n{RELAY}', rows)
    assert levels(built) == [("point-current", "error")]
    assert amps(built)["CD1"] == [0.8, 0, 0.8]


def test_the_load_on_a_divider_draws_through_the_resistor_ahead_of_it(tmp_path: Path) -> None:
    declared = f'{VALVE}R1, R2 = Resistor("R1").pin("2", N), Resistor("R2")'
    rows = "with power(P, ret=N), wire(F1, R2) as X: load(SV1)\nwith power(X): feed(R1)"
    built = build(tmp_path, declared, rows)
    assert said(built) == [("protection-current", OVERLOAD)]
    assert amps(built) == {"F1": [5]}


def test_a_part_with_a_pole_in_each_line_is_no_load_in_series(tmp_path: Path) -> None:
    declared = """\
CB1 = Breaker("CB1", poles=3, amps=10)
M1 = Motor("M1", volts="480vac", fla=3).pin(Earth, PE)
RB1 = Bank3("RB1")"""
    built = build(tmp_path, declared, "with power(L1, L2, L3), wire(CB1, RB1): load(M1)")
    assert said(built) == []
    ((*poles,),) = (x.poles for x in built.protections)
    assert [(pole.amps, pole.uncounted) for pole in poles] == [(3, ())] * 3


@pytest.mark.parametrize(("part", "level"), [("", "warning"), (", R1", "error")])
def test_a_right_voltage_past_the_part_leaves_the_wrong_one_an_error(
    tmp_path: Path, part: str, level: str
) -> None:
    """The lamp gets 24 V straight from DC. The build reads no voltage past the resistor."""
    declared = 'PL1 = PilotLight("PL1", volts="120vac")\n'
    declared += 'LS3, LS4 = LimitSwitch("LS3"), LimitSwitch("LS4")\n'
    declared += 'R1 = Resistor("R1")' * bool(part)
    rows = f"""\
with power(DC), wire(LS1.no): feed(TB[1])
with power(P), wire(LS2.no{part}): feed(TB[1])
with power(M), wire(LS3.no): feed(TB[2])
with power(N), wire(LS4.no): feed(TB[2])
with power(TB[1], ret=TB[2]): load(PL1)"""
    built = build(tmp_path, declared, rows)
    assert [x for x in levels(built) if x[0] == "volts-mismatch"] == [("volts-mismatch", level)]


@pytest.mark.parametrize("kind", KINDS.values(), ids=KINDS)
@pytest.mark.parametrize(
    ("volts", "draw", "current"),
    [('"6vac"', "ma=20", 0.02), ('"60vac"', "va=600", 10), ("None", "va=600", 5)],
    ids=["mA", "VA", "VA with no voltage of its own"],
)
def test_a_load_behind_the_part_draws_its_own_current_and_gets_no_mismatch(
    tmp_path: Path, kind: str, volts: str, draw: str, current: float
) -> None:
    """The build turns VA into amps at the voltage of the load, or at that of the supply if it states none."""
    declared = f"""\
F1 = Fuse("F1", amps=15)
SV1 = SolenoidValve("SV1", volts={volts}, {draw})
R1 = {kind}("R1")"""
    built = build(tmp_path, declared, "with power(P, ret=N), wire(F1, R1): load(SV1)")
    assert said(built) == []
    assert amps(built) == {"F1": [current]}
    ((pole,),) = (x.poles for x in built.protections)
    assert pole.uncounted == ()


@pytest.mark.parametrize("wrong", [False, True], ids=["right", "one line twice"])
@pytest.mark.parametrize("ahead", ["three", "one", "snubber", "contact", "bypass"])
def test_a_part_at_a_reversing_starter_gives_no_line_twice(
    tmp_path: Path, ahead: str, wrong: bool
) -> None:
    """Both contactors closed bring another line behind the part, and a load can still have one line twice."""
    declared = """\
CB1 = Breaker("CB1", poles=3, amps=40)
KF, KR = Contactor("KF").spare("coil"), Contactor("KR").spare("coil")
M1 = Motor("M1", volts="480vac", fla=3).pin(Earth, PE)
"""
    declared += {
        "three": 'RB1 = Bank3("RB1")',
        "one": 'R1 = Resistor("R1")',
        "snubber": 'R1 = Resistor("R1").pin({"1": M1["T1"], "2": M1["T3"]})',
        "contact": 'R1 = Resistor("R1").pin({"1": KF["1L1"], "2": KF["2T1"]})',
        "bypass": 'RB1 = Bank3("RB1")',
    }[ahead]
    lines = "L1, L1, L3" if wrong else "L1, L2, L3"
    rows = {
        "three": f"with power({lines}), wire(CB1, RB1) as (X, Y, Z): ...\n",
        "one": f"with power({lines}), wire(CB1) as (X, Y, W): ...\nwith power(W), wire(R1) as Z: ...\n",
    }.get(ahead, f"with power({lines}), wire(CB1) as (X, Y, Z): ...\n")
    way = "Or(KF, RB1)" if ahead == "bypass" else "KF"
    rows += f"with power(X, Y, Z), wire({way}): load(M1)"
    if ahead in ("three", "one"):
        rows += "\nwith power(Z, Y, X), wire(KR): load(M1)"
    found = [code for code, level in levels(build(tmp_path, declared, rows)) if level == "error"]
    assert ("same-supply" in found) == (wrong and ahead not in ("three", "one"))


def test_a_part_in_series_that_states_its_volts_is_no_load(tmp_path: Path) -> None:
    declared = f'{VALVE}R1 = Shunt("R1", volts="250vac")'
    built = build(tmp_path, declared, "with power(P, ret=N), wire(F1, R1): load(SV1)")
    assert said(built) == [("protection-current", OVERLOAD)]
    assert [x.device for x in built.loads] == ["SV1"]


def test_a_contact_beside_the_part_still_gives_the_load_a_known_voltage(tmp_path: Path) -> None:
    declared = 'SV1 = SolenoidValve("SV1", volts="24vac", va=6)\nR1 = Resistor("R1")'
    built = build(tmp_path, declared, "with power(P, ret=N), wire(Or(LS1.no, R1)): load(SV1)")
    assert [code for code, _ in said(built)] == ["volts-mismatch"]


def test_a_part_in_one_line_leaves_the_current_of_a_three_phase_load(tmp_path: Path) -> None:
    declared = """\
CB1 = Breaker("CB1", poles=3, amps=40)
H1 = Oven("H1", volts="480vac", va=20000)
R1 = Resistor("R1")"""
    rows = """\
with power(L1, L2, L3), wire(CB1) as (A, B, C): ...
with power(A), wire(R1) as D: ...
with power(D, B, C): load(H1)"""
    built = build(tmp_path, declared, rows)
    assert said(built) == []
    assert amps(built) == {"CB1": pytest.approx([20000 / 480 / 3**0.5] * 3)}


@pytest.mark.parametrize("more", ["", ", R1"], ids=["without", "with"])
def test_a_load_with_no_return_keeps_its_finding(tmp_path: Path, more: str) -> None:
    declared = 'SV1 = SolenoidValve("SV1")\n' + 'R1 = Resistor("R1")' * bool(more)
    built = build(tmp_path, declared, f"with power(P), wire(LS1.no{more}): load(SV1)")
    assert [code for code, _ in said(built)] == ["unconnected-pin"]


@pytest.mark.parametrize("more", ["", ", R1"], ids=["without", "with"])
def test_the_range_of_a_current_loop_is_compared_through_the_part(
    tmp_path: Path, more: str
) -> None:
    declared = 'PT1 = LoopTransmitter("PT1", signal="4..20ma")\nAI = Card("AI")\n'
    declared += 'R1 = Resistor("R1")' * bool(more)
    built = build(tmp_path, declared, f"with power(DC), wire(PT1{more}): sense(AI.ai1)")
    assert [code for code, _ in said(built)] == ["signal-mismatch"]


# ── rows that meet ──────────────────────────────────────────────────────


def test_the_part_between_two_motor_leads_leaves_a_reversing_starter_as_it_is(
    tmp_path: Path,
) -> None:
    declared = """\
KF, KR = (Contactor(f"K{x}").spare("coil") for x in "FR")
M1 = Motor("M1", volts="480vac", fla=3).pin(Earth, PE)
"""
    rows = """\
with power(L1, L2, L3), wire(KF) as (A, B, C): ...
with power(L3, L2, L1), wire(KR) as (D, E, F): ...
with power(A): feed(TB[1])
with power(B): feed(TB[2])
with power(C): feed(TB[3])
with power(D): feed(TB[1])
with power(E): feed(TB[2])
with power(F): feed(TB[3])
with power(TB[1], TB[2], TB[3]): load(M1)
"""
    without = build(tmp_path, declared, rows)
    assert [code for code, _ in said(without)] == ["contactors-both-on"]
    more = 'R1 = Resistor("R1").pin("2", TB[2])'
    built = build(tmp_path, declared + more, rows + "with power(TB[1]): feed(R1)")
    assert said(built) == said(without)


@pytest.mark.parametrize("place", ["SV1", "TB[1]"], ids=["a load", "a terminal"])
def test_a_part_joins_no_two_supplies(tmp_path: Path, place: str) -> None:
    to = "load(SV1)" if place == "SV1" else "feed(TB[1])"
    rows = f"with power(P), wire(R1): {to}\nwith power(H), wire(LS1.no): {to}\n"
    if place != "SV1":
        rows += "with power(TB[1]): load(SV1)\n"
    declared = 'SV1 = SolenoidValve("SV1").pin(Return, HN)\nPL1 = PilotLight("PL1")\n'
    rows += "with power(P, ret=N): load(PL1)"
    wired = build(tmp_path, declared, rows.replace("R1", "LS2.no"))
    assert [code for code, _ in said(wired)] == ["supplies-meet"]
    assert said(build(tmp_path, f'{declared}R1 = Resistor("R1")', rows)) == []


# ── ordinary circuits ───────────────────────────────────────────────────

# The devices, the rows, and the two pins of the load that the part goes across. SERIES is where
# it goes in series with the load.
CIRCUITS = {
    "valve behind a fuse and a switch": (
        VALVE,
        "with power(P, ret=N), wire(F1, LS1.noSERIES): load(SV1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
    "two loads on one fuse": (
        VALVE + 'PL1 = PilotLight("PL1", volts="120vac", ma=20)',
        "with power(P, ret=N), wire(F1) as X: ...\n"
        "with power(X, ret=N), wire(LS1.noSERIES): load(SV1)\nwith power(X, ret=N): load(PL1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
    "a valve for another voltage": (
        VALVE.replace("120vac", "24vac"),
        "with power(P, ret=N), wire(F1SERIES): load(SV1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
    "a load behind either of two switches": (
        VALVE,
        "with power(P, ret=N), wire(F1, Or(LS1.no, LS2.no)SERIES): load(SV1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
    "a heater between two lines": (
        'F1 = Fuse("F1", poles=2, amps=5)\n'
        'HTR1 = HeatingElement("HTR1", volts="480vac", watts=5000)',
        "with power(L1, L2), wire(F1) as (A, B): ...\n"
        "with power(A, ret=B), wire(LS1.noSERIES): load(HTR1)",
        ('HTR1["1"]', 'HTR1["2"]'),
    ),
    "a coil on a DC supply": (
        'PWS1 = PowerSupply("PWS1", volts_out="24vdc", amps=0.05).pin(Earth, PE)\n'
        'CR1 = ControlRelay("CR1", volts="24vdc", ma=100).spare("contact")',
        "with power(P, ret=N): load(PWS1)\n"
        "with power(PWS1.pos, ret=PWS1.neg), wire(LS1.noSERIES): load(CR1)",
        ('CR1["A1"]', 'CR1["A2"]'),
    ),
    "a valve on a transformer": (
        'T1 = Transformer("T1", primary="480vac", secondary="120vac", va=100)\n' + VALVE,
        "with power(L1, L2): load(T1)\n"
        "with power(T1.x1, ret=T1.x2), wire(F1, LS1.noSERIES): load(SV1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
    "a load with its return behind a switch": (
        VALVE,
        "with power(N), wire(LS2.no) as B: ...\nwith power(P, ret=B), wire(F1, LS1.noSERIES): load(SV1)",
        ('SV1["1"]', 'SV1["2"]'),
    ),
}
PLACES = {"in series": True, "across": False}


@pytest.mark.parametrize(
    ("circuit", "series", "kind"), cross({name: name for name in CIRCUITS}, PLACES, KINDS)
)
def test_a_part_at_a_load_lowers_no_current_and_changes_no_other_finding(
    tmp_path: Path, circuit: str, series: bool, kind: str
) -> None:
    declared, rows, pins = CIRCUITS[circuit]
    without = build(tmp_path, declared, rows.replace("SERIES", ""))
    more = f'\nR1 = {kind}("R1")'
    if not series:
        more += f'.pin({{"1": {pins[0]}, "2": {pins[1]}}})'
    built = build(tmp_path, declared + more, rows.replace("SERIES", ", R1" if series else ""))
    before, after = amps(without), amps(built)
    assert before.keys() == after.keys()
    for device, each in before.items():
        assert max(each) > 0
        assert all(b >= a - 1e-9 for a, b in zip(each, after[device], strict=True)), device
    expected = [x for x in said(without) if not (series and x[0] == "volts-mismatch")]
    if circuit != "a valve for another voltage":
        assert after == before
        assert said(built) == expected
    assert {code for code, _ in said(built)} == {code for code, _ in expected}
