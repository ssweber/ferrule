"""Every shape of drawing that the generator below makes draws as a package that checks clean.

The generator combines a block's source, an item of a row, the item's
place in the row's body and the number of lines. The named shapes below it
are drawings that reviews found wrong. After them come the drawings of
`pinned_shapes.py`, those of `ground_rows.py` and those of `windows.py`. `check_grid()` draws
each one as a package (`ferrule.grid.page`) and checks its pages. A drawing with an error
finding must still draw, so that the user sees the findings on the sheet.

The usual run checks the generated drawings of `GENERATED_USUAL` and every
named drawing. `make test-hypothesis` checks the other generated drawings.

The tests also check drawings that Hypothesis composes from the grammar in
`random_shapes.py`. The usual run checks a fixed set of them. `make
test-hypothesis` checks many more, and other ones on each run. When it
finds a drawing that fails, add the drawing to `SHAPES` under a name that
says what is special about it.
"""

from __future__ import annotations

import itertools
import re
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

import oracle
import page_checks
import pytest
from anchored import astray
from crossed import HYPOTHESIS, covering
from ground_rows import GROUND_ROWS
from hypothesis import HealthCheck, given, settings
from joined_rows import INTERLOCKED, JOINED_ROWS
from once import (
    drawn_twice,
    pieces,
    premade_faults,
    premade_rules,
    shared_faults,
    span_faults,
    spare_faults,
    spares_once,
    uncabled,
    undrawn,
    unspanned,
)
from pinned_shapes import PINNED
from probes import bank_blocks
from random_shapes import drawings
from stamps import count_faults, leg_faults
from terminal_faults import unexpected
from test_banks import loads
from windows import WINDOWS

import ferrule
from ferrule.grid.boxed import boxed
from ferrule.grid.mismatch import undrawn_ends
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import draw, package
from ferrule.grid.placed import Placed, wires
from ferrule.grid.sheet import composed
from ferrule.grid.symbol import spreads
from ferrule.ids import PinId, SupplyId, WireId
from ferrule.scene import Group
from ferrule.style import PRESETS, STYLE, Style

RAILS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
"""

# The declaration of each device by its tag. A drawing declares only the devices that its rows
# use, so that it has no `device-unused` error.
DEVICES = {
    **{f"LS{n}": f'LimitSwitch("LS{n}")' for n in range(1, 13)},
    **{f"R{n}": f'ControlRelay("R{n}").spare("contact")' for n in range(1, 9)},
    **{f"CB{n}": f'Breaker("CB{n}", poles=3)' for n in (1, 2, 3, 5, 6, 7, 8, 9)},
    "CB4": 'Breaker("CB4", poles=2)',
    "FU1": 'Fuse("FU1")',
    **{f"MTR{n}": f'Motor("MTR{n}").pin(Earth, PE)' for n in (1, 2, 3)},
    "PWS1": 'PowerSupply("PWS1", phases=3).pin(Earth, PE)',
    "TB": 'Strip("TB", T=Terminals(12, wires=4))',
    "W1": 'Cable("W1", "4C 16 AWG", cores=["BK", "WH", "RD", "GN"])',
    **{f"PX{n}": f'Sensor("PX{n}")' for n in (1, 2)},
    "PX3": 'Sensor("PX3", connector=M12_4).mount(Cordset(connector=M12_4))',
    # A sensor with two outputs on a cordset, and a sensor on an extension in a receptacle.
    "PX4": 'Sensor("PX4", connector=M12_4, contacts="NO NO").mount(Cordset(connector=M12_4))',
    "PX5": (
        'Sensor("PX5", connector=M12_4)'
        ".mount([Extension(connector=M12_4), Cordset(connector=M12_4)])"
    ),
    # The same with tags on the cables, which no page prints: one on the cordset, one on each
    # piece, and one on the extension alone, whose cordset takes it. The colors of CB8 differ
    # from those of the sensor.
    "PX6": 'Sensor("PX6", connector=M12_4).mount(Cordset("CB6", connector=M12_4))',
    "PX7": (
        'Sensor("PX7", connector=M12_4)'
        '.mount([Extension("EX7", connector=M12_4), Cordset("CB7", connector=M12_4)])'
    ),
    "PX8": (
        'Sensor("PX8", connector=M12_4).mount([Extension("EX8", connector=M12_4), OtherCord()])'
    ),
    # A CPU and an output card, each on a ZIPLink cable to a module of its own.
    # A drawing that uses one states the pins that it leaves unused.
    "PLC1": 'C0_10DD2E_D("PLC1").pin(Earth, PE)',
    "ZL1": 'ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])',
    "DO1": 'C0_16TD2("DO1", cpu=PLC1)',
    "ZL2": 'ZL_RTB20("ZL2").mount([ZL_C0_CBL20(), DO1])',
}
# A cordset whose sheet gives other colors than the sensor has, one of them on another pin.
OTHER_CORD = """\
class OtherCord(Cordset, connector=M12_4):
    colors = {1: "RD", 2: "WH", 3: "BK", 4: "OG"}
"""
# The devices that a drawing declares with each device of a ZIPLink: the card, its CPU, and
# the module that its cable goes into.
ZIPLINKED = {
    "PLC1": ("ZL1",),
    "ZL1": ("PLC1",),
    "DO1": ("PLC1", "ZL2"),
    "ZL2": ("PLC1", "DO1"),
}
# The pins of the CPU and of the card. A drawing leaves the others unused.
PLC1_PINS = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0 24vdc 0V ETH".split()
DO1_PINS = [*"V1 C1 V2 C2".split(), *(str(n) for n in range(1, 17))]


def spare(tag: str, pins: Sequence[str], used: str) -> str:
    """Return the row that leaves each of *pins* of *tag* unused, except the pins of *used*."""
    rest = [pin for pin in pins if pin not in used.split()]
    return f"    {tag}.spare({', '.join(repr(pin) for pin in rest)})\n"


def drawing(rows: str) -> str:
    """Return a drawing file whose sheet holds *rows*, with the devices that they use."""
    named = {tag for tag in DEVICES if re.search(rf"\b{tag}\b", rows)}
    named |= {other for tag in named for other in ZIPLINKED.get(tag, ())}
    used = [tag for tag in DEVICES if tag in named]
    if re.search(r"\bDC0?\b", rows):
        used.append("PWS1")
    text = RAILS
    if named & ZIPLINKED.keys():
        text += "from ferrule.hardware.automationdirect import *\n"
    if "PX8" in named:
        text += OTHER_CORD
    text += 'with Location("Main"):\n'
    text += "".join(f"    {tag} = {DEVICES[tag]}\n" for tag in dict.fromkeys(used))
    if "PWS1" in used:
        if "DC0" not in rows:
            text += 'PWS1.spare("-")\n'
        text += 'DC, DC0 = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
    text += 'with Sheet("S"):\n' + rows
    if "PLC1" in used and "PLC1.spare" not in rows:
        # A row of the generator takes an output of the CPU, from the common V1.
        text += spare("PLC1", PLC1_PINS, "V1 Y1")
    return text


# ── The generator ─────────────────────────────────────────────────────

# The rows that make the points that the items below name. X2 and X3 are one point each, and
# T4 and T5 are three points each.
NAMES = {
    "X2": "    with power(P, ret=N1):\n        with wire(LS2.no) as X2: load(R2)\n",
    "X3": "    with power(P, ret=N1):\n        with wire(LS8.no) as X3: load(R3)\n",
    "T4": "    with power(L1, L2, L3):\n        with wire(CB5) as T4: ...\n",
    "T5": "    with power(L1, L2, L3):\n        with wire(CB9) as T5: ...\n",
}

# Each source by its number of lines: the rows that make what it names, and the source.
SOURCES: dict[str, dict[int, tuple[str, str]]] = {
    "rails": {1: ("", "P"), 3: ("", "L1, L2, L3")},
    "a supply output": {
        1: ("    with power(L1, L2, L3): load(PWS1)\n", "DC"),
        3: ("    with power(L1, L2, L3): load(PWS1)\n", "DC, L2, L3"),
    },
    "a terminal group": {
        1: ("    with power(L1):\n        with wire(FU1): feed(TB[1])\n", "TB[1]"),
        3: (
            "    with power(L1, L2, L3):\n        with wire(CB1): feed(TB[1, 2, 3])\n",
            "TB[1, 2, 3]",
        ),
    },
    "screws": {
        1: ("    with power(L1): feed(FU1)\n", 'FU1["2"]'),
        3: ("    with power(L1, L2, L3): feed(CB1)\n", 'CB1["2", "4", "6"]'),
    },
    "a name of several points": {
        1: ("    with power(P):\n        with wire(LS3.no) as X1: ...\n", "X1"),
        3: ("    with power(L1, L2, L3):\n        with wire(CB1) as T3: ...\n", "T3"),
    },
    "a supply output and screws": {
        3: (
            "    with power(L1, L2, L3): load(PWS1)\n    with power(L2, L3): feed(CB4)\n",
            'DC, CB4["2", "4"]',
        ),
    },
    "a column of parts": {
        1: ("    with power(L1):\n        with wire(FU1): feed((TB[1],))\n", "(TB[1],)"),
        3: (
            "    with power(L1, L3):\n        with wire(CB4): feed((TB[1], TB[3]))\n",
            "TB[1], L2, TB[3]",
        ),
    },
}

# Each item by its number of lines. The text of a nested block is what follows its source.
ITEMS: dict[str, dict[int, str]] = {
    "a part": {1: "LS4.no", 3: "CB2"},
    "a terminal group": {1: "TB[7]", 3: "TB[7, 8, 9]"},
    "an or": {1: "Or(LS4.no, LS5.no)", 3: "Or(CB2, CB3)"},
    "an or with a named branch": {1: "Or(LS4.no, X2)", 3: "Or(CB2, T4)"},
    "an or of names": {1: "Or(X2, X3)", 3: "Or(T4, T5)"},
    "a nested and and or": {
        1: "Or(LS4.no, And(LS5.no, Or(LS6.no, LS7.no)))",
        3: "Or(CB2, And(CB3, Or(CB6, CB7)))",
    },
    "a nested and and or with a name": {
        1: "Or(LS4.no, And(X2, Or(LS6.no, LS7.no)))",
        3: "Or(CB2, And(T4, Or(CB6, CB7)))",
    },
    # The branches bring different numbers of lines, so the build reports `line-count`.
    "an or of different widths": {1: "Or(LS4.no, T4)", 3: "Or(CB2, LS4.no)"},
    "a nested block": {1: "", 3: ""},
    # On three lines, `ret=` gives `ret-lines`.
    "a nested block with its own ret=": {1: ", ret=N2", 3: ", ret=N2"},
    "an off-page end": {1: "LS4.no", 3: "CB2"},
    "an off-page end after an or": {1: "Or(LS4.no, LS5.no)", 3: "Or(CB2, CB3)"},
    # The pins of pre-made cables in each position: the outputs of a prox on a cordset, and
    # an output of a CPU on a ZIPLink. LS4 keeps the two outputs from being wired in parallel.
    "both outputs of a prox on a cordset": {1: "Or(PX4.contact[1], And(PX4.contact[2], LS4.no))"},
    "an output of a CPU on a ZIPLink": {1: "PLC1.y[1]"},
}

POSITIONS = ("on the block", "first", "later", "only")


def _combinations() -> list[tuple[str, str, str, int]]:
    """Return the source, the item, the position and the number of lines of each drawing."""
    return [
        (source, item, position, n)
        for source, item, position, n in itertools.product(SOURCES, ITEMS, POSITIONS, (1, 3))
        if n in ITEMS[item] and n in SOURCES[source]
    ]


def _name(source: str, item: str, position: str, n: int) -> str:
    return f"{source}, {item}, {position}, {n} lines"


def generated() -> dict[str, str]:
    """Return every drawing of the generator, by a name that says what it combines."""
    return {_name(*each): _drawing(*each) for each in _combinations()}


_GENERATED_NAMES = frozenset(_name(*each) for each in _combinations())

GENERATED_USUAL = frozenset(_name(*each) for each in covering(_combinations()))
"""The generated drawings that the usual run takes where a test samples them.

Together they have every pair of values from any two of these lists:
the source, the item, the position and the number of lines. `make test-hypothesis` takes the other
generated drawings.
"""


def usual(name: str) -> bool:
    """Say whether the usual run takes the drawing *name* where a test samples the drawings.

    It takes each drawing that the generator does not make.
    """
    return name in GENERATED_USUAL or name not in _GENERATED_NAMES


def _drawing(source: str, item: str, position: str, n: int) -> str:
    before, start = SOURCES[source][n]
    ret = ", ret=N1" if n == 1 else ""
    part = "LS1.no" if n == 1 else "CB8"

    def load(k: int) -> str:
        return f"load(R{k + 4})" if n == 1 else f"load(MTR{k})"

    text = ITEMS[item][n]
    after = ""
    if item.startswith("a nested block"):
        named = start if position == "on the block" else "W"
        row = f"with power({named}{text}): {load(1)}"
    elif item.startswith("an off-page end"):
        row = f"with wire({text}) as Z: ..."
        after = f"    with power(Z{ret}): {load(3)}\n"
    else:
        row = f"with wire({text}): {load(1)}"
    head = (
        f"with wire({part}) as W:" if item.startswith("a nested block") else f"with wire({part}):"
    )
    match position:
        case "on the block":
            body = [f"        {row}", f"        {load(2)}"]
        case "first":
            body = [f"        {head}", f"            {row}", f"            {load(2)}"]
        case "later":
            body = [f"        {head}", f"            {load(2)}", f"            {row}"]
        case _:
            body = [f"        {head}", f"            {row}"]
    block = f"    with power({start}{ret}):\n" + "".join(line + "\n" for line in body)
    rows = before + block + after
    return drawing("".join(v for k, v in NAMES.items() if k in rows) + rows)


# ── Shapes that reviews found ─────────────────────────────────────────

# A line that starts at the name of a row that it stands in. The rows or the blocks between the
# two leave the row's line, so the line starts at the name and the row ends at it.
UNDER_OTHER_ROWS = {
    "a block from the row's name under another switch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no):\n"
        "                load(R1)\n"
        "                with power(X): load(R2)\n"
    ),
    "a block from the row's name under a block from another rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            load(R1)\n"
        "            with power(Q):\n"
        "                load(R3)\n"
        "                with power(X): load(R2)\n"
    ),
    "a block from the row's name under a switch in a block from it": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with power(X):\n"
        "                with wire(LS2.no):\n"
        "                    load(R1)\n"
        "                    with power(X): load(R2)\n"
    ),
    "a block from each of two names under another switch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no) as Y:\n"
        "                with wire(LS3.no):\n"
        "                    load(R1)\n"
        "                    with power(Y): load(R2)\n"
        "                    with power(X): load(R3)\n"
    ),
    "a block from a rail, the row's name and a rail under another switch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no):\n"
        "                load(R1)\n"
        "                with power(L1, X, N1): load(MTR1)\n"
    ),
    "a block from the row's name of three points under another breaker": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3:\n"
        "            with wire(CB2):\n"
        "                load(MTR1)\n"
        "                with power(T3): load(MTR2)\n"
    ),
    "the row's name in an or of a row under another switch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no):\n"
        "                with wire(Or(LS3.no, X)): load(R2)\n"
    ),
    "the row's name before a part in an or of a row in it": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no, Or(LS3.no, And(X, LS4.no))): load(R2)\n"
    ),
    # The terminal is on the row's own point. The wire of the block still starts at LS1.
    "a block from the row's name under a terminal on its point": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(TB[1]):\n"
        "                load(R1)\n"
        "                with power(X): load(R2)\n"
    ),
    "the row's name in an or after a terminal on its point": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(TB[1], Or(LS3.no, X)): load(R1)\n"
    ),
    "the row's name twice in an or that ends a row with a name": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(TB[1], Or(X, X)) as Y: ...\n"
        "    with power(Y, ret=N1): load(R1)\n"
    ),
    "the row's name beside another name of its point": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS3.no) as Y: load(R1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no, Or(Y, LS4.no)):\n"
        "                with wire(Or(X, Y)) as Z: ...\n"
        "    with power(Z, ret=N1): load(R2)\n"
    ),
    # The build rejects the breaker of three poles, so no wire after the `Or` shows the fault.
    "the row's name in an or before a part that the build rejects": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS3.no) as X: load(R1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as Y:\n"
        "            with wire(TB[1], Or(And(X, LS4.no), Y), CB1) as Z: ...\n"
        "    with power(Z, ret=N1): load(R2)\n"
    ),
    "a ret= that names a row with a body": (
        "    with power(N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no): load(R2)\n"
        "    with power(P, ret=X): load(R1)\n"
        "    R2.pin(Return, N1)\n"
    ),
}

# A block from the source of the line outside it, after a terminal on the same point. The wire of
# the block starts before the terminal, so the block goes on from no line.
PAST_A_TERMINAL = {
    "a block from the rail after a terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]):\n"
        "            load(R1)\n"
        "            with power(P): load(R2)\n"
    ),
    "a row from the rail after a terminal, and a block in it": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]):\n"
        "            load(R1)\n"
        "            with power(P):\n"
        "                with wire(LS1.no, TB[2]):\n"
        "                    with power(P): load(R2)\n"
    ),
    "a block from three rails after three terminals": (
        "    with power(L1, L2, L3):\n"
        "        with wire(TB[1, 2, 3]):\n"
        "            load(MTR1)\n"
        "            with power(L1, L2, L3): load(MTR2)\n"
    ),
    "a block from another rail after a terminal on it": (
        "    with power(P, ret=N1):\n"
        "        load(R1)\n"
        "        with power(Q):\n"
        "            with wire(TB[1]):\n"
        "                load(R2)\n"
        "                with power(Q): load(R3)\n"
    ),
    "a block from a supply output after a terminal": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(DC, ret=DC0):\n"
        "        with wire(TB[1]):\n"
        "            load(R1)\n"
        "            with power(DC): load(R2)\n"
    ),
    "a block from a pin after a terminal on its point": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            with wire(TB[1]):\n"
        "                load(R1)\n"
        '                with power(LS1["14"]): load(R2)\n'
    ),
    "an input on a ZIPLink from the rail after a terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]):\n"
        "            load(R1)\n"
        "            with power(P): sense(PLC1.x[1])\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1")
    ),
}

# Drawings where a line starts at a pin, a terminal or a name of a row around it, and the page
# drew it through a part, drew it nowhere, or printed names in vain. Each lists the names that
# the page prints.
LINE_STARTS: dict[str, tuple[str, list[str]]] = {
    "a block from a pin left of an or, first in the row of a terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            with wire(Or(LS2.no, LS3.no)):\n"
        "                with wire(TB[1]):\n"
        '                    with power(LS1["14"]): load(R1)\n'
        "                    load(R2)\n",
        ["P"],
    ),
    "a block from three pins left of an or, first in the row of three terminals": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1):\n"
        "            with wire(Or(CB2, CB3)):\n"
        "                with wire(TB[1, 2, 3]):\n"
        '                    with power(CB1["2"], CB1["4"], CB1["6"]): load(MTR1)\n'
        "                    load(MTR2)\n",
        ["L1", "L2", "L3"],
    ),
    "a block from each of two names with a terminal between": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(TB[1]) as Y:\n"
        "                load(R1)\n"
        "                with power(Y):\n"
        "                    load(R2)\n"
        "                    with power(X): load(R3)\n",
        ["P", "X", "X"],
    ),
    "a block from a pin in a block from a name after a terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            with wire(TB[1]) as Y:\n"
        "                with power(Y):\n"
        "                    load(R1)\n"
        '                    with power(LS1["14"]): load(R2)\n',
        ["P"],
    ),
    "a block from the rail in a block from a name after a terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]) as X:\n"
        "            load(R1)\n"
        "            with power(X):\n"
        "                load(R2)\n"
        "                with power(P): load(R3)\n",
        ["P", "P"],
    ),
    "a switch after the name of a terminal, in an or after a second one": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]) as X:\n"
        "            with wire(TB[2]):\n"
        "                with wire(Or(And(X, LS1.no), LS2.no), Or(LS3.no, LS4.no)): load(R1)\n",
        ["P", "X", "X"],
    ),
    "a row in the row of the same name, whose header starts from the outer row": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS6.no, Or(And(X, LS5.no), LS7.no)) as X:\n"
        "                with wire(Or(And(X, LS8.no), LS9.no)): load(R6)\n",
        ["P", "X", "X", "X"],
    ),
}

# A block from the name of a row that it stands in. The wire of the block starts at a screw that
# the line leaves, or at a terminal that the line can start at. So the page prints no name.
ON_THE_LINE = {
    "a block in the row of an output of a CPU on a ZIPLink": (
        "    with power(P, ret=N1):\n"
        "        with wire(PLC1.y[1]) as X:\n"
        "            load(R1)\n"
        "            with power(X): load(R2)\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 V1 Y1")
    ),
    "a block in the row of an output of a card on a ZIPLink": (
        "    with power(P, ret=N1):\n"
        "        with wire(DO1.y[1]) as X:\n"
        "            load(R1)\n"
        "            with power(X): load(R2)\n"
        '    DO1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "") + spare("DO1", DO1_PINS, "V1 C1 1")
    ),
    "a block from a row that ends at a terminal, after a second one": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no, TB[1]) as X:\n"
        "            with wire(TB[2]):\n"
        "                load(R1)\n"
        "                with power(X): load(R2)\n"
    ),
    "a block from the name of a terminal, after a second one": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]) as X:\n"
        "            with wire(TB[2]):\n"
        "                load(R1)\n"
        "                with power(X): load(R2)\n"
    ),
    "a block from the name of a terminal on a supply output, after a second one": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(DC, ret=DC0):\n"
        "        with wire(TB[1]) as X:\n"
        "            with wire(TB[2]):\n"
        "                load(R1)\n"
        "                with power(X): load(R2)\n"
    ),
    "a block from the names of three terminals, after three more": (
        "    with power(L1, L2, L3):\n"
        "        with wire(TB[1, 2, 3]) as (A, B, C):\n"
        "            with wire(TB[4, 5, 6]):\n"
        "                load(MTR1)\n"
        "                with power(A, B, C): load(MTR2)\n"
    ),
    "an input on a ZIPLink from the name of a terminal, after a second one": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1]) as X:\n"
        "            with wire(TB[2]):\n"
        "                load(R1)\n"
        "                with power(X): sense(PLC1.x[1])\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1")
    ),
}

SHAPES = {
    # An odd return runs through contacts past the load.
    "odd return to a terminal": (
        "    with power(P):\n        with wire(LS1.no): load(R1)\n    R1.pin(Return, And(LS2.no, N1))\n"
    ),
    "odd return to the right rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no): load(R2)\n"
        "        load(R1)\n"
        "        with wire(LS4.no): load(R3)\n"
        "    R1.pin(Return, And(LS2.no, LS3.no, N1))\n"
    ),
    # The Return pin of a 3-wire prox lands on ret= and draws as a stub.
    "prox under ret": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX1): load(R1)\n"
        "        with wire(LS1.no, PX2): load(R2)\n"
    ),
    # Its pins print by color or by connector pin, as `Style.labels.leads` says.
    "prox on a cordset": "    with power(P, ret=N1):\n        with wire(PX3): load(R1)\n",
    # A load of a contact leaves the output lead BK with no wire. BK is the lead of a pin of
    # the sensor, so the note of the cordset's spare leads leaves it out.
    "prox on a cordset into a contact, its output lead with no wire": (
        "    with power(P, ret=N1):\n        with wire(PX3): load(R1.contact)\n"
    ),
    # A field cable's cores in one capsule, so that a move of its marking shows in
    # `unbroken_pages.json`.
    "four cores of a field cable on rows that follow each other": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[1], W1.BK): load(R1)\n"
        "        with wire(TB[2], W1.WH): load(R2)\n"
        "        with wire(TB[3], W1.RD): load(R3)\n"
        "        with wire(TB[4], W1.GN): load(R4)\n"
    ),
    # The sensor has a pin on each lead of the cordset, so it prints no note.
    "prox with two outputs on a cordset": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX4.contact[1]): load(R1)\n"
        "        with wire(PX4.contact[2]): load(R2)\n"
    ),
    "prox on an extension in a receptacle": (
        "    with power(P, ret=N1):\n        with wire(LS1.no, PX5): load(R1)\n"
    ),
    "prox on a cordset with a tag": (
        "    with power(P, ret=N1):\n        with wire(PX6): load(R1)\n"
    ),
    "proxes on tagged extensions, one with a tagged cordset": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX7): load(R1)\n"
        "        with wire(PX8): load(R2)\n"
    ),
    "prox on a cordset with a tag into a CPU on a ZIPLink": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX6): sense(PLC1.x[1])\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1")
    ),
    "inputs and outputs of a CPU on a ZIPLink, the outputs from one V1": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no): sense(PLC1.x[1])\n"
        "        with wire(PLC1.y[1]): load(R1)\n"
        "        with wire(PLC1.y[2]): load(R2)\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1 V1 Y1 Y2")
    ),
    "outputs of a card on a ZIPLink from one V1": (
        "    with power(P, ret=N1):\n"
        "        with wire(DO1.y[1]): load(R1)\n"
        "        with wire(DO1.y[2]): load(R2)\n"
        '    DO1.pin("C1", N1)\n'
        + spare("PLC1", PLC1_PINS, "")
        + spare("DO1", DO1_PINS, "V1 C1 1 2")
    ),
    "two outputs of a prox on a cordset into inputs on a ZIPLink": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX4.contact[1]): sense(PLC1.x[1])\n"
        "        with wire(PX4.contact[2]): sense(PLC1.x[2])\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1 X2")
    ),
    # A row names the module's terminal that an output's wire lands on. The build reports the
    # terminal as full, and the page still draws each wire whole.
    "an output on a ZIPLink and a row from its module terminal": (
        "    with power(P, ret=N1):\n"
        "        with wire(PLC1.y[1]): load(R1)\n"
        "        with wire(ZL1.Y1): load(R2)\n" + spare("PLC1", PLC1_PINS, "V1 Y1")
    ),
    # A row draws the wire at the terminal of a free pin. The pin's line names the wire's point
    # and draws no wire.
    "a row from a limit switch to a ZIPLink's terminal beside the free pins": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no): sense(PLC1.x[1])\n"
        "        with wire(LS2.no, ZL1.X2): load(R1)\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1 X2")
    ),
    # Only the free pin draws the wire from the row, whose line ends at the name of its point.
    "a row that only names its point, for a free pin of a ZIPLink": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no): sense(PLC1.x[1])\n"
        "        with wire(LS2.no) as A: ...\n"
        '    PLC1.pin("C1", N1).pin("X2", A)\n' + spare("PLC1", PLC1_PINS, "C1 X1 X2")
    ),
    # Only the return of a block uses the name.
    "a row that only names its point, for the return of a block": (
        "    with power(N1):\n"
        "        with wire(LS2.no) as A: ...\n"
        "    with power(P, ret=A):\n"
        "        with wire(LS1.no): load(R1)\n"
    ),
    # The row just fits on a sheet. With one switch more, a cut puts the module's terminals on one
    # page and the cores on the next (`tests/test_cable_drawing.py`).
    "a row of twelve limit switches into an input on a ZIPLink": (
        "    with power(P, ret=N1):\n"
        f"        with wire({', '.join(f'LS{n}.no' for n in range(1, 13))}): sense(PLC1.x[1])\n"
        '    PLC1.pin("C1", N1)\n' + spare("PLC1", PLC1_PINS, "C1 X1")
    ),
    "prox under no ret": (
        "    with power(P):\n        with wire(PX1): load(R1)\n    PX1.pin(Return, N2)\n"
        "    R1.pin(Return, N2)\n"
    ),
    "nested or in a block with ret, nested ret block with or": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1.no, And(LS2.no, Or(LS3.no, LS4.no)))) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N2):\n"
        "                with wire(Or(LS5.no, LS6.no)): load(R2)\n"
        "                load(R5)\n"
        "            load(R3)\n"
        "        load(R4)\n"
    ),
    "three nested rets": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N2):\n"
        "                with wire(LS2.no) as Y:\n"
        "                    load(R2)\n"
        "                    with power(Y, ret=N3):\n"
        "                        load(R3)\n"
        "                    load(R5)\n"
        "            load(R6)\n"
        "        load(R4)\n"
    ),
    "multi-line or then rows": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1):\n"
        "            with wire(Or(CB2, CB3)): load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "multi-line or in a header with a body of two": (
        "    with power(L1, L2, L3):\n"
        "        with wire(Or(CB2, CB3)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "wide part then narrow part then or": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1, LS1.no):\n"
        "            with wire(Or(CB2, CB3)): load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "one-line or after a three-line part": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1, Or(LS1.no, LS2.no)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "off-page end inside a nested block": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with power(X):\n"
        "                with wire(LS2.no) as Y: ...\n"
        "                with wire(LS3.no): load(R1)\n"
        "            load(R2)\n"
        "    with power(Y, ret=N1):\n"
        "        load(R3)\n"
    ),
    "block from a supply output and terminals": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power(DC, TB[1], TB[2]):\n"
        "        with wire(LS1.no, LS2.no): load(R1)\n"
        "        with wire(LS3.no): load(R2)\n"
    ),
    "block from terminals and a supply output": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power((TB[1], TB[2]), DC, ret=DC0):\n"
        "        with wire(LS1.no): load(R1)\n"
        "        load(R2)\n"
    ),
    "deep nesting": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as A:\n"
        "            with power(A):\n"
        "                with wire(LS2.no) as B:\n"
        "                    with power(B):\n"
        "                        with wire(LS3.no) as C:\n"
        "                            with power(C):\n"
        "                                with wire(Or(LS4.no, LS5.no)): load(R1)\n"
        "                                load(R2)\n"
        "                            load(R3)\n"
        "                    load(R4)\n"
        "            load(R5)\n"
    ),
    "or of names in the body": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS2.no) as Y: load(R3)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3.no):\n"
        "            with wire(Or(X, Y)): load(R1)\n"
        "            load(R4)\n"
    ),
    "or with a named branch and rows": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(Or(LS3.no, X, LS4.no)):\n"
        "            load(R1)\n"
        "            load(R4)\n"
    ),
    "nested ret same as outer": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N1):\n"
        "                load(R2)\n"
        "        load(R4)\n"
    ),
    "terminal column, first body item a nested block": (
        "    with power(P):\n"
        "        with wire(LS1.no): feed(TB[1])\n"
        "    with power(TB[1], ret=N1):\n"
        "        with power(TB[1]):\n"
        "            load(R1)\n"
        "        load(R2)\n"
    ),
    "terminal column, nested block from a row": (
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power(TB[1], TB[2]):\n"
        "        with wire(LS1.no) as X:\n"
        "            with power(X, ret=N1):\n"
        "                load(R1)\n"
        "            load(R2)\n"
        "        with wire(LS2.no): load(R3)\n"
    ),
    "or whose first branch is a block-starting row": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with power(X):\n"
        "                with wire(Or(LS2.no, LS3.no)):\n"
        "                    load(R1)\n"
        "                    load(R2)\n"
        "            with wire(Or(LS4.no, LS5.no)): load(R3)\n"
        "            load(R4)\n"
    ),
    "inner or with a named branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(Or(LS3.no, And(LS4.no, Or(X, LS5.no)))): load(R1)\n"
    ),
    "a name of several points as a nested source": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3:\n"
        "            with power(T3):\n"
        "                with wire(CB2): load(MTR1)\n"
        "                load(MTR2)\n"
        "            load(MTR3)\n"
    ),
    "or of names of several points": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(CB2) as T4: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(Or(T3, T4), CB3): load(MTR1)\n"
    ),
    "two rows of an or, each with a ret= block": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1.no, LS2.no)) as X:\n"
        "            with power(X, ret=N2):\n"
        "                load(R1)\n"
        "            with power(X, ret=N3):\n"
        "                load(R2)\n"
        "            load(R3)\n"
    ),
    "first body item an or with a named branch, and rows": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3.no):\n"
        "            with wire(Or(LS4.no, X)): load(R1)\n"
        "            load(R4)\n"
    ),
    "or of a name of three points and a breaker": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(Or(CB2, T3), CB3): load(MTR1)\n"
    ),
    "a name of three points in a header": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(T3, CB3): load(MTR1)\n"
    ),
    "terminals and a supply, rows of three lines": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power((TB[1], TB[2]), DC):\n"
        "        with wire(CB1): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "a supply and terminals, rows of three lines": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power(DC, TB[1], TB[2]):\n"
        "        with wire(CB1): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "multi-line or from terminals": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1): feed(TB[1, 2, 3])\n"
        "    with power(TB[1, 2, 3]):\n"
        "        with wire(Or(CB2, CB3)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "multi-line or from screws": (
        "    with power(L1, L2, L3):\n"
        "        feed(CB1)\n"
        '    with power(CB1["2", "4", "6"]):\n'
        "        with wire(Or(CB2, CB3)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "off-page end inside a nested ret= block": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with power(X, ret=N2):\n"
        "                with wire(Or(LS2.no, LS3.no)) as Y: ...\n"
        "                load(R1)\n"
        "            load(R2)\n"
        "        load(R3)\n"
        "    with power(Y, ret=N1):\n"
        "        load(R4)\n"
    ),
    "or after a group of three terminals": (
        "    with power(L1, L2, L3):\n        with wire(TB[4, 5, 6], Or(CB2, CB3)): load(MTR1)\n"
    ),
    "or after a group of two terminals, relays": (
        "    with power(L1, L2):\n        with wire(CB4, TB[4, 5], Or(CB4, CB4)): load(MTR1)\n"
    ),
    "row of a group of three terminals, first body item an or": (
        "    with power(L1, L2, L3):\n"
        "        with wire(TB[4, 5, 6]):\n"
        "            with wire(Or(CB2, CB3)): load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "or after one terminal": (
        "    with power(P, ret=N1):\n        with wire(LS1.no, TB[4], Or(LS2.no, LS3.no)): load(R1)\n"
    ),
    "or of names, first body item, no sibling": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS2.no) as Y: load(R3)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3.no):\n"
        "            with wire(Or(X, Y)): load(R1)\n"
    ),
    "or after an or": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1.no, LS2.no)):\n"
        "            with wire(Or(LS3.no, LS4.no)): load(R1)\n"
        "            load(R2)\n"
    ),
    "a row of an or with a named branch inside a block with ret=": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3.no):\n"
        "            with wire(Or(LS4.no, X)): load(R1)\n"
        "        load(R4)\n"
    ),
    "a nested block whose row has an or with a named branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3.no) as Y:\n"
        "            with power(Y):\n"
        "                with wire(Or(LS4.no, X)): load(R1)\n"
        "        load(R4)\n"
    ),
    "an or of a part and a name of three points": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1.no, T3)): load(R1)\n"
        "        load(R2)\n"
    ),
    "an or of a three-pole part and a one-line part, from a name of three points": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(T3, ret=N1):\n"
        "        with wire(Or(CB2, LS1.no)): load(MTR1)\n"
        "        load(R1)\n"
    ),
    "an or in an and in an or with a name of three points, then a part": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(Or(CB2, And(T3, Or(CB5, CB6))), CB7): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "an or of a name and a three-pole part, on one line": (
        NAMES["X2"] + "    with power(P, ret=N1):\n        with wire(Or(X2, CB2)): load(R1)\n"
    ),
    "an or of a name and a three-pole part, on three lines": (
        NAMES["X2"] + "    with power(L1, L2, L3):\n"
        "        with wire(Or(X2, CB2)): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "an or of a name and a three-pole part, on three lines, named": (
        NAMES["X2"] + "    with power(L1, L2, L3):\n"
        "        with wire(Or(X2, CB2)) as Z: ...\n"
        "    with power(Z):\n"
        "        load(MTR1)\n"
    ),
    "an or of a name of three points and a one-line part": (
        NAMES["T4"] + "    with power(L1, L2, L3):\n"
        "        with wire(Or(T4, LS4.no)): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "an or of a name of three points and an and of one-line parts": (
        NAMES["T4"] + "    with power(L1, L2, L3):\n"
        "        with wire(Or(T4, And(LS4.no, LS5.no))): load(MTR1)\n"
    ),
    "an or of a name of one point and a three-pole part, from a name of three points": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as Z: ...\n"
        "    with power(L1, L2, L3):\n"
        "        with wire(CB2) as Z2: ...\n"
        "    with power(Z2):\n"
        "        with wire(Or(Z, CB3)) as Z3: ...\n"
        "    with power(Z3):\n"
        "        load(MTR1)\n"
        "    with power(Z, ret=N1):\n"
        "        load(R1)\n"
    ),
    "an or of names after a terminal": (
        NAMES["X2"]
        + NAMES["X3"]
        + "    with power(P, ret=N1):\n        with wire(TB[1], Or(X2, X3)): load(R1)\n"
    ),
    "an or of an and of names and a name, after a terminal": (
        NAMES["X2"]
        + NAMES["X3"]
        + "    with power(P, ret=N1):\n        with wire(LS7.no) as X7: load(R7)\n"
        + "    with power(P, ret=N1):\n"
        "        with wire(TB[1], Or(And(X2, Or(X3, LS3.no)), X7)) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R1)\n"
    ),
    # The outer `Or` leaves the branch of the inner one out, so no join is on its terminals.
    "an or of terminals in a bypassing branch": (
        "    with power(P, ret=N1):\n        with wire(Or(LS1.no, Or(TB[1], TB[2])), LS3.no): load(R1)\n"
    ),
    "an or of terminal groups in a branch dropped for its line count": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no, Or(LS2.no, And(CB3, Or(TB[1, 2, 3], TB[4, 5, 6])))): load(R1)\n"
    ),
    "an or of terminals in an or of terminals in a bypassing branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1.no, Or(TB[1], Or(TB[2], TB[3]))), LS3.no): load(R1)\n"
    ),
    # Hypothesis found the drawings from here on.
    # The stub from TB[1] is the only line at its join, and no line goes on from the join.
    "one stub at a join, then a name on its point and a part of three lines": (
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(And(Or(X1, And(LS2.no, LS3.no)), TB[1]), CB1), X1, CB2) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R2)\n"
    ),
    # The row brings one line and its block has three. The other two lines drop from the
    # rails, and the three terminals of the first body item start on those rails too.
    "a row of one line in a block of three, then a row of three terminals": (
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1):\n        load(MTR1)\n"
        "    with power(T1):\n"
        "        with wire(LS1.no):\n"
        "            with wire(TB[1, 2, 3]) as Z2: ...\n"
        "            load(MTR2)\n"
        "    with power(Z2): load(MTR3)\n"
    ),
    # The build names the wire LS1:14>LS2:14 at the joins of X2 and X1 in the inner `Or`. The
    # join of X1 stands below the join of X2, and no line of the wire runs between the two.
    "one wire at two joins of an or of names in an or": (
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
        + NAMES["X2"]
        + "    with power(P, ret=N1):\n"
        "        with wire(Or(X1, And(Or(X2, X1), Or(X2, X1)))) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R3)\n"
    ),
    # The body of the row is a block from T1, so no line goes on from the join of the `Or`.
    "an or whose line goes on to no part, before a block from another point": (
        "    with power(L1, L2, L3):\n        with wire(CB3) as T1: ...\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(And(LS5.no, TB[1]), TB[2])):\n"
        "            with power(T1): load(MTR1)\n"
    ),
    **UNDER_OTHER_ROWS,
    **PAST_A_TERMINAL,
    **{name: rows for name, (rows, _) in LINE_STARTS.items()},
    **ON_THE_LINE,
}


# Drawings of several sheets. One sheet draws each thing that stands once for a cable or a device:
# a free pin of a ZIPLink cable, the spares of a field cable and the note of a cordset.
# A wire at a free pin's terminal does not say which sheet that is.
_FIRST = '    with power(P, ret=N1):\n        with wire(LS1.no): sense(PLC1.x[1])\n    PLC1.pin("C1", N1)\n'
_NEXT = 'with Sheet("T"):\n    with power(P, ret=N1):\n'
_TWO_INPUTS = spare("PLC1", PLC1_PINS, "C1 X1 X2")
SHEETS = {
    "a field cable to a ZIPLink's terminal, a sheet after the free pins": (
        _FIRST
        + _NEXT
        + "        with wire(TB[1], W1.BK, LS2.no, W1.WH, ZL1.X2): load(R1)\n"
        + _TWO_INPUTS
    ),
    "a field cable to a pinned input, a sheet after the free pins": (
        _FIRST
        + _NEXT
        + "        with wire(TB[1], W1.BK, LS2.no, W1.WH) as A: load(R1)\n"
        + '    PLC1.pin("X2", A)\n'
        + _TWO_INPUTS
    ),
    # The first sheet reaches the cable and draws no core of it that spares can stand under.
    "a load's return on a field cable, a sheet before the cable's rows": (
        "    with power(P):\n"
        "        with wire(LS1.no): load(R1)\n"
        "    R1.pin(Return, W1.BK)\n"
        + _NEXT
        + "        with wire(LS2.no, W1.WH, TB[1]): load(R2)\n"
        + "        with wire(LS3.no, W1.BK, TB[2]): load(R3)\n"
    ),
    "a block from a core of a field cable, a sheet before the cable's rows": (
        "    with power(W1.BK, ret=N1):\n"
        "        with wire(LS1.no): load(R1)\n"
        + _NEXT
        + "        with wire(LS2.no, W1.WH, TB[1]): load(R2)\n"
        + "        with wire(LS3.no, W1.BK, TB[2]): load(R3)\n"
    ),
    "a cordset to a ZIPLink's terminal, a sheet after the free pins": (
        _FIRST + _NEXT + "        with wire(PX3, ZL1.X2): load(R1)\n" + _TWO_INPUTS
    ),
    "a cordset to a pinned input, a sheet after the free pins": (
        _FIRST
        + _NEXT
        + "        with wire(PX3) as A: load(R1)\n"
        + '    PLC1.pin("X2", A)\n'
        + _TWO_INPUTS
    ),
    "a limit switch to a ZIPLink's terminal, a sheet after the free pins": (
        _FIRST + _NEXT + "        with wire(LS2.no, ZL1.X2): load(R1)\n" + _TWO_INPUTS
    ),
    "a row that only names its point, a sheet after the free pin of a ZIPLink": (
        _FIRST
        + _NEXT
        + "        with wire(LS2.no) as A: ...\n"
        + '    PLC1.pin("X2", A)\n'
        + _TWO_INPUTS
    ),
    "a ret= that names a row with a body on another sheet": (
        "    with power(N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no): load(R2)\n"
        "    R2.pin(Return, N1)\n" + 'with Sheet("T"):\n' + "    with power(P, ret=X): load(R1)\n"
    ),
    "a ZIPLink with rows on three sheets": (
        _FIRST
        + _NEXT
        + "        with wire(LS2.no): sense(PLC1.x[2])\n"
        + _NEXT.replace('"T"', '"U"')
        + "        with wire(PLC1.y[1]): load(R1)\n"
        + "        with wire(PLC1.y[2]): load(R2)\n"
        + spare("PLC1", PLC1_PINS, "C1 X1 X2 V1 Y1 Y2")
    ),
    "prox on a cordset with a tag into two loads and a second sheet": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no, PX6) as A:\n"
        "            load(R1)\n"
        "            load(R2)\n"
        'with Sheet("T"):\n'
        "    with power(A, ret=N1):\n"
        "        with wire(LS2.no): load(R3)\n"
    ),
}

# The cut of this sheet asks for an arrow at X1, X2 and X3. The arrows make the wires longer than
# they are on the sheet as it is first composed. In the `iec` preset the arrows of Z1 and Z2 on
# page 2.1 stand in one zone, and each name refers to its own.
ARROWS_IN_ONE_ZONE = (
    "    with power(P, ret=N1):\n        with wire(LS2.no) as X1: load(R1)\n"
    "    with power(P, ret=N1):\n        with wire(LS3.no) as X2: load(R2)\n"
    "    with power(P, ret=N1):\n        with wire(LS4.no) as X3: load(R3)\n"
    "    with power(P, ret=N1):\n"
    "        with wire(LS1.no, Or(X1, And(X1, R1.contact)), Or(X2, X1, X3)) as Z1:\n"
    "            with power(Z1):\n"
    "                with wire(Or(And(LS5.no, R2.contact), Z1, Z1), R3.contact) as Z2:\n"
    "                    with power(Z1): load(R4)\n"
    "        load(R6)\n"
    "        load(R7)\n"
    "    with power(Z2, ret=N1): load(R5)\n"
)
SHAPES |= {
    "arrows that a cut asks for, two of them in one zone": ARROWS_IN_ONE_ZONE,
    # The build rejects this drawing, because Z1 ends at no pin of its own.
    "an as name after an Or of two names, at no pin": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS3.no) as X1: load(R1)\n"
        "        with wire(LS4.no) as X2: load(R3)\n"
        "        with wire(LS1.no, LS2.no, Or(X1, X1)) as Z1:\n"
        "            with wire(Or(And(Z1, Or(X2, Z1)), Z1)) as Z2:\n"
        "                load(R4)\n"
    ),
}


def _cases() -> list[object]:
    cases: list[object] = []
    rows = {k: drawing(v) for k, v in (SHAPES | SHEETS).items()}
    fixed = PINNED | GROUND_ROWS | WINDOWS | JOINED_ROWS | INTERLOCKED
    texts = {**generated(), **rows, **fixed}
    for name, text in texts.items():
        marks = [] if usual(name) else [HYPOTHESIS]
        cases.append(pytest.param(text, id=name, marks=marks))
    return cases


@pytest.mark.parametrize("text", _cases())
def test_the_shape_draws_as_a_package_that_checks_clean(text: str) -> None:
    check_grid(text)


# The build rejects this drawing, because the row of the long name has no part. So the name ends at
# PWS1:+ itself, and the cut asks for an arrow there. The name PWS1 / 24vdc stands for the pin too,
# on the page of PWS1, and cites no arrow. With the arrow, the sheet fits on one page.
NAME_ON_AN_OUTPUT = (
    "    with power(L1, L2, L3): load(PWS1)\n"
    "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
    "    with power(P, ret=N1):\n        with wire(LS2.no) as X2: load(R3)\n"
    "    with power(DC, ret=DC0):\n        with wire(Or(X1, X1)) as Z1: ...\n"
    "    with power(DC, ret=DC0):\n        with wire(X2) as Z2_CALL_FOR_HEAT: ...\n"
    "    with power(Z1, ret=N1): load(R2)\n"
    "    with power(Z2_CALL_FOR_HEAT, ret=N1): load(R4)\n"
)
# The same, with the block of the long name on the next page.
NAME_ON_AN_OUTPUT_TWO_PAGES = NAME_ON_AN_OUTPUT.replace(
    "Or(X1, X1)", "Or(X1, And(R1.contact, LS5.no))"
)


@pytest.mark.parametrize(
    "rows",
    [ARROWS_IN_ONE_ZONE, NAME_ON_AN_OUTPUT, NAME_ON_AN_OUTPUT_TWO_PAGES],
    ids=["two arrows in one zone", "an as name on a supply output", "its block on the next page"],
)
def test_the_arrows_of_a_cut_draw_in_the_iec_preset(rows: str) -> None:
    check_grid(drawing(rows), PRESETS["iec"])


def test_a_stub_to_the_bank_of_ret_draws_in_the_iec_preset_too() -> None:
    # No line reaches the rail of the bank, so the iec preset draws no name for it. The stub of
    # the sensor's 0 V lead names the terminal of the bank that its wire lands on.
    check_grid(
        PINNED["a sensor's 0 V lead that no row draws, to the bank of ret=, issue 275"],
        PRESETS["iec"],
    )


# A text right of an end column, beside the right rail of a block with `ret=`. Each drawing
# has a row after the text's row, so that the rail runs down past the text.
BESIDE_THE_RAIL = {
    "the name at an arrow": (
        "",
        "    R3 = ControlRelay('R3').spare('contact')\n",
        "    with power(P, ret=N1):\n"
        "        load(R1)\n"
        "        with wire(LS1.no) as {word}: ...\n"
        "        load(R2)\n"
        "    with power({word}, ret=N1): load(R3)\n",
    ),
    "a motor's description": (
        "",
        "    MTR1 = Motor('MTR1', '{word}').pin(Earth, PE)\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            load(R1)\n"
        "            with power(L1, L2, L3): load(MTR1)\n"
        "            load(R2)\n",
    ),
    "the rail's name at an earth mark": (
        "{word} = Rail.earth('{word}')\n",
        "    MTR1 = Motor('MTR1').pin(Earth, {word})\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            load(R1)\n"
        "            with power(L1, L2, L3): load(MTR1)\n"
        "            load(R2)\n",
    ),
    "a bracket's name": (
        "",
        "    CB1 = Breaker('CB1', poles=3)\n    MTR1 = Motor('MTR1').pin(Earth, PE)\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no):\n"
        "            load(R1)\n"
        "            with power(L1, L2, L3):\n"
        "                with wire(CB1) as {word}: ...\n"
        "            load(R2)\n"
        "    with power({word}): load(MTR1)\n",
    ),
}


@pytest.mark.parametrize("kind", BESIDE_THE_RAIL)
@pytest.mark.parametrize("length", range(1, 25))
def test_a_text_right_of_an_end_column_stays_clear_of_the_right_rail(
    kind: str, length: int
) -> None:
    # The end column is on the grid, and the rail is on the grid at a zone line. A text of each width
    # puts the column at another place between two grid lines.
    rails, devices, rows = BESIDE_THE_RAIL[kind]
    word = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:length]
    text = RAILS + rails + 'with Location("Main"):\n    LS1 = LimitSwitch("LS1")\n'
    text += "".join(f"    R{n} = ControlRelay('R{n}').spare('contact')\n" for n in (1, 2))
    text += devices + 'with Sheet("S"):\n' + rows
    text = text.replace("{word}", word)
    assert not [f for f in ferrule.build(_record(text)).findings if f.level == "error"]
    check_grid(text)


def test_the_right_rail_past_a_row_too_long_for_the_sheet_stands_clear_of_the_pin_name() -> None:
    # The rail of such a row stands past the frame, a short way right of the coil. The
    # row after it makes the rail run down past the name of the coil's pin, "A2".
    text = RAILS + 'with Location("Main"):\n'
    text += '    S = [LimitSwitch(f"LS{n}").no for n in range(1, 21)]\n'
    text += "".join(f"    R{n} = ControlRelay('R{n}').spare('contact')\n" for n in (1, 2))
    text += 'with Sheet("S"):\n    with power(P, ret=N1):\n'
    text += "        with wire(*S):\n            load(R1)\n        load(R2)\n"
    assert not [f for f in ferrule.build(_record(text)).findings if f.level == "error"]
    check_grid(text)


# Hypothesis composed this drawing. Its build has errors: the header `wire(T1)` names a point,
# and CB1's outputs are open. The build still has the wires L1, L2 and L3 to MTR1 and MTR2.
# An earlier layout joined Z1 to L1 alone, so no drawn path reached V and W of either motor.
LOAD_AFTER_A_BLOCK_FROM_ITS_NAME = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(T1) as Z1:
            with power(Z1):
                load(MTR1)
            load(MTR2)
"""


def test_a_block_from_the_name_of_a_row_that_names_a_point_draws_every_wire() -> None:
    check_grid(LOAD_AFTER_A_BLOCK_FROM_ITS_NAME)


def _record(text: str) -> ferrule.RecordedProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.record(path)


# How many composed drawings the usual run draws. They are the same on every run.
BOUNDED = 150
# How many composed drawings `make test-hypothesis` draws. The test is split into
# SHARDS tests of MANY // SHARDS each, so that the workers can run them at the same time.
MANY = 2000
SHARDS = 6
# A composed drawing takes long to make, and that is no fault of the strategy.
SLOW = [HealthCheck.too_slow, HealthCheck.data_too_large]


# The errors of a package that a drawing may have: a row or a block taller than a page. The cut
# measures each one on the grid and the page still draws.
TOO_TALL = ("row-not-drawn", "block-too-tall")


def slanted(placed: Placed) -> list[tuple[int, int]]:
    """Return the track and the column of each cell of *placed* that draws a line that is neither level nor upright.

    A line of a glyph runs from the side of its cell to a pin of its
    symbol. The line slants when the placement puts the track of the cell
    off the line of the pin. A link of a `chain()` slants on purpose (`Cell.slant`).
    """
    cells = placed.grid.cells
    return [at for box, _, at in wires(placed) if min(box.w, box.h) > 1e-6 and not cells[at].slant]


def check_grid(text: str, style: Style = STYLE, *, always: bool = True) -> None:
    """Draw *text* as a package in *style* and assert everything that must hold of its pages.

    The pages of each sheet print as n, n.1, n.2 and so on, in order. The
    pages of each sheet join the pins of the build and no other pins
    (`check_pages`), and they draw every wire of the sheet (`undrawn`).
    The legs of each page, the ones that the cut copies onto its arrows
    and names too, hold what `tests/stamps.py` says (`leg_faults`).
    The pages of a sheet draw a pin of a block device no more often than
    wires run into it (`drawn_twice`). Each wire into a shared pin is
    drawn by the topmost line that brings it in, and by no other line
    (`shared_faults`). The parts of a block device on rows that follow
    each other on the sheet are one span, in one column, and no line
    enters a span from above or below (`span_faults`, `unspanned`).
    The cores of a cable on rows that follow each other
    are one capsule, and each spare core of a cable stands once, on a
    track where no line runs (`uncabled`, `spare_faults`, `spares_once`).
    The cores of the pre-made cables of a pin stand next
    to it on its line, and the pages hold what Sam ruled on pre-made
    cables (`premade_faults`, `premade_rules`). A span splits
    only where a page ends (`pieces`).
    When the build finds no error, each reference stands by the glyph
    that prints it (`astray`). No text of a page stands on a text or on
    ink where the page had room to keep them apart. Each line that a cell
    draws is level or upright (`slanted`). Each page draws, and
    with no error nothing on it reaches above the frame or into the
    title band. The references, the figures, the arrows of the page cuts
    and the earth marks pass the checks of `tests/page_checks.py`
    (`package_faults`). With *always* False, the references of a drawing that the build rejects
    go unchecked there. Also, each text of a slot prints (`silent_faults`).
    No chevron of a molded plug stands on other ink or on a text
    (`chevron_faults`).
    """
    built = ferrule.build(_record(text))
    found = package(built, style)
    wrong = [f for f in found.findings if f.level == "error" and f.code not in TOO_TALL]
    assert wrong == [], "\n".join(f.concise() for f in wrong)
    rejected = any(f.level == "error" for f in built.findings)
    clean = not rejected and not any(f.level == "error" for f in found.findings)
    for sheet in built.sheets:
        pages = [page for page in found.pages if page.number == sheet.number]
        labels = [page.label for page in pages]
        assert labels == [
            str(sheet.number),
            *(f"{sheet.number}.{n}" for n in range(1, len(labels))),
        ]
        if sheet.blocks:
            grids = [page.placed.grid for page in pages]
            # An arrow that a cut asks for takes room, so the wires of the sheet run farther.
            whole = composed(built, sheet, style, apart=grids[0].apart, crossed=grids[0].crossed)
            # `boxed()` adds an arrow at each pin that another sheet names, and `package()` draws that
            # build.
            assert unexpected(grids, boxed(built)[0], sheet) == []
            assert count_faults(grids, whole) == [], labels
            assert undrawn(grids, built, sheet) == [], labels
            assert shared_faults(grids, built, sheet) == [], labels
            assert drawn_twice(grids, built, sheet) == [], labels
            for each in grids:
                assert span_faults(each) == [], each.label
                assert spare_faults(each) == [], each.label
                assert leg_faults(each, built, whole) == [], each.label
            assert unspanned(whole, built, sheet, lambda name: spreads(name, style)) == []
            assert uncabled(whole, built) == []
            assert premade_faults(whole, built) == []
            assert pieces(grids, whole) == [], labels
    # The sheet "Devices" comes after those of the build, and it has no rows.
    numbers = [sheet.number for sheet in built.sheets]
    assert [*dict.fromkeys(page.number for page in found.pages)][: len(numbers)] == numbers
    every = [page.placed.grid for page in found.pages if page.number in numbers]
    # Only a wire that no row draws can be on no page. The findings of the package name it.
    lost = (
        {}
        if rejected
        else undrawn_ends(built, every, {f.device for page in found.pages for f in page.figures})
    )
    assert [wire.id for wire in built.wires if wire.id in lost and wire.sheet is not None] == []
    assert spares_once(every, built) == []
    assert premade_rules(every, built) == []
    for page in found.pages:
        # Where a reference stands on a drawing that the build rejects needs no rule.
        if not rejected:
            assert astray(page.placed) == [], page.label
        assert overlaps(page.placed) == [], page.label
        assert slanted(page.placed) == [], page.label
        scene = draw(built, page)
        assert scene.items, page.label
        if clean:
            assert oracle.outside_frame(scene) == [], page.label
    refer = always or not rejected
    assert page_checks.package_faults(built, found, style, references=refer) == []


def test_a_fixed_set_of_blocks_from_a_bank_draws_as_a_package_that_checks_clean() -> None:
    # The blocks from a bank sense inputs of a PLC and start rows from its outputs, so their
    # pages hold spans. Some run onto several pages.
    @settings(
        max_examples=20,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=SLOW,
    )
    @given(bank_blocks())
    def run(text: str) -> None:
        check_grid(text)

    run()


def test_a_fixed_set_of_composed_drawings_draws_as_a_package_that_checks_clean() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test.
    @settings(
        max_examples=BOUNDED,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=SLOW,
    )
    @given(drawings())
    def run(text: str) -> None:
        # The fixed set draws one drawing in 4 in the iec preset too, whose blocks have one rail
        # for each return. `make test-hypothesis` draws each one in both.
        seen.append(text)
        check_grid(text)
        if len(seen) % 4 == 0:
            check_grid(text, PRESETS["iec"])

    seen: list[str] = []

    run()


@pytest.mark.parametrize("style", [STYLE, PRESETS["iec"]], ids=["us", "iec"])
def test_an_or_of_three_lines_that_ends_at_terminals_draws_clean(style: Style) -> None:
    """The build leaves out the wires that join the branches at CB7 and CB9.

    The wire from TB:1 joins an end that the build keeps.
    """
    breakers = "\n".join(f'    CB{n} = Breaker("CB{n}", poles=3)' for n in range(2, 10))
    text = f"""\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
{breakers}
    MTR4 = Motor("MTR4").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB2) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB6) as T3: ...
    with power(L1, L2, L3):
        with wire(
            Or(And(T1, CB3), T2),
            Or(
                And(T1, Or(CB5, T3, T1)),
                And(T2, Or(CB7, And(CB8, CB9))),
                And(T2, TB[1, 2, 3]),
            ),
        ) as Z2: ...
    with power(Z2): load(MTR4)
"""
    check_grid(text, style, always=False)


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=SLOW)
@given(text=drawings())
def test_every_composed_drawing_draws_as_a_package_that_checks_clean(shard: int, text: str) -> None:
    # An error can put a name on the wrong point, and no rule says which references it then needs.
    check_grid(text, always=False)
    check_grid(text, PRESETS["iec"], always=False)


@pytest.mark.parametrize(
    ("items", "n"),
    [
        ("A=Bank([1, 2]), B=Bank([1, 2])", 2),
        ("A=Bank([1, 2, 3]), B=Bank([2, 3])", 4),
        ("A=Bank(2), B=Bank([1, 2, 3])", 2),
    ],
)
def test_a_bar_on_no_point_draws_as_a_package_that_checks_clean(items: str, n: int) -> None:
    # Bank B repeats markings of bank A, and the wires land on bank A. The build finds the
    # terminals that the wires use by their text, so it bars bank B's terminals too. Those are
    # on no point, and so is their bar (`BuiltWire.point`).
    text = loads(items, n)
    built = ferrule.build(_record(text))
    assert [w.kind for w in built.wires if w.point is None] == ["bar"]
    check_grid(text)


# The row starts at the name that its header uses in an `Or` in an `Or`. The name stands before the
# run of line that has the wire number, and reaches past the start of the run.
LONG_NAME_IN_NESTED_ORS = (
    "    with power(P, ret=N1):\n        with wire(LS1.no) as Z1_CALL_FOR_HEAT: load(R1)\n"
    "    with power(Z1_CALL_FOR_HEAT, ret=N1):\n"
    "        with wire(Or(Or(And(Z1_CALL_FOR_HEAT, LS5.no), LS2.no), LS6.no)): load(R2)\n"
)


def test_a_long_name_in_nested_ors_stands_clear_of_the_next_wire_number() -> None:
    check_grid(drawing(LONG_NAME_IN_NESTED_ORS))


# A supply output named like the coil pin R2:A1, on the point of that pin.
# The wire from PWS1:+ to the output's name and the wire from PWS1:+ to the pin print alike.
NAMED_LIKE_A_PIN = (
    "from ferrule import *\n"
    "from ferrule.hardware.generic import *\n"
    'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
    'PE = Rail.earth("PE")\n'
    'with Location("Main"):\n'
    '    PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE)\n'
    '    R1 = ControlRelay("R1").spare("contact")\n'
    '    R2 = ControlRelay("R2").spare("contact")\n'
    'DC, DC0 = PWS1.pos("R2:A1"), PWS1.neg("0vdc")\n'
    'with Sheet("S"):\n'
    "    with power(L1, L2, L3): load(PWS1)\n"
    "    with power(DC, ret=DC0): load(R1)\n"
    '    with power(PWS1["+"], ret=DC0): load(R2)\n'
)


def _data(items: Iterable[object], key: str) -> list[str]:
    """Return the value of each pair named *key* in the data of the groups in *items*, nested ones too."""
    found: list[str] = []
    for item in items:
        if isinstance(item, Group):
            found += [value for name, value in item.data if name == key]
            found += _data(item.items, key)
    return found


def test_a_supply_output_named_like_a_pin_keeps_its_wires_apart_from_the_pins() -> None:
    built = ferrule.build(_record(NAMED_LIKE_A_PIN))
    assert [f.code for f in built.findings] == ["name-colon", "lock-name"]
    to_name = WireId(PinId("PWS1", "+"), SupplyId("R2:A1"))
    to_pin = WireId(PinId("PWS1", "+"), PinId("R2", "A1"), nth=2)
    assert {to_name, to_pin} <= {w.id for w in built.wires}
    assert (str(to_name), str(to_pin)) == ("PWS1:+>R2:A1", "PWS1:+>R2:A1#2")
    drawn = [
        value for page in package(built).pages for value in _data(draw(built, page).items, "wire")
    ]
    assert {"PWS1:+>R2:A1", "PWS1:+>R2:A1#2"} <= set(drawn)
    check_grid(NAMED_LIKE_A_PIN)


def test_the_generator_makes_a_few_hundred_drawings() -> None:
    assert 200 <= len(generated()) <= 700
