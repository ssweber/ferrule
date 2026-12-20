"""Drawings with parts on the return side of a load, for the tests of `ferrule.grid`.

An odd return runs the Return pin of a load through contacts to a point, as in
`R1.pin(Return, And(LS2, N1))`. The sheet draws the contacts right of
the load, on the line of the pin.

`RETURNS` holds named drawings, one for each way that such a line can end and for each
mistake that a drawing can make with it. `return_sides()` is a Hypothesis strategy that
composes more of them. Many drawings of both have error findings. The grid must still
compose them, and every check of the grid must hold.
"""

from __future__ import annotations

from hypothesis import strategies as st

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load


class Latch(Device):
    coil = Load("A1", "B1", Return("A2"), symbol="coil", default=True)


P, Q, N1, N2 = Rail.supply("P", "Q", "N1", "N2")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
"""

DECLARATIONS = {
    "LS": 'LimitSwitch("{tag}")',
    "TS": 'TempSwitch("{tag}")',
    "R": 'ControlRelay("{tag}").spare("contact")',
    "CB": 'Breaker("{tag}", poles=3)',
    "LR": 'Latch("{tag}")',
    "MTR": 'Motor("{tag}").pin(Earth, PE)',
}
STRIP = 'TB = Strip("TB", T=Terminals(40, wires=4), N=Bank(8))'


def drawing(rows: str) -> str:
    """Return a drawing file whose sheet holds *rows*, with the devices that the rows name."""
    tags = []
    for kind in DECLARATIONS:
        for n in range(1, 40):
            if f"{kind}{n}" in _words(rows):
                tags.append((kind, f"{kind}{n}"))
    text = HEAD + 'with Location("Main"):\n'
    text += "".join(f"    {tag} = {DECLARATIONS[kind].format(tag=tag)}\n" for kind, tag in tags)
    if "TB" in _words(rows):
        text += f"    {STRIP}\n"
    return text + 'with Sheet("S"):\n' + rows


def _words(text: str) -> set[str]:
    """Return each run of letters and digits in *text*."""
    found = "".join(c if c.isalnum() else " " for c in text)
    return set(found.split())


_BLOCK = "    with power(P, ret=N1):\n"
_BANK = "    with power(N1): feed(TB.N)\n    with power(P, ret=TB.N):\n"

RETURNS = {
    name: drawing(rows)
    for name, rows in {
        "one contact to the right rail": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1, N1))\n",
        "a normally closed contact and a second contact": _BLOCK
        + "        with wire(LS1): load(R1)\n    R1.pin(Return, And(~TS1, LS2, N1))\n",
        "a contact to a rail under no ret=": (
            "    with power(P):\n        load(R1)\n    R1.pin(Return, And(LS1, N1))\n"
        ),
        "a contact to another rail than ret=": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1, N2))\n",
        "a contact and a terminal": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1, TB[1], N1))\n",
        "a contact to a terminal": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1, TB[3]))\n",
        "a contact to the pin of another load": _BLOCK
        + "        load(R1)\n        load(R2)\n    R1.pin(Return, And(LS1, R2['A2']))\n",
        "a contact to a named point": _BLOCK
        + "        with wire(LS1) as X1: load(R2)\n        load(R1)\n"
        + "    R1.pin(Return, And(LS2, X1))\n",
        "two loads through contacts to a bank under no ret=": (
            "    with power(P):\n        load(R1)\n        load(R2)\n"
            "    R1.pin(Return, And(LS1, TB.N))\n    R2.pin(Return, And(LS2, TB.N))\n"
        ),
        # The build lands both odd returns on one terminal of the bank, and the page draws it
        # once. The line of R3 crosses the line of R2 on its way there.
        "two loads through contacts to the bank of ret=": _BANK
        + "        load(R1)\n        load(R2)\n        load(R3)\n"
        + "    R1.pin(Return, And(LS1, TB.N))\n    R3.pin(Return, And(LS2, LS3, TB.N))\n",
        "a load in an Or row and a load in a row of that row": _BLOCK
        + "        with wire(Or(LS1, LS2)):\n            load(R1)\n"
        + "            with wire(LS3): load(R2)\n"
        + "    R1.pin(Return, And(LS4, N1))\n    R2.pin(Return, And(LS5, LS6, N1))\n",
        "a load in a nested block with a ret= of its own": _BLOCK
        + "        load(R1)\n        with power(P, ret=N2):\n            load(R2)\n"
        + "    R1.pin(Return, And(LS1, N1))\n    R2.pin(Return, And(LS2, N2))\n",
        "a block that starts at a pin of a contact": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1, LS2, N1))\n"
        + "    with power(LS1['14'], ret=N1): load(R2)\n",
        "a load of three lines above a load with a contact": (
            "    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n" + _BLOCK
        )
        + "        load(R1)\n    R1.pin(Return, And(LS1, N1))\n",
        # One Return pin ends both lines of the latch. The page draws its contacts once.
        "a load with one Return pin on two lines": (
            "    with power(P, Q):\n        load(LR1)\n    LR1.pin(Return, And(LS1, LS2, N1))\n"
        ),
        # The drawings below have error findings.
        "a contact that a header names too": _BLOCK
        + "        with wire(LS1): load(R2)\n        load(R1)\n    R1.pin(Return, And(LS1, N1))\n",
        "a breaker of three poles as a contact": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(CB1, N1))\n",
        "a contact with no normally closed side": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(~LS1, LS2, N1))\n",
        "a Return pin that a second load lands on a pin of the contact": _BLOCK
        + "        load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS1, N1))\n    R2.pin(Return, LS1['13'])\n",
        # The review of this module found the next two. The header cell of LS1 has a name of
        # the point after it, and the check must still ask the cell right of R1 to land.
        "a contact that a header with a name and no body names too": (
            "    with power(P):\n        with wire(LS1) as X1: ...\n"
            "    with power(P, ret=N1):\n        load(R1)\n"
            "    R1.pin(Return, And(LS1, N1))\n"
            "    with power(X1): load(R2)\n    R2.pin(Return, N2)\n"
        ),
        "a last contact of two returns that a header names too": _BLOCK
        + "        with wire(LS1) as X1: load(R3)\n        load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS1, N1))\n    R2.pin(Return, And(LS2, LS1, N1))\n",
        # Hypothesis found this one. LS3 ends the odd return of R2, and the odd return of
        # R1 runs through it to LS4.
        "a last contact that another return runs through": _BLOCK
        + "        with wire(Or(LS3, LS5)): load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS3, LS4, N2))\n    R2.pin(Return, And(LS2, LS3, TB.N))\n",
        # Hypothesis found this one. The odd return of R3, which no row draws, puts both
        # sides of R2 on the point of the bank. The line into R2 starts at LS3.
        "a load with the point of the bank on both sides": (
            "    with power(P, ret=TB.N):\n        with power(P):\n"
            "            with wire(Or(LS1, LS2)): load(R1)\n"
            "        with wire(LS3): load(R2)\n"
            "    R3.pin(Return, And(LS3, TB[2], TB.N))\n"
        ),
        # Enough loads for three pages of the style. A cut between two tracks leaves each
        # contact beside its load.
        "thirty loads, every second one through a contact": _BLOCK
        + "".join(f"        load(R{n})\n" for n in range(1, 31))
        + "".join(f"    R{n}.pin(Return, And(LS{n}, N1))\n" for n in range(1, 31, 2)),
    }.items()
}


@st.composite
def return_sides(draw: st.DrawFn) -> str:
    """Return a drawing of one to three blocks whose loads return through contacts.

    A block starts from P. It has no `ret=`, a rail or a bank. A child is a
    load, a row, an `Or` row or a nested block. About two loads in three
    have an odd return of one to three contacts. A contact is a limit
    switch, a normally closed temperature switch or a terminal. One in
    eight is a switch that a header of the sheet names, which is an error.
    The line ends at the rail of the block, another rail, the bank, a
    terminal, the Return pin of an earlier load or a named point.
    """
    count = {"R": 0, "LS": 0, "TS": 0, "TB": 0, "X": 0}
    pins: list[str] = []
    loads: list[str] = []
    headed: list[str] = []
    names: list[str] = []

    def new(kind: str) -> str:
        count[kind] += 1
        return f"{kind}{count[kind]}"

    def contact() -> str:
        kind = draw(st.sampled_from(("LS", "LS", "TS", "TB", "again")))
        if kind == "again" and headed:
            return draw(st.sampled_from(headed))
        if kind == "TB":
            return f"TB[{new('TB')[2:]}]"
        if kind == "TS":
            return f"~{new('TS')}"
        return new("LS")

    def load(ret: str) -> str:
        tag = new("R")
        if draw(st.integers(0, 2)):
            ends = ["N1", "N2", "TB.N", f"TB[{count['TB'] + 1}]"]
            ends += [ret.partition("=")[2]] * 3 if ret else []
            ends += [f"{draw(st.sampled_from(loads))}['A2']"] if loads else []
            ends += [draw(st.sampled_from(names))] if names else []
            end = draw(st.sampled_from(ends))
            if end.startswith("TB["):
                new("TB")
            contacts = [contact() for _ in range(draw(st.integers(1, 3)))]
            pins.append(f"    {tag}.pin(Return, And({', '.join(contacts)}, {end}))\n")
        loads.append(tag)
        return f"load({tag})"

    def switch() -> str:
        headed.append(new("LS"))
        return headed[-1]

    def child(depth: int, ret: str) -> list[str]:
        kinds = ["load", "load", "row", "named", "or"] + (["power"] if depth else [])
        match draw(st.sampled_from(kinds)):
            case "load":
                return [load(ret)]
            case "row":
                return [f"with wire({switch()}): {load(ret)}"]
            case "named":
                names.append(new("X"))
                return [f"with wire({switch()}) as {names[-1]}: {load(ret)}"]
            case "or":
                return [f"with wire(Or({switch()}, {switch()})): {load(ret)}"]
            case _:
                inner = draw(st.sampled_from(("", ", ret=N1", ", ret=N2")))
                body = [
                    line
                    for _ in range(draw(st.integers(1, 2)))
                    for line in child(depth - 1, inner or ret)
                ]
                return [f"with power(P{inner}):", *(f"    {line}" for line in body)]

    rows = ""
    for _ in range(draw(st.integers(1, 3))):
        ret = draw(st.sampled_from(("", ", ret=N1", ", ret=N1", ", ret=TB.N")))
        if ret == ", ret=TB.N" and "feed(TB.N)" not in rows:
            rows += "    with power(N1): feed(TB.N)\n"
        body = [line for _ in range(draw(st.integers(1, 6))) for line in child(1, ret)]
        rows += f"    with power(P{ret}):\n" + "".join(f"        {line}\n" for line in body)
    return drawing(rows + "".join(pins))
