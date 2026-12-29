"""What an output or a pole with a rating in amps carries, and the voltage of a drive's output.

Every rating and draw in these drawings is made up.
"""

from __future__ import annotations

import cmath
import itertools
import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import ferrule
from ferrule.built import BuiltProject

HEAD = """
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Group, Joins, Load, Return, Source, Through, Transform
from ferrule.quantities import Amps

class Heater(Device):
    takes = {"fla": ("draw", "element"), "va": ("draw", "element"), "volts": ("volts", "element")}
    element = Load("1", "2")

class Heater3(Device):
    takes = {"fla": ("draw", "element"), "va": ("draw", "element")}
    element = Load("1", "2", "3")

class Motor6(Device):
    takes = {"fla": ("draw", "windings")}
    windings = Load("U1", "V1", "W1", "U2", "V2", "W2")

class Reactor(Device):
    poles = Through(("A1", "A2"), ("B1", "B2"), ("C1", "C2"))

class Frame(Device):
    takes = {"fla": ("draw", "x")}
    x = Load("P")

class Star(Device):
    contactor = True
    poles = Through(("1", "S"), ("3", "S"), ("5", "S"))

@dataclass(kw_only=True)
class Inverter(Device):
    takes = {
        "fla": ("draw", "line"), "volts_out": ("volts", "motor"), "amps": ("rating", "motor"),
        "va": ("rating", "motor"),
    }
    volts_out: str | None = None
    line = Transform("1", "2", "3", default=True)
    motor = Source("4", "5", "6")

class Cutout(Device):
    takes = {"amps": ("rating", "path"), "watts": ("rating", "path")}
    path = Through("1", "2")

class ThreePole(Device):
    takes = {"amps": ("rating", "out")}
    out = Contact(no=(("1", "2"), ("3", "4"), ("5", "6")), default=True)

class Card(Device):
    takes = {"amps": ("rating", "a")}
    a = Through("V", "A")
    outs = Group("a", common="V", per_point=Amps(0.5))

class Winding(Device):
    # A center tap that is wrongly written as one part with three pins.
    takes = {"volts": ("volts", "sec"), "va": ("rating", "sec"), "amps": ("rating", "sec")}
    sec = Source("X1", "X0", "X2")

@dataclass(kw_only=True)
class Wye(Device):
    takes = {
        "volts": ("volts", "a", "b"), "bc": ("volts", "b", "c"), "ac": ("volts", "a", "c"),
        "an": ("volts", "a", "n"), "bn": ("volts", "b", "n"), "cn": ("volts", "c", "n"),
    }
    bc: str = "208vac"
    ac: str = "208vac"
    an: str = "120vac"
    bn: str = "120vac"
    cn: str = "120vac"
    a, b, c, n = Source("A"), Source("B"), Source("C"), Source("N")

class Split24(Device):
    takes = {"volts": ("volts", "out"), "amps": ("rating", "out")}
    out = Source("+1", "+2", "-")

@dataclass(kw_only=True)
class Tapped(Device):
    takes = {
        "volts": ("volts", "x1", "x2"), "left": ("volts", "x1", "x0"), "right": ("volts", "x0", "x2")
    }
    left: str | None = None
    right: str | None = None
    x1, x0, x2 = Source("X1"), Source("X0"), Source("X2")

class Three(Device):
    takes = {"amps": ("rating", "a", "b", "c")}
    a, b, c = Source("A"), Source("B"), Source("C")

with Location("Main"):
    PE = Rail.earth("PE")
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    X1, X2, X3, X0 = Rail.supply("X1", "X2", "X3", neutral="X0", volts="208y/120vac")
    Y1, Y2, Y0 = Rail.supply("Y1", "Y2", neutral="Y0", volts="120/240vac")
    Q1, Q2, Q0 = Rail.supply("Q1", "Q2", neutral="Q0")
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    TB = Strip("TB", T=Terminals(3))
"""


def drawing(devices: str, rows: str) -> str:
    """Return a drawing with the types and supplies of `HEAD`, *devices* in Main and *rows* in S."""
    lines = [HEAD.rstrip(), *(f"    {x}" for x in devices.strip().splitlines())]
    lines += ['with Sheet("S"):', *(f"    {x}" for x in rows.strip().splitlines())]
    return "\n".join(lines) + "\n"


def build(text: str) -> BuiltProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))


CODES = ("supply-current", "pole-current", "volts-mismatch", "rating-value")


def said(built: BuiltProject) -> list[tuple[str, str, str]]:
    """Return the code, the level and the message of each finding of the checks that this file tests."""
    return sorted((f.code, f.level, f.message) for f in built.findings if f.code in CODES)


# ── Drawings ────────────────────────────────────────────────────────────


def motors(*fla: float, more: str = "") -> str:
    """Return the declarations of 460 VAC motors M1, M2 and so on, with these nameplate currents."""
    return "\n".join(
        f'M{i} = Motor("M{i}", volts="460vac", fla={x}{more}).pin(Earth, PE)'
        for i, x in enumerate(fla, 1)
    )


def drive(options: str = 'volts_out="460vac", amps=10', kind: str = "Drive") -> str:
    return f'V1 = {kind}("V1", {options}).pin(Earth, PE)\n'


STARTER = 'S1 = SoftStarter("S1", amps=10).spare("ST", "Run").pin({"A1": P, "A2": N})\n'
# The contactor that joins the three ends of the windings to one star point.
STAR = 'K3 = Star("K3")\n'
RELAY = 'R1 = SolidStateRelay("R1", amps=10).pin({"3": P, "4": N})\n'
FEED = "with power(L1, L2, L3): load(V1)\n"
OUT = "with power(V1.output):\n"
LINE = "with power(L1, L2, L3):\n"


def contactors(*tags: str) -> str:
    """Return the declarations of contactors that a pushbutton elsewhere would switch."""
    return "".join(f'{t} = Contactor("{t}").pin({{"A1": P, "A2": N}})\n' for t in tags)


NAMED = FEED + OUT + "    with wire(R1) as (U, V, W): ...\n"
REACTOR = 'R1 = Reactor("R1")\n'
HEATERS = "".join(f'H{i} = Heater("H{i}", fla=AMPS)\n' for i in (1, 2, 3))
DELTA = "with power(U, V): load(H1)\nwith power(V, W): load(H2)\nwith power(W, U): load(H3)"


def over(text: str, code: str = "supply-current", level: str = "error") -> tuple[str, str, str]:
    return code, level, f"{text}, over its rating of 10 A"


def pole(text: str, level: str = "error") -> tuple[str, str, str]:
    return over(text, "pole-current", level)


ISSUE = """
VFD1 = Drive("VFD1", volts_in="480vac", volts_out="230vac", amps=5).pin(Earth, PE)
SS1 = SoftStarter("SS1", volts="24vdc", amps=5).spare("ST", "Run")
SSR1 = SolidStateRelay("SSR1", volts="24vdc", amps=1)
M1 = Motor("M1", volts="460vac", fla=20).pin(Earth, PE)
M2 = Motor("M2", volts="460vac", fla=20).pin(Earth, PE)
H1 = Horn("H1", volts="480vac", ma=5000)
"""
ISSUE_ROWS = """
with power(L1, L2, L3):
    load(VFD1)
    with wire(SS1): load(M2)
with power(VFD1.output): load(M1)
with power(P, ret=N):
    load(SS1)
    load(SSR1)
with power(L1, ret=L2):
    with wire(SSR1): load(H1)
"""
WRONG_VOLTS = (
    "volts-mismatch",
    "error",
    "M1 is built for 460 VAC ±10% (414..506 V) but is wired across {} VAC ±5% ({} V) from V",
)

DRAWINGS: dict[str, tuple[str, str, list[tuple[str, str, str]]]] = {
    # The four faults of issue #319.
    "the drawing of the issue": (
        ISSUE,
        ISSUE_ROWS,
        [
            ("pole-current", "error", "SS1 carries 20 A for M2, over its rating of 5 A"),
            ("pole-current", "error", "SSR1 carries 5 A for H1, over its rating of 1 A"),
            ("supply-current", "error", "VFD1 supplies 20 A to M1, over its rating of 5 A"),
            (*WRONG_VOLTS[:2], WRONG_VOLTS[2].format(230, "218.5..241.5") + "FD1"),
        ],
    ),
    # The current of a drive's output.
    "a motor at the rating": (drive() + motors(10), FEED + OUT + "    load(M1)", []),
    "a motor above 80 % of the rating": (drive() + motors(9.9), FEED + OUT + "    load(M1)", []),
    "two motors on one drive": (
        drive() + motors(6, 5),
        FEED + OUT + "    load(M1)\n    load(M2)",
        [over("V1 supplies 11 A to M1 and M2")],
    ),
    "a motor with only hp=": (
        drive() + motors(6) + '\nM2 = Motor("M2", volts="460vac", hp=10).pin(Earth, PE)',
        FEED + OUT + "    load(M1)\n    load(M2)",
        [
            (
                "supply-current",
                "info",
                "M2 states no nameplate current, so the build did not check the rating of V1 "
                "against it",
            )
        ],
    ),
    "a drive that states no output voltage": (
        drive("amps=10") + motors(20),
        FEED + OUT + "    load(M1)",
        [over("V1 supplies 20 A to M1")],
    ),
    "a load in VA on a drive that states no output voltage": (
        drive("amps=10") + 'H1 = Heater3("H1", va=16000)',
        FEED + OUT + "    load(H1)",
        [],
    ),
    "a three-phase load in VA": (
        # 16000 VA at 460 V on three phases is 20.08 A.
        drive() + 'H1 = Heater3("H1", va=16000)',
        FEED + OUT + "    load(H1)",
        [over("V1 supplies 20.0817 A to H1")],
    ),
    "a reactor and an overload before the motor": (
        drive()
        + REACTOR
        + 'OL1 = Overload("OL1", amps=(15, 25)).spare("95", "96", "97", "98")\n'
        + motors(20),
        FEED + OUT + "    with wire(R1, OL1): load(M1)",
        [over("V1 supplies 20 A to M1")],
    ),
    "a motor on two of the three lines": (
        drive() + REACTOR + motors(20).replace(".pin(", '.spare("T3").pin('),
        NAMED + 'M1.pin({"T1": U, "T2": V})',
        [over("V1 supplies 20 A to M1")],
    ),
    "a drive with a bypass contactor": (
        drive() + contactors("K1", "K2") + motors(20),
        FEED + OUT + "    with wire(K1): load(M1)\n" + LINE + "    with wire(K2): load(M1)",
        # With K1 closed and K2 open, V1 supplies all of the 20 A.
        [over("V1 supplies 20 A to M1")],
    ),
    "a drive that is large enough, with a bypass contactor": (
        drive() + contactors("K1", "K2") + motors(8),
        FEED + OUT + "    with wire(K1): load(M1)\n" + LINE + "    with wire(K2): load(M1)",
        [],
    ),
    "a drive with one motor of two": (
        drive() + contactors("K1", "K2") + motors(6, 6),
        FEED + OUT + "    with wire(K1): load(M1)\n    with wire(K2): load(M2)",
        [over("V1 may supply 12 A to M1 and M2", level="warning")],
    ),
    "a drive with one motor of two, and one is too large": (
        drive() + contactors("K1", "K2") + motors(6, 11),
        FEED + OUT + "    with wire(K1): load(M1)\n    with wire(K2): load(M2)",
        [over("V1 supplies 11 A to M2")],
    ),
    "two motors behind one contactor": (
        drive() + contactors("K1") + motors(6, 6),
        FEED + OUT + "    with wire(K1):\n        load(M1)\n        load(M2)",
        [over("V1 supplies 12 A to M1 and M2")],
    ),
    "a motor always on, and one behind a contactor": (
        drive() + contactors("K1") + motors(6, 6),
        FEED + OUT + "    load(M1)\n    with wire(K1): load(M2)",
        [over("V1 may supply 12 A to M1 and M2", level="warning")],
    ),
    "a rating in VA on an output": (
        # 7967 VA at 460 V on three phases is 10 A.
        'V1 = Inverter("V1", volts_out="460vac", va=7967.4337148)\n' + motors(20),
        FEED + "with power(V1.motor): load(M1)",
        [over("V1 supplies 20 A to M1")],
    ),
    "a type of the user's own": (
        'V1 = Inverter("V1", volts_out="230vac", amps=10)\n' + motors(20),
        FEED + "with power(V1.motor): load(M1)",
        [
            over("V1 supplies 20 A to M1"),
            (*WRONG_VOLTS[:2], WRONG_VOLTS[2].format(230, "218.5..241.5") + "1"),
        ],
    ),
    # The voltage of a drive's output.
    "a motor on the voltage of its drive": (
        drive('volts_out="460vac"') + motors(20),
        FEED + OUT + "    load(M1)",
        [],
    ),
    "a motor that fits a drive of several voltages": (
        drive('volts_out="380..480vac"')
        + 'M1 = Motor("M1", volts="400vac", fla=1).pin(Earth, PE)\n'
        + 'M2 = Motor("M2", volts="460vac", fla=1).pin(Earth, PE)',
        FEED + OUT + "    load(M1)\n    load(M2)",
        [],
    ),
    "a motor above the voltages of its drive": (
        drive('volts_out="200..240vac"') + motors(1),
        FEED + OUT + "    load(M1)",
        [(*WRONG_VOLTS[:2], WRONG_VOLTS[2].format("200..240", "190..252") + "1")],
    ),
    "a bypass on another voltage": (
        drive('volts_out="230vac"') + contactors("K1", "K2") + motors(1),
        FEED + OUT + "    with wire(K1): load(M1)\n" + LINE + "    with wire(K2): load(M1)",
        [
            (
                "volts-mismatch",
                "warning",
                "M1 is built for 460 VAC ±10% (414..506 V), but it can also get "
                "230 VAC ±5% (218.5..241.5 V) from V1",
            )
        ],
    ),
    "a drive with a DC output": (
        drive('volts_out="230vdc"') + motors(1),
        FEED + OUT + "    load(M1)",
        [
            (
                "rating-value",
                "warning",
                "V1.output has three pins, and the build can't tell the voltage between two of "
                "them from 230 VDC, so it checks no load against it",
            )
        ],
    ),
    "a center tap that is written as one part": (
        'T1 = Winding("T1", volts="240vac", va=1000)\nH1 = Heater("H1", volts="120vac")\n'
        'H2 = Heater("H2", fla=4)',
        'H1.pin({"1": T1["X1"], "2": T1["X0"]})\nH2.pin({"1": T1["X1"], "2": T1["X2"]})',
        [
            (
                "volts-mismatch",
                "warning",
                "H1 is built for 120 VAC, but it may get 240 VAC from T1",
            )
        ],
    ),
    "too much on a winding that is written as one part": (
        'T1 = Winding("T1", volts="240vac", va=2400)\nH1 = Heater("H1", fla=20)',
        'H1.pin({"1": T1["X1"], "2": T1["X2"]})',
        [over("T1 may supply 20 A to H1", level="warning")],
    ),
    "three outputs with one rating": (
        'T1 = Three("T1", amps=10)\nH1 = Heater("H1", fla=20)',
        'H1.pin({"1": T1["A"], "2": T1["B"]})',
        [over("T1 supplies 20 A to H1")],
    ),
    # The poles of a soft starter and of other types.
    "a starter with a bypass contactor": (
        STARTER + contactors("K1") + motors(20),
        LINE + "    with wire(Or(S1, K1)): load(M1)",
        [pole("S1 may carry 20 A for M1", "warning")],
    ),
    "one motor behind a starter with feeds of two voltages": (
        drive('volts_out="460vac"') + STARTER + contactors("K1", "K2") + motors(20),
        FEED + OUT + "    with wire(K1) as (A, B, C): ...\n"
        "with power(A, B, C):\n    with wire(S1): load(M1)\n"
        + LINE
        + "    with wire(K2): feed(A, B, C)",
        [pole("S1 carries 20 A for M1")],
    ),
    "two reversing contactors behind a starter": (
        STARTER + contactors("K1", "K2") + motors(20),
        LINE + "    with wire(S1) as (A, B, C): ...\n"
        "with power(A, B, C):\n    with wire(K1): load(M1)\n"
        "with power(C, B, A):\n    with wire(K2): load(M1)",
        [pole("S1 carries 20 A for M1")],
    ),
    "two reversing contactors behind a drive": (
        drive() + contactors("K1", "K2") + motors(20) + "\n" + REACTOR,
        NAMED + "with power(U, V, W):\n    with wire(K1): load(M1)\n"
        "with power(W, V, U):\n    with wire(K2): load(M1)",
        [over("V1 supplies 20 A to M1")],
    ),
    "a star-delta starter behind a starter": (
        STARTER + contactors("K1", "K2") + STAR + 'M1 = Motor6("M1", fla=10)',
        LINE + "    with wire(S1) as (A, B, C): ...\n"
        "with power(A, B, C):\n    with wire(K1) as (D, E, F): ...\n"
        "with power(B, C, A):\n    with wire(K2) as (G, H, I): ...\n"
        'K3.pin({"1": G, "3": H, "5": I, "S": TB[1]})\n'
        'M1.pin({"U1": D, "V1": E, "W1": F, "U2": G, "V2": H, "W2": I})',
        [],
    ),
    "three windings of a star-delta motor, each with its own current": (
        # In delta, each line carries 9.87 A. In a star, it carries the current of one winding.
        # K2 and K3 together would short the lines, so no line is on all three windings.
        STARTER + contactors("K1", "K2") + STAR + HEATERS.replace("AMPS", "5.7"),
        LINE + "    with wire(S1) as (A, B, C): ...\n"
        "with power(A, B, C):\n    with wire(K1) as (D, E, F): ...\n"
        "with power(B, C, A):\n    with wire(K2) as (G, H, I): ...\n"
        'K3.pin({"1": G, "3": H, "5": I, "S": TB[1]})\n'
        'H1.pin({"1": D, "2": G})\nH2.pin({"1": E, "2": H})\nH3.pin({"1": F, "2": I})',
        [],
    ),
    "a star-delta motor that is too large for its starter": (
        STARTER + contactors("K1", "K2") + STAR + 'M1 = Motor6("M1", fla=20)',
        LINE + "    with wire(S1) as (A, B, C): ...\n"
        "with power(A, B, C):\n    with wire(K1) as (D, E, F): ...\n"
        "with power(B, C, A):\n    with wire(K2) as (G, H, I): ...\n"
        'K3.pin({"1": G, "3": H, "5": I, "S": TB[1]})\n'
        'M1.pin({"U1": D, "V1": E, "W1": F, "U2": G, "V2": H, "W2": I})',
        [pole("S1 carries 20 A for M1")],
    ),
    "a starter inside the delta of a motor": (
        # Each pole feeds one lead of six. It carries 8.66 A, the nameplate current over √3. The
        # type pairs no leads, so the build takes the nameplate current for each lead.
        STARTER + 'M1 = Motor6("M1", fla=15)',
        LINE + "    with wire(S1) as (A, B, C): ...\n"
        'M1.pin({"U1": A, "V1": B, "W1": C, "U2": L2, "V2": L3, "W2": L1})',
        [pole("S1 may carry 15 A for M1", "warning")],
    ),
    "three heaters in delta that do not fit": (
        STARTER + HEATERS.replace("AMPS", "6"),
        LINE + "    with wire(S1) as (U, V, W): ...\n" + DELTA,
        [pole("S1 may carry 10.3923 A for H1 and H2", "warning")],
    ),
    "three heaters in a star that no neutral joins": (
        STARTER + HEATERS.replace("AMPS", "12"),
        LINE
        + "    with wire(S1) as (A, B, C): ...\n"
        + "".join(
            f'H{i}.pin({{"1": {x}, "2": TB[1]}})\n' for i, x in ((1, "A"), (2, "B"), (3, "C"))
        ),
        [pole("S1 may carry 12 A for H1", "warning")],
    ),
    "three heaters in a star with one that is smaller": (
        # The middle of the star is not at the potential of the neutral.
        STARTER + HEATERS.replace("AMPS", "12").replace('"H3", fla=12', '"H3", fla=11'),
        LINE
        + "    with wire(S1) as (A, B, C): ...\n"
        + "".join(
            f'H{i}.pin({{"1": {x}, "2": TB[1]}})\n' for i, x in ((1, "A"), (2, "B"), (3, "C"))
        ),
        [pole("S1 may carry 12 A for H1", "warning")],
    ),
    "loads on both halves and the whole of a center tap": (
        RELAY
        + 'T1 = Tapped("T1", volts="240vac", left="120vac", right="120vac")\n'
        + HEATERS.replace("AMPS", "6"),
        'with power(T1["X1"]):\n    with wire(R1) as A: ...\n'
        "with power(A, T1.x0): load(H1)\nwith power(A, T1.x2): load(H2)\n"
        "with power(T1.x0, T1.x2): load(H3)",
        [pole("R1 carries 12 A for H1 and H2")],
    ),
    "a relay in the 0 V of two supplies": (
        RELAY + 'H1 = Horn("H1", ma=6000)\nH2 = Horn("H2", ma=6000)\n'
        'PS1, PS2 = (PowerSupply(t, volts_out="24vdc").pin(Earth, PE) for t in ("PS1", "PS2"))',
        'PS1.pin("-", TB[1])\nPS2.pin("-", TB[1])\nwith power(TB[1]):\n    with wire(R1) as A: ...\n'
        "with power(PS1.pos, ret=A): load(H1)\nwith power(PS2.pos, ret=A): load(H2)",
        [pole("R1 carries 12 A for H1 and H2")],
    ),
    "three poles in parallel": (
        # The build can't tell how the poles share the current.
        'R1 = ThreePole("R1", amps=10)\nH1 = Heater("H1", fla=20)',
        'R1.pin({"1": L1, "3": L1, "5": L1, "2": TB[1], "4": TB[1], "6": TB[1]})\n'
        "with power(TB[1], L2): load(H1)",
        [],
    ),
    "a relay in the neutral": (
        RELAY + 'H1 = Horn("H1", ma=6000)\nH2 = Horn("H2", ma=6000)',
        "with power(X0):\n    with wire(R1) as BACK: ...\n"
        "with power(X1, ret=BACK):\n    load(H1)\n    load(H2)",
        [pole("R1 carries 12 A for H1 and H2")],
    ),
    "a load past the relay": (
        RELAY + 'H1 = Horn("H1", ma=6000)\nH2 = Horn("H2", ma=20000)',
        "with power(X1, ret=X0):\n    with wire(R1): load(H1)\n    load(H2)",
        [],
    ),
    "a relay with loads behind two switches": (
        RELAY
        + 'H1 = Horn("H1", ma=6000)\nH2 = Horn("H2", ma=6000)\n'
        + 'LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")',
        "with power(X1, ret=X0):\n    with wire(R1) as A: ...\n"
        "with power(A, ret=X0):\n    with wire(LS1.no): load(H1)\n    with wire(LS2.no): load(H2)",
        [pole("R1 may carry 12 A for H1 and H2", "warning")],
    ),
    "a Through part of the user's own": (
        'C1 = Cutout("C1", amps=10)\nH1 = Horn("H1", ma=12000)',
        "with power(X1, ret=X0):\n    with wire(C1): load(H1)",
        [pole("C1 carries 12 A for H1")],
    ),
    "a rating that is no current": (
        'C1 = Cutout("C1", watts=10)\nH1 = Horn("H1", ma=12000)',
        "with power(X1, ret=X0):\n    with wire(C1): load(H1)",
        [
            (
                "rating-value",
                "error",
                "the build can't check C1's rating against its loads: "
                "the build can't tell the voltage",
            )
        ],
    ),
    # Parts that other checks cover.
    "an output of a group with a rating per point": (
        'C1 = Card("C1", amps=10)\nH1 = Horn("H1", ma=12000)',
        "with power(X1, ret=X0):\n    with wire(C1.a): load(H1)",
        [],
    ),
    "a fuse, a contactor and an overload": (
        'F1 = FusedDisconnect("F1", amps=10)\nK1 = Contactor("K1", hp=5).pin({"A1": P, "A2": N})\n'
        'OL1 = Overload("OL1", amps=(5, 10)).spare("95", "96", "97", "98")\n' + motors(20),
        LINE + "    with wire(F1, K1, OL1): load(M1)",
        [],
    ),
}


def heaters(amps: float, *ends: tuple[str, ...]) -> tuple[str, str]:
    """Return the declarations and the pins of heaters H1, H2 and so on, each on these points."""
    kinds = ["Heater3" if len(x) == 3 else "Heater" for x in ends]
    devices = [f'H{i} = {k}("H{i}", fla={amps})\n' for i, k in enumerate(kinds, 1)]
    pins = [
        f'H{i}.pin("{pin}", {x})\n'
        for i, points in enumerate(ends, 1)
        for pin, x in enumerate(points, 1)
    ]
    return "".join(devices), "".join(pins)


STAR_POINT = tuple((x, "TB[1]") for x in "ABC")
BEHIND = LINE + "    with wire(S1) as (A, B, C): ...\n"
TWO_FEEDS = (
    LINE + "    with wire(K1, S1) as (A, B, C): ...\n"
    'K2.pin({"1L1": X1, "3L2": X2, "5L3": X3})\n'
    'K2.pin({"2T1": S1["1L1"], "4T2": S1["3L2"], "6T3": S1["5L3"]})\n'
)
OVERLOADS = "".join(
    f'OL{i} = Overload("OL{i}", amps=(5, 10)).spare("95", "96", "97", "98")\n' for i in (1, 2)
)
RELAYED = "with power({}):\n    with wire(R1) as A: ...\n"

# A star of three heaters whose middle is no neutral, because one of them is smaller.
UNEVEN = heaters(6, *STAR_POINT)[0].replace('"H3", fla=6', '"H3", fla=5')

UNKNOWN: dict[str, tuple[str, str, float]] = {
    # The devices, the rows, and the current of the worst line or pole, worked out by hand.
    "a star with no neutral, and a motor": (
        STARTER + UNEVEN + motors(6),
        BEHIND + heaters(6, *STAR_POINT)[1] + "with power(A, B, C): load(M1)",
        12,
    ),
    "a star with no neutral, and a motor, on a drive": (
        drive() + REACTOR + UNEVEN + motors(6),
        FEED
        + OUT
        + "    with wire(R1) as (A, B, C): ...\n"
        + heaters(6, *STAR_POINT)[1]
        + "with power(A, B, C): load(M1)",
        12,
    ),
    "two heaters on a starter with two feeds": (
        STARTER + contactors("K1", "K2") + heaters(9, ("A", "B"), ("A", "C"))[0],
        TWO_FEEDS + heaters(9, ("A", "B"), ("A", "C"))[1],
        9 * math.sqrt(3),
    ),
    "a center tap with one voltage missing": (
        RELAY
        + 'T1 = Tapped("T1", volts="240vac", left="120vac")\n'
        + heaters(6, ("A", "T1.x0"), ("A", "T1.x2"))[0],
        RELAYED.format("T1.x1") + heaters(6, ("A", "T1.x0"), ("A", "T1.x2"))[1],
        12,
    ),
    "a split-phase supply that states no voltage": (
        RELAY + heaters(6, ("A", "Q2"), ("A", "Q0"))[0],
        RELAYED.format("Q1") + heaters(6, ("A", "Q2"), ("A", "Q0"))[1],
        12,
    ),
    "all the loads of one line of a wye of four outputs": (
        RELAY
        + 'T1 = Wye("T1", volts="208vac")\n'
        + heaters(6, ("A", "T1.c"), ("A", "T1.a"), ("A", "T1.n"))[0],
        RELAYED.format("T1.b") + heaters(6, ("A", "T1.c"), ("A", "T1.a"), ("A", "T1.n"))[1],
        6 + 6 * math.sqrt(3),
    ),
    "a center tap that is one part": (
        'T1 = Winding("T1", volts="240vac", amps=10)\n'
        + heaters(5.5, ('T1["X1"]', 'T1["X0"]'), ('T1["X1"]', 'T1["X2"]'))[0],
        heaters(5.5, ('T1["X1"]', 'T1["X0"]'), ('T1["X1"]', 'T1["X2"]'))[1],
        11,
    ),
    "two DC outputs and their minus in one part": (
        'T1 = Split24("T1", volts="24vdc", amps=10)\n'
        + heaters(6, ('T1["+1"]', 'T1["-"]'), ('T1["+2"]', 'T1["-"]'))[0],
        heaters(6, ('T1["+1"]', 'T1["-"]'), ('T1["+2"]', 'T1["-"]'))[1],
        12,
    ),
    "a load on two lines and the neutral of a wye of four outputs": (
        RELAY + 'T1 = Wye("T1", volts="208vac")\n' + heaters(12, ("A", "T1.b", "T1.c"))[0],
        RELAYED.format("T1.n") + heaters(12, ("A", "T1.b", "T1.c"))[1],
        # Between nothing and 12 A, because nothing says which current fla= gives.
        12,
    ),
}


@pytest.mark.parametrize("name", UNKNOWN)
def test_a_sum_is_never_too_low_when_the_build_cannot_tell_an_angle(name: str) -> None:
    devices, rows, truth = UNKNOWN[name]
    found = [
        x for x in said(build(drawing(devices, rows))) if x[0] in ("supply-current", "pole-current")
    ]
    ((_, level, message),) = found
    assert level == "warning"
    assert float(message.split(" A ")[0].split()[-1]) >= truth - 1e-4


@pytest.mark.parametrize("rails", ["X1, X2, X0", "Y1, Y2, Y0", "Q1, Q2, Q0"])
def test_a_load_on_two_lines_and_the_neutral_may_carry_its_amps_in_the_neutral(rails: str) -> None:
    one, two, neutral = rails.split(", ")
    devices, pins = heaters(12, (one, two, "A"))
    built = build(drawing(RELAY + devices, RELAYED.format(neutral) + pins))
    assert said(built) == [pole("R1 may carry 12 A for H1", "warning")]


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_rated_part_is_checked_against_the_loads_that_it_carries(name: str) -> None:
    devices, rows, findings = DRAWINGS[name]
    assert said(build(drawing(devices, rows))) == sorted(findings)


def test_the_carets_are_on_the_stated_values_and_each_hint_says_what_to_do() -> None:
    built = build(drawing(ISSUE, ISSUE_ROWS))
    marked = {}
    for f in built.findings:
        (frame,) = f.frames
        assert frame.caret is not None
        at, column, length = frame.caret
        marked[f.message.split()[0], f.code] = (frame.lines[at][column : column + length], f.hint)
    assert marked.pop(("M1", "volts-mismatch"))[0] == 'volts="460vac"'
    assert marked == {
        (tag, code): (
            f"amps={rating}",
            f"use a {tag} rated {amps} A or more, or move loads off {tag}",
        )
        for tag, code, rating, amps in (
            ("VFD1", "supply-current", 5, 20),
            ("SS1", "pole-current", 5, 20),
            ("SSR1", "pole-current", 1, 5),
        )
    }


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        (
            "a drive with one motor of two",
            "the build can't tell whether M1 and M2 are on at the same time",
        ),
        (
            "three heaters in delta that do not fit",
            "the currents of H1 and H2 are not in phase, and the build assumes one power factor "
            "for both",
        ),
        (
            "three heaters in a star with one that is smaller",
            "the build finds no supply across H1. It follows no supply through another load",
        ),
        (
            "too much on a winding that is written as one part",
            "no load on all three pins of T1.sec shows that they are three lines, so the build "
            "can't tell the current that the rating allows",
        ),
    ],
)
def test_a_warning_says_why_the_current_is_unsure(name: str, reason: str) -> None:
    devices, rows, _ = DRAWINGS[name]
    (found,) = [f for f in build(drawing(devices, rows)).findings if f.code in CODES]
    assert found.hint.startswith(f"{reason}. Check the current by hand. If it is too high, use a ")
    assert found.hint.endswith(" that much, leave it as it is")


def test_the_hint_for_a_rating_in_va_asks_for_va() -> None:
    devices, rows, _ = DRAWINGS["too much on a winding that is written as one part"]
    (found,) = [f for f in build(drawing(devices, rows)).findings if f.code in CODES]
    assert "use a T1 rated 4800 VA or more, or move loads off T1." in found.hint


def test_a_motor_below_the_voltage_of_its_drive_gets_the_range_to_write() -> None:
    motor = 'M1 = Motor("M1", volts="400vac", fla=1).pin(Earth, PE)'
    built = build(drawing(drive('volts_out="480vac"') + motor, FEED + OUT + "    load(M1)"))
    (found,) = [f for f in built.findings if f.code in CODES]
    fix = 'write volts_out="400..480vac"'
    assert f"{fix} if V1 can be set to 400 VAC" in found.hint
    fixed = drive('volts_out="400..480vac"') + motor
    assert not said(build(drawing(fixed, FEED + OUT + "    load(M1)")))


def test_a_starter_is_checked_whichever_way_it_is_wired() -> None:
    # No row passes the starter, and the supply states no voltage.
    pins = 'S1.pin({"1L1": L1, "3L2": L2, "5L3": L3, "2T1": TB[1], "4T2": TB[2], "6T3": TB[3]})\n'
    text = drawing(STARTER + motors(20), pins + "with power(TB[1], TB[2], TB[3]): load(M1)")
    text = text.replace('"L3", volts="480vac"', '"L3"')
    assert said(build(text)) == [pole("S1 carries 20 A for M1")]


@pytest.mark.parametrize("options", ['volts_out="460vac", amps=10', "amps=10"])
def test_the_order_of_the_file_changes_no_finding(options: str) -> None:
    # The two sums of K1 and K2 are equal, so the order could pick one of them.
    devices = drive(options) + contactors("K1", "K2") + motors(11, 11)
    rows = [f"{OUT}    with wire(K{i}): load(M{i})" for i in (1, 2)]
    lines = devices.splitlines()
    one, two = (
        said(build(drawing("\n".join(lines[::step]), FEED + "\n".join(rows[::step]))))
        for step in (1, -1)
    )
    assert one == two == [over("V1 supplies 11 A to M1")]


def test_a_supply_total_leaves_the_loads_of_a_drive_out() -> None:
    # The minus of PS1 is on V, one line of the drive. H1 gets its voltage from the drive alone.
    built = build(
        drawing(
            drive()
            + REACTOR
            + 'PS1 = PowerSupply("PS1", volts_out="24vdc", amps=1).pin(Earth, PE).spare("+")\n'
            + 'H1 = Heater("H1", fla=5)',
            NAMED + "with power(L1, ret=L2): load(PS1)\n"
            'PS1.pin("-", V)\nwith power(U, V): load(H1)',
        )
    )
    (supply,) = built.supplies
    assert (supply.device, supply.counted) == ("PS1", ())


# ── Random loads against a slow definition ──────────────────────────────

THIRD = cmath.rect(1, math.radians(120))
SUPPLIES: dict[str, tuple[complex, complex, complex]] = {
    "V1.output": (1, THIRD.conjugate(), THIRD),
    "L1, L2, L3": (1, THIRD.conjugate(), THIRD),
    "X1, X2, X0": (1, THIRD.conjugate(), 0),
    "Y1, Y2, Y0": (1, -1, 0),
}
"""What feeds the drive's output or the poles, with the potential of each of its lines."""
FUSES = 'S1 = FusedDisconnect("S1", amps=10)\n'


@dataclass(frozen=True)
class Loads:
    """Loads behind one drive, one starter or three fuses, each with its lines, its amps and its contactor.

    The return of a load on two lines is on the second one. `rows` says
    whether a row passes the poles, or `.pin()` alone wires them.
    """

    supply: str
    rows: bool
    each: tuple[tuple[tuple[int, ...], float, str], ...]

    def text(self, poles: str = STARTER) -> str:
        used = sorted({k for *_, k in self.each if k})
        devices = (drive() if self.supply == "V1.output" else poles) + REACTOR + contactors(*used)
        if self.supply == "V1.output":
            rows = FEED + OUT
        elif self.rows:
            rows = f"with power({self.supply}):\n    with wire(S1) as (X, Y, Z): ...\n"
            rows += "with power(X, Y, Z):\n"
        else:
            ends = zip(("1L1", "3L2", "5L3"), self.supply.split(", "), strict=True)
            pins = [f'"{pin}": {rail}' for pin, rail in ends]
            pins += [f'"{pin}": TB[{i}]' for i, pin in enumerate(("2T1", "4T2", "6T3"), 1)]
            rows = f"S1.pin({{{', '.join(pins)}}})\nwith power(TB[1], TB[2], TB[3]):\n"
        rows += "    with wire(R1) as (A1, A2, A3): ...\n"
        for k in used:
            rows += f"with power(A1, A2, A3):\n    with wire({k}) as ({k}1, {k}2, {k}3): ...\n"
        for i, (ends, amps, k) in enumerate(self.each, 1):
            points = [f"{k or 'A'}{end + 1}" for end in ends]
            if len(ends) == 3:
                devices += f'H{i} = Heater3("H{i}", fla={amps})\n'
                rows += f"with power({', '.join(points)}): load(H{i})\n"
            else:
                devices += f'H{i} = Horn("H{i}", ma={amps * 1000})\n'
                rows += f"with power({points[0]}, ret={points[1]}): load(H{i})\n"
        return drawing(devices, rows)

    def currents(self) -> tuple[float, float]:
        """Return the largest sure current, and the largest of any loads in one line.

        Loads give a sure current when they are in phase in one line, behind
        one contactor or behind none. Loads in front of the contactors and
        behind the same one are on with them. In a neutral, these may take so
        much away that the line carries less.

        Only a load on all three lines shows that the drive's output is
        three-phase. Without one, the loads of a line add up in full.
        """
        known = self.supply != "V1.output" or any(len(ends) == 3 for ends, *_ in self.each)
        volts = SUPPLIES[self.supply]
        sure = most = 0.0
        for line in range(3):
            sums = [0j]
            flows: dict[str, complex] = {"": 0j, "K1": 0j, "K2": 0j}
            same: dict[tuple[object, ...], list[float]] = {}
            for ends, amps, k in self.each:
                if line in ends:
                    away = sum(volts[line] - volts[e] for e in ends)
                    current = amps * away / abs(away) if known else amps
                    phase = round(cmath.phase(away), 6) if known else frozenset(ends)
                    same.setdefault((k, phase), []).append(amps)
                    for x in flows if k == "" else (k,):
                        flows[x] += current
                    # The load may be off.
                    sums += [x + current for x in sums]
            most = max(most, *map(abs, sums))
            for (k, _), group in same.items():
                each = [x for x in (sum(group), *group) if x <= abs(flows[str(k)]) + 1e-9]
                sure = max(sure, *each, 0.0)
        return sure, most


@st.composite
def some_loads(draw: st.DrawFn) -> Loads:
    supply = draw(st.sampled_from(sorted(SUPPLIES)))
    ends: list[tuple[int, ...]] = list(itertools.permutations(range(3), 2))
    if 0 not in SUPPLIES[supply]:
        ends.append((0, 1, 2))
    one = st.tuples(
        st.sampled_from(ends), st.sampled_from([2.0, 3.5, 6.0]), st.sampled_from(["", "K1", "K2"])
    )
    return Loads(supply, draw(st.booleans()), tuple(draw(st.lists(one, min_size=1, max_size=5))))


def agrees(loads: Loads) -> None:
    """Ask that the build reports the currents of the slow definition when they are over 10 A."""
    sure, most = loads.currents()
    found = said(build(loads.text()))
    if not found:
        assert most <= 10 + 1e-9
        return
    ((code, level, message),) = found
    assert code == ("supply-current" if loads.supply == "V1.output" else "pole-current")
    assert level == ("error" if sure > 10 + 1e-9 else "warning")
    amps = float(message.split(" A ")[0].split()[-1])
    assert amps > 10
    assert math.isclose(amps, sure if level == "error" else most, abs_tol=1e-4)


def fuses_agree(loads: Loads) -> None:
    """Ask that three fuses in the place of the starter carry the currents of the slow definition."""
    if loads.supply == "V1.output":
        return
    sure, most = loads.currents()
    # The pins of the fuses are 1 to 6, and those of the starter are 1L1 to 6T3.
    built = build(re.sub(r'"(\d)[LT]\d":', r'"\1":', loads.text(FUSES)))
    (guard,) = built.protections
    amps = max(pole.amps for pole in guard.poles)
    assert math.isclose(amps, most, abs_tol=1e-4)
    found = [f for f in built.findings if f.code == "protection-current"]
    if amps <= 8:
        assert not found
        return
    ((level, message),) = [(f.level, f.message) for f in found]
    assert level == ("error" if sure > 10 + 1e-9 else "warning")
    assert ("over its rating" in message) == (amps > 10)
    assert math.isclose(float(message.split(" A ")[0].split()[-1]), amps, abs_tol=1e-4)


def test_a_fixed_set_of_loads_agrees_with_the_slow_definition() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out.
    @settings(max_examples=60, derandomize=True, database=None, deadline=None)
    @given(some_loads())
    def run(loads: Loads) -> None:
        agrees(loads)
        fuses_agree(loads)

    run()


@settings(max_examples=1000, deadline=None, suppress_health_check=(HealthCheck.too_slow,))
@given(loads=some_loads())
def test_any_loads_agree_with_the_slow_definition(loads: Loads) -> None:
    agrees(loads)
    fuses_agree(loads)
