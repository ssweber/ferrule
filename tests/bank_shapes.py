"""Drawings of terminals that several lines use, and three makers of random ones.

Each drawing of `BANKS` has a line that enters or leaves a bank at another terminal than the one
that the feed lands on, or items that name one terminal. `random_banks()` composes sheets from a
few kinds of row, and `random_ahead()` puts such rows after a switch or an `Or`.
`random_sheets()` names terminals in most places that a row can.
"""

from __future__ import annotations

import random
import re
from collections.abc import Iterator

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
_LOOSE = "T=Terminals(6, wires=6)"
_BANK_AND_FOUR = "A=Bank(4, wires=6), T=Terminals([5, 6, 7, 8], wires=6)"
_SMALL = "A=Bank(2), B=Bank(2)"
_SMALL_ONES = "A=Bank(3, wires=1), B=Bank(3, wires=1)"
_SPILLS = "with wire(TB.A, Or(LS1.no, LS2.no, LS3.no)): load(R1)"
_FROM_X = "P > N / with wire(LS99.no) as X: load(R99) / X > N / feed(TB.A) / X > N / with wire(TB.A): feed(TB.B)"
_X = "P > N / with wire(LS99.no) as X: load(R99)"
_A_AND_B = (
    "X > N / with wire(TB.A, LS1.no): load(R1) / TB.A > N / with wire(TB.B, LS2.no): load(R2)"
)
_LOOSE_FIRST = "TB[5] > N / with wire(TB[5], LS1.no): load(R1)"
_DRAWINGS: dict[str, tuple[str, tuple[str, ...]]] = {
    "two blocks that share its terminal": (
        "A=Bank(1, wires=6)",
        ("P > N / feed(TB.A) / TB.A > N / load(R1) / load(R2) / TB.A > N / load(R3)",),
    ),
    "a row from the rail through the terminal that two rows of the bank share": (
        "A=Bank(1, wires=6)",
        (
            "P > N / with wire(TB[1], LS1.no): load(R1)"
            " / TB.A > N / with wire(LS2.no): load(R2) / with wire(LS3.no): load(R3)",
        ),
    ),
    "two sheets": (
        _FOUR,
        ("P > N / with wire(TB.A, LS1.no): load(R1)", "P > N / with wire(TB.A, LS2.no): load(R2)"),
    ),
    "three rows of one sheet": (
        _FOUR,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    "a feed and two rows, with a terminal each": (
        "A=Bank(8, wires=1)",
        (
            "P > N / feed(TB.A) / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)",
        ),
    ),
    "a return through a terminal of no bank": (
        "T=Terminals(2), A=Bank(4, wires=1)",
        (
            "N > N / feed(TB.A) / P > TB.A / with wire(LS1.no): load(R1)"
            " / R1.pin(Return, And(TB[1], TB.A))",
        ),
    ),
    "a return through a terminal of another bank": (
        "T=Bank(2), A=Bank(4, wires=1)",
        (
            "N > N / feed(TB.A) / P > TB.A / with wire(LS1.no): load(R1)"
            " / R1.pin(Return, And(TB.T, TB.A))",
        ),
    ),
    "three sheets with several rows": (
        _SIX,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)",
            "P > N / with wire(TB.A, LS3.no): load(R3) / with wire(TB.A, LS4.no): load(R4)",
            "P > N / with wire(TB.A, LS5.no): load(R5)",
        ),
    ),
    "an Or whose branches leave two terminals": (
        _FOUR,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, Or(LS2.no, LS3.no)): load(R2)",
            "P > N / with wire(TB.A, Or(LS4.no, LS5.no)): load(R3)",
        ),
    ),
    "an Or with a terminal in each branch": (
        _FOUR,
        ("P > N / with wire(Or(And(TB.A, LS1.no), And(TB.A, LS2.no))): load(R1)",),
    ),
    "an Or with a terminal in one branch, on a later sheet": (
        _SIX,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1)",
            "P > N / with wire(Or(LS2.no, And(TB.A, LS3.no))): load(R2)"
            " / with wire(Or(And(TB.A, LS4.no), LS5.no)): load(R3)",
        ),
    ),
    "an Or that ends at a terminal": (
        _SIX,
        ("P > N / with wire(Or(LS1.no, LS2.no, LS3.no), TB.A): load(R1)",),
    ),
    "a branch behind a switch, below a block from the bank": (
        "A=Bank(8)",
        (
            "TB[2] > N / with wire(TB.A, LS1.no): load(R1) / load(R2)"
            " / P > N / with wire(Or(LS2.no, And(TB.A, LS3.no))): load(R3)",
        ),
    ),
    "two rows that name one terminal after the rail": (
        _FOUR,
        ("P > N / with wire(TB[2], LS1.no): load(R1) / with wire(TB[2], LS2.no): load(R2)",),
    ),
    "a row and a feed that bring one wire into a terminal": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / feed(TB[2]) / with wire(TB[2], LS2.no): load(R2)",
        ),
    ),
    "a feed above a row that brings its wire into the terminal": (
        _FOUR,
        ("P > N / feed(TB[2]) / with wire(TB[2], LS1.no): load(R1)",),
    ),
    "two feeds of one terminal": (_FOUR, ("P > N / feed(TB[2]) / P > N / feed(TB[2])",)),
    "a row whose header is a terminal that a row above draws": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / P > N / with wire(TB[2]):"
            " /     with wire(LS2.no): load(R2) /     load(R3)",
        ),
    ),
    "an Or whose branches start at a terminal that a row above draws": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1)"
            " / with wire(Or(And(TB[2], LS2.no), And(TB[2], LS3.no))): load(R2)",
        ),
    ),
    "an Or whose branches are terminals that rows above draw": (
        _FOUR,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / with wire(TB[3], LS2.no): load(R2)"
            " / with wire(Or(TB[2], TB[3]), LS3.no): load(R3)",
        ),
    ),
    "two branches of an Or that start at one terminal": (
        _FOUR,
        ("P > N / with wire(Or(And(TB[2], LS2.no), And(TB[2], LS3.no))): load(R2)",),
    ),
    "two branches of an Or and a row that start at one terminal": (
        _FOUR,
        (
            "P > N / with wire(Or(And(TB[2], LS2.no), And(TB[2], LS3.no))): load(R2)"
            " / with wire(TB[2], LS1.no): load(R1)",
        ),
    ),
    "two rows that run through two terminals": (
        _FOUR,
        (
            "P > N / with wire(TB[2], TB[3], LS1.no): load(R1)"
            " / with wire(TB[2], TB[3], LS2.no): load(R2)",
        ),
    ),
    "two rows whose header is a group of a terminal": (
        _FOUR,
        ("P > N / with wire((TB[2],), LS1.no): load(R1) / with wire((TB[2],), LS2.no): load(R2)",),
    ),
    # In the next drawings, a branch of an `Or` is only the terminal that the line has just left.
    "a last branch that is the terminal before the Or": (
        _FOUR,
        ("P > N / with wire(TB[1], Or(TB[2], TB[1]), LS3.no): load(R1)",),
    ),
    "a last branch that is the terminal before the Or, on terminals of no bank": (
        "T=Terminals(6, wires=4)",
        ("P > N / with wire(TB[1], Or(TB[2], TB[1]), LS3.no): load(R1)",),
    ),
    "a last branch of three that is the terminal before the Or": (
        _FOUR,
        ("P > N / with wire(TB[1], Or(TB[2], TB[3], TB[1]), LS3.no): load(R1)",),
    ),
    "a last branch that is the terminal at the head of the block": (
        _SIX,
        ("P > N / feed(TB[1]) / TB.A > N / with wire(Or(TB[2], TB[1]), LS3.no): load(R1)",),
    ),
    "a branch around two switches that is the terminal before the Or": (
        _SIX,
        ("P > N / with wire(TB.A, Or(And(LS1.no, LS2.no), TB[1])): load(R1)",),
    ),
    # In the next drawings, a feed under a row names only what the header of the row ends at.
    "a row that feeds the terminal of its header": (
        _FOUR,
        ("P > N / with wire(TB[1]): feed(TB[1])",),
    ),
    "a row that feeds the bank of its header": (
        _FOUR,
        ("P > N / with wire(TB[3]): feed(TB.A)",),
    ),
    "a row that feeds the group of terminals of its header": (
        "T=Terminals([42, 43])",
        ("P > N / with power(P, N): /     with wire(TB[42, 43]): feed((TB[42], TB[43]))",),
    ),
    "blocks from later terminals": (
        _FOUR,
        (
            "P > N / feed(TB[1]) / TB[2] > N / load(R1) / TB[3] > N / with wire(LS1.no): load(R2)",
            "TB[4] > N / with wire(LS2.no): load(R3)",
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
            "TB[2] > N / feed(TB[2]) / with wire(LS1.no): load(R2)",
        ),
    ),
    "a terminal with a feed of its own on another sheet": (
        _SIX,
        (
            "P > N / feed(TB.A) / TB.A > N / load(R1) / load(R2)",
            "P > N / feed(TB.A) / with wire(TB.A, LS1.no): load(R3)",
        ),
    ),
    "a comb on one sheet": (
        _COMB,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.B, LS2.no): load(R2)"
            " / with wire(TB.B, LS3.no): load(R3)",
        ),
    ),
    "a comb across sheets": (
        _COMB,
        (
            "P > N / feed(TB.A)",
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.B, LS2.no): load(R2)"
            " / TB.B > N / load(R3) / load(R4)",
            "TB.B > N / load(R5) / load(R6)",
        ),
    ),
    "a comb and an Or": (
        _COMB,
        (
            "P > N / feed(TB.A) / TB.B > N / with wire(Or(LS1.no, LS2.no)): load(R1)"
            " / with wire(TB.B, Or(LS3.no, LS4.no)): load(R2)",
        ),
    ),
    "a comb that feeds the bank before it, into an Or": (
        "A=Bank(4, wires=1), J=Comb(), B=Bank(8)",
        ("P > N / feed(TB.B) / TB.B > N / with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "rows that each bring a switched line to a terminal": (
        _SIX,
        (
            "P > N / with wire(LS1.no, TB.A, LS2.no): load(R1) / with wire(LS3.no, TB.A, LS4.no): load(R2)",
        ),
    ),
    "a bank that a wire joins to the next": (
        _TWO,
        (
            "P > N / feed(TB.A) / TB.A > N / feed(TB.B) / TB.B > N / load(R1) / load(R2)",
            "TB.A > N / with wire(TB.B, LS1.no): load(R3) / with wire(TB.B, LS2.no): load(R4)",
        ),
    ),
    "a bank that a wire joins to the next, with a row to each load": (
        _TWO,
        (
            "P > N / feed(TB.A) / TB.A > N / feed(TB.B)"
            " / TB.B > N / with wire(TB.B, LS3.no): load(R1) / with wire(TB.B, LS4.no): load(R2)",
            "TB.A > N / with wire(TB.B, LS1.no): load(R3) / with wire(TB.B, LS2.no): load(R4)",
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
            " / with wire(LS1.no): load(R1) / TB[2] > TB[6] / with wire(LS2.no): load(R2)",
            "TB[3] > TB[7] / with wire(LS3.no): load(R3) / P > TB.B / with wire(LS4.no): load(R4)",
        ),
    ),
    "a feed at a later terminal of the return": (
        _TWO,
        (
            "P > N / with power(N): feed(TB[7]) / P > TB[5] / with wire(LS1.no): load(R1)"
            " / P > TB.B / with wire(LS2.no): load(R2)",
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
    # In the next drawings, a row goes on from a terminal that another item draws.
    "an Or after a bank, with the bank in one branch": (
        _SIX,
        ("P > N / with wire(TB.A, Or(And(TB.A, LS1.no), LS2.no)): load(R1)",),
    ),
    "an Or after a bank, with the bank in one branch, above a row": (
        _SIX,
        (
            "P > N / with wire(TB.A, Or(And(TB.A, LS1.no), LS2.no)): load(R1)"
            " / with wire(TB.A, LS3.no): load(R2)",
        ),
    ),
    "an Or under a row that ends at its bank": (
        _SIX,
        (
            "P > N / with wire(TB.A): /     with wire(Or(And(TB.A, LS1.no), LS2.no)): load(R1)"
            " /     with wire(LS3.no): load(R2)",
        ),
    ),
    "an Or after two terminals, with the first of them in one branch": (
        _SIX,
        ("P > N / with wire(TB[1], TB.A, Or(And(TB[1], LS1.no), LS2.no)): load(R1)",),
    ),
    "an Or with the terminal of the row around it in one branch": (
        _SIX,
        (
            "P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[1]):"
            " /     with wire(TB.A, Or(And(TB[1], LS2.no), LS3.no)): load(R2)",
        ),
    ),
    "an Or with the terminal of the row above in one branch": (
        _SIX,
        (
            "P > N / with wire(TB[1], LS1.no): load(R1)"
            " / with wire(TB.A, Or(And(TB[1], LS2.no), LS3.no)): load(R2)",
        ),
    ),
    "a row that ends at a terminal, above two branches from it": (
        _LOOSE,
        (
            "P > N / with wire(TB[1], LS1.no): load(R1) / TB[1] > N / with wire(TB[2]): load(R2)"
            " / with wire(Or(And(TB[2], LS2.no), And(TB[2], LS3.no))): load(R3)",
        ),
    ),
    "a row from a terminal, above two branches from it": (
        _LOOSE,
        (
            "P > N / with wire(TB[1], LS1.no): load(R1) / TB[1] > N / with wire(TB[2], LS4.no): load(R2)"
            " / with wire(Or(And(TB[2], LS2.no), And(TB[2], LS3.no))): load(R3)",
        ),
    ),
    "a row under an Or of one terminal twice": (
        _SIX,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / with wire(Or(TB[4], TB[4])):"
            " /     with wire(TB[2], LS2.no): load(R2)",
        ),
    ),
    "a row under an Or of two terminals": (
        _SIX,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / with wire(Or(TB[4], TB[3])):"
            " /     with wire(TB[2], LS2.no): load(R2)",
        ),
    ),
    "a group of terminals that feeds itself, below a row from one of them": (
        _LOOSE,
        (
            "P > N / with wire(TB[1], LS1.no): load(R1) / with power(P, N):"
            " /     with wire((TB[1], TB[2])): feed((TB[1], TB[2]))",
        ),
    ),
    "a row that feeds the terminal of its header, above a row to another": (
        _SIX,
        (
            "TB[1] > N / with wire(TB[4], LS1.no): load(R1) / P > N / with wire(TB[1]):"
            " /     feed(TB[1]) /     with wire(TB[4], LS2.no): load(R2)",
        ),
    ),
    "two blocks from a terminal, with a feed and a row of another": (
        _LOOSE,
        (
            "P > N / feed(TB[1])",
            "TB[1] > N / feed(TB[2]) / TB[1] > N / with wire(TB[2], LS1.no): load(R1)",
        ),
    ),
    "a block from a terminal inside a block from another": (
        _LOOSE,
        (
            "P > N / feed(TB[4]) / feed(TB[1])",
            "TB[4] > N / with power(TB[1], ret=N): /     feed(TB[3])"
            " /     with wire(TB[3], LS1.no): load(R1)",
        ),
    ),
    "a block from a bank under a row to a terminal of no bank": (
        "A=Bank(4, wires=6), T=Terminals([8], wires=6)",
        (
            "P > N / with wire(TB[2]): /     load(R1) /     with wire(LS1.no, TB[8]): /         load(R2)"
            " /         with power(TB.A, ret=N): load(R3) / with wire(TB[1], LS2.no): load(R4)",
        ),
    ),
    "a comb whose banks end the two branches of an Or": (
        "A=Bank(4, wires=1), J=Comb(), B=Bank(4, wires=1)",
        ("P > N / with wire(Or(And(LS1.no, TB.B), And(LS2.no, TB.A)), LS3.no): load(R1)",),
    ),
    "a row to a terminal of a bank that the block starts from": (
        _SIX,
        ("P > N / feed(TB[1])", "TB.A > N / with wire(TB[4], LS1.no): load(R1)"),
    ),
    "a feed and a row under a switch, of a terminal that a switched row draws": (
        _LOOSE,
        (
            "P > N / with wire(LS1.no, TB[2], LS2.no): load(R1) / with wire(LS3.no):"
            " /     feed(TB[2]) /     with wire(TB[2], LS4.no): load(R2)",
        ),
    ),
    # The build has the wire TB:1>TB:5, and the first row goes from TB:5 back to TB:1.
    "a row from a terminal of no bank back to the bank that feeds it": (
        _BANK_AND_FOUR,
        ("TB[5] > N / with wire(TB.A): load(R1) / P > N / with wire(TB[1], TB[5]): load(R2)",),
    ),
    "a comb with rows and a branch that enter both banks": (
        "A=Bank(3), J=Comb(), B=Bank(9)",
        (
            "P > N / with wire(TB[12], TB.A, LS1.no): load(R1) / with wire(TB[1]):"
            " /     with wire(TB[5], LS2.no): load(R2)",
            "TB.A > N / with wire(TB.A, Or(LS3.no, And(TB[5], LS4.no))): load(R3)",
        ),
    ),
    # The wire that joins the branches starts at another terminal than the branch ends at.
    "a last branch that ends at a terminal of a bank": (
        _SIX,
        ("P > N / with wire(Or(LS1.no, And(LS2.no, TB[2]))): load(R1)",),
    ),
    # The wire from P lands on TB:5, and only a wire of sheet B joins TB:5 to TB:1.
    "a block inside a block from the rail, at a terminal that a wire of another sheet feeds": (
        _BANK_AND_FOUR,
        (
            "P > N / with power(TB[1], ret=N): load(R1) / load(R2)",
            "P > N / with wire(TB[5]): feed(TB[1])",
        ),
    ),
    "a block inside a block from the rail, at a bank that a wire of another sheet feeds": (
        _BANK_AND_FOUR,
        (
            "P > N / with power(TB.A, ret=N): load(R1) / load(R2)",
            "P > N / with wire(TB[5]): feed(TB[1])",
        ),
    ),
    # Bank B takes one wire at each terminal, so the wires of its rows start at three terminals.
    "an Or of a full bank under a header of its bank, with rows of another bank": (
        "A=Bank(4, wires=2), B=Bank(5, wires=1)",
        (
            "TB.B > N / with wire(TB[3], LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.B): /     with wire(TB.B, Or(LS3.no, LS4.no, LS5.no)): load(R3)"
            " /     with wire(TB.A, LS6.no): load(R4) / P > N / feed(TB.A) / feed(TB.B)",
        ),
    ),
    # The `.pin()` lands R1:A2 on TB:4, and only the wire TB:1>TB:4 joins that to N.
    "a return to a bank that a wire joins to the bank of the rail": (
        "T=Bank(3), Z=Bank(3)",
        (
            "N > N / feed(TB.T) / TB.T > N / feed(TB.Z)",
            "P > N / load(R1) / load(R2) / R1.pin(Return, TB.Z)",
        ),
    ),
    # The name "TB / P" of the last sheet gives no terminal, and the first row takes TB:3.
    "a block from a terminal that another terminal feeds": (
        _LOOSE,
        (
            "P > N / feed(TB[1])",
            "TB[1] > N / with wire(TB[2], LS1.no): load(R1)",
            "TB[2] > N / with wire(TB[3], LS2.no): load(R2) / with wire(LS3.no): load(R3)",
        ),
    ),
    "a block from a terminal that a bank feeds": (
        _BANK_AND_FOUR,
        (
            "P > N / feed(TB.A) / with wire(TB.A): feed(TB[5])",
            "TB[5] > N / with wire(TB[6], LS1.no): load(R1) / with wire(LS2.no): load(R2)",
        ),
    ),
    "a block from a terminal inside a block from the rail": (
        _LOOSE,
        (
            "P > N / with power(TB[2], ret=N): /     with wire(TB[3], LS2.no): load(R2)"
            " /     with wire(LS3.no): load(R3) / load(R1)",
            "P > N / with wire(TB[1]): feed(TB[2])",
        ),
    ),
    "a block from the rail inside a block from a terminal of no bank": (
        "A=Bank(3, wires=1), B=Bank(3, wires=1), T=Terminals([7, 8], wires=6)",
        (
            "P > N / with wire(TB.A): feed(TB.B)",
            "P > N / with power(TB[7], ret=N): /     with wire(LS1.no): load(R1)"
            " /     with power(P, ret=N): /         with wire(TB.A, LS2.no): load(R2)"
            " /     with wire(TB[3], LS3.no): load(R3)",
        ),
    ),
    # Bank A is full, so the last switches of the `Or` start at bank B. A wire of a feed joins the two.
    "an Or that spills to a second bank, above the feed of that bank": (
        _SMALL,
        (f"P > N / {_SPILLS} / with wire(TB.A): feed(TB.B)",),
    ),
    "an Or that spills to a second bank, below the feed of that bank": (
        _SMALL,
        (f"P > N / with wire(TB.A): feed(TB.B) / {_SPILLS}",),
    ),
    "an Or that spills to a second bank, before the sheet that feeds that bank": (
        _SMALL,
        (f"P > N / {_SPILLS}", "TB.A > N / feed(TB.B)"),
    ),
    "an Or that spills to a second bank, after the sheet that feeds that bank": (
        _SMALL,
        ("TB.A > N / feed(TB.B)", f"P > N / {_SPILLS}"),
    ),
    "an Or that spills to a second bank along a comb": (
        "A=Bank(2), J=Comb(), B=Bank(2)",
        (f"P > N / {_SPILLS}",),
    ),
    "an Or of five that spills to a second bank": (
        "A=Bank(3), B=Bank(3)",
        (
            "P > N / with wire(TB.A, Or(LS1.no, LS2.no, LS3.no, LS4.no, LS5.no)): load(R1)"
            " / with wire(TB.A): feed(TB.B)",
        ),
    ),
    "an Or that spills to a second bank, with one wire at each terminal": (
        _SMALL_ONES,
        (f"P > N / {_SPILLS} / with wire(TB.A): feed(TB.B)",),
    ),
    "rows that spill to a second bank": (
        _SMALL,
        (
            "P > N / with wire(TB.A): /     with wire(LS1.no): load(R1) /     with wire(LS2.no): load(R2)"
            " /     with wire(LS3.no): load(R3) / with wire(TB.A): feed(TB.B)",
        ),
    ),
    # P feeds bank B, and bank A takes its wire from there. So no line runs from P to TB:2.
    "a row that names a bank which only a wire of another sheet feeds": (
        _SMALL_ONES,
        (
            "P > N / feed(TB.A) / with wire(TB.A): feed(TB.B)",
            "P > N / with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",
        ),
    ),
    # The name "TB / P" of sheet B stands for the terminals of TB. P has no wire to bank B.
    "a block from a terminal whose first row goes back to the bank that feeds it": (
        _TWO,
        (
            "P > N / feed(TB.A) / TB.A > N / feed(TB.B)",
            "TB[6] > N / with wire(TB.B, TB.A, LS1.no): load(R1)",
        ),
    ),
    "a block from a terminal of a small bank that goes back to the bank that feeds it": (
        _SMALL_ONES,
        (
            "P > N / feed(TB.A) / TB[1] > N / feed(TB.B)",
            "TB[5] > N / with wire(TB[1], LS1.no): load(R1)",
        ),
    ),
    # Bank A is full, so the feed from X lands on bank B, and no line leaves the name X.
    "a name whose bank is full, with rows of the bank": (
        _SMALL,
        (
            f"{_FROM_X} / X > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    "a name whose bank of six is full, with rows of the bank": (
        "A=Bank(6), B=Bank(6)",
        (
            f"{_FROM_X} / X > N / "
            + " / ".join(f"with wire(TB.A, LS{n}.no): load(R{n})" for n in range(1, 12)),
        ),
    ),
    "a name whose bank takes one wire at each terminal, with an Or": (
        _SMALL_ONES,
        (f"{_FROM_X} / X > N / with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    # The row of LS2 draws the wire between the banks, so the last block draws nothing.
    "a name whose feeds come after the rows of the banks": (
        "A=Bank(6), B=Bank(8)",
        (f"{_X} / {_A_AND_B} / X > N / feed(TB.A) / with wire(TB.A): feed(TB.B)",),
    ),
    "a name whose feeds come after the rows of the banks, in two blocks": (
        "A=Bank(6), B=Bank(8)",
        (f"{_X} / {_A_AND_B} / X > N / feed(TB.A) / X > N / with wire(TB.A): feed(TB.B)",),
    ),
    "a name whose feeds come after a row from a loose terminal": (
        "A=Bank(6), T=Terminals([7, 8])",
        (
            f"{_X} / X > N / with wire(TB.A, LS1.no): load(R1) / TB[7] > N / with wire(TB[7], LS2.no): load(R2)"
            " / X > N / feed(TB.A) / with wire(TB.A): feed(TB[7])",
        ),
    ),
    "rows that name a full bank, on a sheet after its feeds": (
        _SMALL,
        (
            "P > N / feed(TB.A) / with wire(TB.A): feed(TB.B)",
            "P > N / with wire(TB.A): /     with wire(LS1.no): load(R1) /     with wire(LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    # Bank A has no terminal for the second `Or`, so its row starts at the name "TB:A / P".
    "two rows that name a full bank, with one wire at each terminal": (
        "A=Bank(2, wires=1), B=Bank(4, wires=1)",
        (
            f"P > N / {_SPILLS} / with wire(TB.A, Or(And(TB.B, LS4.no), LS5.no, And(TB[2], LS6.no),"
            " And(TB[5], LS7.no), LS8.no)): load(R2) / P > N / feed(TB.A) / with wire(TB.A): feed(TB.B)"
            " / TB.A > N / with wire(TB.A, LS9.no): load(R3) / with wire(TB.B): "
            "/     with wire(LS10.no): load(R4) /     with wire(LS11.no): load(R5)"
            " / with wire(TB.A): /     with wire(LS12.no): load(R6) /     with wire(LS13.no): load(R7)",
        ),
    ),
    # The feed draws the wire into TB:5, and the row starts at a second symbol of TB:5.
    "a block that names its loose terminal again, with a row of a bank": (
        _BANK_AND_FOUR,
        (f"P > N / feed(TB[5]) / {_LOOSE_FIRST} / with wire(TB[2], LS2.no): load(R2)",),
    ),
    "a block that names its loose terminal again, with a row from it to a bank": (
        _BANK_AND_FOUR,
        (f"P > N / feed(TB[5]) / {_LOOSE_FIRST} / with wire(TB[5], TB[1], LS2.no): load(R2)",),
    ),
    "a block that names its loose terminal again, below a feed from the bank": (
        _BANK_AND_FOUR,
        (
            "P > N / feed(TB.A) / with wire(TB[4]): feed(TB[5])"
            f" / {_LOOSE_FIRST} / with wire(TB[2], LS2.no): load(R2)",
        ),
    ),
    # The bank of the inner block is full, so its row starts at bank C. The name "TB / P" stands
    # for that terminal too.
    "a block from a full bank inside a block from the rail": (
        "A=Bank(2, wires=1), B=Bank(3, wires=1), C=Bank(3, wires=1), T=Terminals(2, wires=4)",
        (
            "TB.B > N / feed(TB.C) / P > N / with wire(TB[9]): feed(TB[1])"
            " / P > N / with wire(TB.A): feed(TB.B) / P > N / with wire(TB[5], LS1.no): load(R1)"
            " / with power(TB.A, ret=N): /     with wire(LS2.no): load(R2)",
        ),
    ),
    # Another sheet or a lower row draws the wire that joins the branches of the `Or`.
    "an Or that ends at two banks, with their wire on another sheet": (
        _TWO,
        (
            "P > N / with wire(Or(And(LS1.no, TB.A), And(LS2.no, TB.B))): load(R1)",
            "TB.A > N / load(R2) / with wire(TB[6], LS3.no): load(R3)",
        ),
    ),
    "an Or that ends at the two banks of a comb, with a wire of another sheet along it": (
        _COMB,
        (
            "P > N / with wire(Or(And(LS4.no, TB.A), And(LS5.no, TB.B))): load(R4)",
            "TB.B > N / load(R1) / with wire(TB[2], LS1.no): load(R2) / load(R3)",
        ),
    ),
    "an Or that ends at two banks, with their wire in a lower row": (
        _TWO,
        (
            "P > N / with wire(Or(And(LS1.no, TB[2]), And(LS2.no, TB.B))): load(R1)"
            " / TB.A > N / load(R5) / with wire(TB[5], LS5.no): load(R6)",
        ),
    ),
    "an Or with a branch that ends at a bank, and a feed of the bank in its body": (
        _FOUR,
        ("P > N / with wire(Or(LS1.no, And(LS2.no, TB[2]))): /     feed(TB.A) /     load(R1)",),
    ),
    "a row of a terminal and a feed of its bank": (
        _FOUR,
        ("P > N / with wire(TB[3], LS1.no): load(R1) / feed(TB.A)",),
    ),
    "two rows from a terminal of no bank": (
        _LOOSE,
        ("P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[1], LS2.no): load(R2)",),
    ),
    "a row between two rows from another terminal": (
        _SIX,
        (
            "P > N / with wire(TB[2], LS1.no): load(R1) / with wire(TB[1], LS2.no): load(R2)"
            " / with wire(TB[2], LS3.no): load(R3)",
        ),
    ),
    # Each branch of an `Or` leaves the rail at a dot and passes its own terminal.
    "an Or that names the bank again in one branch": (
        _SIX,
        ("P > N / with wire(TB.A, Or(LS1.no, And(TB.A, LS2.no))): load(R1)",),
    ),
    "an Or that names the bank again in two of three branches, above a row": (
        _SIX,
        (
            "P > N / with wire(TB.A, Or(And(TB.A, LS1.no), And(TB.A, LS2.no), LS3.no)): load(R1)"
            " / with wire(TB.A, LS4.no): load(R2)",
        ),
    ),
    "an Or of the bank, with one wire on each terminal": (
        "A=Bank(8, wires=1)",
        ("P > N / with wire(TB.A, Or(And(TB.A, LS1.no), And(TB.A, LS2.no), LS3.no)): load(R1)",),
    ),
    "an Or of the bank that starts a block, fed on the sheet before": (
        _SIX,
        (
            "P > N / feed(TB.A)",
            "TB.A > N / with wire(Or(And(TB.A, LS1.no), And(TB.A, LS2.no), LS3.no)): load(R1)",
        ),
    ),
    "an Or of the bank that starts a block, fed on the same sheet": (
        _SIX,
        (
            "P > N / feed(TB.A) / TB.A > N"
            " / with wire(TB.A, Or(And(TB.A, LS1.no), And(TB.A, LS2.no), LS3.no)): load(R1)",
        ),
    ),
    "an Or of the bank after a switch": (
        _SIX,
        ("P > N / with wire(LS9.no, TB.A, Or(LS1.no, And(TB.A, LS2.no))): load(R1)",),
    ),
    # In these, the line into the `Or` comes out of a switch or of another `Or`, and feeds one row.
    # It splits before the terminals, as a line from the rail does.
    "an Or of the bank in a row under a switch": (
        _SIX,
        ("P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank with three branches, in a row under a switch": (
        _SIX,
        ("P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, LS2.no, LS3.no)): load(R1)",),
    ),
    "an Or of the bank whose first branch is an Or, in a row under a switch": (
        _SIX,
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A, Or(Or(LS1.no, LS2.no), LS3.no)): load(R1)",
        ),
    ),
    "an Or of the bank whose first branch has two switches, in a row under a switch": (
        _SIX,
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A, Or(And(LS1.no, LS2.no), LS3.no)): load(R1)",
        ),
    ),
    "an Or of the bank that the row names twice, in a row under a switch": (
        _SIX,
        ("P > N / with wire(LS9.no): /     with wire(TB.A, TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank, with one wire on each terminal, in a row under a switch": (
        "A=Bank(6, wires=1)",
        ("P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank in a row under the row that names the bank": (
        _SIX,
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A):"
            " /         with wire(Or(LS1.no, LS2.no)): load(R1)",
        ),
    ),
    "an Or of the bank in a row under a switch and the bank": (
        _SIX,
        ("P > N / with wire(LS9.no, TB.A): /     with wire(Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank in a row under an Or": (
        _SIX,
        (
            "P > N / with wire(Or(LS8.no, LS9.no)): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",
        ),
    ),
    # The row and the row around it both name the bank.
    "an Or of the bank in a row that names the bank again": (
        _SIX,
        ("P > N / with wire(TB.A): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank in a row that names the bank again, under a switch": (
        _SIX,
        ("P > N / with wire(LS9.no, TB[1]): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",),
    ),
    "an Or of the bank under a switch, above a load": (
        _SIX,
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1) /     load(R2)",
        ),
    ),
    "an Or of the bank under a switch, below a load": (
        _SIX,
        (
            "P > N / with wire(LS9.no): /     load(R2) /     with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",
        ),
    ),
    "a comb under a switch, with its second bank in a branch": (
        _COMB,
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, And(TB.B, LS2.no))): load(R1)",
        ),
    ),
    "a comb under a switch, with a terminal of a bank in each branch": (
        _COMB,
        (
            "P > N / with wire(LS9.no):"
            " /     with wire(TB.B, Or(And(TB.A, LS1.no), And(TB[5], LS2.no))): load(R1)",
        ),
    ),
    "a bank under a switch, with a terminal of no bank in a branch": (
        "A=Bank(4), T=Terminals([5, 6], wires=6)",
        (
            "P > N / with wire(LS9.no): /     with wire(TB.A, Or(LS1.no, And(TB[5], LS2.no))): load(R1)",
        ),
    ),
    "an Or of the bank in a branch of an Or": (
        _SIX,
        (
            "P > N / with wire(TB.A, Or(And(TB.A, LS1.no), And(TB.A, Or(LS2.no, And(TB.A, LS3.no))),"
            " LS4.no)): load(R1)",
        ),
    ),
    "an Or of the bank in a row that goes on on another sheet": (
        _SIX,
        (
            "P > N / with wire(TB.A, Or(LS1.no, And(TB.A, LS2.no))) as X: load(R1)",
            "X > N / with wire(LS3.no): load(R2)"
            " / P > N / with wire(TB.A, Or(LS5.no, And(TB.A, LS6.no))): load(R3)",
        ),
    ),
    "rows of a block from the bank that name no terminal": (
        _SIX,
        (
            "P > N / with wire(LS9.no): feed(TB.A)",
            "TB.A > N / with wire(LS1.no): load(R1) / with wire(LS2.no): load(R2)"
            " / with wire(LS3.no): load(R3)",
        ),
    ),
    "a body whose last row names the bank again": (
        _SIX,
        (
            "P > N / with wire(TB.A): /     with wire(LS1.no): load(R1)"
            " /     with wire(LS2.no): load(R2) /     with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    "a body whose first row names the bank again": (
        _SIX,
        (
            "P > N / with wire(TB.A): /     with wire(TB.A, LS1.no): load(R1)"
            " /     with wire(LS2.no): load(R2)",
        ),
    ),
    "a body in a body, with the bank named again in each": (
        _SIX,
        (
            "P > N / with wire(TB.A): /     with wire(LS1.no): load(R1) /     with wire(TB.A):"
            " /         with wire(LS2.no): load(R2) /         with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    "a body with a load, and a row that names the bank again": (
        _SIX,
        ("P > N / with wire(TB.A): /     load(R1) /     with wire(TB.A, LS2.no): load(R2)",),
    ),
    "a body in a block from the bank": (
        _SIX,
        (
            "P > N / with wire(LS9.no): feed(TB.A)",
            "TB.A > N / with wire(TB.A): /     with wire(LS1.no): load(R1)"
            " /     with wire(TB.A, LS2.no): load(R2)",
        ),
    ),
    # LS3 uses TB:1 and LS4 uses TB:2, in an Or that is the first branch of another one.
    "an Or in the first branch of an Or, with the bank named again": (
        _SIX,
        (
            "P > N / with wire(TB.A, Or(Or(LS3.no, And(TB.A, LS4.no)), LS5.no)): load(R1)"
            " / with wire(TB.A, LS6.no): load(R2)",
        ),
    ),
    # The feed brings the wire from P to TB:3, and LS6 starts there.
    "a feed of the terminal that a branch above starts at": (
        "A=Bank(8)",
        (
            "P > N / with wire(TB.A): /     with wire(LS3.no): load(R1)"
            " /     with wire(LS4.no): load(R2) /     load(R3)"
            " / with wire(TB.A, Or(LS5.no, LS6.no)): load(R4) / feed(TB[3])",
        ),
    ),
    # The name "TB-1 / P" leads on to LS3, and TB:2 leads on to LS5 and LS6.
    "a feed of the terminal that a block starts at, and rows from the next one": (
        _SIX,
        (
            "TB[1] > N / with wire(TB.A, LS3.no): load(R1) / P > N / with wire(TB.A, LS5.no): load(R2)"
            " / feed(TB.A) / with wire(TB.A, LS6.no): load(R3)",
        ),
    ),
    "a feed of the terminal that a load of another block starts at": (
        _SIX,
        ("TB[2] > N / load(R1) / P > N / feed(TB[2])",),
    ),
    # Nothing in the project uses X, so the page draws no line to it.
    "a row that ends at a terminal and has a name that nothing uses": (
        _LOOSE,
        ("P > N / with wire(LS1.no, TB[1]) as X: /     with power(P, ret=N): load(R1)",),
    ),
    "a row that ends at a bank and has a name that nothing uses": (
        _SIX,
        ("P > N / with wire(LS1.no, TB.A) as X: /     with power(P, ret=N): load(R1)",),
    ),
    "a row that ends at a terminal and has a name that another sheet uses": (
        _LOOSE,
        (
            "P > N / with wire(LS1.no, TB[1]) as X: /     with power(P, ret=N): load(R1)",
            "X > N / with wire(LS2.no): load(R2)",
        ),
    ),
    # The block from the bank draws TB:3, and the wire from P to the bank ends at TB:2 of sheet B.
    "a row from the rail through a terminal of the block above, fed on another sheet": (
        "A=Bank(4, wires=3)",
        (
            "TB.A > N / with wire(LS1.no): load(R1) / with wire(LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3) / P > N / with wire(LS4.no): load(R4)"
            " / with wire(TB.A, LS5.no): load(R5)",
            "P > N / with wire(TB[2], LS6.no): load(R6) / with wire(TB.A):"
            " /     with wire(TB[1], Or(LS7.no, And(TB[4], LS8.no))): load(R7)",
        ),
    ),
    # TB:5 feeds TB:1 in the lower block, which draws it. The wire from P lands on TB:2, and the row
    # of LS1 is the only one of sheet A that can draw it.
    "a row from the rail through a terminal that the block below feeds": (
        _BANK_AND_FOUR,
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / TB[5] > N"
            " / with wire(TB[1], LS2.no): load(R2) / with wire(TB[2], LS3.no): load(R3)",
            "P > N / with wire(TB[2], LS4.no): load(R4)",
        ),
    ),
    # The feed lands on TB:1. The row or the header names TB:3, and the branches or the rows below
    # it go on from TB:1 and TB:2.
    "a feed, and an Or of the bank after another terminal": (
        "A=Bank(8)",
        (
            "P > N / feed(TB.A) / TB.A > N / with wire(TB[3], Or(And(TB.A, LS1.no), And(TB.A, LS2.no))): load(R1)",
        ),
    ),
    "a feed, and a body of the bank after another terminal": (
        "A=Bank(8)",
        (
            "P > N / feed(TB.A) / TB.A > N / with wire(TB[3]):"
            " /     with wire(TB.A, LS1.no): load(R1) /     with wire(TB.A, LS2.no): load(R2)",
        ),
    ),
    "a comb, a feed, and an Or of the bank after a terminal of the other bank": (
        "A=Bank(6), J=Comb(), B=Bank(6)",
        (
            "P > N / feed(TB.A) / TB.A > N"
            " / with wire(TB.B, Or(And(TB.A, LS1.no), And(TB.A, LS2.no))): load(R1)",
        ),
    ),
    # The wires of LS5 and LS8 start at a terminal of bank A. The wires of LS7 and LS9 start at
    # bank B, which feeds bank A.
    "an Or after two banks, with an Or in its second branch": (
        _TWO,
        (
            "P > N / with wire(TB[6], TB.A, Or(LS5.no, Or(And(TB.B, LS7.no), LS8.no, And(TB.B, LS9.no)))):"
            " load(R3)",
            "P > N / with wire(TB[7], TB.A): load(R4)",
        ),
    ),
    # The feed comes through a switch, and three rows go on from the bank that it feeds.
    "three rows of a bank, below a feed through a switch": (
        "A=Bank(8)",
        (
            "P > N / with wire(LS4.no): feed(TB.A) / TB.A > N / with wire(TB[1], LS1.no): load(R1)"
            " / with wire(TB[1], LS2.no): load(R2) / with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    # The feed draws the one wire into TB:2, so no line comes into the symbol in the row of LS2.
    "a feed and a block of one loose terminal, below a switch": (
        "T=Terminals(4, wires=4)",
        (
            "P > N / with wire(LS1.no): /     with power(TB[2], ret=N): /         load(R1)"
            " /         with wire(TB[2], LS2.no): load(R2) /     feed(TB[2])",
        ),
    ),
    # The line to LS4 runs from TB:7 to TB:2, and only this row draws the wire between the two.
    "a comb, a feed, and a row through both banks": (
        "A=Bank(6), J=Comb(), B=Bank(6)",
        (
            "P > N / feed(TB.A) / P > N / with wire(TB[1], LS3.no): load(R3)"
            " / with wire(TB.B, TB.A, LS4.no): load(R4)",
        ),
    ),
    # Each row of the first block starts at a terminal that a row below draws.
    "a block from the bank whose rows all start at terminals drawn below": (
        "A=Bank(3, wires=4)",
        (
            "TB.A > N / with wire(LS1.no): load(R1) / with wire(TB[3], LS2.no): load(R2)"
            " / P > N / with wire(LS3.no): load(R3) / with wire(TB[3], LS4.no): load(R4)"
            " / P > N / with wire(TB[2], TB[1], LS5.no): load(R5)",
        ),
    ),
    # The feed lands on TB:2, which sheet B does not draw. The one row of its first block starts at
    # the symbol of TB:3 in the second block.
    "a block from the bank whose only row starts at a terminal drawn below": (
        _SIX,
        (
            "P > P / feed(TB[2]) / TB[2] > N / with wire(LS3.no): load(R3)",
            "TB.A > N / with wire(TB[3], LS1.no): load(R1) / P > N / with wire(TB[3], LS2.no): load(R2)",
        ),
    ),
    # Nothing goes on from the terminal at the end of the row. The block that starts at the name X
    # holds only a block from the rail.
    "a row that ends at a terminal, with a block from the rail inside": (
        _SIX,
        (
            "P > N / with wire(LS2.no): /     with wire(TB[1]) as X:"
            " /         with power(X, ret=N): /             with power(P, ret=N): load(R2)",
        ),
    ),
    "a row that ends at a loose terminal, with a block from the rail inside": (
        "T=Terminals(1, wires=9)",
        (
            "P > N / with wire(LS2.no): /     with wire(TB[1]) as X:"
            " /         with power(X, ret=N): /             with power(P, ret=N): load(R2)",
        ),
    ),
    "two branches that end at terminals, with a block from the rail inside": (
        _SIX,
        (
            "P > N / with wire(Or(And(LS1.no, TB[1]), And(LS2.no, TB[2]))) as X:"
            " /     with power(X, ret=N): /         with power(P, ret=N): load(R2)",
        ),
    ),
    # The feed of the bank brings no wire, because the block around it starts on the bar. So the row
    # needs no line from TB:2 to it.
    "a feed of the bank in a block at one of its terminals": (
        _SIX,
        (
            "P > N / feed(TB[2]) / TB[2] > N / feed(TB.A) / with wire(LS1.no): load(R1)"
            " / TB.A > N / with wire(TB[4], LS2.no): load(R2)",
        ),
    ),
    # The wire into the first branch comes in at TB:1, and the wire to LS1 leaves another terminal.
    # So the second branch draws TB:1.
    "an Or whose first branch only comes in at the terminal of the second": (
        "A=Bank(4, wires=6)",
        (
            "P > N / feed(TB[4]) / with wire(TB[2], Or(And(TB.A, LS1.no), And(TB[1], LS2.no), LS3.no)): load(R1)"
            " / TB[1] > N / with wire(TB[1], LS4.no): load(R2)",
        ),
    ),
    # In the next drawings, a row uses both banks of a comb (#424).
    "three rows of a comb, and an Or of both banks": (
        "A=Bank(2), J=Comb(), B=Bank(4)",
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)"
            " / with wire(Or(And(TB.A, LS4.no), And(TB.B, LS5.no))): load(R4)",
        ),
    ),
    "an Or of both banks of a comb, and three rows": (
        "A=Bank(2), J=Comb(), B=Bank(4)",
        (
            "P > N / with wire(Or(And(TB.A, LS4.no), And(TB.B, LS5.no))): load(R4)"
            " / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)",
        ),
    ),
    "five rows of a comb, and an Or of both banks": (
        "A=Bank(2), J=Comb(), B=Bank(4)",
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3) / with wire(TB.A, LS4.no): load(R4)"
            " / with wire(TB.A, LS5.no): load(R5)"
            " / with wire(Or(And(TB.A, LS6.no), And(TB.B, LS7.no))): load(R6)",
        ),
    ),
    "three rows of a comb, and an Or with two branches from its other bank": (
        "A=Bank(2), J=Comb(), B=Bank(6)",
        (
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)"
            " / with wire(TB.A, LS3.no): load(R3)"
            " / with wire(Or(And(TB.A, LS4.no), And(TB.B, LS5.no), And(TB.B, LS6.no))): load(R4)",
        ),
    ),
    "an Or of both banks of a comb, and the first bank is full": (
        "A=Bank(1, wires=1), J=Comb(), B=Bank(4)",
        ("P > N / with wire(Or(And(TB.A, LS1.no), And(TB.B, LS2.no))): load(R1)",),
    ),
    "a comb, and a block of another sheet from the bank that feeds a row": (
        "A=Bank(3), J=Comb(), B=Bank(8)",
        (
            "TB[2] > N / with wire(TB[5], LS1.no): load(R1)",
            "TB.A > N / load(R2) / P > N / with wire(TB[1], TB[4], TB.A, LS9.no): load(R6)",
        ),
    ),
    "a comb, and rows of another sheet from its other bank": (
        "A=Bank(3), J=Comb(), B=Bank(8)",
        (
            "P > N / with wire(TB.A, TB[5], LS1.no): load(R1)",
            "P > N / with wire(TB[4]): /     load(R2) /     with wire(TB.A, LS2.no): load(R3)"
            " /     with wire(TB[1], LS3.no): load(R4)",
        ),
    ),
    "a comb, and blocks of two sheets from one terminal": (
        "A=Bank(3), J=Comb(), B=Bank(8)",
        (
            "TB[5] > N / with wire(TB[3], LS1.no): load(R1)",
            "TB[5] > N / with wire(TB.A, LS2.no): load(R2) / with power(TB[1], ret=N): feed(TB[4])"
            " / P > N / with wire(TB.A, LS3.no): load(R3)",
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
        with wire(TB[1], LS1.no): load(R1)
with Sheet("B"):
    with power(PS1["+V2"], ret=PS1["-V1"]):
        with wire(TB[3], LS2.no): load(R2)
"""

# Drawings that join two rails, or two sides of a switch, at a bank. The build reports the error
# and still wires the rows, and the page draws each row on.
WRONG = {
    "two rows and a row through a switch": _drawing(
        _SIX,
        _sheets(
            "P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[1], LS2.no): load(R2)"
            " / with wire(TB[1], LS5.no): load(R5) / with wire(LS3.no, TB[2], LS4.no): load(R3)"
        ),
    ),
    "two rows, and another rail on a second sheet": _drawing(
        _SIX,
        _sheets(
            "P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[1], LS2.no): load(R2)",
            "N > N / feed(TB[3])",
        ),
    ),
}


def _from_field(row: str) -> str:
    """Return a drawing of *row* on a bank of four terminals, with each limit switch in the field."""
    return _in_field(_drawing(_FOUR, _sheets(f"P > N / {row}")))


def _in_field(text: str) -> str:
    """Return the drawing *text* with each limit switch in the field."""
    switches = [line for line in text.splitlines() if re.match(r" +LS\d+ = ", line)]
    kept = [line for line in text.splitlines() if line not in switches]
    at = kept.index('with Sheet("A"):')
    return "\n".join([*kept[:at], 'with Location("Field"):', *switches, *kept[at:]]) + "\n"


# A branch of an `Or` ends at the bank. The wire that joins it to the others also comes from the
# field, and it lands on the terminal of the branch, so the page draws that terminal once.
FROM_FIELD = {
    f"bank, an Or from the field, {name}": _from_field(f"with wire(Or({branches})): load(R1)")
    for name, branches in {
        "whose first branch ends at the bank": "And(LS1.no, TB.A), LS2.no",
        "whose last branch ends at the bank": "LS2.no, And(LS1.no, TB.A)",
        "whose first of three branches ends at the bank": "And(LS1.no, TB.A), LS2.no, LS3.no",
        "whose second of three branches ends at the bank": "LS2.no, And(LS1.no, TB.A), LS3.no",
        "whose branches both end at the bank": "And(LS1.no, TB.A), And(LS2.no, TB.A)",
        "whose two of three branches end at the bank": "And(LS1.no, TB.A), And(LS2.no, TB.A), LS3.no",
    }.items()
}
_SWITCHES = "TB.A > N / " + " / ".join(f"with wire(LS{n}.no): load(R{n})" for n in range(1, 5))
_FED = "P > N / feed(TB.A)"
_THROUGH = "P > N / with wire(LS9.no): feed(TB.A)"
_ONE_EACH = ["TB-1", "TB-2", "TB-3", "TB-4"]
# Four switches in the field, on a block from a bank (#425). The page of the block is the same
# wherever the feed of the bank stands. Each drawing comes with the symbol that each row
# passes. The last row of the full bank splits off after the symbol of the row above it.
SWITCHES: dict[str, tuple[str, list[str]]] = {
    f"bank, four switches, {name}": (_in_field(_drawing(strip, _sheets(*bodies))), terminals)
    for name, (strip, bodies, terminals) in {
        "the feed above": (_SIX, (f"{_FED} / {_SWITCHES}",), _ONE_EACH),
        "the feed below": (_SIX, (f"{_SWITCHES} / {_FED}",), _ONE_EACH),
        "the feed on another sheet": (_SIX, (_FED, _SWITCHES), _ONE_EACH),
        # The wires of LS9 and LS8 feed the bank, so each shares the terminal of a row.
        "a feed through a switch": (
            _SIX,
            (f"{_THROUGH} / {_SWITCHES}",),
            _ONE_EACH,
        ),
        "two feeds": (
            _SIX,
            (f"{_THROUGH} / with wire(LS8.no): feed(TB.A) / {_SWITCHES}",),
            _ONE_EACH,
        ),
        "a comb": (
            "A=Bank(2), J=Comb(), B=Bank(4)",
            (f"{_FED} / {_SWITCHES.replace('TB.A', 'TB.B')}",),
            ["TB-3", "TB-4", "TB-5", "TB-6"],
        ),
        "a full bank": (
            "A=Bank(3, wires=1)",
            (f"{_FED} / {_SWITCHES}",),
            ["TB-2", "TB-3", "TB:A", ""],
        ),
    }.items()
}
_CARD_PINS = (
    "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0 24vdc 0V ETH"  # C0-10DD2E-D
).split()


def _card(rows: str, module: str = "") -> str:
    """Return a drawing of *rows* on a fed bank of six terminals, with the PLC that they use.

    *module* declares the ZIPLink module that the PLC is on.
    """
    used = {f"{kind.upper()}{n}" for kind, n in re.findall(r"PLC1\.([xy])\[(\d)\]", rows)}
    used |= {"V1"} if any(pin[0] == "Y" for pin in used) else set()
    fed = '.pin("C1", N)' if any(pin[0] == "X" for pin in used) else ""
    used |= {"C1"} if fed else set()
    spare = ", ".join(f'"{pin}"' for pin in _CARD_PINS if pin not in used)
    text = _drawing(_SIX, _sheets(f"P > N / feed(TB.A) / TB.A > N / {rows}"))
    kit, supply = "from ferrule.hardware.generic import *\n", 'P, N = Rail.supply("P", "N")\n'
    strip = '    TB = Strip("TB"'
    assert text.count(kit) == text.count(supply) == text.count(strip) == 1
    text = text.replace(kit, f"from ferrule.hardware.automationdirect import *\n{kit}")
    text = text.replace(supply, f'{supply}PE = Rail.earth("PE")\n')
    card = f'    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE){fed}.spare({spare})\n{module}'
    return text.replace(strip, card + strip)


_OUTPUTS = " / ".join(f"with wire(PLC1.y[{n}]): load(R{n})" for n in range(1, 5))
_INPUTS = " / ".join(f"with wire(LS{n}.no): sense(PLC1.x[{n}])" for n in range(1, 5))
_ZIPLINK = '    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])\n'
_X = tuple(f"x[{n}]" for n in range(1, 5))
_Y = tuple(f"y[{n}]" for n in range(1, 5))
# The points of one PLC on a bank. The outputs share the wire into V1, so only the first one
# passes a terminal. Each drawing comes with the parts of each box of the PLC.
CARDS: dict[str, tuple[str, list[tuple[str, ...]]]] = {
    f"bank, {name}": (_card(rows, module), boxes)
    for name, (rows, module, boxes) in {
        "the outputs of a PLC": (_OUTPUTS, "", [_Y]),
        "a switch and the outputs of a PLC": (
            f"with wire(LS9.no): load(R9) / {_OUTPUTS}",
            "",
            [_Y],
        ),
        "the outputs of a PLC on a ZIPLink": (
            _OUTPUTS,
            _ZIPLINK,
            [_Y],
        ),
        "the inputs of a PLC": (_INPUTS, "", [_X]),
        "the inputs and the outputs of a PLC": (
            f"{_INPUTS} / {_OUTPUTS}",
            "",
            [_X, _Y],
        ),
        "an output of a PLC with two loads": (
            _OUTPUTS.replace(": load(R1)", ": /     load(R1) /     load(R5)"),
            "",
            [_Y[:1], _Y[1:]],
        ),
        "an output of a PLC with an Or": (
            _OUTPUTS.replace("y[1])", "y[1], Or(LS1.no, LS2.no))"),
            "",
            [_Y[:1], _Y[1:]],
        ),
        "a switch between two outputs of a PLC": (
            _OUTPUTS.replace(" / ", " / with wire(LS9.no): load(R9) / ", 1),
            "",
            [_Y[:1], _Y[1:]],
        ),
        "an output of a PLC in a block inside the block of the others": (
            _OUTPUTS.replace(
                "with wire(PLC1.y[2])", "with power(TB.A): /     with wire(PLC1.y[2])"
            ),
            "",
            [_Y],
        ),
        "the outputs of a PLC in two blocks": (
            _OUTPUTS.replace(" / ", " / TB.A > N / ", 1),
            "",
            [_Y[:1], _Y[1:]],
        ),
    }.items()
}
# The line of the second output starts at TB:3, and TB:3 stands right of the first output. So
# the second output always stands right of the first one. The build reports that the rows join.
CHASING = _card(
    "with wire(PLC1.y[1], TB[3]): load(R1) / with wire(TB[3], PLC1.y[5]): load(R2)"
).replace('"V2", ', "")
BANKS = {
    f"bank, {name}": _drawing(strip, _sheets(*bodies))
    for name, (strip, bodies) in _DRAWINGS.items()
} | FROM_FIELD
BANKS |= {name: text for name, (text, _) in (SWITCHES | CARDS).items()}
BANKS |= {
    "bank, a box of terminals in the field": _FIELD_BOX,
    "bank, two screws of one supply": _SUPPLY,
}


def _combs() -> dict[str, str]:
    """Return drawings in which a comb brings the feed of one bank back to the bank before it.

    Each terminal of the bank before the comb takes one wire.
    """
    bodies = {
        "an Or": "with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)",
        "an Or over a row": "with wire(TB.A, Or(LS1.no, LS2.no)): load(R1)"
        " / with wire(TB.A, LS3.no): load(R2)",
        "a row over an Or": "with wire(TB.A, LS3.no): load(R1)"
        " / with wire(Or(LS1.no, And(TB.A, LS2.no))): load(R2)",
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


def random_errors(seed: int) -> str:
    """Return the drawing `random_banks(seed)` with one more sheet, whose rail N feeds the bank that P feeds.

    The build reports the two rails on one bank, and wires what it can.
    """
    more = _sheets("N > N / feed(TB[1])").replace('Sheet("A")', 'Sheet("D")')
    return random_banks(seed) + more


def random_banks(seed: int) -> str:
    """Return a drawing of up to three sheets whose rows and blocks use the banks of one strip."""
    pick = random.Random(seed)
    strip = pick.choice(
        ["A=Bank(8), B=Bank(8)", "A=Bank(8, wires=1), B=Bank(8)", "A=Bank(3), J=Comb(), B=Bank(8)"]
    )
    switches = iter(f"LS{n}.no" for n in range(1, 500))
    loads = iter(f"load(R{n})" for n in range(1, 500))
    out: list[str] = []
    for title in "ABC"[: pick.randint(1, 3)]:
        out.append(f'with Sheet("{title}"):')
        for _ in range(pick.randint(1, 3)):
            source = pick.choice(["P", "P", "P", "P", "TB.A", "TB[2]", "TB[1]"])
            out.append(f"    with power({source}, ret=N):")
            for _ in range(pick.randint(1, 3)):
                at = pick.choice(["TB.A", "TB.A", "TB.A", f"TB[{pick.randint(1, 3)}]"])
                rows = _rows(at, "TB.A", switches, loads)
                out += ["        " + row for row in rows[pick.choice([*rows, "row", "row"])]]
    return _drawing(strip, "\n".join(out) + "\n")


def _rows(
    at: str, bank: str, switches: Iterator[str], loads: Iterator[str]
) -> dict[str, list[str]]:
    """Return the lines of one row of each kind from *at*, which is *bank* or a terminal of it."""
    a, b = next(switches), next(switches)
    return {
        "feed": [f"feed({at})"],
        "load": [next(loads)],
        "row": [f"with wire({at}, {a}): {next(loads)}"],
        "or": [f"with wire({at}, Or({a}, {b})): {next(loads)}"],
        "both": [f"with wire(Or(And({at}, {a}), And({bank}, {b}))): {next(loads)}"],
        "one": [f"with wire(Or({a}, And({at}, {b}))): {next(loads)}"],
        "body": [
            f"with wire({at}):",
            f"    with wire({a}): {next(loads)}",
            f"    with wire({at}, {b}): {next(loads)}",
            f"    {next(loads)}",
        ],
    }


def random_ahead(seed: int) -> str:
    """Return a drawing of one sheet whose banks stand after a switch or an `Or`.

    Each line that comes out of a switch or an `Or` has a strip of its own,
    with one bank or with two that a comb joins. It often feeds one row
    alone, and one to three rows otherwise.
    """
    pick = random.Random(seed)
    switches = iter(f"LS{n}.no" for n in range(1, 500))
    loads = iter(f"load(R{n})" for n in range(1, 500))
    strips = ""
    out = ['with Sheet("A"):', "    with power(P, ret=N):"]
    for n in range(1, pick.randint(2, 4) + 1):
        strip = pick.choice(["A=Bank(6)", "A=Bank(6, wires=1)", "A=Bank(3), J=Comb(), B=Bank(4)"])
        strips += f'    T{n} = Strip("T{n}", {strip})\n'
        bank = pick.choice([f"T{n}.A", f"T{n}.B"]) if "J=" in strip else f"T{n}.A"
        a, b = next(switches), next(switches)
        head = pick.choice([a, a, f"Or({a}, {b})", f"TB.A, {a}"])
        ends = pick.choice(["", "", "", f", {bank}"])
        out.append(f"        with wire({head}{ends}):")
        for _ in range(pick.choice([1, 1, 1, 2, 3])):
            at = pick.choice([f"T{n}.A", f"T{n}.A", bank, f"T{n}[{pick.randint(1, 3)}]"])
            a, b, c = next(switches), next(switches), next(switches)
            rows = _rows(at, bank, switches, loads) | {
                "twice": [f"with wire({bank}, {at}, Or({a}, {b})): {next(loads)}"],
                "under": [f"with wire({at}):", f"    with wire(Or({a}, {b})): {next(loads)}"],
                "again": [
                    f"with wire({at}):",
                    f"    with wire({bank}, Or({a}, {b})): {next(loads)}",
                ],
                "three": [f"with wire({at}, Or(Or({a}, {b}), {c})): {next(loads)}"],
                "ands": [f"with wire({at}, Or(And({a}, {b}), {c})): {next(loads)}"],
            }
            out += ["            " + row for row in rows[pick.choice([*rows, "or"])]]
    text = _drawing("A=Bank(8)", "\n".join(out) + "\n")
    return text.replace("    TB = Strip(", strips + "    TB = Strip(", 1)


_WIDE_STRIPS = (
    "A=Bank(6)",
    "T=Terminals(8, wires=6)",
    "A=Bank(6, wires=3)",
    "A=Bank(3), J=Comb(), B=Bank(8)",
    "A=Bank(4, wires=6), T=Terminals([5, 6, 7, 8], wires=6)",
)


class _Sheets:
    """The random choices of one drawing of `random_sheets()`.

    A *scope* says which terminals a line can name. It is None on a line
    from a rail, which names the terminals of TB. A line that ran through a
    switch names two terminals of TC that no other line has. A drawing in
    which such a line went back to TB would often be a short.
    """

    def __init__(self, seed: int) -> None:
        self.pick = random.Random(seed)
        self.strip = self.pick.choice(_WIDE_STRIPS)
        self.switches = iter(f"LS{n}.no" for n in range(1, 900))
        self.loads = iter(f"load(R{n})" for n in range(1, 900))
        self.scopes = iter(range(1, 600, 2))

    def chance(self, odds: float) -> bool:
        return self.pick.random() < odds

    def terminal(self, scope: int | None) -> str:
        if scope is not None:
            return f"TC[{scope + self.chance(0.3)}]"
        if "A=" in self.strip and self.chance(0.35):
            return "TB.A"
        return f"TB[{self.pick.choice([1, 1, 1, 2, 2, 3, 4, 5])}]"

    def series(self, scope: int | None, depth: int) -> tuple[list[str], int]:
        """Return the items of a series, and the scope of the line that leaves it."""
        out = [self.terminal(scope)] if self.chance(0.55) else []
        if out and self.chance(0.15):
            out.append(self.terminal(scope))
        if depth < 3 and self.chance(0.35 / (depth + 1)):
            out.append(self.either(scope, depth + 1))
        else:
            out.append(next(self.switches))
        leaves = next(self.scopes)
        if self.chance(0.2):
            out.append(self.terminal(leaves))
        if self.chance(0.2):
            if depth < 2 and self.chance(0.5):
                out.append(self.either(leaves, depth + 1))
            else:
                out.append(next(self.switches))
            leaves = next(self.scopes)
        return out, leaves

    def either(self, scope: int | None, depth: int) -> str:
        count = self.pick.choice([2, 2, 2, 3])
        if self.chance(0.08):
            return f"Or({', '.join(self.terminal(scope) for _ in range(count))})"
        out = []
        for _ in range(count):
            items, _ = self.series(scope, depth)
            out.append(items[0] if len(items) == 1 else f"And({', '.join(items)})")
        if self.chance(0.04):
            out.append(self.terminal(scope))
        return f"Or({', '.join(out)})"

    def pair(self) -> str:
        return f"(TB[{self.pick.randint(1, 5)}], TN[{self.pick.randint(1, 4)}])"

    def rows(self, scope: int | None, depth: int) -> list[str]:
        """Return the lines of the body of a block or a row."""
        out: list[str] = []
        for _ in range(self.pick.randint(1, 3 if depth < 2 else 2)):
            kind = self.pick.random()
            if kind < 0.10:
                out.append(next(self.loads))
            elif kind < 0.22:
                out.append(f"feed({self.terminal(scope)})")
            elif kind < 0.30 and scope is None:
                out.append("with power(P, N):")
                if self.chance(0.3):
                    out.append(f"    feed({self.pair()})")
                elif self.chance(0.5):
                    out.append(f"    with wire({self.pair()}): feed({self.pair()})")
                else:
                    out.append(f"    with wire({self.pair()}):")
                    out.append(f"        with wire({self.pair()}): feed({self.pair()})")
                    out.append(f"        feed({self.pair()})")
            elif kind < 0.40 and depth < 3:
                sources = [self.terminal(scope)]
                if scope is None:
                    sources += [self.terminal(scope), "P"]
                source = self.pick.choice(sources)
                out.append(f"with power({source}, ret=N):")
                out += self.under(None if source == "P" else scope, depth)
            elif kind < 0.62 and depth < 3:
                if self.chance(0.5):
                    head, inside = [self.terminal(scope)], scope
                else:
                    head, inside = self.series(scope, 1)
                out.append(f"with wire({', '.join(head)}):")
                out += self.under(inside, depth)
            else:
                items, _ = self.series(scope, 0)
                if self.chance(0.1):
                    items = [f"({self.terminal(scope)},)", *items]
                out.append(f"with wire({', '.join(items)}): {next(self.loads)}")
        return out

    def under(self, scope: int | None, depth: int) -> list[str]:
        return ["    " + row for row in self.rows(scope, depth + 1)]


def random_sheets(seed: int) -> str:
    """Return a drawing of one or two sheets whose rows name terminals in most places that a row can.

    A row can name a terminal before, after and inside an `Or`, at the head
    of a block or a row in another row, in a pair and in a feed. The build
    reports an error in about four of ten drawings, because their rows
    join what must stay apart.
    """
    sheets = _Sheets(seed)
    pick = sheets.pick
    out: list[str] = []
    for title in "ABC"[: pick.randint(1, 2)]:
        out.append(f'with Sheet("{title}"):')
        for _ in range(pick.randint(1, 3)):
            source = pick.choice(["P", "P", "P", sheets.terminal(None)])
            out.append(f"    with power({source}, ret=N):")
            out += ["        " + row for row in sheets.rows(None, 0)]
    text = "\n".join(out) + "\n"
    last = max([2, *map(int, re.findall(r"TC\[(\d+)", text))])
    more = (
        f'    TC = Strip("TC", T=Terminals({last}, wires=9))\n'
        '    TN = Strip("TN", T=Terminals(4, wires=9))\n'
    )
    return _drawing(sheets.strip, text).replace("    TB = Strip(", more + "    TB = Strip(", 1)
