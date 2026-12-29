"""Drawings with rows that end at one place, for `test_joined.py`, `test_shapes.py` and `test_grid.py`.

`JOIN` holds the drawings whose rows the page joins, and `APART` those
whose rows stay apart (`ferrule.grid.joined`). `INTERLOCKED` holds the
drawings with a mechanical interlock on two contactors whose rows join
(`ferrule.grid.links`). No drawing here has an error. Some have a warning,
because two contactors feed one motor and nothing on the sheet keeps them
from being on together.
"""

from __future__ import annotations

import re

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load
class SixLead(Device):
    starts = Load("U1", "V1", "W1", symbol="motor_3ph")
    ends = Load("W2", "U2", "V2", symbol="motor_3ph")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
MAIN, FIELD = Location("Main"), Location("Field")
"""

# The declaration of each device that a row can name. A drawing declares those that it does.
DEVICES = {
    "CB1": 'with MAIN: CB1 = Breaker("CB1", poles=3, amps=15)',
    "CB2": 'with MAIN: CB2 = Breaker("CB2", poles=3, amps=15)',
    **{
        f"M{n}": f'with MAIN: M{n} = Contactor("M{n}", "{what}").spare("coil")'
        for n, what in enumerate(("Forward", "Reverse", "Slow", "Fast"), start=1)
    },
    **{f"X{n}": f'with MAIN: X{n} = Contactor("X{n}").spare("coil")' for n in range(1, 9)},
    **{
        f"OL{n}": f'with MAIN: OL{n} = Overload("OL{n}").spare("95", "96", "97", "98")'
        for n in (1, 2)
    },
    "SS": 'with MAIN: SS = SoftStarter("SS").spare("A1", "A2", "ST", "Run")',
    "TB": 'with MAIN: TB = Strip("TB", M=Terminals([1, 2, 3, 4, 5, 6], wires=6))',
    "W1": 'W1 = Cable("W1", cores=["BN", "BK", "GY"], ends=(MAIN, FIELD))',
    "MTR1": 'with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)',
    "MTR2": 'with FIELD: MTR2 = SixLead("MTR2")',
    "LS1": 'with FIELD: LS1 = LimitSwitch("LS1")',
    "LS2": 'with FIELD: LS2 = LimitSwitch("LS2")',
    "R1": 'with MAIN: R1 = ControlRelay("R1").pin(Return, N).spare("contact")',
}

FROM = "with power(L1, L2, L3), wire(CB1)"
ENDS = "(TB[1], TB[2], TB[3])"
CORES = "(W1.BN, W1.BK, W1.GY)"
TURNED = "(TB[3], TB[2], TB[1])"
ON = "with power(TB[1], TB[2], TB[3]): load(MTR1)\n"

JOIN = {
    "a pair that ends at terminals, turned at the terminals": (
        f"{FROM}:\n    with wire(M1): feed({ENDS})\n    with wire(M2): feed({TURNED})\n{ON}"
    ),
    "a pair that ends at the motor, turned at the source": (
        f"{FROM} as (A, B, C):\n    with wire(M1): load(MTR1)\n"
        "with power(C, B, A), wire(M2): load(MTR1)\n"
    ),
    "a pair with the terminals in each row": (
        f"{FROM} as (A, B, C):\n    with wire(M1, {ENDS}): load(MTR1)\n"
        f"with power(C, B, A), wire(M2, {ENDS}): load(MTR1)\n"
    ),
    "a pair with the terminals and the cores of a cable in each row": (
        f"{FROM} as (A, B, C):\n    with wire(M1, {ENDS}, {CORES}): load(MTR1)\n"
        f"with power(C, B, A), wire(M2, {ENDS}, {CORES}): load(MTR1)\n"
    ),
    "a pair from the rails, turned at the rails": (
        "with power(L1, L2, L3), wire(M1): load(MTR1)\n"
        "with power(L3, L2, L1), wire(M2): load(MTR1)\n"
    ),
    "a pair whose second contactor has the first name": (
        f"{FROM} as (A, B, C):\n    with wire(M2): load(MTR1)\n"
        "with power(C, B, A), wire(M1): load(MTR1)\n"
    ),
    "a pair with an overload in each row": (
        f"{FROM}:\n    with wire(M1, OL1): feed({ENDS})\n    with wire(M2, OL2): feed({TURNED})\n{ON}"
    ),
    "a pair with one overload after the joint": (
        f"{FROM} as (A, B, C):\n    with wire(M1): feed(OL1.poles)\n"
        "with power(C, B, A), wire(M2): feed(OL1.poles)\n"
        f"with power(OL1.poles), wire({ENDS}): load(MTR1)\n"
    ),
    "a bypass around a soft starter": (
        f"{FROM}:\n    with wire(M1, SS, M3): feed({ENDS})\n    with wire(M2): feed({ENDS})\n{ON}"
    ),
    "three contactors, the second turned": (
        f"{FROM}:\n    with wire(M1): feed({ENDS})\n    with wire(M2): feed({TURNED})\n"
        f"    with wire(M3): feed({ENDS})\n{ON}"
    ),
    "a third row that joins after the terminals of a pair": (
        f"{FROM}:\n    with wire(M1, {ENDS}): load(MTR1)\n    with wire(M2, {ENDS}): load(MTR1)\n"
        "    with wire(M3): load(MTR1)\n"
    ),
    "a pair with an Or in the first row": (
        f"{FROM}:\n    with wire(Or(M1, M3)): feed({ENDS})\n    with wire(M2): feed({TURNED})\n{ON}"
    ),
    "a pair with a comment on each row": (
        f"{FROM}:\n    comment('One way')\n    with wire(M1): feed({ENDS})\n"
        f"    comment('The other way')\n    with wire(M2): feed({TURNED})\ncomment('Out')\n{ON}"
    ),
    "a pair whose terminals start two rows": (
        f"{FROM}:\n    with wire(M1): feed({ENDS})\n    with wire(M2): feed({TURNED})\n"
        "with power(TB[1, 2, 3]):\n    load(MTR1)\n    feed((TB[4], TB[5], TB[6]))\n"
    ),
}

APART = {
    "a pair from two sources": (
        "with power(L1, L2, L3), wire(CB1, M1): load(MTR1)\n"
        "with power(G1, G2, G3), wire(CB2, M2): load(MTR1)\n"
    ),
    "a pair with a row between them": (
        f"{FROM}:\n    with wire(M1): load(MTR1)\n    with wire(M3): feed({ENDS})\n"
        "    with wire(M2): load(MTR1)\n"
    ),
    "a pair with a name after a contactor": (
        f"{FROM}:\n    with wire(M1) as (A, B, C): load(MTR1)\n    with wire(M2): load(MTR1)\n"
        f"with power(A, B, C): feed({ENDS})\n"
    ),
    "a star-delta starter": (
        "with power(L1, L2, L3), wire(CB1) as (A, B, C):\n"
        "    with wire(M1): load(MTR2.starts)\n"
        "with power(A, B, C), wire(M2): load(MTR2.ends)\n"
    ),
    "two control rows of one line": (
        "with power(P):\n    with wire(LS1.no): load(R1)\n    with wire(LS2.no): load(R1)\n"
    ),
}

# Rows that would join, on a sheet that then needs a cut through them.
PARTED = {
    "a pair with a header too long for a page": (
        f"{FROM}:\n    with wire(M1, X1, X2, X3, X4, X5, X6, X7, X8): load(MTR1)\n"
        "    with wire(M2): load(MTR1)\n"
    ),
    "nine contactors at one motor": f"{FROM}:\n    with wire(M1): load(MTR1)\n"
    + "".join(f"    with wire(X{n}): load(MTR1)\n" for n in range(1, 9)),
}


def drawing(rows: str) -> str:
    """Return the drawing of *rows*, with each device that they name."""
    used = [text for name, text in DEVICES.items() if re.search(rf"\b{name}\b", rows)]
    body = "".join(f"    {line}\n" for line in rows.splitlines())
    return HEAD + "\n".join(used) + '\nwith Sheet("S"):\n' + body


def interlocked(
    text: str, one: str, two: str, says: tuple[str, str] | None = None, mounted: bool = True
) -> str:
    """Return the drawing *text* with a mechanical interlock on the contactors *one* and *two*.

    *says* holds another description for each of the two, or "" for none. When
    *mounted* is False, the drawing has no interlock and is the same otherwise.
    """
    for tag, said in zip((one, two), says or (None, None), strict=True):
        words = r"\2" if said is None else said and f', "{said}"'
        mount = ".mount(MI1)" if mounted else ""
        text, n = re.subn(rf'(Contactor\("{tag}")(, "\w+")\)', rf"\1{words}){mount}", text)
        assert n == 1, tag
    interlock = 'with MAIN: MI1 = MechInterlock("MI1")\n' if mounted else ""
    return text.replace(HEAD, HEAD + interlock, 1)


_LONG = (
    "Conveyor forward contactor for the infeed end",
    "Conveyor reverse contactor for the infeed end",
)
# Descriptions of 7, 24 and 78 letters for the second contactor, when the first has none.
ONE_DESCRIBED = {
    f"an interlock with a description of {len(text)} letters on the second contactor": text
    for text in (
        "Reverse",
        "Reverse contactor of the",
        "Reverse contactor of the main conveyor at the infeed end of the packing line A",
    )
}
_THREE = JOIN["three contactors, the second turned"]
# The rows of each drawing with an interlock, the two contactors that it is on, and other
# descriptions for them.
INTERLOCKS: dict[str, tuple[str, tuple[str, str], tuple[str, str] | None]] = {
    "an interlock on a pair that ends at terminals": (
        JOIN["a pair that ends at terminals, turned at the terminals"],
        ("M1", "M2"),
        None,
    ),
    "an interlock on a pair that ends at the motor": (
        JOIN["a pair that ends at the motor, turned at the source"],
        ("M1", "M2"),
        None,
    ),
    "an interlock on a pair with a comment on each row": (
        JOIN["a pair with a comment on each row"],
        ("M1", "M2"),
        None,
    ),
    "an interlock on a pair with long descriptions": (
        JOIN["a pair with an overload in each row"],
        ("M1", "M2"),
        _LONG,
    ),
    "an interlock on the first two of three contactors": (_THREE, ("M1", "M2"), None),
    "an interlock on the last two of three contactors": (_THREE, ("M2", "M3"), None),
    "an interlock on the contactors next to each other of an Or and a second row": (
        JOIN["a pair with an Or in the first row"],
        ("M2", "M3"),
        _LONG,
    ),
    "an interlock before an Or in the first row": (
        f"{FROM}:\n    with wire(M1, Or(X1, X2)): feed({ENDS})\n    with wire(M2): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    "an interlock before an Or in the second row": (
        f"{FROM}:\n    with wire(M1): feed({ENDS})\n    with wire(M2, Or(X1, X2)): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    "an interlock after an Or in the first row": (
        f"{FROM}:\n    with wire(Or(X1, X2), M1): feed({ENDS})\n    with wire(M2): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    "an interlock after an Or in each row": (
        f"{FROM}:\n    with wire(Or(X1, X2), M1): feed({ENDS})\n"
        f"    with wire(Or(X3, X4), M2): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    "an interlock before a soft starter with a bypass": (
        f"{FROM}:\n    with wire(M1, Or(SS, M3)): feed({ENDS})\n    with wire(M2): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    "an interlock whose line crosses the wires of an And in an Or": (
        f"{FROM}:\n    with wire(M1, X1): feed({ENDS})\n"
        f"    with wire(Or(X2, And(X3, M2))): feed({TURNED})\n{ON}",
        ("M1", "M2"),
        None,
    ),
    **{
        name: (
            JOIN["a pair that ends at terminals, turned at the terminals"],
            ("M1", "M2"),
            ("", text),
        )
        for name, text in ONE_DESCRIBED.items()
    },
    "an interlock on a bypass and the contactor after a soft starter": (
        JOIN["a bypass around a soft starter"],
        ("M2", "M3"),
        None,
    ),
}


JOINED_ROWS = {name: drawing(rows) for name, rows in (JOIN | APART).items()}
INTERLOCKED = {
    name: interlocked(drawing(rows), *pair, says) for name, (rows, pair, says) in INTERLOCKS.items()
}
PARTED_ROWS = {name: drawing(rows) for name, rows in PARTED.items()}
