"""The current of one pole, which is the same for a fuse, a breaker and a part with another rating.

Every rating and draw in these drawings is made up. test_rated.py compares
the currents with a slow definition on random loads, and test_returning.py
with a trial of every set of contacts.
"""

from __future__ import annotations

import math

import pytest
from test_rated import (
    HEATERS,
    LINE,
    OVERLOADS,
    STAR,
    STAR_POINT,
    STARTER,
    TWO_FEEDS,
    build,
    contactors,
    drawing,
    heaters,
    motors,
)

from ferrule.built import BuiltCurrent, BuiltProject

ROOT3 = math.sqrt(3)
FUSES = 'F1 = FusedDisconnect("F1", amps=10)\n'
FUSE = 'F1 = Fuse("F1", amps=10)\n'
BEHIND = LINE + "    with wire(F1) as (A, B, C): ...\n"
DELTA = "with power(A, B): load(H1)\nwith power(B, C): load(H2)\nwith power(C, A): load(H3)\n"
HORNS = "".join(f'H{i} = Horn("H{i}", ma=AMPS)\n' for i in (1, 2, 3))
RETURNS = (
    "with power(A, ret=B): load(H1)\nwith power(B, ret=C): load(H2)\nwith power(C, ret=A): load(H3)"
)
WYE = "with power({}):\n    with wire(F1) as {}: ...\n"


def said(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the level and the message of each finding about a current."""
    codes = ("protection-current", "pole-current")
    return sorted((f.level, f.message) for f in built.findings if f.code in codes)


def poles(built: BuiltProject, device: str = "F1") -> list[float]:
    (guard,) = (x for x in built.protections if x.device == device)
    return [pole.amps for pole in guard.poles]


def near(text: str, percent: int, verb: str = "may carry") -> list[tuple[str, str]]:
    return [("warning", f"F1 {verb} {text}, {percent}% of its rating of 10 A")]


def over(text: str, level: str = "warning") -> list[tuple[str, str]]:
    may = "carries" if level == "error" else "may carry"
    return [(level, f"F1 {may} {text}, over its rating of 10 A")]


# The devices, the rows, the current of each pole and the findings.
DRAWINGS: dict[str, tuple[str, str, list[float], list[tuple[str, str]]]] = {
    "three heaters in delta": (
        FUSES + HEATERS.replace("AMPS", "5.7"),
        BEHIND + DELTA,
        [5.7 * ROOT3] * 3,
        near("9.8727 A for H1 and H3", 99),
    ),
    "three loads that return on the next line": (
        FUSES + HORNS.replace("AMPS", "9000"),
        BEHIND + RETURNS,
        [9 * ROOT3] * 3,
        over("15.5885 A for H1 and H3"),
    ),
    "three heaters in delta behind terminals": (
        FUSES + HEATERS.replace("AMPS", "5.7"),
        LINE
        + "    with wire(F1): feed(TB[1, 2, 3])\n"
        + "with power(TB[1], TB[2]): load(H1)\nwith power(TB[2], TB[3]): load(H2)\n"
        + "with power(TB[3], TB[1]): load(H3)",
        [5.7 * ROOT3] * 3,
        near("9.8727 A for H1 and H3", 99),
    ),
    "loads on one pair of lines": (
        FUSES + HEATERS.replace("AMPS", "5.5"),
        BEHIND + "with power(A, B):\n    load(H1)\n    load(H2)\nwith power(B, C): load(H3)",
        [11, 5.5 * abs(2 + complex(0.5, ROOT3 / 2)), 5.5],
        [
            (
                "error",
                "F1 may carry 14.5516 A for H1, H2 and H3, over its rating of 10 A",
            )
        ],
    ),
    "a wye with loads on the neutral": (
        FUSE + HEATERS.replace("AMPS", "6"),
        WYE.format("X0", "A") + "with power(X1, A): load(H1)\nwith power(X2, A): load(H2)\n"
        "with power(X3, A): load(H3)",
        [6],
        [],
    ),
    "two loads on one line of a wye, and one on each other line": (
        # The loads may be off on the other lines.
        FUSE + heaters(6, *[()] * 4)[0] + 'LS1 = LimitSwitch("LS1")',
        WYE.format("X0", "A")
        + "with power(X1, A): load(H1)\nwith power(X2, A): load(H2)\n"
        + "with power(X3, A): load(H3)\n"
        + "with power(X1):\n    with wire(LS1) as D: ...\nwith power(D, A): load(H4)",
        [12],
        over("12 A for H1 and H4"),
    ),
    "a line of a wye with loads on the neutral and on another line": (
        FUSE + HEATERS.replace("AMPS", "6"),
        WYE.format("X1", "A") + "with power(A, X0): load(H1)\nwith power(A, X2): load(H2)\n"
        "with power(X2, X3): load(H3)",
        [12 * math.cos(math.radians(15))],
        over("11.5911 A for H1 and H2"),
    ),
    "split phase": (
        # A load on both lines is in phase with one on a line and the neutral.
        FUSE + HEATERS.replace("AMPS", "4.5"),
        WYE.format("Y1", "A") + "with power(A, Y0): load(H1)\nwith power(A, Y2): load(H2)\n"
        "with power(Y2, Y0): load(H3)",
        [9],
        near("9 A for H1 and H2", 90, "carries"),
    ),
    "a motor and a load on two lines": (
        FUSES + motors(6) + '\nH1 = Heater("H1", fla=6)',
        BEHIND + "with power(A, B, C): load(M1)\nwith power(A, B): load(H1)",
        [12 * math.cos(math.radians(15))] * 2 + [6],
        over("11.5911 A for H1 and M1"),
    ),
    "one set of fuses for two contactors": (
        FUSES + contactors("K1", "K2") + motors(6, 6),
        LINE + "    with wire(F1) as (A, B, C): ...\nwith power(A, B, C):\n"
        "    with wire(K1): load(M1)\n    with wire(K2): load(M2)",
        [12, 12, 12],
        over("12 A for M1 and M2"),
    ),
    "a reversing starter and another motor": (
        FUSES + contactors("K1", "K2") + motors(6, 5),
        BEHIND + "with power(A, B, C):\n    with wire(K1): load(M1)\n    load(M2)\n"
        "with power(C, B, A):\n    with wire(K2): load(M1)",
        [11, 11, 11],
        over("11 A for M1 and M2"),
    ),
    "a star with no neutral": (
        # The build follows no supply through another load, so it can't tell that 9 A flows.
        FUSES + heaters(9, *STAR_POINT)[0],
        BEHIND + heaters(9, *STAR_POINT)[1],
        [9, 9, 9],
        near("9 A for H1", 90),
    ),
    "a fuse that the drawing gives no supply": (
        FUSE + 'H1 = Heater("H1", fla=12)',
        WYE.format("TB[1]", "A") + "with power(A, L2): load(H1)",
        [12],
        over("12 A for H1"),
    ),
    "a fuse that only pins connect": (
        FUSE + 'H1 = Heater("H1", fla=12)',
        'F1.pin({"1": L1, "2": TB[1]})\nwith power(TB[1], L2): load(H1)',
        [12],
        over("12 A for H1", "error"),
    ),
    "a load with both ends past one point": (
        # Contacts can put W on two lines, but never the two ends of H1.
        FUSE + 'H1 = Heater("H1", fla=12)\nLS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")',
        "LS1.pin({'13': L1, '14': TB[1]})\nLS2.pin({'13': L2, '14': TB[1]})\n"
        + WYE.format("TB[1]", "A")
        + "with power(A, TB[1]): load(H1)",
        [0],
        [],
    ),
}


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_fuse_carries_the_sum_of_its_loads_by_phase(name: str) -> None:
    devices, rows, amps, findings = DRAWINGS[name]
    built = build(drawing(devices, rows))
    assert poles(built) == pytest.approx(amps)
    assert said(built) == findings


REVERSING = (
    "with power(A, B, C):\n    with wire(K1): load(M1)\n"
    "with power(C, B, A):\n    with wire(K2): load(M1)\n"
)
LAMPS = "with power(A, X0): load(H1)\nwith power(C, X0): load(H2)\n"
WYE_LINES = "with power(X1, X2, X3):\n    with wire({}) as ({}): ...\n"
SINGLE = "".join(f'F{i} = Fuse("F{i}", amps=AMPS)\n' for i in (1, 2, 3))
SINGLE_ROWS = "".join(
    f"with power({line}):\n    with wire(F{i}) as {x}: ...\n"
    for i, (line, x) in enumerate((("X1", "A"), ("X2", "B"), ("X3", "C")), 1)
)
KS = contactors("K1", "K2")
STAR_DELTA = (
    "with power(A, B, C):\n    with wire(K1) as (D, E, F): ...\n"
    "with power(B, C, A):\n    with wire(K2) as (G, H, I): ...\n"
    'K3.pin({"1": G, "3": H, "5": I, "S": TB[1]})\n'
    'M1.pin({"U1": D, "V1": E, "W1": F, "U2": G, "V2": H, "W2": I})\n'
)
TWO_MOTORS = KS + STAR + 'M1 = Motor6("M1", fla=3)\n'
BREAKER = 'F1 = Breaker("F1", poles=3, amps={})\n'
SWITCHES = "".join(f'LS{i} = LimitSwitch("LS{i}")\n' for i in (1, 2))
BRANCHES = "".join(f'F{i} = Fuse("F{i}", amps=5)\n' for i in (2, 3))
STARS = "".join(f'H{i}.pin({{"1": {x}, "2": TB[1]}})\n' for i, x in enumerate("ABC", 1))
ON_DC = "with power(P):\n    with wire(F1) as A: ...\n"
DRIVE = 'V1 = Inverter("V1", fla=3, volts_out="460vac", amps=50)\n' + contactors("K1", "K2", "K3")
# V1 feeds M1 through K3, and the lines feed it through K2.
BYPASS = (
    "with power({}):\n    with wire(K1): load(V1)\n    with wire(K2): load(M1)\n"
    "with power(V1.motor):\n    with wire(K3): load(M1)\n"
)
GENERATOR = (
    'U1, U2, U3 = Rail.supply("U1", "U2", "U3")\nF2 = Breaker("F2", poles=3, amps=15)\n'
    'TC = Strip("TC", T=Terminals(3))\n'
)
TWO_MAINS = BREAKER.format(60) + GENERATOR
BOTH_ON_BUS = (
    LINE + "    with wire(F1): feed(TC[1, 2, 3])\n"
    'F2.pin({"1": U1, "2": TC[1], "3": U2, "4": TC[2], "5": U3, "6": TC[3]})\n'
)


NEUTRAL = WYE.format("X0", "A") + "".join(f"with power({{}}, A): load(H{i})\n" for i in (1, 2, 3))


def errors(*tags: str, text: str) -> list[tuple[str, str]]:
    return [("error", f"{tag} {text}") for tag in tags]


# The devices, the rows, the currents of the poles by device, worked out by hand, and the findings.
STATES: dict[str, tuple[str, str, dict[str, list[float]], list[tuple[str, str]]]] = {
    # A path from X1 through both contactors would end on X3, and short the two.
    "a reversing starter and lamps": (
        BREAKER.format(12) + KS + motors(3) + "\n" + HEATERS.replace("AMPS", "5"),
        WYE_LINES.format("F1", "A, B, C") + REVERSING + LAMPS,
        {"F1": [8, 3, 8]},
        [],
    ),
    "a reversing starter and lamps behind a contactor": (
        # The three poles of K4 close together, so K1 and K2 short X1 and X3 here too.
        BREAKER.format(12)
        + KS
        + contactors("K4")
        + motors(3)
        + "\n"
        + HEATERS.replace("AMPS", "5"),
        WYE_LINES.format("F1, K4", "A, B, C") + REVERSING + LAMPS,
        {"F1": [8, 3, 8]},
        [],
    ),
    "a reversing starter and heaters in delta behind a contactor": (
        BREAKER.format(12.4)
        + KS
        + contactors("K4")
        + motors(3)
        + "\n"
        + HEATERS.replace("AMPS", "4"),
        LINE + "    with wire(F1, K4) as (A, B, C): ...\n" + REVERSING + DELTA,
        {"F1": [3 + 4 * ROOT3] * 3},
        [("warning", "F1 may carry 9.9282 A for H1, H3 and M1, 80% of its rating of 12.4 A")],
    ),
    "a reversing starter and lamps behind three fuses": (
        SINGLE.replace("AMPS", "12") + KS + motors(3) + "\n" + HEATERS.replace("AMPS", "5"),
        SINGLE_ROWS + REVERSING + LAMPS,
        {"F1": [8], "F2": [3], "F3": [8]},
        [],
    ),
    "a reversing starter with a breaker of its own, and lamps": (
        BREAKER.format(12)
        + 'CB1 = Breaker("CB1", poles=3, amps=5)\n'
        + KS
        + motors(3)
        + "\n"
        + HEATERS.replace("AMPS", "5"),
        WYE_LINES.format("F1", "D, E, F")
        + "with power(D, E, F):\n    with wire(CB1) as (A, B, C): ...\n"
        + REVERSING
        + LAMPS.replace("(A", "(D").replace("(C", "(F"),
        {"F1": [8, 3, 8], "CB1": [3, 3, 3]},
        [],
    ),
    "a star-delta starter and lamps": (
        BREAKER.format(12) + TWO_MOTORS + HEATERS.replace("AMPS", "5"),
        WYE_LINES.format("F1", "A, B, C") + STAR_DELTA + LAMPS,
        {"F1": [8, 3, 8]},
        [],
    ),
    "a contact on each of two fused lines, and a load after them": (
        SINGLE.replace("AMPS", "10") + SWITCHES + heaters(5, (), (), ())[0],
        SINGLE_ROWS
        + "LS1.pin({'13': A, '14': TB[1]})\nLS2.pin({'13': B, '14': TB[1]})\n"
        + "with power(A, X0): load(H1)\nwith power(B, X0): load(H2)\n"
        + "with power(TB[1], X0): load(H3)\n",
        {"F1": [10], "F2": [10], "F3": [0]},
        [
            ("warning", f"F{i} may carry 10 A for H{i} and H3, 100% of its rating of 10 A")
            for i in (1, 2)
        ],
    ),
    "a changeover contact between two fused lines": (
        # H3 is on X1 or on X2. A path from X1 through both throws would short the two.
        SINGLE.replace("AMPS", "10")
        + 'LS1 = FloatSwitch("LS1")\n'
        + HEATERS.replace("AMPS", "5").replace('"H3", fla=5', '"H3", fla=2'),
        SINGLE_ROWS
        + "LS1.pin({'1': TB[1], '4': A, '2': B})\n"
        + "with power(A, X0): load(H1)\nwith power(B, X0): load(H2)\n"
        + "with power(TB[1], X0): load(H3)\n",
        {"F1": [7], "F2": [7], "F3": [0]},
        [],
    ),
    "the two throws of one contact": (
        # By hand, F1 carries 6 A, because one throw is open. The build counts both throws.
        'F1 = Fuse("F1", amps=10)\nLS1 = FloatSwitch("LS1")\n' + HEATERS.replace("AMPS", "6"),
        "with power(P):\n    with wire(F1) as A: ...\nwith power(A):\n"
        "    with wire(LS1): feed(TB[1])\nwith power(A):\n    with wire(~LS1): feed(TB[2])\n"
        "with power(TB[1], N): load(H1)\nwith power(TB[2], N): load(H2)",
        {"F1": [12]},
        over("12 A for H1 and H2"),
    ),
    # Each of these motors gets its lines through the fuses alone.
    "a motor beside a reversing starter": (
        SINGLE.replace("AMPS", "10") + KS + motors(3, 12),
        SINGLE_ROWS + REVERSING + "with power(A, B, C): load(M2)",
        {"F1": [15], "F2": [15], "F3": [15]},
        errors("F1", "F2", "F3", text="may carry 15 A for M1 and M2, over its rating of 10 A"),
    ),
    "a reversing starter alone": (
        SINGLE.replace("AMPS", "10") + KS + motors(12),
        SINGLE_ROWS + REVERSING,
        {"F1": [12], "F2": [12], "F3": [12]},
        errors("F1", "F2", "F3", text="carries 12 A for M1, over its rating of 10 A"),
    ),
    "a motor beside a star-delta starter": (
        SINGLE.replace("AMPS", "10") + TWO_MOTORS + 'M2 = Motor("M2", fla=12).pin(Earth, PE)',
        SINGLE_ROWS + STAR_DELTA + "with power(A, B, C): load(M2)",
        {"F1": [15], "F2": [15], "F3": [15]},
        errors("F1", "F2", "F3", text="may carry 15 A for M1 and M2, over its rating of 10 A"),
    ),
    # Only a contact keeps two loads apart, and one in front of both does not.
    "two loads with a fuse each": (
        'F1 = Fuse("F1", amps=3)\n'
        + BRANCHES
        + 'H1 = Heater("H1", fla=1.9)\nH2 = Heater("H2", fla=1.5)',
        "with power(P):\n    with wire(F1) as A: ...\n"
        "with power(A):\n    with wire(F2) as B: ...\nwith power(A):\n    with wire(F3) as C: ...\n"
        "with power(B, N): load(H1)\nwith power(C, N): load(H2)",
        {"F1": [3.4], "F2": [1.9], "F3": [1.5]},
        errors("F1", text="carries 3.4 A for H1 and H2, over its rating of 3 A"),
    ),
    "three motors with a breaker each": (
        BREAKER.format(20)
        + "".join(f'CB{i} = Breaker("CB{i}", poles=3, amps=15)\n' for i in (1, 2, 3))
        + motors(8, 8, 8),
        BEHIND
        + "with power(A, B, C):\n"
        + "".join(f"    with wire(CB{i}): load(M{i})\n" for i in (1, 2, 3)),
        {"F1": [24, 24, 24], "CB1": [8, 8, 8]},
        errors("F1", text="carries 24 A for M1, M2 and M3, over its rating of 20 A"),
    ),
    "one contactor for two motors with an overload each": (
        BREAKER.format(10) + contactors("K1") + OVERLOADS + motors(6, 6),
        LINE + "    with wire(F1, K1) as (A, B, C): ...\nwith power(A, B, C):\n"
        "    with wire(OL1): load(M1)\n    with wire(OL2): load(M2)",
        {"F1": [12, 12, 12]},
        errors("F1", text="carries 12 A for M1 and M2, over its rating of 10 A"),
    ),
    "two feeds for two motors with an overload each": (
        STARTER.replace("S1", "F1") + KS + OVERLOADS + motors(6, 6),
        TWO_FEEDS.replace("S1", "F1")
        + "with power(A, B, C):\n    with wire(OL1): load(M1)\n    with wire(OL2): load(M2)",
        {},
        errors("F1", text="carries 12 A for M1 and M2, over its rating of 10 A"),
    ),
    # The build follows no supply through another load, so no current in a star is sure.
    "a balanced star": (
        FUSES + HEATERS.replace("AMPS", "12"),
        BEHIND + STARS,
        {"F1": [12, 12, 12]},
        over("12 A for H1"),
    ),
    "a balanced star behind a contactor": (
        FUSES + contactors("K1") + HEATERS.replace("AMPS", "12"),
        LINE + "    with wire(F1, K1) as (A, B, C): ...\n" + STARS,
        {"F1": [12, 12, 12]},
        over("12 A for H1"),
    ),
    "a star that is not balanced": (
        FUSES + HEATERS.replace("AMPS", "12").replace('"H3", fla=12', '"H3", fla=11'),
        BEHIND + STARS,
        {"F1": [12, 12, 11]},
        over("12 A for H1"),
    ),
    # The build drops no load without a trace.
    "a load with one wired lead": (
        FUSE + 'H1 = Frame("H1", fla=7)\nH2 = Heater("H2", fla=5)',
        "with power(P):\n    with wire(F1) as A: ...\nH1.pin({'P': A})\nwith power(A, N): load(H2)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1 and H2, over its rating of 10 A"),
    ),
    "a load with two leads on one line, and one of them past the fuse": (
        # With LS2 and LS3 closed, TB[1] is on X2, and F1 brings X2 to TB[2] too. LS1 would
        # short X1 and X2 then, so H1 has X1 and X2 alone.
        FUSE + SWITCHES + 'LS3 = LimitSwitch("LS3")\nH1 = Heater3("H1", fla=4)',
        "LS1.pin({'13': X1, '14': TB[1]})\nLS2.pin({'13': X2, '14': TB[1]})\n"
        "F1.pin({'1': TB[1], '2': TB[3]})\nLS3.pin({'13': TB[3], '14': TB[2]})\n"
        "H1.pin({'1': X1, '2': TB[1], '3': TB[2]})",
        {"F1": [4]},
        [],
    ),
    "two fuses that short a supply, and a load that never runs": (
        # F2 and F3 join P and N, so the build takes them as contacts. H1 stands across P alone.
        FUSE + BRANCHES + 'H1 = Heater("H1", fla=12)\nH2 = Heater("H2", fla=4)',
        "with power(P):\n    with wire(F1) as A: ...\nwith power(A, P): load(H1)\n"
        "with power(P):\n    with wire(F2): feed(TB[1])\nF3.pin({'1': TB[1], '2': N})\n"
        "with power(TB[1], N): load(H2)",
        {"F1": [0], "F2": [4], "F3": [0]},
        [],
    ),
    "an error on one pole and more current on another": (
        'F1 = Breaker("F1", poles=2, amps=10)\nLS1 = LimitSwitch("LS1")\n'
        'H1 = Heater("H1", fla=11)\nH2 = Heater("H2", fla=8)\nH3 = Heater("H3", fla=8)',
        "with power(Y1, Y2):\n    with wire(F1) as (A, B): ...\n"
        "with power(A, Y0): load(H1)\nwith power(B, Y0): load(H2)\n"
        "with power(B):\n    with wire(LS1) as D: ...\nwith power(D, Y0): load(H3)",
        {"F1": [11, 16]},
        errors("F1", text="may carry 16 A for H2 and H3, over its rating of 10 A"),
    ),
    **{
        f"two motors with a {kind} each": (
            BREAKER.format(10)
            + "".join(f'X1{i} = {kind}("X1{i}")\n' for i in (1, 2))
            + motors(6, 6),
            BEHIND + "with power(A, B, C):\n"
            "    with wire(X11): load(M1)\n    with wire(X12): load(M2)",
            {"F1": [12, 12, 12]},
            errors("F1", text="carries 12 A for M1 and M2, over its rating of 10 A"),
        )
        for kind in ("Disconnect", "Reactor")
    },
    "two supplies that state no voltage, side by side": (
        # The supplies share one minus. PS1 or PS2 alone may carry both heaters. F3 carries them
        # for sure.
        'PS1, PS2 = (PowerSupply(t).pin(Earth, PE) for t in ("PS1", "PS2"))\n'
        + "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in range(1, 6))
        + HEATERS.replace("AMPS", "6"),
        "with power(X1, ret=X0):\n    load(PS1)\n    load(PS2)\n"
        "with power(PS1.neg): feed(TB[2])\nPS2.pin('-', TB[2])\n"
        "with power(PS1.pos):\n    with wire(F1): feed(TB[1])\n"
        "F2.pin({'1': PS2['+'], '2': TB[1]})\n"
        "with power(TB[1]):\n    with wire(F3) as D: ...\n"
        "with power(D):\n    with wire(F4) as E: ...\n"
        "with power(D):\n    with wire(F5) as G: ...\n"
        "with power(E, TB[2]): load(H1)\nwith power(G, TB[2]): load(H2)",
        {"F1": [12], "F2": [12], "F3": [12], "F4": [6], "F5": [6]},
        errors("F3", text="carries 12 A for H1 and H2, over its rating of 10 A")
        + [
            ("warning", f"F{i} may carry 12 A for H1 and H2, over its rating of 10 A")
            for i in (1, 2)
        ],
    ),
    "contacts side by side, and a load with three leads on two lines": (
        # With K1 closed, both loads are on X2 and X3, so F2 and F3 carry 12 A. The third lead of
        # H1 is then open.
        SINGLE.replace("AMPS", "10")
        + contactors("K1")
        + "".join(f'LS{i} = LimitSwitch("LS{i}")\n' for i in (2, 3, 4))
        + 'TC = Strip("TC", T=Terminals(4))\n'
        + 'H1 = Heater3("H1", fla=6)\nH2 = Heater("H2", fla=6)',
        SINGLE_ROWS
        + "with power(A, B, C):\n    with wire(K1): feed(TC[1, 2, 3])\n"
        + "LS2.pin({'13': B, '14': TC[2]})\nLS3.pin({'13': A, '14': TC[2]})\n"
        + "with power(TC[2]):\n    with wire(LS4): feed(TC[4])\n"
        + "with power(TC[4], TC[2], C): load(H1)\nwith power(TC[3], B): load(H2)",
        {"F1": [6], "F2": [12], "F3": [12]},
        errors("F2", "F3", text="carries 12 A for H1 and H2, over its rating of 10 A"),
    ),
    **{
        f"a load on two lines and a fused neutral, {name}": (
            # The neutral carries 12 A in a wye. In split phase, it carries 12 A at most.
            FUSE + 'H1 = Heater3("H1", fla=12)',
            WYE.format(neutral, "A") + f"with power({one}, {two}, A): load(H1)",
            {"F1": [12]},
            over("12 A for H1"),
        )
        for name, one, two, neutral in (
            ("a wye", "X1", "X2", "X0"),
            ("split phase", "Y1", "Y2", "Y0"),
        )
    },
    "a load with both leads on one point": (
        FUSE + 'H1 = Heater("H1", fla=12)\nH2 = Heater("H2", fla=1)',
        "with power(P):\n    with wire(F1) as A: ...\nwith power(A, N): load(H2)\n"
        "H1.pin({'1': A, '2': A})",
        {"F1": [1]},
        [],
    ),
    "a load with both leads on one point behind a soft starter": (
        STARTER + 'H1 = Heater("H1", fla=12)\n' + motors(2),
        BEHIND.replace("F1", "S1") + "with power(A, B, C): load(M1)\nH1.pin({'1': A, '2': A})",
        {},
        [],
    ),
    "a load with both leads on one point behind a part of the user's own": (
        'R1 = Cutout("R1", amps=10)\nH1 = Heater("H1", fla=12)\nH2 = Heater("H2", fla=1)',
        "with power(P):\n    with wire(R1) as A: ...\nwith power(A, N): load(H2)\n"
        "H1.pin({'1': A, '2': A})",
        {},
        [],
    ),
    "a load across a closed fuse": (
        FUSE + 'H1 = Heater("H1", fla=12)\nH2 = Heater("H2", fla=1)',
        "with power(P):\n    with wire(F1) as A: ...\nwith power(A, N): load(H2)\n"
        "with power(P, A): load(H1)",
        {"F1": [1]},
        [],
    ),
    # A neutral carries nothing when the three loads are on. Each of them alone gives it 12 A.
    "three loads on a fused neutral": (
        FUSE + HEATERS.replace("AMPS", "12"),
        NEUTRAL.format("X1", "X2", "X3"),
        {"F1": [12]},
        over("12 A for H1"),
    ),
    "three loads with a fuse each on a fused neutral": (
        FUSE
        + "".join(f'F{i} = Fuse("F{i}", amps=15)\n' for i in (2, 3, 4))
        + HEATERS.replace("AMPS", "12"),
        "".join(
            f"with power(X{i}):\n    with wire(F{i + 1}) as {x}: ...\n"
            for i, x in enumerate("DEG", 1)
        )
        + NEUTRAL.format("D", "E", "G"),
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a load that a fuse would feed only while another fuse is open": (
        # K1 puts H1 on Y2, and LS1 then shorts Y1 to it. F1 carries 12 A only once F2 has blown.
        "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in (1, 2))
        + 'K1 = ThreePole("K1")\nLS1 = LimitSwitch("LS1")\nH1 = Heater("H1", fla=12)',
        "with power(Y1):\n    with wire(F1) as A: ...\nwith power(Y2):\n    with wire(F2) as B: ...\n"
        "K1.pin({'1': B, '2': TB[1], '3': Y0, '4': TB[2], '5': A, '6': TB[3]})\n"
        "LS1.pin({'13': TB[3], '14': TB[1]})\nH1.pin({'1': TB[1], '2': TB[2]})",
        {"F1": [0], "F2": [12]},
        errors("F2", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "three fuses that short three lines": (
        # F2 carries 12 A when F1 and F3 are open. With every fuse closed, it carries a short.
        "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in (1, 2, 3)) + 'H1 = Heater("H1", fla=12)',
        "with power(X1):\n    with wire(F1): feed(TB[1])\n"
        "F2.pin({'1': X2, '2': TB[1]})\nF3.pin({'1': X3, '2': TB[1]})\n"
        "with power(TB[1], X1): load(H1)",
        {"F1": [0], "F2": [12], "F3": [12]},
        [("warning", f"F{i} may carry 12 A for H1, over its rating of 10 A") for i in (2, 3)],
    ),
    "two fuses side by side": (
        # Nothing tells how they share the 12 A.
        "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in (1, 2)) + 'H1 = Heater("H1", fla=12)',
        "with power(P):\n    with wire(F1): feed(TB[1])\nF2.pin({'1': P, '2': TB[1]})\n"
        "with power(TB[1], N): load(H1)",
        {"F1": [12], "F2": [12]},
        [("warning", f"F{i} may carry 12 A for H1, over its rating of 10 A") for i in (1, 2)],
    ),
    "a path of two contacts beside a fuse": (
        FUSE + SWITCHES + 'H1 = Heater("H1", fla=12)',
        "with power(P):\n    with wire(F1): feed(TB[1])\n"
        "LS1.pin({'13': P, '14': TB[2]})\nLS2.pin({'13': TB[2], '14': TB[1]})\n"
        "with power(TB[1], N): load(H1)",
        {"F1": [12]},
        over("12 A for H1"),
    ),
    # A second supply. Two lines of two supplies are a short, so no path goes from one to the other.
    "a drive with a bypass, beside a motor": (
        # F2 carries 6 A with K1 and K2 closed. M2 is not behind it.
        BREAKER.format(60)
        + "".join(f'F{i} = Breaker("F{i}", poles=3, amps=15)\n' for i in (2, 3))
        + DRIVE
        + contactors("K4")
        + motors(3, 11),
        BEHIND + "with power(A, B, C):\n    with wire(F2) as (D, E, F): ...\n"
        "    with wire(F3, K4): load(M2)\n" + BYPASS.format("D, E, F"),
        {"F1": [17] * 3, "F2": [6] * 3, "F3": [11] * 3},
        [],
    ),
    "a motor that is too large, beside a drive with a bypass": (
        BREAKER.format(10) + DRIVE + contactors("K4") + motors(3, 12),
        BEHIND + BYPASS.format("A, B, C") + "with power(A, B, C):\n    with wire(K4): load(M2)",
        {"F1": [18] * 3},
        errors("F1", text="may carry 18 A for M1, M2 and V1, over its rating of 10 A"),
    ),
    "a transfer switch, and a motor on the first supply": (
        # F2 feeds M1 while K2 is closed, and never M2.
        BREAKER.format(10) + GENERATOR + KS + motors(12, 5),
        BEHIND + "with power(U1, U2, U3):\n    with wire(F2) as (D, E, F): ...\n"
        "with power(A, B, C):\n    load(M2)\n    with wire(K1): feed(TC[1, 2, 3])\n"
        'K2.pin({"1L1": D, "3L2": E, "5L3": F, "2T1": TC[1], "4T2": TC[2], "6T3": TC[3]})\n'
        "with power(TC[1, 2, 3]): load(M1)",
        {"F1": [17] * 3, "F2": [12] * 3},
        errors("F1", text="may carry 17 A for M1 and M2, over its rating of 10 A"),
    ),
    "a relay that picks one of two transformers": (
        # H3 is on F1 or on F2. CR1 and CR2 together would join two windings, and the build knows
        # no voltage between them.
        "".join(
            f'F{i} = Fuse("F{i}", amps=10)\n'
            f'T{i} = Tapped("T{i}", volts="120vac").pin({{"X2": PE}})\n'
            for i in (1, 2)
        )
        + 'CR1, CR2 = ControlRelay("CR1"), ControlRelay("CR2")\n'
        + HEATERS.replace("AMPS", "3"),
        "".join(
            f"with power(T{i}.x1):\n    with wire(F{i}) as {x}: ...\n"
            f"with power({x}, T{i}.x2): load(H{i})\n"
            f"CR{i}.pin({{'13': {x}, '14': TB[1]}})\n"
            for i, x in ((1, "A"), (2, "B"))
        )
        + "with power(TB[1], T1.x2): load(H3)",
        {"F1": [6], "F2": [6]},
        [],
    ),
    "a changeover contact between two DC supplies": (
        # H1 is always on F1. No path goes through both throws, so F2 never feeds it.
        'PS1, PS2 = (PowerSupply(t).pin(Earth, PE) for t in ("PS1", "PS2"))\n'
        + "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in (1, 2))
        + 'CR1 = ControlRelay("CR1", contacts="SPDT")\n'
        + 'H1 = Heater("H1", fla=11)\nH2 = Heater("H2", fla=2)',
        "with power(X1, ret=X0):\n    load(PS1)\n    load(PS2)\n"
        "with power(PS1.neg): feed(TB[2])\nPS2.pin('-', TB[2])\n"
        "with power(PS1.pos):\n    with wire(F1) as A: ...\n"
        "with power(PS2.pos):\n    with wire(F2) as B: ...\n"
        "CR1.pin({'11': TB[1], '14': A, '12': B})\n"
        "with power(A, TB[2]): load(H1)\nwith power(TB[1], TB[2]): load(H2)",
        {"F1": [13], "F2": [2]},
        errors("F1", text="may carry 13 A for H1 and H2, over its rating of 10 A"),
    ),
    # The contacts of one coil move together.
    "two contacts of one relay": (
        FUSE + 'CR1 = ControlRelay("CR1", contacts="NO NO")\n' + HORNS.replace("AMPS", "6000"),
        ON_DC + "with power(A, ret=N):\n    with wire(CR1.contact[1]): load(H1)\n"
        "    with wire(CR1.contact[2]): load(H2)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1 and H2, over its rating of 10 A"),
    ),
    "a load behind an NO and an NC contact of one relay": (
        FUSE + 'CR1 = ControlRelay("CR1", contacts="NO NC")\nH1 = Horn("H1", ma=12000)',
        ON_DC + "with power(A, ret=N):\n    with wire(CR1.contact[1], ~CR1.contact[2]): load(H1)",
        {"F1": [0]},
        [],
    ),
    "a load behind an instant and a timed contact of one timer": (
        # H1 is on from the moment that the coil turns on until the delay is over.
        FUSE
        + 'TR1 = TimerRelay("TR1", on_delay="5 s", contacts="SPDT")\nH1 = Horn("H1", ma=12000)',
        ON_DC + "with power(A, ret=N):\n    with wire(TR1.contact, ~TR1.timed): load(H1)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a load behind both throws of one contact": (
        FUSE + 'LS1 = FloatSwitch("LS1")\nH1 = Heater("H1", fla=12)',
        ON_DC + "LS1.pin({'1': TB[1], '4': A, '2': TB[2]})\nwith power(TB[2], N): load(H1)",
        {"F1": [0]},
        [],
    ),
    "a load from one throw of a contact to the other": (
        FUSE + 'LS1 = FloatSwitch("LS1")\nH1 = Heater("H1", fla=12)',
        ON_DC + "LS1.pin({'1': A, '4': TB[1], '2': TB[2]})\nH1.pin({'1': TB[1], '2': TB[2]})",
        {"F1": [0]},
        [],
    ),
    "a load with an NO contact in its feed and an NC contact of the same relay in its return": (
        FUSE + 'CR1 = ControlRelay("CR1", contacts="NO NC")\nH1 = Heater("H1", fla=12)',
        ON_DC + "CR1.pin({'13': A, '14': TB[1], '21': TB[2], '22': N})\n"
        "H1.pin({'1': TB[1], '2': TB[2]})",
        {"F1": [0]},
        [],
    ),
    **{
        f"two contactors that turn on one load, and {tag} that turns on another": (
            # With that contactor closed, 12 A flows, whichever of the two names sorts first.
            FUSE + contactors(tag, "K2") + HEATERS.replace("AMPS", "6"),
            ON_DC + f'{tag}.pin({{"1L1": A, "2T1": TB[1], "3L2": A, "4T2": TB[2]}})\n'
            'K2.pin({"1L1": A, "2T1": TB[1]})\n'
            "with power(TB[1], N): load(H1)\nwith power(TB[2], N): load(H2)",
            {"F1": [12]},
            errors("F1", text="carries 12 A for H1 and H2, over its rating of 10 A"),
        )
        for tag in ("K1", "K3")
    },
    "a fuse behind either of two contacts": (
        FUSE + SWITCHES + 'H1 = Heater("H1", fla=12)',
        "with power(P):\n    with wire(Or(LS1, LS2), F1) as A: ...\nwith power(A, N): load(H1)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a fuse between two outputs of a transformer that states no voltage": (
        # F1 and F2 short the two outputs, so the build doesn't count both as closed.
        'T1 = Tapped("T1")\n'
        + "".join(f'F{i} = Fuse("F{i}", amps=10)\n' for i in (1, 2))
        + 'H1 = Heater("H1", fla=12)',
        "with power(T1.x1):\n    with wire(F1): feed(TB[1])\n"
        "F2.pin({'1': T1.x2, '2': TB[1]})\nwith power(TB[1], T1.x2): load(H1)",
        {"F1": [12], "F2": [0]},
        over("12 A for H1"),
    ),
    "two loads on a fused neutral": (
        # H1 and H2 are 120° apart, so the neutral carries 12 A with both on.
        FUSE + HEATERS.replace("AMPS", "12"),
        WYE.format("X0", "A") + "with power(X1, A): load(H1)\nwith power(X2, A): load(H2)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a fused neutral, and a breaker for loads on two lines": (
        # With CB1 off, H1 alone puts 12 A in the neutral. With it on, 12.53 A flows.
        FUSE
        + 'F2 = Fuse("F2", amps=15)\nCB1 = Breaker("CB1", poles=2, amps=15)\n'
        + HEATERS.replace("AMPS", "12").replace('"H2", fla=12', '"H2", fla=1'),
        "with power(X1):\n    with wire(F2) as D: ...\n"
        "with power(X1, X2):\n    with wire(CB1) as (E, G): ...\n" + NEUTRAL.format("D", "E", "G"),
        {"F1": [13]},
        errors("F1", text="may carry 13 A for H1 and H2, over its rating of 10 A"),
    ),
    # Two main breakers on one bus. Both closed would be a short, so one of them is open.
    "a motor behind two main breakers": (
        TWO_MAINS + BREAKER.format(10).replace("F1", "F3") + motors(12),
        BOTH_ON_BUS + "with power(TC[1, 2, 3]):\n    with wire(F3): load(M1)",
        {"F1": [12] * 3, "F2": [12] * 3, "F3": [12] * 3},
        errors("F3", text="carries 12 A for M1, over its rating of 10 A"),
    ),
    "two motors on one contactor behind two main breakers": (
        TWO_MAINS + BREAKER.format(10).replace("F1", "F3") + contactors("K1") + motors(6, 6),
        BOTH_ON_BUS + "with power(TC[1, 2, 3]):\n    with wire(F3, K1):\n"
        "        load(M1)\n        load(M2)",
        {"F3": [12] * 3},
        errors("F3", text="carries 12 A for M1 and M2, over its rating of 10 A"),
    ),
    "a load on two DC supplies with a fuse each": (
        # The two supplies may be in parallel, so each fuse is beside the other one.
        "".join(f'F{i} = Fuse("F{i}", amps=20)\n' for i in (1, 2))
        + 'F3 = Fuse("F3", amps=10)\nPS1, PS2 = (PowerSupply(t).pin(Earth, PE) for t in ("PS1", "PS2"))\n'
        'H1 = Heater("H1", fla=12)',
        "with power(X1, ret=X0):\n    load(PS1)\n    load(PS2)\n"
        "with power(PS1.neg): feed(TB[2])\nPS2.pin('-', TB[2])\n"
        "with power(PS1.pos):\n    with wire(F1): feed(TB[1])\n"
        "F2.pin({'1': PS2.pos, '2': TB[1]})\n"
        "with power(TB[1]):\n    with wire(F3) as A: ...\nwith power(A, TB[2]): load(H1)",
        {"F1": [12], "F2": [12], "F3": [12]},
        errors("F3", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a load behind the heaters and the trip contact of an overload": (
        # The trip contact stays closed while the heaters carry current.
        FUSE + 'OL1 = Overload("OL1", amps=(9, 14))\nH1 = Heater("H1", fla=12)',
        "with power(P):\n    with wire(F1) as A: ...\n"
        "OL1.pin({'1L1': A, '2T1': TB[1], '95': TB[1], '96': TB[2]})\n"
        "with power(TB[2], N): load(H1)",
        {"F1": [12]},
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
    "a contact beside a fuse that is behind a contactor": (
        # With LS1 closed, LS1 takes some of the 12 A.
        FUSE + SWITCHES + 'H1 = Heater("H1", fla=12)',
        "with power(P):\n    with wire(LS2) as B: ...\nwith power(B):\n    with wire(F1): feed(TB[1])\n"
        "LS1.pin({'13': B, '14': TB[1]})\nwith power(TB[1], N): load(H1)",
        {"F1": [12]},
        over("12 A for H1"),
    ),
    "a load from one throw of a contact to a load behind the other": (
        # With LS1 on its NO side, H1 and H2 are in series. The build finds no current through a
        # second load, so it counts H1 in full.
        FUSE + 'LS1 = FloatSwitch("LS1")\n' + HEATERS.replace("AMPS", "12"),
        ON_DC + "LS1.pin({'1': A, '4': TB[1], '2': TB[2]})\n"
        "H1.pin({'1': TB[1], '2': TB[2]})\nwith power(TB[2], N): load(H2)",
        {"F1": [24]},
        errors("F1", text="may carry 24 A for H1 and H2, over its rating of 10 A"),
    ),
    # A selector switch is in one of its positions.
    "a contact for HAND and one for HAND and AUTO": (
        FUSE
        + 'SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND HAND_AUTO AUTO")\n'
        + HEATERS.replace("AMPS", "6"),
        # H1 and H2 are on in HAND, and H2 and H3 in AUTO. So 12 A surely flows, and never 18 A.
        ON_DC
        + "SS1.pin({'13': A, '14': TB[1], '23': A, '24': TB[2], '33': A, '34': TB[3]})\n"
        + "".join(f"with power(TB[{i}], N): load(H{i})\n" for i in (1, 2, 3)),
        {"F1": [18]},
        errors("F1", text="may carry 18 A for H1, H2 and H3, over its rating of 10 A"),
    ),
    "a load behind the contacts for HAND and AUTO": (
        FUSE + 'SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")\n'
        'H1 = Heater("H1", fla=12)',
        ON_DC + "SS1.pin({'13': A, '14': TB[1], '23': TB[1], '24': TB[2]})\n"
        "with power(TB[2], N): load(H1)",
        {"F1": [0]},
        [],
    ),
    "a contact for HAND beside one for AUTO, and then one for OFF": (
        FUSE + 'SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO OFF")\n'
        'H1 = Heater("H1", fla=12)',
        ON_DC + "SS1.pin({'13': A, '14': TB[1], '23': A, '24': TB[1], '33': TB[1], '34': TB[2]})\n"
        "with power(TB[2], N): load(H1)",
        {"F1": [0]},
        [],
    ),
    "a load whose second lead is on a terminal with no other wire": (
        # The drawing leaves out the way back, so the build counts the load.
        FUSE + 'H1 = Heater("H1", fla=12)',
        ON_DC + "with power(A, TB[1]): load(H1)",
        {"F1": [12]},
        over("12 A for H1"),
    ),
}


# A pole in the neutral, with H1 always on. H2 and H3 are on the other lines, behind contacts of
# which one may always be closed. The devices, the rows, and the findings.
FUSED_NEUTRAL = 'F1.pin({"1": X0, "2": TC[1]})\n'
ONE_OF_TWO = (
    FUSED_NEUTRAL + 'H1.pin({"1": X1, "2": TC[1]})\nK1.pin({PINS})\n'
    'H2.pin({"1": TC[2], "2": TC[1]})\nH3.pin({"1": TC[3], "2": TC[1]})\n'
)
RELAY_PINS = '"13": X2, "14": TC[2], "21": X2, "22": TC[3]'
SWITCH_PINS = RELAY_PINS.replace("21", "23").replace("22", "24")
CHANGEOVER = 'K1 = ControlRelay("K1", contacts="NO NC")\n'
UNEVEN = "".join(f'H{i} = Heater("H{i}", fla={x})\n' for i, x in enumerate((10.5, 6, 6), 1))
SPLIT = "".join(f'H{i} = Heater("H{i}", fla={x})\n' for i, x in enumerate((12, 3, 3), 1))
LIGHT = UNEVEN.replace("fla=6", "fla=3")
TIMED = FUSE + 'K1 = TimerRelay("K1", {}_delay="5 s", contacts="SPDT")\n'
LEVER = 'K1 = Selector("K1", positions="{}", contacts="{}")\n'
UNSURE = over("12 A for H2 and H3")
KEPT_ON: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    # By hand 9.1 A flows in both positions.
    "a relay in a wye": (
        FUSE + CHANGEOVER + UNEVEN,
        ONE_OF_TWO.replace("PINS", RELAY_PINS),
        UNSURE,
    ),
    "a load that a relay puts on one of two lines": (
        FUSE + CHANGEOVER + UNEVEN.split("H3")[0],
        FUSED_NEUTRAL + 'H1.pin({"1": X1, "2": TC[1]})\nH2.pin({"1": TC[2], "2": TC[1]})\n'
        'K1.pin({"13": X2, "14": TC[2], "21": X3, "22": TC[2]})\n',
        over("10.5 A for H1"),
    ),
    "a switch with two positions": (
        FUSE + LEVER.format("LOCAL REMOTE", "LOCAL REMOTE") + UNEVEN,
        ONE_OF_TWO.replace("PINS", SWITCH_PINS),
        UNSURE,
    ),
    "a float switch": (
        FUSE + 'K1 = FloatSwitch("K1")\n' + UNEVEN,
        ONE_OF_TWO.replace("PINS", '"1": X2, "4": TC[2], "2": TC[3]'),
        UNSURE,
    ),
    # By hand 9 A flows in both positions.
    "a relay in split phase": (
        FUSE + CHANGEOVER + SPLIT,
        ONE_OF_TWO.replace("PINS", RELAY_PINS).replace("X", "Y"),
        over("12 A for H1"),
    ),
    "a relay behind a transformer with a center tap": (
        FUSE
        + 'T1 = Tapped("T1", volts="240vac", left="120vac", right="120vac")\n'
        + CHANGEOVER
        + SPLIT,
        ONE_OF_TWO.replace("PINS", RELAY_PINS)
        .replace("X0", "T1.x0")
        .replace("X1", "T1.x1")
        .replace("X2", "T1.x2"),
        over("12 A for H1"),
    ),
    # One of the two contacts is always closed, so F1 carries 9.4 A at most.
    "the instant NO and the timed NC contact of an on delay": (
        TIMED.format("on") + LIGHT,
        ONE_OF_TWO.replace("PINS", '"24": TC[2], "21": X2, "15": X2, "16": TC[3]'),
        over("10.5 A for H1"),
    ),
    "the instant NC and the timed NO contact of an off delay": (
        TIMED.format("off") + LIGHT,
        ONE_OF_TWO.replace("PINS", '"22": TC[2], "21": X2, "15": X2, "18": TC[3]'),
        over("10.5 A for H1"),
    ),
    # These errors are true. Both contacts are open while the timer is timing.
    "the instant NC and the timed NO contact of an on delay": (
        TIMED.format("on") + LIGHT,
        ONE_OF_TWO.replace("PINS", '"22": TC[2], "21": X2, "15": X2, "18": TC[3]'),
        errors("F1", text="carries 10.5 A for H1, over its rating of 10 A"),
    ),
    "the instant NO and the timed NC contact of an off delay": (
        TIMED.format("off") + LIGHT,
        ONE_OF_TWO.replace("PINS", '"24": TC[2], "21": X2, "15": X2, "16": TC[3]'),
        errors("F1", text="carries 10.5 A for H1, over its rating of 10 A"),
    ),
    # In OFF, H1 alone is on.
    "a HAND OFF AUTO switch": (
        FUSE + LEVER.format("HAND OFF AUTO", "HAND AUTO") + UNEVEN,
        ONE_OF_TWO.replace("PINS", SWITCH_PINS),
        errors("F1", text="may carry 12 A for H2 and H3, over its rating of 10 A"),
    ),
    # The pole in the line carries the 12 A of H1.
    "a breaker that opens the lines and the neutral": (
        BREAKER.format(10) + CHANGEOVER + SPLIT,
        'F1.pin({"1": Y1, "2": TC[4], "3": Y2, "4": TC[5], "5": Y0, "6": TC[1]})\n'
        + ONE_OF_TWO.replace(FUSED_NEUTRAL, "")
        .replace("PINS", RELAY_PINS)
        .replace("X1", "TC[4]")
        .replace("X2", "TC[5]"),
        errors("F1", text="carries 12 A for H1, over its rating of 10 A"),
    ),
}


@pytest.mark.parametrize("name", KEPT_ON)
def test_an_error_in_a_neutral_needs_each_changeover_in_one_position(name: str) -> None:
    devices, rows, findings = KEPT_ON[name]
    built = build(drawing('TC = Strip("TC", T=Terminals(5))\n' + devices, rows))
    assert said(built) == findings


@pytest.mark.parametrize(
    ("pins", "level"),
    [
        # Both NO contacts are closed when the coil is on for longer than the on delay.
        ('"67": A, "68": TB[1], "57": TB[1], "58": TB[2]', "error"),
        # The NC contact of the on delay and the NO contact of the off delay are closed together
        # only while a delay runs. The build makes no error of that.
        ('"55": A, "56": TB[1], "57": TB[1], "58": TB[2]', "warning"),
    ],
    ids=["steady", "timing"],
)
def test_an_error_with_two_timers_on_one_coil_needs_a_steady_state(pins: str, level: str) -> None:
    devices = (
        "from ferrule.parts import Attach\n"
        'class Wide(Contactor):\n    second = Attach(kind="aux-front")\n'
        'K1 = Wide("K1").mount(TimerBlock(on_delay="5 s"), TimerBlock(off_delay="9 s"))\n'
        f'{FUSE}H1 = Heater("H1", fla=12)'
    )
    rows = ON_DC + f"K1.pin({{{pins}}})\nwith power(TB[2], N): load(H1)"
    assert said(build(drawing(devices, rows))) == over("12 A for H1", level)


def test_no_error_rests_on_a_motor_that_a_relay_never_leaves_on_two_lines() -> None:
    # Both contacts of K1 put the third lead of M1 on X3. So M1 and H1 are 30° apart, and F1
    # carries 11.6 A.
    devices = f'F1 = Fuse("F1", amps=11.8)\n{CHANGEOVER}M1 = Heater3("M1", fla=6)\n'
    rows = (
        'F1.pin({"1": X1, "2": TB[1]})\nH1.pin({"1": TB[1], "2": X2})\n'
        'K1.pin({"13": X3, "14": TB[2], "21": X3, "22": TB[2]})\n'
        'M1.pin({"1": TB[1], "2": X2, "3": TB[2]})'
    )
    assert said(build(drawing(devices + 'H1 = Heater("H1", fla=6)', rows))) == [
        ("warning", "F1 may carry 12 A for H1 and M1, over its rating of 11.8 A")
    ]


def test_no_error_rests_on_a_contactor_that_shorts_two_lines_when_it_closes() -> None:
    # The second and the third pole of K1 join L2 and L3.
    devices = 'K1 = ThreePole("K1", amps=10)\nH1 = Heater("H1", fla=12)'
    rows = (
        'K1.pin({"1": L1, "2": TB[1], "3": L2, "4": TB[2], "5": L3, "6": TB[2]})\n'
        'H1.pin({"1": TB[1], "2": L2})'
    )
    assert said(build(drawing(devices, rows))) == [
        ("warning", "K1 may carry 12 A for H1, over its rating of 10 A")
    ]


@pytest.mark.parametrize(
    ("devices", "rows", "reason"),
    [
        (
            BREAKER.format(10) + HEATERS.replace("AMPS", "7"),
            'F1.pin({"1": Q1, "2": TB[1], "3": Q2, "4": TB[2], "5": Q0, "6": TB[3]})\n'
            'H1.pin({"1": TB[1], "2": TB[3]})\nH2.pin({"1": TB[2], "2": TB[3]})',
            "the build can't tell the angles between the currents of H1 and H2, so it adds them in "
            "full",
        ),
        (
            # The minus output shows that the supply is DC.
            FUSE
            + 'PS1 = PowerSupply("PS1").pin(Earth, PE)\nLS1 = LimitSwitch("LS1")\n'
            + HEATERS.replace("AMPS", "7"),
            'with power(X1, ret=X0): load(PS1)\nF1.pin({"1": PS1.pos, "2": TB[1]})\n'
            'LS1.pin({"13": TB[1], "14": TB[2]})\n'
            'H1.pin({"1": TB[1], "2": PS1.neg})\nH2.pin({"1": TB[2], "2": PS1.neg})',
            "the build can't tell whether H1 and H2 are on at the same time",
        ),
    ],
    ids=["two lines and a neutral", "DC"],
)
def test_the_hint_is_true_when_a_supply_states_no_voltage(
    devices: str, rows: str, reason: str
) -> None:
    findings = build(drawing(devices, rows)).findings
    (hint,) = (f.hint for f in findings if f.code == "protection-current")
    assert hint.startswith(f"{reason}. Check the current by hand.")


# Devices whose contacts one coil, lever or button moves: how to declare one, the pins of two
# contacts that close together, and the pins of one that is open then.
MOVED: dict[str, tuple[str, str, str, str]] = {
    "a contactor and its aux block": (
        'K1 = Contactor("K1", aux="NO NC")\nK1.mount(AuxBlock(aux="NO"))',
        "13 14",
        "53 54",
        "21 22",
    ),
    "the poles of a contactor and its aux block": (
        'K1 = Contactor("K1")\nK1.mount(AuxBlock(aux="NO NC"))',
        "1L1 2T1",
        "53 54",
        "61 62",
    ),
    "one aux block": (
        'K1 = Contactor("K1")\nK1.mount(AuxBlock(aux="NO NO NC"))',
        "53 54",
        "63 64",
        "71 72",
    ),
    "a timer block": (
        'K1 = Contactor("K1")\nK1.mount(TimerBlock(on_delay="5 s", timed="NO NO NC"))',
        "57 58",
        "67 68",
        "75 76",
    ),
    "a relay": ('K1 = ControlRelay("K1", contacts="NO NO NC")', "13 14", "23 24", "31 32"),
    "a selector switch": (
        'K1 = Selector("K1", positions="HAND OFF AUTO", contacts="HAND HAND AUTO")',
        "13 14",
        "23 24",
        "33 34",
    ),
    "a pushbutton": ('K1 = Pushbutton("K1", contacts="NO NO NC")', "13 14", "23 24", "31 32"),
    "an e-stop": ('K1 = EStop("K1", contacts="NC NC NO")', "11 12", "21 22", "33 34"),
    "contact blocks on a pushbutton": (
        'K1 = Pushbutton("K1").mount([ContactBlock(contacts=x) for x in ("NO", "NO", "NC")])',
        "13 14",
        "23 24",
        "31 32",
    ),
    "a safety relay": ('K1 = SafetyRelay("K1")', "13 14", "23 24", "41 42"),
}


def _on(pins: str, a: str, b: str) -> str:
    """Return the entries of `.pin()` that put the contact with *pins* between *a* and *b*."""
    return "".join(f"'{pin}': {at}, " for pin, at in zip(pins.split(), (a, b), strict=True))


@pytest.mark.parametrize("name", MOVED)
def test_a_changeover_of_two_contacts_never_joins_its_two_feeds(name: str) -> None:
    # H1 is on F1 or on F2. H2 is always on F1, and H3 on F2.
    device, one, _, other = MOVED[name]
    devices = (
        'F1, F2 = Fuse("F1", amps=3), Fuse("F2", amps=2)\n'
        + "".join(f'H{i} = Heater("H{i}", fla={x})\n' for i, x in enumerate((0.5, 1.4, 0.3), 1))
        + device
    )
    rows = ON_DC + (
        "with power(P):\n    with wire(F2) as B: ...\n"
        "with power(A, N): load(H2)\nwith power(B, N): load(H3)\n"
        f"K1.pin({{{_on(one, 'A', 'TB[1]')}{_on(other, 'B', 'TB[1]')}}})\n"
        "with power(TB[1], N): load(H1)"
    )
    built = build(drawing(devices, rows))
    assert poles(built, "F1") == pytest.approx([1.9])
    assert poles(built, "F2") == pytest.approx([0.8])
    assert said(built) == []


@pytest.mark.parametrize("name", MOVED)
def test_the_loads_on_two_contacts_that_close_together_surely_add_up(name: str) -> None:
    device, one, two, _ = MOVED[name]
    rows = ON_DC + (
        f"K1.pin({{{_on(one, 'A', 'TB[1]')}{_on(two, 'A', 'TB[2]')}}})\n"
        "with power(TB[1], N): load(H1)\nwith power(TB[2], N): load(H2)"
    )
    built = build(drawing(FUSE + HEATERS.replace("AMPS", "6") + device, rows))
    assert said(built) == over("12 A for H1 and H2", "error")


@pytest.mark.parametrize("name", MOVED)
def test_a_load_behind_two_contacts_that_never_close_together_draws_nothing(name: str) -> None:
    device, one, _, other = MOVED[name]
    rows = ON_DC + (
        f"K1.pin({{{_on(one, 'A', 'TB[1]')}{_on(other, 'TB[1]', 'TB[2]')}}})\n"
        "with power(TB[2], N): load(H1)"
    )
    built = build(drawing(FUSE + 'H1 = Heater("H1", fla=12)\n' + device, rows))
    assert poles(built) == [0]
    assert said(built) == []


def test_the_same_file_gives_the_same_findings_past_the_limit_of_tries() -> None:
    # H1 is behind five steps, each a relay contact beside a limit switch. H2 is behind the
    # second contacts of the five relays. That is more than 64 sets of contacts, and the one that
    # turns on both loads is near the 64th.
    relays = ["R1", "R2", "R3", "R4", "A1"]
    devices = FUSE + HEATERS.replace("AMPS", "6")
    devices += "".join(f'{x} = ControlRelay("{x}", contacts="NO NO")\n' for x in relays)
    devices += "".join(f'LS{x} = LimitSwitch("LS{x}")\n' for x in relays)
    steps = ", ".join(f"Or({x}.contact[1], LS{x})" for x in relays)
    row = ", ".join(f"{x}.contact[2]" for x in relays)
    rows = ON_DC + (
        f"with power(A):\n    with wire({steps}) as B: ...\n    with wire({row}) as C: ...\n"
        "with power(B, N): load(H1)\nwith power(C, N): load(H2)"
    )
    text = drawing(devices, rows)
    first = said(build(text))
    assert len(first) == 1
    assert all(said(build(text)) == first for _ in range(9))


@pytest.mark.parametrize("name", STATES)
def test_a_pole_carries_the_most_of_the_states_that_short_nothing(name: str) -> None:
    devices, rows, amps, findings = STATES[name]
    built = build(drawing(devices, rows))
    for tag, each in amps.items():
        assert poles(built, tag) == pytest.approx(each), tag
    assert said(built) == sorted(findings)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("two fuses side by side", "H1 can also get power another way"),
        (
            "three loads on a fused neutral",
            "the build finds no state of the contacts in which all of the current of H1 surely "
            "flows here",
        ),
    ],
)
def test_the_hint_says_why_the_current_of_one_load_is_unsure(name: str, reason: str) -> None:
    devices, rows, *_ = STATES[name]
    findings = build(drawing(devices, rows)).findings
    (hint,) = (f.hint for f in findings if f.message.startswith("F1 may carry"))
    assert hint.startswith(f"{reason}. Check the current by hand.")


def test_a_load_with_both_leads_on_one_point_is_listed() -> None:
    devices, rows, *_ = STATES["a load with both leads on one point"]
    (guard,) = build(drawing(devices, rows)).protections
    left = ("H1.element: the build finds no supply across it",)
    assert guard.poles == (BuiltCurrent("2", 1, ("H2.element",), left),)


def test_a_soft_starter_follows_the_same_rule_as_a_fuse() -> None:
    devices, rows, *_ = STATES["a reversing starter and lamps"]
    starter = STARTER.replace("amps=10", "amps=RATING")
    devices = devices.replace(BREAKER.format(12), starter)
    rows = rows.replace("F1", "S1")
    assert not said(build(drawing(devices.replace("RATING", "8"), rows)))
    ((level, message),) = said(build(drawing(devices.replace("RATING", "7.9"), rows)))
    assert (level, message) == (
        "warning",
        "S1 may carry 8 A for H1 and M1, over its rating of 7.9 A",
    )


def test_the_hint_of_an_error_names_the_sure_current_and_covers_every_pole() -> None:
    devices, rows, *_ = STATES["an error on one pole and more current on another"]
    (hint,) = (
        f.hint for f in build(drawing(devices, rows)).findings if f.code == "protection-current"
    )
    assert hint == (
        "F1 carries 11 A for H1 alone, so use a F1 rated 20 A or more, which is 125% of its load, "
        "or move loads off F1"
    )


def test_a_load_that_runs_through_another_load_counts() -> None:
    # H1 runs while LS1 is open, in series with H2, which states no draw. So F1 carries 12 A at
    # most.
    devices = FUSE + SWITCHES + 'H1 = Heater("H1", fla=12)\nH2 = Heater("H2")'
    rows = (
        "with power(P):\n    with wire(F1) as A: ...\nwith power(A):\n"
        "    with wire(LS1): feed(TB[1])\nwith power(A, TB[1]): load(H1)\n"
        "with power(TB[1], N): load(H2)"
    )
    (guard,) = build(drawing(devices, rows)).protections
    left = ("H2.element: states no draw",)
    assert guard.poles == (BuiltCurrent("2", 12, ("H1.element",), left),)


@pytest.mark.parametrize(
    "name", ["three heaters in delta", "three loads that return on the next line"]
)
def test_a_fuse_a_breaker_and_a_starter_in_one_row_carry_the_same_current(name: str) -> None:
    devices, rows, amps, _ = DRAWINGS[name]
    devices = devices.replace("5.7", "6")
    more = (
        'CB1 = Breaker("CB1", poles=3, amps=10)\n'
        'S1 = SoftStarter("S1", amps=10).spare("ST", "Run").pin({"A1": P, "A2": N})\n'
    )
    built = build(drawing(devices + more, rows.replace("wire(F1)", "wire(F1, CB1, S1)")))
    assert poles(built) == poles(built, "CB1") == pytest.approx([max(amps[0], 6 * ROOT3)] * 3)
    found = said(built)
    assert [x.split()[0] for _, x in found] == ["CB1", "F1", "S1"]
    assert {(level, x.split()[3]) for level, x in found} == {
        ("warning", f"{round(max(amps[0], 6 * ROOT3), 4):g}")
    }


def test_the_hint_gives_125_percent_of_the_sum_by_phase() -> None:
    devices, rows, *_ = DRAWINGS["three heaters in delta"]
    built = build(drawing(devices, rows))
    (hint,) = (f.hint for f in built.findings if f.code == "protection-current")
    assert hint == (
        "the currents of H1 and H3 are not in phase, and the build assumes one power factor for "
        "both. Check the current by hand. If it is too high, use a F1 rated 12.3409 A or more, "
        "which is 125% of its load, or move loads off F1. If F1 never carries that much, leave it "
        "as it is"
    )
    (guard,) = built.protections
    assert guard.minimum == pytest.approx(5.7 * ROOT3 * 1.25)
    assert guard.fuse_rating == guard.breaker_rating == 15


def test_the_project_lists_each_load_that_the_sum_leaves_out() -> None:
    devices = FUSE + HEATERS.replace("AMPS", "6") + 'H4 = Heater("H4")'
    rows = WYE.format("X0", "A") + "".join(
        f"with power(X{min(i, 3)}, A): load(H{i})\n" for i in (1, 2, 3, 4)
    )
    (guard,) = build(drawing(devices, rows)).protections
    why = "the build can't tell how much of its current adds to this sum"
    left = ("H2.element: " + why, "H3.element: " + why, "H4.element: states no draw")
    assert guard.poles == (BuiltCurrent("2", 6, ("H1.element",), left),)
