"""Drawings of banks whose terminals several lines use, and a maker of random ones.

Each drawing of `BANKS` has a line that enters or leaves a bank at another terminal than the one
that the feed lands on. `random_banks()` composes sheets from the same rows.
"""

from __future__ import annotations

import random
import re

_HEAD = """from ferrule import *
from ferrule.hardware.generic import *
class Prox(Sensor):
    part = "PX"
P, N = Rail.supply("P", "N")
with Location("Main"):
{devices}    TB = Strip("TB", {strip})
"""
_KINDS = {
    "LS": 'LimitSwitch("LS{n}")',
    "PX": 'Prox("PX{n}")',
    "R": 'ControlRelay("R{n}").spare("contact")',
}


_RAIL = 'P, N = Rail.supply("P", "N")\nwith Location("Main"):\n'
_SUPPLY_HEAD = """L, M = Rail.supply("L", "M")
PE = Rail.earth("PE")
with Location("Main"):
    PS1 = PowerSupply("PS1").pin(Earth, PE)
"""
_SUPPLY_SHEET = 'with Sheet("F"):\n    with power(L, ret=M): load(PS1)\n'
_FUSE_HEAD = """P0, N = Rail.supply("P", "N")
with Location("Main"):
    FU1 = Fuse("FU1")
    R900 = ControlRelay("R900").spare("contact")
"""
_FUSE_ROWS = "    with power(P0, ret=N):\n        with wire(FU1) as P: load(R900)\n"
_STRIP_HEAD = """P0, N = Rail.supply("P", "N")
with Location("Main"):
    TC = Strip("TC", A=Bank(40))
"""
_FIRST = 'with Sheet("A"):\n'
# What stands at the head of each block from P: the lines that declare it, and those that take the
# place of the first line of sheet A.
SOURCES = {
    "a rail": (_RAIL, _FIRST),
    "a named output of a supply": (
        _SUPPLY_HEAD + '    P, N = PS1.pos("P"), PS1.neg("N")\n',
        _SUPPLY_SHEET + _FIRST,
    ),
    "a pin of a supply": (_SUPPLY_HEAD + "    P, N = PS1.pos, PS1.neg\n", _SUPPLY_SHEET + _FIRST),
    "a name of sheet A": (_FUSE_HEAD, _FIRST + _FUSE_ROWS),
    "a name of another sheet": (_FUSE_HEAD, 'with Sheet("F"):\n' + _FUSE_ROWS + _FIRST),
    "a bank of another strip": (
        _STRIP_HEAD,
        'with Sheet("F"):\n    with power(P0, ret=N): feed(TC.A)\nP = TC.A\n' + _FIRST,
    ),
    "a terminal of another strip": (
        _STRIP_HEAD,
        'with Sheet("F"):\n    with power(P0, ret=N): feed(TC[1])\nP = TC[2]\n' + _FIRST,
    ),
}


def fed_from(source: str, text: str) -> str:
    """Return the drawing *text* of `_drawing()` with P from *source*, a key of `SOURCES`."""
    head, first = SOURCES[source]
    assert text.count(_RAIL) == text.count(_FIRST) == 1
    return text.replace(_RAIL, head).replace(_FIRST, first)


def _drawing(strip: str, sheets: str) -> str:
    """Return a drawing of *sheets* with the strip TB of *strip*, and each device that the sheets use."""
    used = sorted(set(re.findall(r"\b(LS|PX|R)(\d+)\b", sheets)))
    devices = "".join(f"    {kind}{n} = {_KINDS[kind].format(n=n)}\n" for kind, n in used)
    return _HEAD.format(devices=devices, strip=strip) + sheets


def _sheets(*bodies: str) -> str:
    """Return a sheet for each of *bodies*, titled A, B and so on.

    A line of a body starts a block when it does not start with a space,
    and ` / ` parts the lines. A line such as `TB[2] > N` starts a block
    from TB[2] that returns to N. The other lines are rows as they are.
    """
    out: list[str] = []
    for title, body in zip("ABCD", bodies, strict=False):
        out.append(f'with Sheet("{title}"):')
        for line in body.split(" / "):
            if " > " in line:
                source, ret = line.split(" > ")
                out.append(f"    with power({source}, ret={ret}):")
            else:
                out.append("        " + line)
    return "\n".join(out) + "\n"


_FOUR = "A=Bank(4)"
_SIX = "A=Bank(6)"
_COMB = "A=Bank(3), J=Comb(), B=Bank(3)"
_TWO = "A=Bank(4), B=Bank(4)"
_DRAWINGS: dict[str, tuple[str, tuple[str, ...]]] = {
    "two sheets": (
        _FOUR,
        ("P > N / with wire(TB.A, LS1): load(R1)", "P > N / with wire(TB.A, LS2): load(R2)"),
    ),
    "three rows of one sheet": (
        _FOUR,
        (
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.A, LS2): load(R2)"
            " / with wire(TB.A, LS3): load(R3)",
        ),
    ),
    "a feed and two rows, with a terminal each": (
        "A=Bank(8, wires=1)",
        ("P > N / feed(TB.A) / with wire(TB.A, LS1): load(R1) / with wire(TB.A, LS2): load(R2)",),
    ),
    "a return through a terminal of no bank": (
        "T=Terminals(2), A=Bank(4, wires=1)",
        (
            "N > N / feed(TB.A) / P > TB.A / with wire(LS1): load(R1)"
            " / R1.pin(Return, And(TB[1], TB.A))",
        ),
    ),
    "a return through a terminal of another bank": (
        "T=Bank(2), A=Bank(4, wires=1)",
        (
            "N > N / feed(TB.A) / P > TB.A / with wire(LS1): load(R1)"
            " / R1.pin(Return, And(TB.T, TB.A))",
        ),
    ),
    "three sheets with several rows": (
        _SIX,
        (
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.A, LS2): load(R2)",
            "P > N / with wire(TB.A, LS3): load(R3) / with wire(TB.A, LS4): load(R4)",
            "P > N / with wire(TB.A, LS5): load(R5)",
        ),
    ),
    "an Or whose branches leave two terminals": (
        _FOUR,
        (
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.A, Or(LS2, LS3)): load(R2)",
            "P > N / with wire(TB.A, Or(LS4, LS5)): load(R3)",
        ),
    ),
    "an Or with a terminal in each branch": (
        _FOUR,
        ("P > N / with wire(Or(And(TB.A, LS1), And(TB.A, LS2))): load(R1)",),
    ),
    "an Or with a terminal in one branch, on a later sheet": (
        _SIX,
        (
            "P > N / with wire(TB.A, LS1): load(R1)",
            "P > N / with wire(Or(LS2, And(TB.A, LS3))): load(R2)"
            " / with wire(Or(And(TB.A, LS4), LS5)): load(R3)",
        ),
    ),
    "an Or that ends at a terminal": (
        _SIX,
        ("P > N / with wire(Or(LS1, LS2, LS3), TB.A): load(R1)",),
    ),
    "a branch behind a switch, below a block from the bank": (
        "A=Bank(8)",
        (
            "TB[2] > N / with wire(TB.A, LS1): load(R1) / load(R2)"
            " / P > N / with wire(Or(LS2, And(TB.A, LS3))): load(R3)",
        ),
    ),
    "two rows that name one terminal after the rail": (
        _FOUR,
        ("P > N / with wire(TB[2], LS1): load(R1) / with wire(TB[2], LS2): load(R2)",),
    ),
    "a row and a feed that bring one wire into a terminal": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1): load(R1) / feed(TB[2]) / with wire(TB[2], LS2): load(R2)",
        ),
    ),
    "a feed above a row that brings its wire into the terminal": (
        _FOUR,
        ("P > N / feed(TB[2]) / with wire(TB[2], LS1): load(R1)",),
    ),
    "two feeds of one terminal": (_FOUR, ("P > N / feed(TB[2]) / P > N / feed(TB[2])",)),
    "a row whose header is a terminal that a row above draws": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1): load(R1) / P > N / with wire(TB[2]):"
            " /     with wire(LS2): load(R2) /     load(R3)",
        ),
    ),
    "an Or whose branches start at a terminal that a row above draws": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1): load(R1)"
            " / with wire(Or(And(TB[2], LS2), And(TB[2], LS3))): load(R2)",
        ),
    ),
    "an Or whose branches are terminals that rows above draw": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1): load(R1) / with wire(TB[3], LS2): load(R2)"
            " / with wire(Or(TB[2], TB[3]), LS3): load(R3)",
        ),
    ),
    "two branches of an Or that start at one terminal": (
        _FOUR,
        ("P > N / with wire(Or(And(TB[2], LS2), And(TB[2], LS3))): load(R2)",),
    ),
    "two branches of an Or and a row that start at one terminal": (
        _FOUR,
        (
            "P > N / with wire(Or(And(TB[2], LS2), And(TB[2], LS3))): load(R2)"
            " / with wire(TB[2], LS1): load(R1)",
        ),
    ),
    "two rows that run through two terminals": (
        _FOUR,
        (
            "P > N / with wire(TB[2], TB[3], LS1): load(R1)"
            " / with wire(TB[2], TB[3], LS2): load(R2)",
        ),
    ),
    "two rows whose header is a group of a terminal": (
        _FOUR,
        ("P > N / with wire((TB[2],), LS1): load(R1) / with wire((TB[2],), LS2): load(R2)",),
    ),
    "blocks from later terminals": (
        _FOUR,
        (
            "P > N / feed(TB[1]) / TB[2] > N / load(R1) / TB[3] > N / with wire(LS1): load(R2)",
            "TB[4] > N / with wire(LS2): load(R3)",
        ),
    ),
    "blocks that leave terminals out": (
        _SIX,
        (
            "P > N / feed(TB[1]) / TB[3] > N / load(R1) / TB[5] > N / load(R2)",
            "TB[2] > N / load(R3) / TB[4] > N / load(R4)",
        ),
    ),
    "a feed at a later terminal": (
        _SIX,
        (
            "P > N / feed(TB[3])",
            "TB[1] > N / load(R1) / TB[2] > N / load(R2) / TB[4] > N / load(R3)",
        ),
    ),
    "a block that feeds the terminal that it starts at": (
        _SIX,
        (
            "P > N / feed(TB[1]) / TB[3] > N / load(R1) / feed(TB[3])",
            "TB[2] > N / feed(TB[2]) / with wire(LS1): load(R2)",
        ),
    ),
    "a terminal with a feed of its own on another sheet": (
        _SIX,
        (
            "P > N / feed(TB.A) / TB.A > N / load(R1) / load(R2)",
            "P > N / feed(TB.A) / with wire(TB.A, LS1): load(R3)",
        ),
    ),
    "a comb on one sheet": (
        _COMB,
        (
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.B, LS2): load(R2)"
            " / with wire(TB.B, LS3): load(R3)",
        ),
    ),
    "a comb across sheets": (
        _COMB,
        (
            "P > N / feed(TB.A)",
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.B, LS2): load(R2)"
            " / TB.B > N / load(R3) / load(R4)",
            "TB.B > N / load(R5) / load(R6)",
        ),
    ),
    "a comb and an Or": (
        _COMB,
        (
            "P > N / feed(TB.A) / TB.B > N / with wire(Or(LS1, LS2)): load(R1)"
            " / with wire(TB.B, Or(LS3, LS4)): load(R2)",
        ),
    ),
    "a comb that feeds the bank before it, into an Or": (
        "A=Bank(4, wires=1), J=Comb(), B=Bank(8)",
        ("P > N / feed(TB.B) / TB.B > N / with wire(TB.A, Or(LS1, LS2)): load(R1)",),
    ),
    "rows that each bring a switched line to a terminal": (
        _SIX,
        ("P > N / with wire(LS1, TB.A, LS2): load(R1) / with wire(LS3, TB.A, LS4): load(R2)",),
    ),
    "a bank that a wire joins to the next": (
        _TWO,
        (
            "P > N / feed(TB.A) / TB.A > N / feed(TB.B) / TB.B > N / load(R1) / load(R2)",
            "TB.A > N / with wire(TB.B, LS1): load(R3) / with wire(TB.B, LS2): load(R4)",
        ),
    ),
    "an `as` name on a later sheet": (
        _SIX,
        ("P > N / with wire(TB.A) as X: load(R1)", "X > N / load(R2) / load(R3) / load(R4)"),
    ),
    "returns to terminals": (
        _TWO,
        (
            "P > N / feed(TB.A) / with power(N): feed(TB.B) / TB[1] > TB[5]"
            " / with wire(LS1): load(R1) / TB[2] > TB[6] / with wire(LS2): load(R2)",
            "TB[3] > TB[7] / with wire(LS3): load(R3) / P > TB.B / with wire(LS4): load(R4)",
        ),
    ),
    "a feed at a later terminal of the return": (
        _TWO,
        (
            "P > N / with power(N): feed(TB[7]) / P > TB[5] / with wire(LS1): load(R1)"
            " / P > TB.B / with wire(LS2): load(R2)",
        ),
    ),
    "sensors that return to terminals": (
        _TWO,
        (
            "P > N / feed(TB.A) / with power(N): feed(TB.B) / TB[1] > TB[5]"
            " / with wire(PX1): load(R1) / TB[2] > TB[6] / with wire(PX2): load(R2)",
            "TB.A > TB.B / with wire(PX3): load(R3)",
        ),
    ),
}

# A block of terminals in the field: each port has a terminal for the supply, for the return and
# for the signal. A cable feeds the two banks, and the signals go back through it.
_FIELD_BOX = """from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
class Prox(Sensor):
    part = "PX"
class Box4(Strip):
    P = Bank(["1.1", "2.1", "3.1", "4.1"])
    N = Bank(["1.3", "2.3", "3.3", "4.3"])
    S = Terminals(["1.4", "2.4", "3.4", "4.4"])
MAIN, FIELD = Location("Main"), Location("Field")
P, N = Rail.supply("24V", "0V")
PE = Rail.earth("PE")
HR = Cable("CBL1", "Home run", cores=["BN", "BU", "WH", "GN", "YE", "GY"], ends=(MAIN, FIELD))
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin("C1", N)
    PLC1.spare("ETH", "24vdc", "0V", "X5", "X6", "X7", "X8", "V1", "V2", "C0", "C2")
    PLC1.spare("Y1", "Y2", "Y3", "Y4", "Y5", "Y6")
    TB1 = Strip("TB1", T=Terminals(8))
with FIELD:
    BOX1 = Box4("BOX1")
    PX = [Prox(f"PX{n}") for n in range(1, 5)]
with Sheet("A"):
    with power(P, N):
        with wire((TB1[1], TB1[2]), (HR.BN, HR.BU)): feed((BOX1.P, BOX1.N))
""" + "".join(
    f'    with power(BOX1["{n}.1"], ret=BOX1["{n}.3"]):\n'
    f'        with wire(PX[{n - 1}], BOX1["{n}.4"], HR.{core}, TB1[{n + 2}]): sense(PLC1.x[{n}])\n'
    for n, core in enumerate(("WH", "GN", "YE", "GY"), 1)
)

# Two + screws of a supply are one point inside it, and each feeds a terminal of one bank.
_SUPPLY = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Joins, Source, Transform
class Supply(Device):
    figure = "box"
    inp = Transform("L", "N", default=True)
    pos, pos2 = Source("+V1"), Source("+V2")
    neg, neg2 = Source("-V1", minus=True), Source("-V2", minus=True)
    plus = Joins("+V1", "+V2")
    minus = Joins("-V1", "-V2")
P, N = Rail.supply("P", "N")
with Location("Main"):
    PS1 = Supply("PS1").spare("-V2")
    LS1, LS2 = (LimitSwitch(f"LS{n}") for n in range(1, 3))
    R1, R2 = (ControlRelay(f"R{n}").spare("contact") for n in range(1, 3))
    TB = Strip("TB", A=Bank(4))
with Sheet("A"):
    with power(P, N): load(PS1)
    with power(PS1["+V1"], ret=PS1["-V1"]):
        with wire(TB[1], LS1): load(R1)
with Sheet("B"):
    with power(PS1["+V2"], ret=PS1["-V1"]):
        with wire(TB[3], LS2): load(R2)
"""

BANKS = {
    f"bank, {name}": _drawing(strip, _sheets(*bodies))
    for name, (strip, bodies) in _DRAWINGS.items()
} | {"bank, a box of terminals in the field": _FIELD_BOX, "bank, two screws of one supply": _SUPPLY}


def _combs() -> dict[str, str]:
    """Return drawings in which a comb brings the feed of one bank back to the bank before it.

    Each terminal of the bank before the comb takes one wire.
    """
    bodies = {
        "an Or": "with wire(TB.A, Or(LS1, LS2)): load(R1)",
        "an Or over a row": "with wire(TB.A, Or(LS1, LS2)): load(R1)"
        " / with wire(TB.A, LS3): load(R2)",
        "a row over an Or": "with wire(TB.A, LS3): load(R1)"
        " / with wire(Or(LS1, And(TB.A, LS2))): load(R2)",
    }
    found = {}
    for size in (4, 8):
        strip = f"A=Bank({size}, wires=1), J=Comb(), B=Bank(8)"
        for name, body in bodies.items():
            rows = f"TB.B > N / {body}"
            feed = "P > N / feed(TB.B)"
            first = f"P > N / feed(TB[{size + 1}])"
            for where, sheets in {
                "the feed above": (f"{feed} / {rows}",),
                "the feed on an earlier sheet": (feed, rows),
                "the feed on a later sheet": (rows, feed),
                "the feed at the first terminal": (f"{first} / {rows}",),
            }.items():
                found[f"{size} terminals, {name}, {where}"] = _drawing(strip, _sheets(*sheets))
    return found


COMBS = _combs()


def random_banks(seed: int) -> str:
    """Return a drawing of up to three sheets whose rows and blocks use the banks of one strip."""
    pick = random.Random(seed)
    strip = pick.choice(
        ["A=Bank(8), B=Bank(8)", "A=Bank(8, wires=1), B=Bank(8)", "A=Bank(3), J=Comb(), B=Bank(8)"]
    )
    switches = iter(f"LS{n}" for n in range(1, 500))
    loads = iter(f"load(R{n})" for n in range(1, 500))
    out: list[str] = []
    for title in "ABC"[: pick.randint(1, 3)]:
        out.append(f'with Sheet("{title}"):')
        for _ in range(pick.randint(1, 3)):
            source = pick.choice(["P", "P", "P", "P", "TB.A", "TB[2]", "TB[1]"])
            out.append(f"    with power({source}, ret=N):")
            for _ in range(pick.randint(1, 3)):
                at = pick.choice(["TB.A", "TB.A", "TB.A", f"TB[{pick.randint(1, 3)}]"])
                a, b = next(switches), next(switches)
                rows = {
                    "feed": [f"feed({at})"],
                    "load": [next(loads)],
                    "row": [f"with wire({at}, {a}): {next(loads)}"],
                    "or": [f"with wire({at}, Or({a}, {b})): {next(loads)}"],
                    "both": [f"with wire(Or(And({at}, {a}), And(TB.A, {b}))): {next(loads)}"],
                    "one": [f"with wire(Or({a}, And({at}, {b}))): {next(loads)}"],
                    "body": [
                        f"with wire({at}):",
                        f"    with wire({a}): {next(loads)}",
                        f"    with wire({at}, {b}): {next(loads)}",
                        f"    {next(loads)}",
                    ],
                }
                out += ["        " + row for row in rows[pick.choice([*rows, "row", "row"])]]
    return _drawing(strip, "\n".join(out) + "\n")
