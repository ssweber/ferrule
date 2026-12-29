"""Drawings of a sheet with more rows than fit on one page, for the tests of the pages.

Each drawing here has a sheet "One" with more rows than fit above the
title band. Sheet "One" is sheet 2, so its extra pages print as 2.1 and
2.2, and sheet "Two" stays sheet 3.
"""

from __future__ import annotations

import re
from pathlib import Path

import test_shapes as shapes

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Fuse, Horn, LimitSwitch

Project("Pages")
P, N1 = Rail.supply("P", "N1")
"""


def panel(one: str, two: str = "") -> str:
    """Return a drawing file with *one* on sheet "One" and *two* on sheet "Two".

    It declares each limit switch LSn and relay Rn that the rows use. A
    relay whose contact sheet "Two" uses has it wired. Every other relay's
    contact is unused.
    """
    rows = one + two
    text = HEAD + 'with Location("Main"):\n'
    for n in sorted({int(n) for n in re.findall(r"\bLS(\d+)\b", rows)}):
        text += f'    LS{n} = LimitSwitch("LS{n}")\n'
    for n in sorted({int(n) for n in re.findall(r"\bR(\d+)\b", rows)}):
        spare = "" if f"R{n}.contact" in two else '.spare("contact")'
        text += f'    R{n} = ControlRelay("R{n}"){spare}\n'
    if "FU1" in rows:
        text += '    FU1 = Fuse("FU1")\n'
    if "H1" in rows:
        text += '    H1 = Horn("H1")\n'
    text += 'with Sheet("One"):\n' + one
    if two:
        text += 'with Sheet("Two"):\n' + two
    return text


def rows(first: int, count: int, indent: int = 8) -> str:
    """Return *count* rows from LSn to the coil of Rn, from n = *first*."""
    pad = " " * indent
    return "".join(f"{pad}with wire(LS{n}): load(R{n})\n" for n in range(first, first + count))


def block(first: int, count: int) -> str:
    """Return a block from P with `ret=` N1 that holds *count* rows."""
    return "    with power(P, ret=N1):\n" + rows(first, count)


# Sheet "Two" draws contacts of R1 and R14, so that it shows references to the extra pages.
HORN = "    with power(P, ret=N1):\n        with wire(R1.contact, R14.contact): load(H1)\n"


def ret_rows(named: range, wired: range) -> str:
    """Return a drawing whose block on "One" has a right rail N1 that only the rows *wired* reach.

    The rows *named* end at an `as` name, and sheet "Two" feeds each coil from its name.
    """
    one = "    with power(P, ret=N1):\n" + "".join(
        f"        with wire(LS{n}) as W{n}: ...\n"
        if n in named
        else f"        with wire(LS{n}): load(R{n})\n"
        for n in sorted([*named, *wired])
    )
    two = "".join(f"    with power(W{n}, ret=N1): load(R{n})\n" for n in named)
    return panel(one, two)


def motors(count: int) -> str:
    """Return a drawing whose block from L1, L2 and L3 feeds *count* motors, each by a breaker."""
    return (
        shapes.RAILS
        + 'with Location("Main"):\n'
        + "".join(
            f'    CB{n} = Breaker("CB{n}", poles=3)\n    MTR{n} = Motor("MTR{n}").pin(Earth, PE)\n'
            for n in range(1, count + 1)
        )
        + 'with Sheet("Motors"):\n    with power(L1, L2, L3):\n'
        + "".join(f"        with wire(CB{n}): load(MTR{n})\n" for n in range(1, count + 1))
    )


# A block whose two groups the rows of two sheets draw, so that each sheet draws a figure of
# it and a reference lists both figures.
TWO_SHEETS = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through

class Card(Device):
    drawn_as = "block"
    a = Through("V", "A")
    b = Through("V", "B")
    c = Through("W", "C")
    outs = Group("a", "b", common="V")
    more = Group("c", common="W")

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    K1 = Card("K1").pin(("V", "W"), P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("One"):
    with power(P, ret=N1):
        with wire(K1.a): load(R1)
with Sheet("Two"):
    with power(P, ret=N1):
        with wire(K1.b): load(R2)
        with wire(K1.c): load(R3)
"""


def _blocks(count: int, pins: int, description: str) -> str:
    """Return the start of a drawing with *count* block devices K1 and on, each with the outputs A1 to A*pins*."""
    text = "from ferrule import *\nfrom ferrule.device import Device\n"
    text += "from ferrule.hardware.generic import PilotLight\nfrom ferrule.parts import Through\n\n"
    text += 'class Outputs(Device):\n    drawn_as = "block"\n'
    text += "".join(f'    a{n} = Through("V", "A{n}")\n' for n in range(1, pins + 1))
    text += '\nwith Location("Panel"):\n'
    text += '    P, N = Rail.supply("24vdc", neutral="0vdc", volts="24vdc")\n'
    return text + "".join(
        f'    K{n} = Outputs("K{n}", "{description}").pin("V", P)\n' for n in range(1, count + 1)
    )


def outputs(count: int, description: str = "") -> str:
    """Return a drawing of a block K1 with *count* outputs and a row from each to a pilot light.

    With vertical circuits, each page draws the figure of K1, and the
    reference beside each box names the figure of its own page.
    """
    text = _blocks(1, count, description)
    text += "".join(f'    PL{n} = PilotLight("PL{n}")\n' for n in range(1, count + 1))
    text += 'with Sheet("Lamps"):\n    with power(P, ret=N):\n'
    return text + "".join(f"        with wire(K1.a{n}): load(PL{n})\n" for n in range(1, count + 1))


def cards(*sheets: range, description: str = "") -> str:
    """Return a drawing with a sheet of figures for each of *sheets*, which holds the numbers of its blocks."""
    text = _blocks(sum(map(len, sheets)), 8, description)
    for numbers in sheets:
        text += f'with Sheet("Cards", show=[{", ".join(f"K{n}" for n in numbers)}]): ...\n'
    return text


def card(count: int) -> str:
    """Return a drawing of a block K1 whose groups run over pages and sheets.

    The group `outs` of K1 has *count* outputs A1 and on, from the common
    V. The group `more` has the outputs C1 to C4, from the common W. Sheet
    "One" draws a row from each output of `outs` and then a row from C1,
    so that a large *count* runs it onto more pages. Sheet "Two" draws the
    rows from C2 to C4. So `more` has a figure on a page of sheet "One" and
    on sheet "Two", and the reference under each box of it lists both.
    """
    outs = [f"a{n}" for n in range(1, count + 1)]
    more = [f"c{n}" for n in range(1, 5)]
    text = "from ferrule import *\nfrom ferrule.device import Device\n"
    text += "from ferrule.hardware.generic import *\nfrom ferrule.parts import Group, Through\n\n"
    text += 'class Card(Device):\n    drawn_as = "block"\n'
    text += "".join(f'    {name} = Through("V", "{name.upper()}")\n' for name in outs)
    text += "".join(f'    {name} = Through("W", "{name.upper()}")\n' for name in more)
    text += f'    outs = Group({", ".join(repr(name) for name in outs)}, common="V")\n'
    text += f'    more = Group({", ".join(repr(name) for name in more)}, common="W")\n\n'
    text += 'P, N1 = Rail.supply("P", "N1")\nwith Location("Main"):\n'
    text += '    K1 = Card("K1").pin(("V", "W"), P)\n'
    names = [*outs, *more]
    text += "".join(
        f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in range(1, len(names) + 1)
    )
    rows = [f"        with wire(K1.{name}): load(R{n})\n" for n, name in enumerate(names, 1)]
    text += 'with Sheet("One"):\n    with power(P, ret=N1):\n' + "".join(rows[: count + 1])
    text += 'with Sheet("Two"):\n    with power(P, ret=N1):\n' + "".join(rows[count + 1 :])
    return text


CABLE_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *

Project("Cables")
PANEL, FIELD = Location("Panel"), Location("Field")
P, N1 = Rail.supply("P", "N1")
PE = Rail.earth("PE")
"""


def cables(cables: str, rows: str) -> str:
    """Return a drawing of the cables *cables* and the rows *rows* of a block from P to N1 on sheet "One".

    A row names a screw TBn of the panel and a core, and loads the relay Rn
    in the field. The drawing declares each screw and each relay that the
    rows name.
    """
    count = max(int(n) for n in re.findall(r"\bTB1\[(\d+)\]", rows))
    relays = sorted({int(n) for n in re.findall(r"\bR(\d+)\b", rows)})
    return (
        CABLE_HEAD
        + cables
        + f'with PANEL:\n    TB1 = Strip("TB1", T=Terminals({count}))\n'
        + "with FIELD:\n"
        + "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in relays)
        + 'with Sheet("One"):\n    with power(P, ret=N1):\n'
        + rows
    )


def cable_rows(cable: str, cores: list[str], first: int = 1) -> str:
    """Return a row for each of *cores* of *cable*, from the screw TB1[n] to the relay Rn, from n = *first*."""
    return "".join(
        f"        with wire(TB1[{n}], {cable}.{core}): load(R{n})\n"
        if core.isidentifier()
        else f"        with wire(TB1[{n}], {cable}[{core}]): load(R{n})\n"
        for n, core in enumerate(cores, first)
    )


def long_cable(count: int) -> str:
    """Return a drawing of a cable W1 of *count* cores, each on a row of its own, and two spares."""
    return cables(
        f'W1 = Cable("W1", "{count + 2}C 18 AWG", cores={count + 2}, ends=(PANEL, FIELD))\n',
        cable_rows("W1", [str(n) for n in range(1, count + 1)]),
    )


def tumbler_without_cores() -> str:
    """Return Tumbler with no core in a row, so that its rows are shorter and no capsule stands in them."""
    text = (Path(__file__).parent.parent / "examples/tumbler/tumbler.py").read_text(
        encoding="utf-8"
    )
    for row, bare in (
        ("cbl1[1], ", ""),
        (", cbl1[3]", ""),
        (", cbl1[4]", ""),
        (", cbl1[5]", ""),
        (".pin(Return, cbl1[2])", ""),
        ("    with power(TB3.B):                                   feed(cbl1[2])\n", "\n"),
        ("cbl2[1], ", ""),
        ("cbl2[3], ", ""),
        ("cbl2[4], ", ""),
        ("with power(TB2.N), wire(cbl2[2]):", "with power(TB2.N):"),
        ("with power(PE), wire(cbl1[9]):", "with power(PE):"),
    ):
        assert text.count(row) == 1, row
        text = text.replace(row, bare)
    return text


def tumbler_guards(count: int) -> str:
    """Return Tumbler with a block of *count* more guard rows on sheet 4, so that it breaks."""
    text = (Path(__file__).parent.parent / "examples/tumbler/tumbler.py").read_text(
        encoding="utf-8"
    )
    tags = range(10, 10 + count)
    declared = "with MACH:\n" + "".join(
        f'    LS{k} = LimitSwitch("LS{k}", "Guard {k}")\n' for k in tags
    )
    declared += "with MAIN:\n" + "".join(
        f'    CR{k} = ControlRelay("CR{k}", "Guard {k} OK")'
        + ("" if k in (10, 11) else '.spare("contact")')
        + "\n"
        for k in tags
    )
    declared += 'with HMIP:\n    AS9 = Horn("AS9")\n\n'
    guards = "    with power(DC_24V, ret=DC_0V):\n" + "".join(
        f"        with wire(LS{k}): load(CR{k}.coil)\n" for k in tags
    )
    horn = "    with power(DC_24V, ret=DC_0V):\n        with wire(CR10.contact, CR11.contact): load(AS9)\n"
    for marker, added in (
        ("eth1 = Cable(", declared),
        ('with Sheet("PLC - Therm Card"):', guards + "\n"),
        ('with Sheet("HMI"):', horn + "\n"),
    ):
        assert marker in text, marker
        text = text.replace(marker, added + marker, 1)
    return text
