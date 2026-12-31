"""Tests of the warnings about the wires of two contactors that feed one motor (`motor_lines`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Load, Resistance, Return, Through, Transform, Source

POLES = (("1", "2"), ("3", "4"), ("5", "6"))

class Reactor(Device):
    coils = Through(*POLES, symbol="box", default=True)

class Choke(Device):
    coil = Through("1", "2", symbol="reactor", default=True)

class Resistors(Device):
    ohms = Resistance(*POLES, default=True)

class TwoLoads(Device):
    one = Load("1U", "1V", "1W", symbol="motor_3ph")
    two = Load("2U", "2V", "2W", symbol="motor_3ph")

class SixLeads(Device):
    takes = {"hp": ("size", "windings")}
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class ThreeLeads(Device):
    windings = Load("T1", "T2", "T3", symbol="motor_1ph", default=True)

class SixPoles(Contactor):
    moves = {"coil": ("poles", "more")}
    more = Through(("7", "8"), ("9", "10"), ("11", "12"), symbol="power_contact")

class OwnHeaters(Device):
    contactor = True
    moves = {"coil": ("poles",), "heaters": ("trip",)}
    coil = Load("A1", Return("A2"), symbol="coil", default=True)
    poles = Through(("1", "11"), ("3", "13"), ("5", "15"), symbol="power_contact", default=True)
    heaters = Through(("12", "2"), ("14", "4"), ("16", "6"), symbol="overload")
    trip = Contact(nc=("95", "96"), symbol="overload_contact")

class Combined(OwnHeaters):
    moves = {"coil": ("poles", "aux"), "heaters": ("trip",)}
    aux = Contact(nc=("21", "22"))
    side = Attach(kind="mech-interlock")

class SideBlock(Device):
    parts_on_host = True
    other = Contact(nc=("91", "92"))
    plug = Attach(kind="aux-front", plug=True)

class Untold(Combined):
    moves = {}

class SoftWithThree(SoftStarter):
    east = "2T1 4T2 6T3 Run A2 11 12 21 22 31 32"
    moves = {"control": ("ready",), "start": ("started",), "poles": ("fault",)}
    ready = Contact(nc=("11", "12"))
    started = Contact(nc=("21", "22"))
    fault = Contact(nc=("31", "32"))

class SoftWithNC(SoftStarter):
    east = "2T1 4T2 6T3 Run A2 11 12"
    moves = {"control": ("aux",)}
    aux = Contact(nc=("11", "12"))

class Rectifier(Device):
    input = Transform("AC1", "AC2", default=True)
    output = Source("+", Return("-"))

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
PE = Rail.earth("PE")
"""
M1 = 'M1 = Motor("M1").pin(Earth, PE)'
KF_ROW = "with power(L1, L2, L3), wire(KF): load(M1)"
SHORTED = 'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])'


def contactors(*tags: str) -> str:
    return "\n".join(f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags)


def mechanical(one: str, two: str) -> str:
    """Return the declarations of two contactors with a mechanical interlock and spare coils."""
    declared = "\n".join(f'{tag} = Contactor("{tag}")' for tag in (one, two))
    spares = f'{one}.spare("coil")\n{two}.spare("coil")'
    return f'{declared}\nMechInterlock("MI").mount({one}, {two})\n{spares}'


def crossed(one: str, two: str) -> tuple[str, str]:
    """Return two contactors, and their coil rows with an NC contact of the other one."""
    devices = "\n".join(f'{x} = Contactor("{x}", aux="NC").pin(Return, N1)' for x in (one, two))
    switches = "\n".join(f'S{x} = LimitSwitch("S{x}")' for x in (one, two))
    rows = (
        f"with power(P), wire(S{one}.no, {two}.aux.nc): load({one})\n"
        f"with power(P), wire(S{two}.no, {one}.aux.nc): load({two})"
    )
    return f"{devices}\n{switches}", rows


def drawing(devices: str, rows: str) -> str:
    lines = ['with Location("Main"):', *(f"    {x}" for x in devices.splitlines())]
    lines += ['with Sheet("S"):', *(f"    {x}" for x in rows.splitlines())]
    return HEAD + "\n".join(lines) + "\n"


def of_motors(built: BuiltProject) -> list[Finding]:
    """Return the findings of the check on *built*, which has no error."""
    errors = [str(f) for f in built.findings if f.level == "error"]
    assert not errors
    return [f for f in built.findings if f.code in ("same-supply", "same-rotation")]


def build(tmp_path: Path, devices: str, rows: str) -> list[Finding]:
    return of_motors(build_text(tmp_path, drawing(devices, rows), "panel.py")[1])


# ── drawings that are right ─────────────────────────────────────────────

CROSSED, COILS = crossed("KF", "KR")
SOFT = 'SS = SoftStarter("SS").spare("control", "start", "run")'
DRIVE = 'D1 = Drive("D1").pin(Earth, PE)'
OUTPUT = 'D1["U/T1"], D1["V/T2"], D1["W/T3"]'
STAR_DELTA = (
    "with power(L1, L2, L3), wire(KM) as (u1, v1, w1): ...\n"
    "with power(L2, L3, L1), wire(KD) as (u2, v2, w2): ...\n"
    f"with power(u2, v2, w2): feed(KS.poles)\n{SHORTED}\n"
)
M2 = M1.replace("M1", "M2")
REACTOR, METER = 'LR = Reactor("LR")', 'PM = Reactor("PM")'
METERED = "with power(L1, L2, L3), wire(PM) as (x, y, z): ...\n"
# Two contactors reverse a motor on one phase by moving its capacitor from *x* to *y*.
CAPACITOR = (
    "with power(x, y, x), wire(KF) as (a, b, c): ...\n"
    'KR.pin({"1L1": x, "3L2": y, "5L3": y, "2T1": a, "4T2": b, "6T3": c})\n'
    "with power(c), wire(C1) as d: ...\nwith power(a, b, d): load(M1)"
)
TWO_BYPASSES = (
    f"{mechanical('KO', 'KB')}\n{mechanical('K2', 'B2').replace('MI', 'MJ')}\n{SOFT}\n{M1}\n{M2}"
)
RIGHT = {
    "a reversing pair": (
        f"{CROSSED}\n{M1}",
        f"{KF_ROW}\nwith power(L3, L2, L1), wire(KR): load(M1)\n{COILS}",
    ),
    "a reversing pair that swaps at the motor": (
        f"{mechanical('KF', 'KR')}\n{M1}",
        f'{KF_ROW}\nKR.pin({{"1L1": L1, "3L2": L2, "5L3": L3}})\n'
        'KR.pin({"2T1": M1["T2"], "4T2": M1["T1"], "6T3": M1["T3"]})',
    ),
    "a reversing pair behind a main contactor": (
        f"{contactors('K0')}\n{mechanical('KF', 'KR')}\n{M1}",
        "with power(L1, L2, L3), wire(K0) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KF): load(M1)\nwith power(a, c, b), wire(KR): load(M1)",
    ),
    "a reversing pair ahead of a soft starter": (
        f"{mechanical('KF', 'KR')}\n{SOFT}\n{M1}",
        "with power(L1, L2, L3), wire(KF): feed(SS.poles)\n"
        "with power(L3, L2, L1), wire(KR): feed(SS.poles)\nwith power(SS.poles): load(M1)",
    ),
    "a reversing pair behind a drive": (
        f"{mechanical('KF', 'KR')}\n{DRIVE}\n{M1}",
        f"with power(L1, L2, L3): load(D1)\nwith power({OUTPUT}), wire(KF): load(M1)\n"
        'with power(D1["W/T3"], D1["V/T2"], D1["U/T1"]), wire(KR): load(M1)',
    ),
    "a transfer pair": (
        f"{mechanical('KN', 'KG')}\n{M1}",
        "with power(L1, L2, L3), wire(KN): load(M1)\nwith power(G1, G2, G3), wire(KG): load(M1)",
    ),
    "a transfer pair ahead of a reversing pair": (
        f"{mechanical('KN', 'KG')}\n{contactors('KF', 'KR')}\n{M1}",
        "with power(L1, L2, L3), wire(KN): feed(KF.poles)\n"
        "with power(G1, G2, G3), wire(KG): feed(KF.poles)\n"
        "with power(KF.poles): load(M1)\n"
        'KR.pin({"1L1": KF["5L3"], "3L2": KF["3L2"], "5L3": KF["1L1"]})\n'
        'KR.pin({"2T1": KF["2T1"], "4T2": KF["4T2"], "6T3": KF["6T3"]})',
    ),
    "a star-delta starter": (
        f'{contactors("KM")}\n{mechanical("KD", "KS")}\nM1 = SixLeads("M1", hp=10)',
        STAR_DELTA + 'M1.pin({"U1": u1, "V1": v1, "W1": w1, "U2": u2, "V2": v2, "W2": w2})',
    ),
    "a star-delta starter with a load for each end": (
        f'{contactors("KM")}\n{mechanical("KD", "KS")}\nM1 = TwoLoads("M1")',
        STAR_DELTA + "with power(u1, v1, w1): load(M1.one)\nwith power(u2, v2, w2): load(M1.two)",
    ),
    "a motor with two windings for two speeds": (
        f'{mechanical("KL", "KH")}\nM1 = TwoLoads("M1")',
        "with power(L1, L2, L3), wire(KL): load(M1.one)\n"
        "with power(L1, L2, L3), wire(KH): load(M1.two)",
    ),
    "a motor with one winding for two speeds": (
        f'{contactors("KH")}\n{mechanical("KL", "KS")}\nM1 = TwoLoads("M1")',
        "with power(L1, L2, L3), wire(KL) as (u1, v1, w1): load(M1.one)\n"
        "with power(L1, L2, L3), wire(KH): load(M1.two)\n"
        f"with power(u1, v1, w1): feed(KS.poles)\n{SHORTED}",
    ),
    "a bypass around a drive": (
        f"{mechanical('KO', 'KB')}\n{DRIVE}\n{M1}",
        f"with power(L1, L2, L3): load(D1)\nwith power({OUTPUT}), wire(KO): load(M1)\n"
        "with power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a bypass around a soft starter": (
        f"{contactors('KB')}\n{SOFT}\n{M1}",
        "with power(L1, L2, L3), wire(SS): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a bypass around a soft starter with a contactor after it": (
        f"{mechanical('KO', 'KB')}\n{SOFT}\n{M1}",
        "with power(L1, L2, L3), wire(SS, KO): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    # The interlock keeps the lines off the output of SS while it starts M2.
    "a soft starter that starts two motors": (
        f"{mechanical('KO', 'KB')}\n{contactors('K2')}\n{SOFT}\n{M1}\n{M2}",
        "with power(L1, L2, L3), wire(SS) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KO): load(M1)\nwith power(a, b, c), wire(K2): load(M2)\n"
        "with power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a soft starter that starts two motors, each with a bypass": (
        TWO_BYPASSES,
        "with power(L1, L2, L3), wire(SS) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KO): load(M1)\nwith power(a, b, c), wire(K2): load(M2)\n"
        "with power(L1, L2, L3), wire(KB): load(M1)\nwith power(L1, L2, L3), wire(B2): load(M2)",
    ),
    "a start through a reactor": (
        f'{mechanical("KA", "KB")}\nLR = Reactor("LR")\n{M1}',
        "with power(L1, L2, L3), wire(LR, KA): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a start through resistors": (
        f'{mechanical("KA", "KB")}\nR1 = Resistors("R1")\n{M1}',
        "with power(L1, L2, L3), wire(R1, KA): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a line and a load contactor in series": (
        f"{mechanical('KA', 'KB')}\n{M1}",
        "with power(L1, L2, L3), wire(KA, KB): load(M1)",
    ),
    "two contactors that are on together": (
        f"{contactors('KA', 'KB')}\n{M1}",
        "with power(L1, L2, L3), wire(KA): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a single-phase motor on three poles": (
        "\n".join(
            f'O{tag} = Overload("O{tag}").spare("trip")\n'
            f'{tag} = Contactor("{tag}", single_phase=True).mount(O{tag})'
            for tag in ("KA", "KB")
        )
        + '\nMechInterlock("MI").mount(KA, KB)\nKA.spare("coil")\nKB.spare("coil")\n'
        + 'M1 = Motor("M1", phases=1).pin(Earth, PE)',
        "with power(L1, L2), wire(KA, OKA): load(M1)\nwith power(L2, L1), wire(KB, OKB): load(M1)",
    ),
    "a single-phase motor with three leads": (
        f'{mechanical("KF", "KR")}\nM1 = ThreeLeads("M1")',
        "with power(L1, L2, L1), wire(KF): load(M1)\nwith power(L1, L2, L2), wire(KR): load(M1)",
    ),
    # Three phases are what gives a motor a rotation.
    "a single-phase motor that gets the same three wires twice": (
        f'{mechanical("KF", "KR")}\nM1 = ThreeLeads("M1")',
        f"{KF_ROW}\n{KF_ROW.replace('KF', 'KR')}",
    ),
    "a soft starter with an emergency contactor beside it": (
        CROSSED.replace(
            'KF = Contactor("KF", aux="NC")', 'KF = SoftWithNC("KF").spare("start", "Run")'
        )
        + f"\n{M1}",
        f"{KF_ROW}\n{KF_ROW.replace('KF', 'KR')}\n{COILS}",
    ),
    "a three-phase motor on one phase, with a capacitor": (
        f'{mechanical("KF", "KR")}\nC1 = Capacitor("C1")\n{M1}',
        "with power(L1, L2, L1), wire(KF) as (a, b, c): ...\n"
        'KR.pin({"1L1": L1, "3L2": L2, "5L3": L2, "2T1": a, "4T2": b, "6T3": c})\n'
        "with power(c), wire(C1) as d: ...\nwith power(a, b, d): load(M1)",
    ),
    **{
        f"a reversing pair ahead of {part}, with a fan that never reverses": (
            mechanical("KF", "KR").replace("= Contactor", "= SixPoles")
            + f"\n{declared}\n{M1}\n{M2}",
            f"with power(L1, L2, L3), wire(KF): feed({poles})\n"
            f"with power(L3, L2, L1), wire(KR): feed({poles})\nwith power({poles}): load(M1)\n"
            "with power(L1, L2, L3), wire(KF.more): load(M2)\n"
            "with power(L1, L2, L3), wire(KR.more): load(M2)",
        )
        for part, declared, poles in (
            ("a soft starter", SOFT, "SS.poles"),
            ("a reactor", REACTOR, "LR.coils"),
        )
    },
    "a reversing pair with a fan that never reverses": (
        mechanical("KF", "KR").replace("= Contactor", "= SixPoles") + f"\n{M1}\n{M2}",
        f"{KF_ROW}\nwith power(L3, L2, L1), wire(KR): load(M1)\n"
        "with power(L1, L2, L3), wire(KF.more): load(M2)\n"
        "with power(L1, L2, L3), wire(KR.more): load(M2)",
    ),
    "a brake that puts DC on two pins": (
        f'{mechanical("KM", "KB")}\nU1 = Rectifier("U1")\n{M1}',
        "with power(L1, L2, L3), wire(KM): load(M1)\nwith power(L1, L2): load(U1)\n"
        'with power(U1["+"], U1["-"], U1["+"]), wire(KB): load(M1)',
    ),
    "a brake from a rail with no voltage": (
        f'B, BN = Rail.supply("B", neutral="BN")\n{mechanical("KM", "KB")}\n{M1}',
        "with power(L1, L2, L3), wire(KM): load(M1)\nwith power(B, BN, B), wire(KB): load(M1)",
    ),
    "a start through a reactor behind a meter": (
        f"{mechanical('KA', 'KB')}\n{METER}\n{REACTOR}\n{M1}",
        METERED + "with power(x, y, z), wire(LR, KA): load(M1)\n"
        "with power(x, y, z), wire(KB): load(M1)",
    ),
    "a start through a reactor with a meter at the motor": (
        f"{mechanical('KA', 'KB')}\n{METER}\n{REACTOR}\n{M1}",
        "with power(L1, L2, L3), wire(LR, KA): feed(PM)\n"
        "with power(L1, L2, L3), wire(KB): feed(PM)\nwith power(PM): load(M1)",
    ),
    "a start through a reactor beside a meter": (
        f"{mechanical('KA', 'KB')}\n{METER}\n{REACTOR}\n{M1}",
        "with power(L1, L2, L3), wire(LR, KA): load(M1)\n"
        "with power(L1, L2, L3), wire(PM, KB): load(M1)",
    ),
    # A walk that passed a reactor would see the same lines behind KA as behind KB.
    "a start through a reactor after the contactor": (
        f"{mechanical('KA', 'KB')}\n{REACTOR}\n{M1}",
        "with power(L1, L2, L3), wire(KA, LR): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a start through a reactor in one line": (
        f'{mechanical("KA", "KB")}\nLX = Choke("LX")\n{M1}',
        "with power(L1), wire(LX) as d: ...\nwith power(d, L2, L3), wire(KA): load(M1)\n"
        "with power(L1, L2, L3), wire(KB): load(M1)",
    ),
    "a soft starter that starts two motors, each with a bypass, behind a meter": (
        f"{TWO_BYPASSES}\n{METER}",
        METERED + "with power(x, y, z), wire(SS) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KO): load(M1)\nwith power(a, b, c), wire(K2): load(M2)\n"
        "with power(x, y, z), wire(KB): load(M1)\nwith power(x, y, z), wire(B2): load(M2)",
    ),
    "a three-phase motor on one phase, with a capacitor, behind a reactor in each line": (
        f'{mechanical("KF", "KR")}\nP1 = Choke("P1")\nP2 = Choke("P2")\nC1 = Capacitor("C1")\n{M1}',
        "with power(L1), wire(P1) as x: ...\nwith power(L2), wire(P2) as y: ...\n" + CAPACITOR,
    ),
    "a three-phase motor on one phase, with a capacitor, behind a main contactor": (
        f'{contactors("K0")}\n{mechanical("KF", "KR")}\nC1 = Capacitor("C1")\n{M1}\n{M2}',
        "with power(L1, L2, L3), wire(K0) as (x, y, z): ...\nwith power(x, y, z): load(M2)\n"
        + CAPACITOR,
    ),
    "capacitors across the motor": (
        f"{mechanical('KF', 'KR')}\n{M1}\n"
        + "\n".join(f'C{i} = Capacitor("C{i}")' for i in (1, 2, 3)),
        "with power(L1, L2, L3), wire(KF) as (a, b, c): load(M1)\n"
        "with power(L3, L2, L1), wire(KR): load(M1)\n"
        'C1.pin({"1": a, "2": b})\nC2.pin({"1": b, "2": c})\nC3.pin({"1": c, "2": a})',
    ),
    # The trip contact of KF opens both coils. So the two are on together and are no pair.
    "two contactors behind one trip contact": (
        'KF = OwnHeaters("KF").pin(Return, N1)\n'
        'KR = OwnHeaters("KR").pin(Return, N1).spare("trip")\n'
        f'SF = LimitSwitch("SF")\n{M1}',
        "with power(L1, L2, L3), wire(KF.poles, KF.heaters): load(M1)\n"
        "with power(L1, L2, L3), wire(KR.poles, KR.heaters): load(M1)\n"
        "with power(P), wire(SF.no, KF.trip.nc) as t: load(KF)\nwith power(t): load(KR)",
    ),
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_starter_that_is_right_has_no_warning(tmp_path: Path, name: str) -> None:
    assert [f.message for f in build(tmp_path, *RIGHT[name])] == []


# ── one line on two pins ────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["alone", "breaker and overload", "coils"])
def test_a_contactor_that_brings_a_line_to_two_pins_has_a_warning(
    tmp_path: Path, name: str
) -> None:
    devices, before, lines, after = f"{contactors('KF', 'KR')}\n{M1}", "", "L1, L2, L3", "load(M1)"
    wrong = "with power(L3, L2, L3), wire(KR): load(M1)"
    if name == "breaker and overload":
        devices += '\nCB = Breaker("CB", poles=3)\nOL = Overload("OL").spare("trip")'
        before = "with power(L1, L2, L3), wire(CB) as (a, b, c): ...\n"
        lines, after = "a, b, c", "feed(OL.poles)"
        wrong = "with power(c, b, c), wire(KR): feed(OL.poles)\nwith power(OL.poles): load(M1)"
    elif name == "coils":
        devices, wrong = f"{CROSSED}\n{M1}", f"{wrong}\n{COILS}"
    rows = f"{before}with power({lines}), wire(KF): {after}\n{wrong}"
    (found,) = build(tmp_path, devices, rows)
    assert (found.code, found.level) == ("same-supply", "warning")
    # A wire behind a breaker has no name.
    line = "one line" if name == "breaker and overload" else "L3"
    assert found.message == f"KR brings {line} to both T1 and T3 of M1"
    assert found.hint == "change the wires of KR so that each pin of M1 has a line of its own"
    assert caret_text(found) == "KR"
    assert "wire(KR)" in found.frames[0].lines[0]


PINS = '"2T1": KF["2T1"], "4T2": KF["4T2"], "6T3": KF["6T3"]'
LINE_TWICE = {
    "behind a main contactor": (
        f"{contactors('K0', 'KF', 'KR')}\n{M1}",
        "with power(L1, L2, L3), wire(K0) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KF): load(M1)\nwith power(c, b, c), wire(KR): load(M1)",
        "KR brings one line to both T1 and T3 of M1",
    ),
    "behind a transfer pair": (
        f"{mechanical('KN', 'KG')}\n{contactors('KF', 'KR')}\n{M1}",
        "with power(L1, L2, L3), wire(KN): feed(KF.poles)\n"
        "with power(G1, G2, G3), wire(KG): feed(KF.poles)\nwith power(KF.poles): load(M1)\n"
        f'KR.pin({{"1L1": KF["5L3"], "3L2": KF["3L2"], "5L3": KF["5L3"], {PINS}}})',
        "KR brings one line to both T1 and T3 of M1",
    ),
    "behind a drive": (
        f"{mechanical('KF', 'KR')}\n{DRIVE}\n{M1}",
        f"with power(L1, L2, L3): load(D1)\nwith power({OUTPUT}), wire(KF): load(M1)\n"
        'with power(D1["W/T3"], D1["V/T2"], D1["W/T3"]), wire(KR): load(M1)',
        "KR brings D1:W/T3 to both T1 and T3 of M1",
    ),
    "an isolator after each contactor": (
        f"{mechanical('KF', 'KR')}\nDF = Disconnect('DF')\nDR = Disconnect('DR')\n{M1}",
        "with power(L1, L2, L3), wire(KF, DF): load(M1)\n"
        "with power(L3, L2, L3), wire(KR, DR): load(M1)",
        "KR brings L3 to both T1 and T3 of M1",
    ),
    "heaters in the contactor that carry the current of both": (
        f'KF = OwnHeaters("KF").spare("coil", "trip")\n{contactors("KR")}\n{M1}',
        "with power(L1, L2, L3), wire(KF.poles) as (a, b, c): feed(KF.heaters)\n"
        "with power(KF.heaters): load(M1)\n"
        'KR.pin({"1L1": L3, "3L2": L2, "5L3": L3, "2T1": a, "4T2": b, "6T3": c})',
        "KR brings L3 to both T1 and T3 of M1",
    ),
    "a soft starter": (
        f"{contactors('KB')}\n{SOFT}\n{M1}",
        "with power(L3, L2, L3), wire(SS): load(M1)\nwith power(L1, L2, L3), wire(KB): load(M1)",
        "SS brings L3 to both T1 and T3 of M1",
    ),
    "one line on every pin": (
        f"{contactors('KF', 'KR')}\n{M1}",
        f"{KF_ROW}\nwith power(L1, L1, L1), wire(KR): load(M1)",
        "KR brings L1 to T1, T2 and T3 of M1",
    ),
    "the second motor of a pair that reverses the first": (
        mechanical("KF", "KR").replace("= Contactor", "= SixPoles") + f"\n{M1}\n{M2}",
        f"{KF_ROW}\nwith power(L3, L2, L1), wire(KR): load(M1)\n"
        "with power(L1, L2, L3), wire(KF.more): load(M2)\n"
        "with power(L1, L2, L1), wire(KR.more): load(M2)",
        "KR brings L1 to both T1 and T3 of M2",
    ),
}


@pytest.mark.parametrize("name", LINE_TWICE)
def test_a_line_on_two_pins_has_a_warning_in_each_kind_of_starter(
    tmp_path: Path, name: str
) -> None:
    devices, rows, message = LINE_TWICE[name]
    (found,) = build(tmp_path, devices, rows)
    assert (found.code, found.message) == ("same-supply", message)


def test_the_hint_has_the_names_of_the_file(tmp_path: Path) -> None:
    text = drawing(
        f"{contactors('KF', 'KR')}\n{M1}", f"{KF_ROW}\nwith power(L3, L2, L3), wire(KR): load(M1)"
    )
    for tag, name in (("KR", "backward"), ("M1", "pump")):
        text = text.replace(f"{tag} =", f"{name} =").replace(f"({tag})", f"({name})")
    (found,) = of_motors(build_text(tmp_path, text, "panel.py")[1])
    assert (
        found.hint == "change the wires of backward so that each pin of pump has a line of its own"
    )


def test_each_motor_on_a_wrong_contactor_has_a_warning(tmp_path: Path) -> None:
    devices = f"{contactors('KF', 'KR')}\n{M1}\n{M2}"
    rows = (
        "with power(L1, L2, L3), wire(KF) as (a, b, c): ...\nwith power(a, b, c): load(M1)\n"
        "with power(a, b, c): load(M2)\n"
        'KR.pin({"1L1": L3, "3L2": L2, "5L3": L3, "2T1": a, "4T2": b, "6T3": c})'
    )
    found = build(tmp_path, devices, rows)
    assert [f.message for f in found] == [
        f"KR brings L3 to both T1 and T3 of {motor}" for motor in ("M1", "M2")
    ]


# ── a pair that doesn't reverse ─────────────────────────────────────────

FORWARD = "L1, L2, L3"


@pytest.mark.parametrize("interlock", ["mechanical", "contacts"])
@pytest.mark.parametrize("lines", [FORWARD, "L2, L3, L1", "L3, L1, L2"])
def test_a_pair_that_does_not_reverse_the_motor_has_a_warning(
    tmp_path: Path, interlock: str, lines: str
) -> None:
    devices, coils = (mechanical("KF", "KR"), "") if interlock == "mechanical" else (CROSSED, COILS)
    rows = f"{KF_ROW}\nwith power({lines}), wire(KR): load(M1)\n{coils}"
    (found,) = build(tmp_path, f"{devices}\n{M1}", rows)
    assert (found.code, found.level) == ("same-rotation", "warning")
    assert found.message == "M1 turns the same way with KF as with KR."
    assert [frame.label for frame in found.frames] == [
        "KF brings three lines to M1",
        "KR brings the same lines to M1 in the same rotation",
    ]
    assert found.hint == "to reverse M1, swap two of the three lines of KF or of KR"
    assert [caret_text(found, i) for i in (0, 1)] == ["KF", "KR"]


@pytest.mark.parametrize("interlock", ["none", "one contact"])
def test_a_pair_that_can_be_on_together_has_only_the_other_warning(
    tmp_path: Path, interlock: str
) -> None:
    devices, coils = contactors("KF", "KR"), ""
    if interlock == "one contact":
        devices, coils = CROSSED, COILS.replace("SKR.no, KF.aux.nc", "SKR.no")
        assert coils != COILS
    rows = f"{KF_ROW}\nwith power(L2, L3, L1), wire(KR): load(M1)\n{coils}"
    _, built = build_text(tmp_path, drawing(f"{devices}\n{M1}", rows), "panel.py")
    warned = {f.code for f in built.findings if f.level != "info"}
    assert "contactors-both-on" in warned
    assert not warned & {"same-rotation", "same-supply"}


def crossed_by(kind: str, contact: str, lines: str, clip: bool = False) -> str:
    """Return a drawing with KF and KR of type *kind*, and *contact* of each in the other's coil row."""
    pair, heaters = ("KF", "KR"), kind in ("Combined", "Untold")
    mount = ".mount(MI)" if clip else ""
    devices = ['MI = MechInterlock("MI")'] if clip else []
    for x in pair:
        devices += [f'{x} = {kind}("{x}"){mount}.pin(Return, N1)', f'S{x} = LimitSwitch("S{x}")']
    rows = [
        f"with power({on}), wire({x}.poles{f', {x}.heaters' * heaters}): load(M1)"
        for x, on in zip(pair, ("L1, L2, L3", lines), strict=True)
    ]
    rows += [
        f"with power(P), wire(S{x}.no, {y}.{contact}): load({x})" for x, y in (pair, pair[::-1])
    ]
    return drawing("\n".join([*devices, M1]), "\n".join(rows))


def about_both(tmp_path: Path, text: str) -> list[tuple[str, str, str | None]]:
    """Return the findings of *text* about two contactors that can be on together."""
    wanted = ("contactors-both-on", "interlock-not-in-series", "same-rotation")
    findings = build_text(tmp_path, text, "panel.py")[1].findings
    return [(f.code, f.message, f.hint and str(f.hint)) for f in findings if f.code in wanted]


BOTH_ON = "KF and KR feed the same point. Make sure that they cannot be on at the same time."
LACKS = "an NC contact of {} in series with the {} of {}"


@pytest.mark.parametrize(
    ("kind", "contact", "keeps_apart"),
    [
        ("Combined", "aux.nc", True),
        ("Combined", "trip.nc", False),
        # This type doesn't say what its coil moves. The symbol says which contact is the trip.
        ("Untold", "aux.nc", True),
        ("Untold", "trip.nc", False),
        ("SoftWithThree", "ready.nc", True),
        ("SoftWithThree", "started.nc", True),
        ("SoftWithThree", "fault.nc", False),
    ],
)
def test_only_a_contact_that_the_coil_moves_is_an_interlock(
    tmp_path: Path, kind: str, contact: str, keeps_apart: bool
) -> None:
    text = crossed_by(kind, contact, "L3, L2, L1")
    coil = "control supply" if kind == "SoftWithThree" else "coil"
    hint = f"put {LACKS.format('KR', coil, 'KF')} and {LACKS.format('KF', coil, 'KR')}"
    hint += ". Only a contact that the coil moves counts"
    warned = [] if keeps_apart else [("contactors-both-on", BOTH_ON, hint)]
    assert about_both(tmp_path, text) == warned


def test_a_contact_on_a_block_that_does_not_say_what_moves_it_is_an_interlock(
    tmp_path: Path,
) -> None:
    text = crossed_by("Contactor", "other.nc", "L3, L2, L1")
    for x in ("KF", "KR"):
        text = text.replace(f'Contactor("{x}")', f'Contactor("{x}").mount(SideBlock())')
    assert about_both(tmp_path, text) == []


def test_a_mechanical_interlock_needs_more_than_the_trip_contacts(tmp_path: Path) -> None:
    assert about_both(tmp_path, crossed_by("Combined", "aux.nc", "L3, L2, L1", clip=True)) == []
    assert about_both(tmp_path, crossed_by("Combined", "trip.nc", "L3, L2, L1", clip=True)) == [
        (
            "interlock-not-in-series",
            f"no NC contact of {y} is in series with {x}.coil",
            f"put {LACKS.format(y, 'coil', x)}. Only a contact that the coil moves counts",
        )
        for x, y in (("KF", "KR"), ("KR", "KF"))
    ]


@pytest.mark.parametrize("contact", ["aux.nc", "trip.nc"])
def test_trip_contacts_make_no_pair_that_reverses_a_motor(tmp_path: Path, contact: str) -> None:
    found = about_both(tmp_path, crossed_by("Combined", contact, "L2, L3, L1"))
    code = "same-rotation" if contact == "aux.nc" else "contactors-both-on"
    assert [x for x, _, _ in found] == [code]


NOT_REVERSING = {
    "behind a main contactor": (
        f"{contactors('K0')}\n{mechanical('KF', 'KR')}\n{M1}",
        "with power(L1, L2, L3), wire(K0) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KF): load(M1)\nwith power(b, c, a), wire(KR): load(M1)",
    ),
    "behind a reactor": (
        f'{mechanical("KF", "KR")}\nLR = Reactor("LR")\n{M1}',
        "with power(L1, L2, L3), wire(LR) as (a, b, c): ...\n"
        "with power(a, b, c), wire(KF): load(M1)\nwith power(b, c, a), wire(KR): load(M1)",
    ),
    "with two lines swapped at the contactor and again at the motor": (
        f"{mechanical('KF', 'KR')}\n{M1}",
        f'{KF_ROW}\nKR.pin({{"1L1": L2, "3L2": L1, "5L3": L3}})\n'
        'KR.pin({"2T1": M1["T2"], "4T2": M1["T1"], "6T3": M1["T3"]})',
    ),
    "with one contactor around the heaters": (
        f'{mechanical("KF", "KR")}\nOL = Overload("OL").spare("trip")\n{M1}',
        f"with power(L1, L2, L3), wire(KF, OL): load(M1)\n{KF_ROW.replace('KF', 'KR')}",
    ),
}


@pytest.mark.parametrize("name", NOT_REVERSING)
def test_a_pair_that_does_not_reverse_has_a_warning_in_each_kind_of_starter(
    tmp_path: Path, name: str
) -> None:
    (found,) = build(tmp_path, *NOT_REVERSING[name])
    assert found.message == "M1 turns the same way with KF as with KR."


def test_a_pair_that_reverses_neither_motor_has_a_warning_for_each(tmp_path: Path) -> None:
    devices = f"{mechanical('KF', 'KR')}\n{M1}\n{M2}"
    rows = (
        "with power(L1, L2, L3), wire(KF) as (a, b, c): load(M1)\nwith power(a, c, b): load(M2)\n"
        "with power(L2, L3, L1), wire(KR): load(M1)"
    )
    assert [f.message for f in build(tmp_path, devices, rows)] == [
        f"{motor} turns the same way with KF as with KR." for motor in ("M1", "M2")
    ]


# ── mistakes that the check misses ──────────────────────────────────────

PAIR = f"{mechanical('KF', 'KR')}\n{M1}"
AT_T3 = "with power(L1, L2, L3), wire(KF) as (a, b, c): ...\nwith power(c), wire(LX) as d: ...\n"
MISSED = {
    **{
        f"{mistake} ahead of {part}": (
            f"{PAIR}\n{declared}",
            f"with power(L1, L2, L3), wire(KF): feed({poles})\n"
            f"with power({lines}), wire(KR): feed({poles})\nwith power({poles}): load(M1)",
        )
        for mistake, lines in (("one line twice", "L3, L2, L3"), ("no reversal", "L3, L1, L2"))
        for part, declared, poles in (
            ("a soft starter", SOFT, "SS.poles"),
            ("a reactor", REACTOR, "LR.coils"),
        )
    },
    **{
        f"{mistake} ahead of a reactor in one line": (
            f'{PAIR}\nLX = Choke("LX")',
            f'{AT_T3}KR.pin({{{lines}, "2T1": a, "4T2": b, "6T3": c}})\n'
            "with power(a, b, d): load(M1)",
        )
        for mistake, lines in (
            ("one line twice", '"1L1": L3, "3L2": L2, "5L3": L3'),
            ("no reversal", '"1L1": L2, "3L2": L3, "5L3": L1'),
        )
    },
    "one line twice, with a breaker ahead of one contactor": (
        f'{PAIR}\nCB = Breaker("CB", poles=3)',
        f"{KF_ROW}\nwith power(L3, L2, L3), wire(CB, KR): load(M1)",
    ),
    "no reversal, with a meter ahead of one contactor": (
        f"{PAIR}\n{METER}",
        "with power(L1, L2, L3), wire(PM, KF): load(M1)\nwith power(L2, L3, L1), wire(KR): load(M1)",
    ),
    "no reversal, with a reactor ahead of each contactor": (
        f'{PAIR}\nLF = Reactor("LF")\n{REACTOR}',
        "with power(L1, L2, L3), wire(LF, KF): load(M1)\n"
        "with power(L2, L3, L1), wire(LR, KR): load(M1)",
    ),
    "one line twice, with another contactor for each of two motors": (
        f"{PAIR}\n{contactors('K1', 'K2')}\n{M2}",
        "with power(L1, L2, L3), wire(KF) as (a, b, c): ...\n"
        'KR.pin({"1L1": L3, "3L2": L2, "5L3": L3, "2T1": a, "4T2": b, "6T3": c})\n'
        "with power(a, b, c), wire(K1): load(M1)\nwith power(a, b, c), wire(K2): load(M2)",
    ),
    "one line twice, with a disconnect around the pair": (
        f'{PAIR}\nD1 = Disconnect("D1")',
        f"{KF_ROW}\nwith power(L3, L2, L3), wire(KR): load(M1)\n"
        "with power(L1, L2, L3), wire(D1): load(M1)",
    ),
    "no reversal, with a pair that feeds two motors by poles of their own": (
        mechanical("KF", "KR").replace("= Contactor", "= SixPoles") + f"\n{M1}\n{M2}",
        f"{KF_ROW}\n{KF_ROW.replace('KF', 'KR')}\n"
        "with power(L1, L2, L3), wire(KF.more): load(M2)\n"
        "with power(L1, L2, L3), wire(KR.more): load(M2)",
    ),
    "one line twice with each contactor": (
        PAIR,
        "with power(L3, L2, L3), wire(KF): load(M1)\nwith power(L3, L2, L2), wire(KR): load(M1)",
    ),
}


@pytest.mark.parametrize("name", MISSED)
def test_the_check_misses_a_mistake(tmp_path: Path, name: str) -> None:
    assert [f.message for f in build(tmp_path, *MISSED[name])] == []


# ── the order of the file ───────────────────────────────────────────────


@pytest.mark.parametrize("lines", ["L3, L2, L3", "L2, L3, L1"])
def test_the_order_of_the_file_changes_no_warning(tmp_path: Path, lines: str) -> None:
    rows = f"{KF_ROW}\nwith power({lines}), wire(KR): load(M1)"
    text = drawing(f"{mechanical('KF', 'KR')}\n{M1}", rows)
    path, built = build_text(tmp_path, text, "panel.py")
    want = [(f.message, f.where) for f in of_motors(built)]
    assert len(want) == 1
    for project in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 1)):
        assert [(f.message, f.where) for f in of_motors(ferrule.build(project))] == want
