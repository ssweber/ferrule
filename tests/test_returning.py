"""What a part with a stated rating carries, when loads return through it or never pass it.

Every rating and draw in these drawings is made up.

`plain()` turns off both changes that opened.py makes to the sums of the
walk, so a build gives what the walk alone finds for an output and a
contactor. The tests at the end compare the two builds. They do it on the
drawings of this file, on those of test_unrated.py, on the examples and on
random circuits. `trial()` closes every set of contacts of a random circuit
that shorts nothing, and it reads no code of ferrule. It says which loads a
part ever carries, which ones never stay on without the part, and the
largest current through the part. The current of a fuse, which comes from
currents.py, is compared with that one.
"""

from __future__ import annotations

import cmath
import itertools
import math
import re
import tempfile
from collections import defaultdict
from collections.abc import Callable, Collection, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_unrated import CASES, follow
from test_unrated import returning as unrated_drawing

import ferrule
from ferrule import motors, opened
from ferrule.built import BuiltCurrent, BuiltProject
from ferrule.capacity import reach
from ferrule.circuit import PoleKey
from ferrule.model import Model
from ferrule.opened import Carried

EXAMPLES = Path(__file__).parent.parent / "examples"

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Group, Input, Load, Return, Source, Through
from ferrule.quantities import Amps

class Lamp(Device):
    takes = {"fla": ("draw", "lamp"), "hp": ("size", "lamp")}
    lamp = Load("1", Return("2"))

class Heater(Device):
    takes = {"fla": ("draw", "element"), "hp": ("size", "element")}
    element = Load("1", "2", "3")

class FourWire(Device):
    takes = {"fla": ("draw", "element")}
    element = Load("1", "2", "3", Return("4"))

class In1(Device):
    x = Input("1", Return("2"))

class Break1(Device):
    contact = Contact(nc=("1", "2"))

class Switch1(Device):
    contactor = True
    takes = {"hp": ("rating", "poles")}
    poles = Through("1", "2")

class Trip1(Device):
    takes = {"amps": ("setting", "poles")}
    poles = Through("1", "2")

class Transformer3(Device):
    y1 = Source("Y1")
    y2 = Source("Y2")
    y3 = Source("Y3")

class Card(Device):
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V", per_point=Amps(0.5), per_common=Amps(0.6))

PE = Rail.earth("PE")
H, N = Rail.supply("H", neutral="N", volts="120vac")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
X1, X2, X3, X0 = Rail.supply("X1", "X2", "X3", neutral="X0", volts="208y/120vac")
with Location("Main"):
    PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")
    P, M = PWS1.pos("P"), PWS1.neg("M")
    PWS2 = PowerSupply("PWS2", volts_out="24vdc", phases=3).pin({Earth: PE, "-": M})
    PWS2.spare("L1", "L2", "L3")
    Q = PWS2.pos("Q")
    TB = Strip("TB", T=Terminals(3))
    T1 = Transformer3("T1")
"""
CODES = (
    "protection-current",
    "contactor-hp",
    "contactor-unchecked",
    "overload-range",
    "overload-unchecked",
    "point-current",
    "common-current",
)


def drawing(devices: str, rows: str) -> str:
    """Return a drawing with the types and supplies of `HEAD`, *devices* in Main and *rows* in S."""
    lines: list[str] = [HEAD.rstrip()]
    lines += [f"    {line}" for line in devices.strip().splitlines()]
    lines += ['with Sheet("S"):', *(f"    {line}" for line in rows.strip().splitlines())]
    return "\n".join(lines) + "\n"


def build(text: str) -> BuiltProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))


def said(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the level and the message of each finding of a check of a stated rating."""
    return [(f.level, f.message) for f in built.findings if f.code in CODES]


def the_pole(built: BuiltProject, device: str = "F1") -> BuiltCurrent:
    (pole,) = next(x for x in built.protections if x.device == device).poles
    return pole


# ── Drawings ────────────────────────────────────────────────────────────

FUSED = 'F1 = Fuse("F1", amps=0.5)\nLS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
TWO = FUSED + 'V1 = Lamp("V1", fla=0.4)\nV2 = Lamp("V2", fla=0.4)'
BACK = "with power({}):\n    with wire(F1) as BACK: ...\n"
OVER = [("error", "F1 carries 0.8 A for V1 and V2, over its rating of 0.5 A")]
MAY_OVER = [("warning", "F1 may carry 0.8 A for V1 and V2, over its rating of 0.5 A")]
ONE_LINE = "with power({}):\n    with wire(CB1) as LINE: ...\nMA.pin(Return, And(C1, LINE))\n"
MOTORS = (
    'CB1 = Breaker("CB1", poles=1, amps=50)\n'
    'MA = Lamp("MA", hp=5, fla=9)\nMB = Lamp("MB", hp=10, fla=16)\nC1 = '
)
MOTOR_ROWS = ONE_LINE.format("L2") + "with power(L1): load(MA)\nwith power(LINE, ret=L3): load(MB)"
SINKING = 'CD1 = Card("CD1")\nV1 = Lamp("V1", fla=0.55)\nV2 = Lamp("V2", fla=0.2)'

DRAWINGS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "a load on a fused neutral": (
        'F1 = Fuse("F1", amps=0.5)\nV1 = GasValve("V1", va=120)',
        BACK.format("N") + "with power(H, ret=BACK): load(V1)",
        [("error", "F1 carries 1 A for V1, over its rating of 0.5 A")],
    ),
    "a load that returns past the fuse": (
        FUSED + 'V1 = Lamp("V1", fla=0.3)\nV2 = Lamp("V2", fla=5)',
        BACK.format("N") + "with power(H, ret=BACK): load(V1)\nwith power(H, ret=N): load(V2)",
        [],
    ),
    "a three-phase load with a neutral": (
        'F1 = Fuse("F1", amps=0.5)\nV1 = FourWire("V1", fla=10)',
        # The neutral carries nothing when the load is balanced, and 10 A when one line is on.
        BACK.format("X0") + "V1.pin(Return, BACK)\nwith power(X1, X2, X3): load(V1)",
        [("warning", "F1 may carry 10 A for V1, over its rating of 0.5 A")],
    ),
    "a contactor in the return of a motor": (
        MOTORS + 'Switch1("C1", hp=3)',
        MOTOR_ROWS,
        [("error", "C1 is rated 3 hp, and it switches MA, which is 5 hp.")],
    ),
    "a contactor that is large enough for that motor": (
        MOTORS + 'Switch1("C1", hp=5)',
        MOTOR_ROWS,
        [],
    ),
    "an overload in the return of a motor": (
        MOTORS + 'Trip1("C1", amps=(2, 4))',
        MOTOR_ROWS,
        [("error", "C1 can be set to 4 A at most, below MA's nameplate current of 9 A")],
    ),
    "an overload that suits that motor": (
        MOTORS + 'Trip1("C1", amps=(8, 10))',
        MOTOR_ROWS,
        [],
    ),
    "two loads on one hot line": (
        TWO,
        BACK.format("X0") + "with power(X1, ret=BACK):\n    load(V1)\n    load(V2)",
        OVER,
    ),
    "one load behind a contact in the return": (
        TWO,
        BACK.format("N") + "V1.pin(Return, And(LS1.no, BACK))\nV2.pin(Return, BACK)\n"
        "with power(H):\n    load(V1)\n    load(V2)",
        MAY_OVER,
    ),
    "two loads on two hot lines": (
        TWO,
        BACK.format("X0")
        + "with power(X1, ret=BACK): load(V1)\nwith power(X2, ret=BACK): load(V2)",
        [],
    ),
    "two supplies with one minus": (
        TWO,
        BACK.format("M") + "with power(P, ret=BACK): load(V1)\nwith power(Q, ret=BACK): load(V2)",
        OVER,
    ),
    "two lines on an output that may be a center tap": (
        # The transformer states no voltage, so the build can't tell the angles.
        TWO,
        BACK.format("T1.y2")
        + "with power(T1.y1, ret=BACK): load(V1)\nwith power(T1.y3, ret=BACK): load(V2)",
        MAY_OVER,
    ),
    "a contact beside the fuse": (
        # With LS2 open, F1 carries the 5 A.
        FUSED + 'V1 = Lamp("V1", fla=5)',
        BACK.format("N").replace("F1", "Or(F1, LS2.no)") + "with power(H, ret=BACK): load(V1)",
        [("warning", "F1 may carry 5 A for V1, over its rating of 0.5 A")],
    ),
    "a contact to another supply beside the fuse": (
        # With LS1 closed, PWS2 feeds V1 too.
        FUSED + 'V1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\nLS1.pin({'13': Q, '14': X})\n"
        "with power(X, ret=M): load(V1)",
        [("warning", "F1 may carry 5 A for V1, over its rating of 0.5 A")],
    ),
    "a contact between two fuses of one supply": (
        # With LS1 closed, the two fuses share the 5 A.
        FUSED + 'F2 = Fuse("F2", amps=0.5)\nV1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\nwith power(P):\n    with wire(F2) as Y: ...\n"
        "LS1.pin({'13': Y, '14': X})\nwith power(X, ret=M): load(V1)",
        [
            ("warning", "F1 may carry 5 A for V1, over its rating of 0.5 A"),
            ("warning", "F2 may carry 5 A for V1, over its rating of 0.5 A"),
        ],
    ),
    "a load on the fuse, and one that changes over to another supply": (
        # LS3 is never on both supplies, so no path leads from Q to V1. The 5 A of V1 are sure, and
        # the 0.1 A of V2 depend on LS3.
        FUSED + 'LS3 = FloatSwitch("LS3")\nF2 = Fuse("F2", amps=5)\n'
        'V1 = Lamp("V1", fla=5)\nV2 = Lamp("V2", fla=0.1)',
        "with power(P):\n    with wire(F1) as X: ...\nwith power(Q):\n    with wire(F2) as Y: ...\n"
        "LS3.pin({'1': TB[1], '2': X, '4': Y})\n"
        "with power(X, ret=M): load(V1)\nwith power(TB[1], ret=M): load(V2)",
        [("error", "F1 may carry 5.1 A for V1 and V2, over its rating of 0.5 A")],
    ),
    "a load on a changeover contact between two supplies": (
        # In one position of LS3, F1 carries the whole 5 A.
        FUSED + 'LS3 = FloatSwitch("LS3")\nV1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\n"
        "LS3.pin({'1': TB[1], '2': X, '4': Q})\nwith power(TB[1], ret=M): load(V1)",
        [("error", "F1 carries 5 A for V1, over its rating of 0.5 A")],
    ),
    "a load on a changeover contact between a supply and an output of another one": (
        # In one position of LS3, F1 carries the whole 5 A.
        FUSED + 'LS3 = FloatSwitch("LS3")\nCD1 = Card("CD1").spare("B")\nV1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\nCD1.pin({'V': Q, 'A': TB[2]})\n"
        "LS3.pin({'1': TB[1], '2': X, '4': TB[2]})\nwith power(TB[1], ret=M): load(V1)",
        [("error", "F1 carries 5 A for V1, over its rating of 0.5 A")],
    ),
    "a load on a changeover contact between a fuse and the same supply": (
        # In one position of LS3, F1 carries the whole 5 A.
        FUSED + 'LS3 = FloatSwitch("LS3")\nV1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\n"
        "LS3.pin({'1': TB[1], '2': X, '4': P})\nwith power(TB[1], ret=M): load(V1)",
        [("error", "F1 carries 5 A for V1, over its rating of 0.5 A")],
    ),
    "a load whose way back opens the contact to another supply": (
        # V1 is on only in HAND, and there Q is off X. So F1 carries the whole 5 A.
        FUSED + 'SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")\n'
        'V1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(F1) as X: ...\n"
        "SS1.pin({'13': M, '14': TB[2], '23': Q, '24': X})\n"
        "with power(X, ret=TB[2]): load(V1)",
        [("error", "F1 carries 5 A for V1, over its rating of 0.5 A")],
    ),
    "a load that two contacts change over between two transformers": (
        # Nothing states a voltage or a minus here, so the supplies may be AC. With both contacts
        # closed, they would then be a short.
        FUSED + 'T2 = Transformer3("T2")\nV1 = Lamp("V1", fla=5)',
        "with power(T1.y1):\n    with wire(F1, LS1.no): feed(TB[1])\n"
        "LS2.pin({'13': T2.y1, '14': TB[1]})\nwith power(TB[1], ret=T1.y3): load(V1)",
        [("error", "F1 carries 5 A for V1, over its rating of 0.5 A")],
    ),
    "two loads that are never on together": (
        # Y is on P or on M. V1 is on only in the first state, and V2 only in the second one.
        TWO + '\nF9 = Fuse("F9", amps=5)',
        "with power(P):\n    with wire(F9) as S: ...\nwith power(S):\n    with wire(LS1.no) as Y: ...\n"
        "LS2.pin({'13': Y, '14': M})\nwith power(Y):\n    with wire(F1) as X: ...\n"
        "with power(X, ret=M): load(V1)\nwith power(S, ret=X): load(V2)",
        [],
    ),
    "a fuse in a return to a point that feeds another load": (
        # F1 carries V1 only. The walk from F1 also reaches V2.
        FUSED + 'F2 = Fuse("F2", amps=6)\nV1 = Lamp("V1", fla=0.3)\nV2 = Lamp("V2", fla=4)',
        "with power(X2):\n    with wire(F2) as X: ...\nV1.pin(Return, And(F1, X))\n"
        "with power(X1): load(V1)\nwith power(X, ret=X0): load(V2)",
        [],
    ),
    "a load from one point to the same point past the fuse": (
        # W is on P or on M, so both ends of V1 are on the one or on the other.
        FUSED + 'LS3 = LimitSwitch("LS3")\nV1 = Lamp("V1", fla=5)',
        "with power(P):\n    with wire(LS1.no) as W: ...\nLS2.pin({'13': W, '14': M})\n"
        "with power(W):\n    with wire(LS3.no) as A: ...\n    with wire(F1) as B: ...\n"
        "with power(A, ret=B): load(V1)",
        [],
    ),
    "two loads beside the contacts of one path": (
        # V1 is on only with LS2 open, and V2 only with LS1 open. With both closed, P is on M.
        # The build finds a state of the contacts for each load alone, so it adds the two loads.
        TWO,
        "with power(M):\n    with wire(F1) as X: ...\nwith power(P):\n    with wire(LS1.no) as W: ...\n"
        "LS2.pin({'13': W, '14': X})\n"
        "with power(W, ret=X): load(V1)\nwith power(P, ret=W): load(V2)",
        MAY_OVER,
    ),
    "a load beside a contact that has both ends on one point": (
        FUSED + 'V1 = Lamp("V1", fla=5)',
        "with power(M):\n    with wire(F1) as X: ...\nLS1.pin({'13': X, '14': P})\n"
        "LS2.pin({'13': X, '14': TB[1]})\nwith power(TB[1], ret=X): load(V1)",
        [],
    ),
    "three lines behind one contactor, on a fused neutral": (
        # K1 switches the three lines together, so the neutral carries nothing. No load has a
        # fuse of its own that could leave one line alone.
        FUSED + 'K1 = Contactor("K1")\n'
        'V1 = Lamp("V1", fla=8)\nV2 = Lamp("V2", fla=8)\nV3 = Lamp("V3", fla=8)',
        BACK.format("X0") + "with power(X1, X2, X3):\n    with wire(K1) as (A, B, C): ...\n"
        "with power(A, ret=BACK): load(V1)\nwith power(B, ret=BACK): load(V2)\n"
        "with power(C, ret=BACK): load(V3)",
        [("warning", "F1 may carry 8 A for V1, over its rating of 0.5 A")],
    ),
    "two loads on one pair of points with two supplies": (
        TWO,
        BACK.format("M")
        + "with power(P):\n    with wire(LS1.no) as W: ...\nLS2.pin({'13': W, '14': Q})\n"
        "with power(W, ret=BACK):\n    load(V1)\n    load(V2)",
        [("error", "F1 carries 0.8 A for V1 and V2, over its rating of 0.5 A")],
    ),
    "a fuse in the return of an input, on a point that feeds a load": (
        # F1 carries only the input's current, which the drawing doesn't state.
        FUSED + 'F9 = Fuse("F9", amps=20)\nV1 = Lamp("V1", fla=8)\nI1 = In1("I1")',
        "with power(M):\n    with wire(F9) as X: ...\nwith power(X, ret=P): load(V1)\n"
        "I1.pin({'1': P, '2': And(F1, X)})",
        [],
    ),
    "a load on a fuse": (
        'F1 = Fuse("F1", amps=0.5)\nV1 = Lamp("V1", fla=0.6)',
        "with power(P):\n    with wire(F1) as X: ...\nwith power(X, ret=M): load(V1)",
        [("error", "F1 carries 0.6 A for V1, over its rating of 0.5 A")],
    ),
    "two loads side by side on a fuse": (
        TWO,
        "with power(P):\n    with wire(F1) as X: ...\n"
        "with power(X, ret=M):\n    load(V1)\n    load(V2)",
        OVER,
    ),
    "a fuse behind a contact": (
        TWO,
        "with power(P):\n    with wire(LS1.no, F1) as X: ...\n"
        "with power(X, ret=M):\n    load(V1)\n    load(V2)",
        OVER,
    ),
    "two fuses on two lines of a transformer": (
        'F1 = Fuse("F1", amps=0.5)\nF2 = Fuse("F2", amps=0.5)\nV1 = Lamp("V1", fla=0.6)',
        "with power(T1.y1):\n    with wire(F1) as X: ...\n"
        "with power(T1.y2):\n    with wire(F2) as Y: ...\nwith power(X, ret=Y): load(V1)",
        [
            ("error", "F1 carries 0.6 A for V1, over its rating of 0.5 A"),
            ("error", "F2 carries 0.6 A for V1, over its rating of 0.5 A"),
        ],
    ),
    "a load on a selector that turns its current around": (
        # In REV, one lead is on P past F1. F1 then feeds the other lead, and V1 is off.
        FUSED + 'SS1 = Selector("SS1", positions="FWD OFF REV", contacts="FWD FWD REV REV")\n'
        'V1 = Lamp("V1", fla=0.7)',
        "with power(P):\n    with wire(F1) as X: ...\nSS1.pin({'13': X, '14': TB[1], '23': TB[2], "
        "'24': M, '33': P, '34': TB[1], '43': X, '44': TB[2]})\n"
        "with power(TB[1], ret=TB[2]): load(V1)",
        [("error", "F1 carries 0.7 A for V1, over its rating of 0.5 A")],
    ),
    "two loads in series beside a third one, while a timer runs": (
        # K1 is on, and neither delay is over. TB1 then has no source, so F1 carries V3, and V1 and
        # V2 in series.
        'F1 = Fuse("F1", amps=0.5)\nclass Wide(Contactor): front2 = Attach(kind="aux-front")\n'
        'K1 = Wide("K1", aux="NO NC").mount(\n    TimerBlock(on_delay="5 s"), '
        'TimerBlock(on_delay="9 s", timed="NO NC")\n)\n'
        'V1, V2, V3 = [Lamp(f"V{n}", fla=0.4) for n in (1, 2, 3)]',
        "with power(P):\n    with wire(F1) as X: ...\n"
        "K1.pin({'21': TB[1], '22': P, '67': M, '68': TB[1]})\n"
        "K1.pin({'13': X, '14': TB[2], '55': TB[2], '56': TB[3]})\n"
        "with power(X, ret=TB[1]): load(V1)\nwith power(TB[1], ret=M): load(V2)\n"
        "with power(TB[3], ret=M): load(V3)",
        [("warning", "F1 may carry 0.8 A for V1 and V3, over its rating of 0.5 A")],
    ),
    "two loads in series to a supply of 12 V, beside a third one": (
        # With K1 off, F1 carries V3, and the current from 24 V to 12 V through V1 and V2.
        'PWS3 = PowerSupply("PWS3", volts_out="12vdc", phases=3).pin({Earth: PE, "-": M})\n'
        'PWS3.spare("L1", "L2", "L3")\nF1 = Fuse("F1", amps=0.5)\n'
        'K1 = ControlRelay("K1", contacts="NO NC").spare("coil")\n'
        'V1, V2, V3 = [Lamp(f"V{n}", fla=0.4) for n in (1, 2, 3)]',
        "with power(P):\n    with wire(F1) as X: ...\n"
        "K1.pin({'13': M, '14': TB[1], '21': X, '22': TB[3]})\n"
        "with power(X, ret=TB[1]): load(V1)\nwith power(TB[1], ret=PWS3.pos('W')): load(V2)\n"
        "with power(TB[3], ret=M): load(V3)",
        [("warning", "F1 may carry 0.8 A for V1 and V3, over its rating of 0.5 A")],
    ),
    "a sinking card": (
        SINKING,
        "with power(M):\n    with wire(CD1.a) as A: ...\n    with wire(CD1.b) as B: ...\n"
        "with power(P, ret=A): load(V1)\nwith power(P, ret=B): load(V2)",
        [
            ("error", "CD1's outs carry 0.75 A together, over their rating of 0.6 A per common"),
            ("error", "CD1.a carries 0.55 A for V1, over its rating of 0.5 A per point"),
        ],
    ),
}


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_part_is_checked_against_the_loads_that_it_carries(name: str) -> None:
    devices, rows, findings = DRAWINGS[name]
    assert sorted(said(build(drawing(devices, rows)))) == sorted(findings)


@pytest.mark.parametrize(
    ("back", "level"),
    [("X1", OVER), ("X2", [])],
    ids=["one line", "two lines"],
)
def test_the_order_of_the_file_changes_no_returning_current(
    back: str, level: list[tuple[str, str]]
) -> None:
    rows = [
        f"with power({back}, ret=BACK): load(V2)",
        "with power(X1, ret=BACK): load(V1)",
    ]
    devices = TWO.splitlines()
    one, two = (
        build(drawing("\n".join(devices[::step]), BACK.format("X0") + "\n".join(rows[::step])))
        for step in (1, -1)
    )
    assert said(one) == said(two) == level
    assert the_pole(one) == the_pole(two)


def test_a_load_that_adds_to_no_sum_is_listed() -> None:
    devices, rows, _ = DRAWINGS["two loads on two hot lines"]
    why = "V2.lamp: the build can't tell how much of its current adds to this sum"
    assert the_pole(build(drawing(devices, rows))) == BuiltCurrent("2", 0.4, ("V1.lamp",), (why,))


def test_a_returning_load_that_states_no_draw_is_listed() -> None:
    rows = BACK.format("N") + "with power(H, ret=BACK):\n    load(V1)\n    load(V2)"
    built = build(drawing(TWO.replace('"V2", fla=0.4', '"V2"'), rows))
    assert the_pole(built) == BuiltCurrent("2", 0.4, ("V1.lamp",), ("V2.lamp: states no draw",))


def test_the_motors_name_the_parts_that_carry_them() -> None:
    built = build(drawing(MOTORS + 'Switch1("C1", hp=3)', MOTOR_ROWS))
    assert {x.device: x.contactors for x in built.motors} == {"MA": ("C1",), "MB": ()}


def test_a_returning_motor_hides_no_finding_of_a_motor_that_the_overload_feeds() -> None:
    # MA is fed through C1, and MB returns through it.
    devices = 'C1 = Trip1("C1", amps=(2, 4))\nMA = Lamp("MA", fla=9)\nMB = Lamp("MB", fla=3)'
    rows = (
        "with power(L2):\n    with wire(C1) as X: ...\n"
        "with power(X, ret=L1): load(MA)\nwith power(L3, ret=X): load(MB)"
    )
    text = "C1 can be set to 4 A at most, below MA's nameplate current of 9 A"
    assert said(build(drawing(devices, rows))) == [("error", text)]


# ── The build against the walk alone ────────────────────────────────────


@contextmanager
def plain() -> Generator[None]:
    """Build with the sums of the walk alone: no load is left out, and no returning load counts."""

    def walked(model: Model, poles: Collection[PoleKey], seen: set[int] | None = None) -> Carried:
        walk = reach(model)
        if seen is None:
            seen = set()
            for pole in poles:
                a, b = (
                    model.point_of.get(model.collected.pin(pole.rec, pin.name)) for pin in pole.pins
                )
                seen |= walk.walk(opened.load_side(walk, a, b))
        return Carried((), (), (), (), False, tuple(walk.fed(seen)[0]))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(opened, "carried_by", walked)
        patch.setattr(motors, "carried_by", walked)
        yield


def currents(built: BuiltProject) -> dict[tuple[str, str | None], BuiltCurrent]:
    """Return each current of a group of *built*, by its device and the name of its output."""
    found: dict[tuple[str, str | None], BuiltCurrent] = {}
    for group in built.groups:
        for each in (*group.currents, *([group.common] if group.common is not None else [])):
            found[group.device, each.part] = each
    return found


def differs_only_by_returning_loads(built: BuiltProject, walked: BuiltProject) -> set[str]:
    """Ask that each current is a sum of the walk, or one of returning loads that is larger.

    A sum of the walk may lack loads. Return their names. A finding of an
    output may differ only where a current does.
    """
    new, old = currents(built), currents(walked)
    assert new.keys() == old.keys()
    gone: set[str] = set()
    changed = set()
    for key, was in old.items():
        now = new[key]
        listed = {x.split(":")[0] for x in now.uncounted}
        away = set(was.counted) - set(now.counted) - listed
        gone |= away
        if now.amps != was.amps:
            changed.add(key[0])
        if set(now.counted) <= set(was.counted):
            assert away or now == was or now.amps == was.amps
        else:
            assert not set(now.counted) & set(was.counted)
            assert away or now.amps > was.amps
    for one, two in ((built, walked), (walked, built)):
        for finding in {*said(one)} - {*said(two)}:
            name = finding[1].split()[0].split("'")[0].split(".")[0]
            assert name in changed or "hp" in finding[1] or "can be set" in finding[1]
    return gone


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_drawing_differs_from_the_walk_only_by_returning_loads(name: str) -> None:
    text = drawing(*DRAWINGS[name][:2])
    with plain():
        walked = build(text)
    differs_only_by_returning_loads(build(text), walked)


@pytest.mark.parametrize("name", CASES)
def test_an_unrated_drawing_differs_from_the_walk_only_by_returning_loads(name: str) -> None:
    case = CASES[name]
    text = follow(unrated_drawing(case), case.tag, case.rating)
    with plain():
        walked = build(text)
    differs_only_by_returning_loads(build(text), walked)


@pytest.mark.parametrize("file", ["pump/pump.py", "tumbler/tumbler.py"])
def test_an_example_gets_the_findings_of_the_walk(file: str) -> None:
    project = ferrule.record(EXAMPLES / file)
    with plain():
        walked = ferrule.build(project)
    assert said(ferrule.build(project)) == said(walked)


# ── Random circuits against a trial of every state ──────────────────────

RATED, RATED_COMMON, RATED_HP = 0.5, 0.6, 3
# The outputs of a transformer. Nothing says whether one of them is a center tap.
TAPS = ("T1.y1", "T1.y2", "T1.y3")
SOURCES = ("PM", "PQM", ("X1", "X2", "X0"), ("X1", "X2", "X3", "X0"), TAPS)
# The lines of each supply. There is a voltage between any two of them.
SUPPLIES = ({"P", "M"}, {"Q", "M"}, {"X1", "X2", "X3", "X0"}, {*TAPS})
KINDS = {
    "F": f'Fuse("{{}}", amps={RATED})',
    "C": f'Switch1("{{}}", hp={RATED_HP})',
    "B": 'Break1("{}")',
}
INNER = ("TB[1]", "TB[2]", "TB[3]")
THIRD = cmath.rect(1, math.radians(120))
# The potential of each source. That of a transformer's output is one of those that it may have.
POTENTIALS: dict[str, complex] = {
    **{"P": 1, "Q": 1, "M": 0, "X0": 0, "X1": 1, "X2": THIRD.conjugate(), "X3": THIRD},
    **dict(zip(TAPS, (1, 0, -1), strict=True)),
}


@dataclass(frozen=True)
class Circuit:
    """A circuit to draw.

    `parts` holds (tag, first point, second point, how). *how* says whether
    a row runs from the first point, from the second one, or whether only
    pins connect the part. The first letter of a tag is in `KINDS`. `card`
    holds the points of V, A and B of a card, or None. Each of `loads` holds
    the points of its two or three pins, its amps and its horsepower. `throw`
    holds the points of the common, the NC side and the NO side of a
    changeover contact, or None.
    """

    parts: tuple[tuple[str, str, str, str], ...]
    card: tuple[str, str, str] | None
    loads: tuple[tuple[tuple[str, ...], float, int], ...]
    throw: tuple[str, str, str] | None = None

    def text(self) -> str:
        devices: list[str] = []
        rows: list[str] = []
        fed: set[str] = set()
        for tag, a, b, how in self.parts:
            devices.append(f"{tag} = {KINDS[tag[0]].format(tag)}")
            start, end = (a, b) if (how == "row" and b in INNER) or a not in INNER else (b, a)
            # Rows of two parts can't end on one terminal, so pins connect the second part.
            if how == "pins" or end in fed:
                rows.append(f'{tag}.pin({{"1": {a}, "2": {b}}})')
            else:
                fed.add(end)
                part = f"{tag}.nc" if tag[0] == "B" else tag
                rows += [f"with power({start}):", f"    with wire({part}): feed({end})"]
        if self.card is not None:
            devices.append('CD1 = Card("CD1")')
            v, a, b = self.card
            rows.append(f'CD1.pin({{"V": {v}, "A": {a}, "B": {b}}})')
        if self.throw is not None:
            devices.append('LS1 = FloatSwitch("LS1")')
            common, nc, no = self.throw
            rows.append(f'LS1.pin({{"1": {common}, "2": {nc}, "4": {no}}})')
        for i, (ends, fla, hp) in enumerate(self.loads, 1):
            kind = "Lamp" if len(ends) == 2 else "Heater"
            devices.append(f'V{i} = {kind}("V{i}", fla={fla}, hp={hp})')
            if len(ends) == 2:
                rows.append(f"with power({ends[0]}, ret={ends[1]}): load(V{i})")
            else:
                pins = ", ".join(f'"{n}": {x}' for n, x in enumerate(ends, 1))
                rows.append(f"V{i}.pin({{{pins}}})")
        return drawing("\n".join(devices), "\n".join(rows))


@st.composite
def circuits(draw: st.DrawFn) -> Circuit:
    sources = tuple(draw(st.sampled_from(SOURCES)))
    points = (*sources, *INNER)
    pairs = [(a, b) for a in points for b in points if a != b and not {a, b} <= {*sources}]
    # Most loads have an end on one point, so that a pole often carries more than one.
    hub = draw(st.sampled_from(INNER))
    throw = None
    if draw(st.booleans()):
        nc, no, *_ = draw(st.permutations([x for x in points if x != hub]))
        throw = (hub, nc, no)
    # In half of the circuits, only one fuse or contactor leads to that point, or only the
    # changeover contact. So it surely carries those loads, unless an output of the card is there
    # too.
    first = []
    if draw(st.booleans()):
        if throw is None:
            tag = draw(st.sampled_from(["F0", "C0"]))
            first = [(tag, draw(st.sampled_from(sources)), hub, "row")]
        pairs = [x for x in pairs if hub not in x]
    count = draw(st.integers(3, 6)) - 2 * len(first)
    parts = tuple(first) + tuple(
        (
            f"{draw(st.sampled_from('FFFCCB'))}{i}",
            *draw(st.sampled_from(pairs)),
            draw(st.sampled_from(["row", "row", "other end", "pins"])),
        )
        for i in range(1, count + 1)
    )
    card = None
    if draw(st.booleans()):
        v = draw(st.sampled_from(points))
        one, two, *_ = draw(st.permutations([p for p in INNER if p != v]))
        card = (v, one, two)
    pick = [x for x in points if x != hub]
    # Most of them return to it from a source.
    twos = [(hub, x) for x in pick] + [(x, hub) for x in (*pick, *sources * 6)]
    twos += [x for x in itertools.permutations(pick, 2) if not {*x} <= {*sources}]
    three = "X3" in sources or sources == TAPS
    threes = [x for x in itertools.permutations(points, 3) if three and hub in x]
    loads = tuple(
        (
            draw(st.sampled_from(threes if threes and draw(st.integers(0, 2)) == 0 else twos)),
            draw(st.sampled_from([0.2, 0.3, 0.4, 0.4, 0.7])),
            draw(st.sampled_from([1, 2, 5])),
        )
        for _ in range(draw(st.integers(2, 3)))
    )
    return Circuit(parts, card, loads, throw)


def shorts(on: set[str]) -> bool:
    """Say whether the sources of *on* are a short when they are on one point."""
    return any(len(supply & on) > 1 for supply in SUPPLIES)


@dataclass
class Trial:
    """What a part carries over every state that shorts nothing.

    `ever` holds the loads that it carries in one state or more: one of
    their ends has no source without it. `stay` holds the loads that are on
    without it in some state. `states` holds, for each state, the loads
    that it carries, in groups whose currents add up. `flow` is the largest
    current through the part, without the states in which the trial can't
    tell the current of a load. `fed` holds each source that feeds a load
    through the part in some state. `split` holds the sources of `fed` that
    feed a load through the part in a state in which it has a second path:
    a source also reaches the same end without the part, or the same source
    reaches another end.
    """

    ever: set[str] = field(default_factory=set)
    stay: set[str] = field(default_factory=set)
    states: list[dict[str, set[str]]] = field(default_factory=list)
    flow: float = 0.0
    fed: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    split: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    @property
    def sure(self) -> set[str]:
        return self.ever - self.stay

    def one_path(self, loads: set[str]) -> bool:
        """Say whether one source feeds all *loads* through the part, and never with a second path."""
        return bool(set.intersection(*(self.fed[x] - self.split[x] for x in loads)))

    def most(self, each: dict[str, float]) -> float:
        """Return the largest sum of *each* over the sure loads that one state adds up."""
        sums = (sum(each[x] for x in own & self.sure) for g in self.states for own in g.values())
        return max(sums, default=0.0)


def trial(built: BuiltProject, circuit: Circuit, fused: bool = False) -> dict[str, Trial]:
    """Return what each part carries, by its tag, or by "a", "b" and "V" for the card.

    With *fused*, try only the states in which every fuse is closed. A fuse
    that shorts two sources when all fuses are closed may be open there too.
    """
    at = {str(pin): i for i, point in enumerate(built.points) for pin in point.pins}
    sources = {
        i: str(rail)
        for i, point in enumerate(built.points)
        for rail in point.rails
        if any(str(rail) in supply for supply in SUPPLIES)
    } | {at[f"T1:{tap[3:].upper()}"]: tap for tap in TAPS if f"T1:{tap[3:].upper()}" in at}
    poles = {tag: (at[f"{tag}:1"], at[f"{tag}:2"]) for tag, *_ in circuit.parts}
    cuts = {tag: {tag} for tag in poles}
    if circuit.card is not None:
        poles |= {x: (at["CD1:V"], at[f"CD1:{x.upper()}"]) for x in "ab"}
        cuts |= {"a": {"a"}, "b": {"b"}, "V": {"a", "b"}}
    if circuit.throw is not None:
        poles |= {x: (at["LS1:1"], at[f"LS1:{pin}"]) for x, pin in (("nc", "2"), ("no", "4"))}
    ends = {
        f"V{i}": [at[f"V{i}:{n}"] for n in range(1, len(points) + 1)]
        for i, (points, _, _) in enumerate(circuit.loads, 1)
    }

    def join(closed: set[str]) -> tuple[Callable[[int], int], dict[int, set[str]]]:
        """Return what tells joined points by one of them, and the sources on each such point."""
        of: dict[int, int] = {}

        def top(x: int) -> int:
            while of.get(x, x) != x:
                x = of[x]
            return x

        for a, b in (poles[x] for x in closed):
            of[top(a)] = top(b)
        reached: dict[int, set[str]] = defaultdict(set)
        for point, name in sources.items():
            reached[top(point)].add(name)
        return top, reached

    def reach(closed: set[str]) -> dict[int, frozenset[str]] | None:
        """Return the sources that each end of a load reaches, or None when two are shorted."""
        top, reached = join(closed)
        if any(map(shorts, reached.values())):
            return None
        return {end: frozenset(reached[top(end)]) for own in ends.values() for end in own}

    def lines(reached: dict[int, frozenset[str]], load: str) -> set[str]:
        """Return the lines that the ends of *load* reach, of the supply that gives the most."""
        every = set().union(*(reached[end] for end in ends[load]))
        return max((every & supply for supply in SUPPLIES), key=len)

    amps = {f"V{i}": fla for i, (_, fla, _) in enumerate(circuit.loads, 1)}

    def current(reached: dict[int, frozenset[str]], load: str, off: int) -> complex | None:
        """Return the current of *load* at its end *off*, or None when nothing tells it.

        Nothing says how a load on three sources divides its current, except
        on the three lines of X1, X2 and X3.
        """
        on = lines(reached, load)
        (near,) = reached[off] & on
        if len(on) > 2 and on != {"X1", "X2", "X3"}:
            return None
        away = POTENTIALS[near] - sum(POTENTIALS[x] for x in on) / len(on)
        return amps[load] * away / abs(away)

    def feeds(found: Trial, pole: tuple[int, int], closed: set[str], running: list[str]) -> None:
        """Fill `fed` and `split` of *found* for one state, in which the loads *running* are on.

        *closed* leaves out the pole.
        """
        top, on = join(closed)
        for near, far in (pole, pole[::-1]):
            sources = on[top(near)]
            for load in running:
                own = ends[load]
                if any(top(end) == top(far) for end in own):
                    beside = {x for end in own if top(end) != top(far) for x in on[top(end)]}
                    found.fed[load] |= sources
                    found.split[load] |= sources if on[top(far)] else sources & beside

    fuses = {x for x in poles if x[0] == "F"}
    top, on = join(fuses)
    held = {x for x in fuses if not shorts(on[top(poles[x][0])])} if fused else set()
    states: list[tuple[set[str], dict[int, frozenset[str]]]] = []
    for count in range(len(poles) + 1):
        for some in itertools.combinations(poles, count):
            # The changeover contact is always in one of its two positions.
            placed = circuit.throw is None or len({"nc", "no"} & {*some}) == 1
            reached = reach({*some}) if placed and held <= {*some} else None
            if reached is not None:
                states.append(({*some}, reached))
    # A load is on when it has as many lines as in the best state, and never on one line alone.
    need = {x: max([2, *(len(lines(reached, x)) for _, reached in states)]) for x in ends}
    found = {tag: Trial() for tag in cuts}
    for closed, reached in states:
        running = [x for x in ends if len(lines(reached, x)) == need[x]]
        for tag, cut in cuts.items():
            without = reach(closed - cut)
            assert without is not None
            if len(cut) == 1 and cut <= closed:
                (pole,) = cut
                feeds(found[tag], poles[pole], closed - cut, running)
            groups: dict[str, set[str]] = defaultdict(set)
            each: list[complex | None] = []
            for load in running:
                if len(lines(without, load)) == need[load]:
                    found[tag].stay.add(load)
                off = [end for end in ends[load] if reached[end] and not without[end]]
                if not off:
                    continue
                found[tag].ever.add(load)
                each.append(current(reached, load, off[0]))
                # On a hot line and on DC, all currents add up. On a neutral, or on an output
                # that may be one, only those of the loads that one line feeds do.
                near = set().union(*(reached[end] for end in off))
                far = lines(reached, load) - near
                if not near & {"X0", *TAPS}:
                    groups["every line"].add(load)
                elif len(far) < 2:
                    groups[str(far)].add(load)
            found[tag].states.append(groups)
            known = [x for x in each if x is not None]
            if len(known) == len(each):
                found[tag].flow = max(found[tag].flow, abs(sum(known)))
    return found


def over(value: float, rated: float) -> bool:
    return value > rated and not math.isclose(value, rated)


def agrees(circuit: Circuit) -> None:
    """Ask that the build changes a sum of the walk only by what `trial()` finds.

    Ask too that the current of a fuse is never below the one that `trial()`
    finds. A fuse that `trial()` overloads in some state gets a finding. An
    error is right only when the overload is sure: it may name only loads that
    no second path leads to, from the same source or from another supply. A
    warning is always allowed, also where the overload is sure.
    """
    text = circuit.text()
    built = build(text)
    with plain():
        walked = build(text)
    differs_only_by_returning_loads(built, walked)
    tried = trial(built, circuit)
    amps = {f"V{i}": fla for i, (_, fla, _) in enumerate(circuit.loads, 1)}
    size = {f"V{i}": float(hp) for i, (_, _, hp) in enumerate(circuit.loads, 1)}
    new, old = currents(built), currents(walked)
    for (device, part), was in old.items():
        tag = device if device != "CD1" else part or "V"
        now, one = new[device, part], tried[tag]
        note = f"{tag}: {was}\n{now}\n{one.ever} {one.stay}\n{text.removeprefix(HEAD.rstrip())}"
        before, counted = ({x.split(".")[0] for x in y.counted} for y in (was, now))
        listed = {x.split(".")[0] for x in now.uncounted}
        # Only a load that the part never carries goes.
        gone = before - counted - listed
        assert not gone & one.ever, note
        if counted <= before:
            assert math.isclose(now.amps, sum(amps[x] for x in before - gone)), note
        else:
            assert counted <= one.sure, note
            assert not over(now.amps, one.most(amps)), note
            assert over(now.amps, sum(amps[x] for x in before - gone)), note
    tried_closed = trial(built, circuit, fused=True)
    for guard in built.protections:
        (pole,), one = guard.poles, tried_closed[guard.device]
        note = f"{pole}\n{one}\n{text.removeprefix(HEAD.rstrip())}"
        # The build rounds a current to a microampere.
        assert one.flow <= pole.amps + 1e-6, note
        found = [
            x
            for x in built.findings
            if x.code == "protection-current" and guard.device in x.message.split()
        ]
        assert found or not over(one.flow, RATED), note
        for each in found:
            # The loads of the sure current may differ from those that `pole` counts.
            told = re.search(r"carries (\S+) A for (.*) alone", each.hint) or re.search(
                r"carr(?:y|ies) (\S+) A for (.*), ", each.message
            )
            assert told is not None, note
            current, sure = float(told[1]), {*re.findall(r"V\d", told[2])}
            assert each.level == "warning" or one.one_path(sure) and over(current, RATED), note
    for tag in (x for x, *_ in circuit.parts if x[0] == "C"):
        one = tried[tag]
        now, was = ({x for x in said(y) if x[1].startswith(f"{tag} ")} for y in (built, walked))
        note = f"{was}\n{now}\n{one.ever} {one.stay}\n{text.removeprefix(HEAD.rstrip())}"
        names = {x for x in size if any(x in m for _, m in was)}
        assert now == was or names - one.ever or over(one.most(size), RATED_HP), note
        assert now or not was or names - one.ever, note


SLOW = (HealthCheck.too_slow, HealthCheck.data_too_large)
# How many circuits the usual run tries. They are the same on every run.
BOUNDED = 60
# How many circuits `make test-hypothesis` tries, in SHARDS tests that the workers share.
MANY = 3000
SHARDS = 12


def test_an_output_of_another_supply_beside_a_fuse_leaves_no_sure_current() -> None:
    # With both outputs off, F1 carries the 0.7 A of V2. With A on, PWS2 feeds V2 too. With B on
    # as well, P reaches V2 through F2 or F3, and past the common of the card.
    circuit = Circuit(
        parts=(
            ("F1", "P", "TB[1]", "row"),
            ("F2", "P", "TB[2]", "row"),
            ("F3", "P", "TB[2]", "row"),
        ),
        card=("Q", "TB[1]", "TB[2]"),
        loads=((("TB[1]", "P"), 0.2, 1), (("TB[1]", "M"), 0.7, 1)),
    )
    agrees(circuit)
    found = [x for x in said(build(circuit.text())) if x[1].startswith("F")]
    assert found == [("warning", "F1 may carry 0.7 A for V2, over its rating of 0.5 A")]


def test_a_load_whose_way_back_moves_to_another_supply_gets_a_warning() -> None:
    # F1 carries the whole 0.7 A of V1 while LS1 is on M. With LS1 on Q, C1 leads from Q to V1. The
    # build doesn't compare the two ways back, so it warns (the docstring of `ferrule.currents`).
    circuit = Circuit(
        parts=(("F1", "P", "TB[2]", "row"), ("C1", "TB[1]", "TB[2]", "pins")),
        card=None,
        loads=((("TB[2]", "TB[1]"), 0.7, 1),),
        throw=("TB[1]", "M", "Q"),
    )
    agrees(circuit)
    found = [x for x in said(build(circuit.text())) if x[1].startswith("F")]
    assert found == [("warning", "F1 may carry 0.7 A for V1, over its rating of 0.5 A")]


def test_a_fuse_gets_a_warning_when_a_contact_leads_past_it_to_another_lead() -> None:
    # With LS1 on TB2, F1 carries the current of both leads. With LS1 on X2, the third lead has a
    # path from X2 past the fuse while the fuse feeds the second lead.
    circuit = Circuit(
        parts=(("F1", "X2", "TB[1]", "row"),),
        card=None,
        loads=((("X1", "TB[1]", "TB[2]"), 0.6, 1),),
        throw=("TB[2]", "X2", "TB[1]"),
    )
    agrees(circuit)
    found = [x for x in said(build(circuit.text())) if x[1].startswith("F")]
    assert found == [("warning", "F1 may carry 0.6 A for V1, over its rating of 0.5 A")]


def test_a_sure_overload_beside_a_load_to_the_same_contact_gets_a_warning() -> None:
    # F1 surely carries V2 while LS1 is on M. The build counts V1 as another way back from TB1,
    # where LS1 always has a source, so it warns.
    circuit = Circuit(
        parts=(("F1", "P", "TB[3]", "row"),),
        card=None,
        loads=((("TB[1]", "M"), 0.2, 1), (("TB[1]", "TB[3]"), 0.7, 1)),
        throw=("TB[1]", "P", "M"),
    )
    agrees(circuit)
    found = [x for x in said(build(circuit.text())) if x[1].startswith("F")]
    assert found == [("warning", "F1 may carry 0.7 A for V2, over its rating of 0.5 A")]


def test_a_load_with_two_leads_is_off_when_both_are_on_the_source_of_its_fuse() -> None:
    # LS1 on P and C1 closed put both leads of V1 on P, one of them past F1. V1 is off there, so
    # that is no second path.
    circuit = Circuit(
        parts=(
            ("F1", "P", "TB[3]", "row"),
            ("C1", "TB[2]", "TB[3]", "row"),
            ("C2", "TB[2]", "M", "row"),
            ("C3", "TB[1]", "M", "row"),
        ),
        card=None,
        loads=((("TB[1]", "TB[2]"), 0.7, 1),),
        throw=("TB[1]", "TB[3]", "P"),
    )
    agrees(circuit)
    found = [x for x in said(build(circuit.text())) if x[1].startswith("F")]
    assert found == [("error", "F1 carries 0.7 A for V1, over its rating of 0.5 A")]


def test_a_fixed_set_of_circuits_agrees_with_a_trial_of_every_state() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test, as in tests/test_grid_return.py.
    @settings(
        max_examples=BOUNDED,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=SLOW,
    )
    @given(circuits())
    def run(circuit: Circuit) -> None:
        agrees(circuit)

    run()


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=SLOW)
@given(circuit=circuits())
def test_every_circuit_agrees_with_a_trial_of_every_state(shard: int, circuit: Circuit) -> None:
    agrees(circuit)
