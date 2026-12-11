"""Every shape of drawing that the generator below makes lays out with no short and no loose end.

The generator combines a block's source, an item of a row, the item's
place in the row's body and the number of lines. The named shapes below it
are drawings that reviews of the layout found wrong. After them come the
drawings of `pinned_shapes.py`, and drawings that Hypothesis composes from
the grammar in `random_shapes.py`. When the layout would draw a short, it
sets a block of the sheet aside (decisions #154). `check()` fails on any
block that is set aside, so that an outline never hides a bug in the layout
from these tests. It fails as well on a row taller than a sheet, which the
layout sets aside too (decisions #156). A sheet whose rows do not fit goes
on over extra pages, and `check()` checks each page, and that nothing on
it reaches above the frame or into the title band. `oracle.py` compares
each sheet with the points that
the built project has the pins on. A drawing with an error finding must
still lay out with no short, no false join and no false line, so that the
user sees the findings on the sheet.

The usual run lays out the generated drawings of `GENERATED_USUAL` and
every named drawing. `make test-hypothesis` lays out the other generated
drawings.

The composed drawings go through the grid, as every page that ferrule
writes does: `check_grid()` draws each one as a package
(`ferrule.grid.page`) and checks its pages. The usual run checks a fixed
set of composed drawings. `make test-hypothesis` checks many more, and
other ones on each run. When it finds a drawing that fails, add the
drawing to `SHAPES` under a name that says what is special about it.
"""

from __future__ import annotations

import itertools
import re
import tempfile
from pathlib import Path

import oracle
import pytest
import test_ladder as ladder
from anchored import astray
from crossed import HYPOTHESIS, covering
from hypothesis import HealthCheck, given, settings
from once import drawn_twice, pieces, shared_faults, span_faults, undrawn, unspanned
from pinned_shapes import PINNED
from random_shapes import drawings
from test_drawn import bank_blocks

import ferrule
from ferrule.grid.nets import check_pages
from ferrule.grid.page import draw, package
from ferrule.grid.place import overlaps
from ferrule.grid.sheet import composed
from ferrule.grid.symbol import boxed
from ferrule.ladder import draw_sheet
from ferrule.layout import SheetPlan, layout
from ferrule.scene import Scene
from ferrule.style import STYLE

RAILS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail("P"), Rail("Q"), Rail("N1"), Rail("N2"), Rail("N3")
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
"""

# The declaration of each device by its tag. A drawing declares only the devices that its rows
# use, so that it has no `device-unused` error.
DEVICES = {
    **{f"LS{n}": f'LimitSwitch("LS{n}")' for n in range(1, 9)},
    **{f"R{n}": f'ControlRelay("R{n}").unused("contact")' for n in range(1, 9)},
    **{f"CB{n}": f'Breaker("CB{n}", poles=3)' for n in (1, 2, 3, 5, 6, 7, 8, 9)},
    "CB4": 'Breaker("CB4", poles=2)',
    "FU1": 'Fuse("FU1")',
    **{f"MTR{n}": f'Motor("MTR{n}").pin(Earth, PE)' for n in (1, 2, 3)},
    "PWS1": 'PowerSupply("PWS1").pin(Earth, PE)',
    "TB": 'Strip("TB", [Terminals(12, wires=4)])',
    **{f"PX{n}": f'Prox3W("PX{n}")' for n in (1, 2)},
}


def drawing(rows: str) -> str:
    """Return a drawing file whose sheet holds *rows*, with the devices that they use."""
    used = [tag for tag in DEVICES if re.search(rf"\b{tag}\b", rows)]
    if re.search(r"\bDC0?\b", rows):
        used.append("PWS1")
    text = RAILS + 'with Location("Main"):\n'
    text += "".join(f"    {tag} = {DEVICES[tag]}\n" for tag in dict.fromkeys(used))
    if "PWS1" in used:
        if "DC0" not in rows:
            text += 'PWS1.unused("-")\n'
        text += 'DC, DC0 = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
    return text + 'with Sheet("S"):\n' + rows


# ── The generator ─────────────────────────────────────────────────────

# The rows that make the points that the items below name. X2 and X3 are one point each, and
# T4 and T5 are three points each.
NAMES = {
    "X2": "    with power(P, ret=N1):\n        with wire(LS2) as X2: load(R2)\n",
    "X3": "    with power(P, ret=N1):\n        with wire(LS8) as X3: load(R3)\n",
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
        1: ("    with power(L1): feed(FU1)\n", 'FU1["2T1"]'),
        3: ("    with power(L1, L2, L3): feed(CB1)\n", 'CB1["2T1", "4T2", "6T3"]'),
    },
    "a name of several points": {
        1: ("    with power(P):\n        with wire(LS3) as X1: ...\n", "X1"),
        3: ("    with power(L1, L2, L3):\n        with wire(CB1) as T3: ...\n", "T3"),
    },
    "a supply output and screws": {
        3: (
            "    with power(L1, L2, L3): load(PWS1)\n    with power(L1, L2): feed(CB4)\n",
            'DC, CB4["2T1", "4T2"]',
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
    "a part": {1: "LS4", 3: "CB2"},
    "a terminal group": {1: "TB[7]", 3: "TB[7, 8, 9]"},
    "an or": {1: "Or(LS4, LS5)", 3: "Or(CB2, CB3)"},
    "an or with a named branch": {1: "Or(LS4, X2)", 3: "Or(CB2, T4)"},
    "an or of names": {1: "Or(X2, X3)", 3: "Or(T4, T5)"},
    "a nested and and or": {
        1: "Or(LS4, And(LS5, Or(LS6, LS7)))",
        3: "Or(CB2, And(CB3, Or(CB6, CB7)))",
    },
    "a nested and and or with a name": {
        1: "Or(LS4, And(X2, Or(LS6, LS7)))",
        3: "Or(CB2, And(T4, Or(CB6, CB7)))",
    },
    # The branches bring different numbers of lines, so the build reports `line-count`.
    "an or of different widths": {1: "Or(LS4, T4)", 3: "Or(CB2, LS4)"},
    "a nested block": {1: "", 3: ""},
    # On three lines, `ret=` gives `ret-lines`.
    "a nested block with its own ret=": {1: ", ret=N2", 3: ", ret=N2"},
    "an off-page end": {1: "LS4", 3: "CB2"},
    "an off-page end after an or": {1: "Or(LS4, LS5)", 3: "Or(CB2, CB3)"},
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
    part = "LS1" if n == 1 else "CB8"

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

SHAPES = {
    # An odd return runs through contacts past the load (decisions #166).
    "odd return to a terminal": (
        "    with power(P):\n        with wire(LS1): load(R1)\n    R1.pin(Return, And(LS2, N1))\n"
    ),
    "odd return to the right rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1): load(R2)\n"
        "        load(R1)\n"
        "        with wire(LS4): load(R3)\n"
        "    R1.pin(Return, And(LS2, LS3, N1))\n"
    ),
    # The Return pin of a 3-wire prox lands on ret= and draws as a stub (decisions #175).
    "prox under ret": (
        "    with power(P, ret=N1):\n"
        "        with wire(PX1): load(R1)\n"
        "        with wire(LS1, PX2): load(R2)\n"
    ),
    "prox under no ret": (
        "    with power(P):\n        with wire(PX1): load(R1)\n    PX1.pin(Return, N2)\n"
        "    R1.pin(Return, N2)\n"
    ),
    "nested or in a block with ret, nested ret block with or": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1, And(LS2, Or(LS3, LS4)))) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N2):\n"
        "                with wire(Or(LS5, LS6)): load(R2)\n"
        "                load(R5)\n"
        "            load(R3)\n"
        "        load(R4)\n"
    ),
    "three nested rets": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N2):\n"
        "                with wire(LS2) as Y:\n"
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
        "        with wire(CB1, LS1):\n"
        "            with wire(Or(CB2, CB3)): load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "one-line or after a three-line part": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1, Or(LS1, LS2)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "off-page end inside a nested block": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            with power(X):\n"
        "                with wire(LS2) as Y: ...\n"
        "                with wire(LS3): load(R1)\n"
        "            load(R2)\n"
        "    with power(Y, ret=N1):\n"
        "        load(R3)\n"
    ),
    "block from a supply output and terminals": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power(DC, TB[1], TB[2]):\n"
        "        with wire(LS1, LS2): load(R1)\n"
        "        with wire(LS3): load(R2)\n"
    ),
    "block from terminals and a supply output": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power((TB[1], TB[2]), DC, ret=DC0):\n"
        "        with wire(LS1): load(R1)\n"
        "        load(R2)\n"
    ),
    "deep nesting": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as A:\n"
        "            with power(A):\n"
        "                with wire(LS2) as B:\n"
        "                    with power(B):\n"
        "                        with wire(LS3) as C:\n"
        "                            with power(C):\n"
        "                                with wire(Or(LS4, LS5)): load(R1)\n"
        "                                load(R2)\n"
        "                            load(R3)\n"
        "                    load(R4)\n"
        "            load(R5)\n"
    ),
    "or of names in the body": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS2) as Y: load(R3)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3):\n"
        "            with wire(Or(X, Y)): load(R1)\n"
        "            load(R4)\n"
    ),
    "or with a named branch and rows": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(Or(LS3, X, LS4)):\n"
        "            load(R1)\n"
        "            load(R4)\n"
    ),
    "nested ret same as outer": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            load(R1)\n"
        "            with power(X, ret=N1):\n"
        "                load(R2)\n"
        "        load(R4)\n"
    ),
    "terminal column, first body item a nested block": (
        "    with power(P):\n"
        "        with wire(LS1): feed(TB[1])\n"
        "    with power(TB[1], ret=N1):\n"
        "        with power(TB[1]):\n"
        "            load(R1)\n"
        "        load(R2)\n"
    ),
    "terminal column, nested block from a row": (
        "    with power(L1, L2):\n"
        "        with wire(CB4): feed((TB[1], TB[2]))\n"
        "    with power(TB[1], TB[2]):\n"
        "        with wire(LS1) as X:\n"
        "            with power(X, ret=N1):\n"
        "                load(R1)\n"
        "            load(R2)\n"
        "        with wire(LS2): load(R3)\n"
    ),
    "or whose first branch is a block-starting row": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            with power(X):\n"
        "                with wire(Or(LS2, LS3)):\n"
        "                    load(R1)\n"
        "                    load(R2)\n"
        "            with wire(Or(LS4, LS5)): load(R3)\n"
        "            load(R4)\n"
    ),
    "inner or with a named branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(Or(LS3, And(LS4, Or(X, LS5)))): load(R1)\n"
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
        "        with wire(Or(LS1, LS2)) as X:\n"
        "            with power(X, ret=N2):\n"
        "                load(R1)\n"
        "            with power(X, ret=N3):\n"
        "                load(R2)\n"
        "            load(R3)\n"
    ),
    "first body item an or with a named branch, and rows": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3):\n"
        "            with wire(Or(LS4, X)): load(R1)\n"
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
        '    with power(CB1["2T1", "4T2", "6T3"]):\n'
        "        with wire(Or(CB2, CB3)):\n"
        "            load(MTR1)\n"
        "            load(MTR2)\n"
    ),
    "off-page end inside a nested ret= block": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            with power(X, ret=N2):\n"
        "                with wire(Or(LS2, LS3)) as Y: ...\n"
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
        "    with power(P, ret=N1):\n        with wire(LS1, TB[4], Or(LS2, LS3)): load(R1)\n"
    ),
    "or of names, first body item, no sibling": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS2) as Y: load(R3)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3):\n"
        "            with wire(Or(X, Y)): load(R1)\n"
    ),
    "or after an or": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1, LS2)):\n"
        "            with wire(Or(LS3, LS4)): load(R1)\n"
        "            load(R2)\n"
    ),
    "a row of an or with a named branch inside a block with ret=": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X: load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3):\n"
        "            with wire(Or(LS4, X)): load(R1)\n"
        "        load(R4)\n"
    ),
    "a nested block whose row has an or with a named branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X:\n"
        "            load(R2)\n"
        "    with power(Q, ret=N1):\n"
        "        with wire(LS3) as Y:\n"
        "            with power(Y):\n"
        "                with wire(Or(LS4, X)): load(R1)\n"
        "        load(R4)\n"
    ),
    "an or of a part and a name of three points": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1, T3)): load(R1)\n"
        "        load(R2)\n"
    ),
    "an or of a three-pole part and a one-line part, from a name of three points": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T3: ...\n"
        "    with power(T3, ret=N1):\n"
        "        with wire(Or(CB2, LS1)): load(MTR1)\n"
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
        "        with wire(Or(T4, LS4)): load(MTR1)\n"
        "        load(MTR2)\n"
    ),
    "an or of a name of three points and an and of one-line parts": (
        NAMES["T4"] + "    with power(L1, L2, L3):\n"
        "        with wire(Or(T4, And(LS4, LS5))): load(MTR1)\n"
    ),
    "an or of a name of one point and a three-pole part, from a name of three points": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as Z: ...\n"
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
        + "    with power(P, ret=N1):\n        with wire(LS7) as X7: load(R7)\n"
        + "    with power(P, ret=N1):\n"
        "        with wire(TB[1], Or(And(X2, Or(X3, LS3)), X7)) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R1)\n"
    ),
    # The outer `Or` leaves the branch of the inner one out, so no join is on its terminals.
    "an or of terminals in a bypassing branch": (
        "    with power(P, ret=N1):\n        with wire(Or(LS1, Or(TB[1], TB[2])), LS3): load(R1)\n"
    ),
    "an or of terminal groups in a branch dropped for its line count": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1, Or(LS2, And(CB3, Or(TB[1, 2, 3], TB[4, 5, 6])))): load(R1)\n"
    ),
    "an or of terminals in an or of terminals in a bypassing branch": (
        "    with power(P, ret=N1):\n"
        "        with wire(Or(LS1, Or(TB[1], Or(TB[2], TB[3]))), LS3): load(R1)\n"
    ),
    # Hypothesis found the drawings from here on.
    # The stub from TB[1] is the only line at its join, and no line goes on from the join.
    "one stub at a join, then a name on its point and a part of three lines": (
        "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(And(Or(X1, And(LS2, LS3)), TB[1]), CB1), X1, CB2) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R2)\n"
    ),
    # The row brings one line and its block has three. The other two lines drop from the
    # rails, and the three terminals of the first body item start on those rails too.
    "a row of one line in a block of three, then a row of three terminals": (
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1):\n        load(MTR1)\n"
        "    with power(T1):\n"
        "        with wire(LS1):\n"
        "            with wire(TB[1, 2, 3]) as Z2: ...\n"
        "            load(MTR2)\n"
        "    with power(Z2): load(MTR3)\n"
    ),
    # The build names the wire LS1:2>LS2:2 at the joins of X2 and X1 in the inner `Or`. The
    # join of X1 stands below the join of X2, and no line of the wire runs between the two.
    "one wire at two joins of an or of names in an or": (
        "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
        + NAMES["X2"]
        + "    with power(P, ret=N1):\n"
        "        with wire(Or(X1, And(Or(X2, X1), Or(X2, X1)))) as Z1: ...\n"
        "    with power(Z1, ret=N1): load(R3)\n"
    ),
    # The body of the row is a block from T1, so no line goes on from the join of the `Or`.
    "an or whose line goes on to no part, before a block from another point": (
        "    with power(L1, L2, L3):\n        with wire(CB3) as T1: ...\n"
        "    with power(P, ret=N1):\n"
        "        with wire(Or(And(LS5, TB[1]), TB[2])):\n"
        "            with power(T1): load(MTR1)\n"
    ),
}


class Pieces(AssertionError):
    """A wire of the build is drawn as runs that do not touch."""


class SetAside(AssertionError):
    """The layout set a block aside, which only a bug in the layout makes it do."""


class FalseLine(AssertionError):
    """A numbered line that no wire makes ends in the air."""


class Undrawn(AssertionError):
    """A wire of the build has no drawn path between its two ends."""


# The shapes that the layout draws wrong: the name of each, with the reason and the error that
# `check()` raises. That error is `SetAside` when the layout raises `Short`, `Cycle` or
# `NoPlace`. Each shape is a strict xfail and needs a known-issues entry in design §5.
ALL_TERMINALS = "an Or whose branches are all terminals, with its name started again by a later block, Hypothesis"
ONE_POLE = (
    "an Or of three lines with a one-pole branch beside a branch that ends at terminals, Hypothesis"
)
POINT_AND_TERMINAL = (
    "an Or with a branch from a named point through a terminal, over a row that starts at a "
    "terminal, Hypothesis"
)
CANNOT: dict[str, tuple[str, type[BaseException]]] = {
    ALL_TERMINALS: (
        "terminals keep the point that they are on, so the name of the Or names the rails. "
        "The layout draws the terminals again where the wires to the load start, and the line "
        "down to the later block runs through one of them",
        SetAside,
    ),
    ONE_POLE: (
        "a part of one pole on a row of three lines is a line-count error. The lines that the "
        "part does not take end on the lines of the other branch, past its terminals",
        SetAside,
    ),
    POINT_AND_TERMINAL: (
        "the oracle is wrong. The sheet draws the path from the contact of the other branch "
        "to TB-2 of the row inside, through the join of the Or. The oracle's screw rule drops "
        "it, because the line into TB-2 is not one that it reads as showing TB-2",
        Undrawn,
    ),
}


def _cases() -> list[object]:
    cases: list[object] = []
    texts = {**generated(), **{k: drawing(v) for k, v in SHAPES.items()}, **PINNED}
    for name, text in texts.items():
        marks = []
        if name in CANNOT:
            reason, error = CANNOT[name]
            marks = [pytest.mark.xfail(strict=True, raises=error, reason=reason)]
        elif not usual(name):
            marks = [HYPOTHESIS]
        cases.append(pytest.param(text, id=name, marks=marks))
    return cases


def false_lines(plan: SheetPlan) -> list[tuple[str | None, tuple[float, float]]]:
    """Return the point and the loose end of each numbered line of *plan* that no wire makes.

    A line shows a wire number when it is part of a wire, or when it joins
    two places of one point, such as a name and a join. A numbered line of
    no wire that ends in the air shows a wire that the build does not have.
    """
    loose = set(ladder.loose_ends(plan))
    return [
        (piece.point, end)
        for piece in plan.wires
        if piece.number and piece.wire is None
        for end in (piece.points[0], piece.points[-1])
        if (piece.point, end) in loose
    ]


def check(path: Path) -> None:
    """Lay out the drawing file at *path* and assert everything that must hold of its sheets."""
    built = ferrule.build(ferrule.record(path))
    # A drawing with an error finding must still lay out with no short, so that the user sees
    # the findings on the sheet. Its lines may end in the air where the build left a pin open.
    placements = layout(built)
    # A row whose header is taller than a page cannot be drawn, nor a block whose sources and
    # first load are (decisions #156). The oracle measures each one on a tall page of its own,
    # so a `row-not-drawn` or a `block-too-tall` passes only when it agrees. Every other
    # finding of the layout fails: its message holds the `Short`, `Cycle` or `NoPlace`.
    wrong = [
        found
        for found in placements.findings
        if found.code not in ("row-not-drawn", "block-too-tall")
        or not oracle.taller_than_a_page(built, found.where.file, found.where.line)
    ]
    if wrong:
        raise SetAside("\n".join(found.concise() for found in wrong))
    # The pages of each sheet print as n, n.1, n.2 and so on, in order, and no label repeats.
    labels = [plan.label for plan in placements.sheets]
    assert len(set(labels)) == len(labels), labels
    for plan in placements.sheets:
        assert plan.label == (f"{plan.number}.{plan.extra}" if plan.extra else str(plan.number))
    for one, two in itertools.pairwise(placements.sheets):
        if two.number == one.number:
            assert two.extra == one.extra + 1, (one.label, two.label)
        else:
            assert two.extra == 0, two.label
    probe = (built, placements)
    ladder.test_the_sheet_never_draws_a_short(probe)
    clean = not any(f.level == "error" for f in built.findings)
    scenes: dict[str, Scene] = {}
    for plan in placements.sheets:
        # With an error finding, the build leaves some pins open, and no line reaches them.
        found = [p for p in oracle.problems(built, plan) if clean or p[0] != "loose"]
        assert found == [], plan.label
        if loose := false_lines(plan):
            raise FalseLine(f"{plan.label}: {loose}")
        scene = scenes[plan.label] = draw_sheet(built, plan)
        assert oracle.outside_frame(scene) == [], plan.label
        # No row reaches into the figure of a device drawn as a block (decisions #158).
        assert oracle.figure_overlaps(scene, plan) == [], plan.label
    assert oracle.reference_problems(built, placements) == []
    assert oracle.line_number_problems(scenes) == []
    assert oracle.figure_problems(built, placements, scenes=scenes) == []
    # The rail arrows of each page break, checked against the order of the pages (decisions #157).
    assert oracle.break_problems(built, placements) == []
    ladder.test_each_dot_sits_on_lines_of_its_own_point(probe)
    ladder.test_no_dot_sits_on_a_pin(probe)
    # A page break can leave a wire on two pages of one sheet, such as the wire from a fuse to
    # the first row after the break (decisions #156). Each page then draws one piece, which
    # reaches the arrow of the break.
    split = oracle.split_wire_problems(built, placements)
    if split:
        raise Pieces("\n".join(split))
    # Every wire of the build is drawn: a drawn path joins its two ends. A row whose header names
    # a point is an error, and the sheet can then draw its name with fewer lines than the block
    # that starts from it. `tests/test_drawn.py` pins one such drawing as an expected failure.
    undrawn = oracle.undrawn_wires(built, placements, scenes)
    if undrawn and not any(f.code == "point-in-header" for f in built.findings):
        raise Undrawn("\n".join(undrawn))
    ladder.test_no_hop_is_within_a_grid_unit_of_a_dot_a_pin_or_a_wire_number(probe)
    ladder.test_every_line_is_a_whole_number_of_units_from_the_top_rail_and_from_the_left_rail(
        probe
    )
    ladder.test_every_line_of_a_figure_is_a_whole_number_of_units_from_the_rails(probe)
    if not clean:
        return
    ladder.test_no_line_ends_in_the_air(probe)
    ladder.test_no_line_crosses_a_text(probe)
    ladder.test_no_text_covers_another_text_or_another_part(probe)
    ladder.test_every_text_keeps_a_gap_from_each_upright_line_beside_it(probe)
    ladder.test_every_text_keeps_a_gap_from_each_level_line_that_it_does_not_label(probe)
    ladder.test_each_wire_number_stands_over_its_own_line(probe)
    ladder.test_no_bracket_and_no_earth_mark_crosses_a_text_a_line_or_a_part(probe)
    ladder.test_every_pin_of_every_part_is_on_the_grid_on_the_sheet(probe)
    ladder.test_a_level_line_hops_over_each_upright_line_that_it_crosses(probe)


@pytest.mark.parametrize("text", _cases())
def test_the_shape_lays_out_with_no_short_no_false_join_and_no_loose_end(
    tmp_path: Path, text: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    check(path)


def check_text(text: str) -> None:
    """Write *text* as a drawing file in a folder of its own, and check its sheets."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        check(path)


# A text right of an end column, beside the right rail of a block with `ret=`. Each drawing
# has a row after the text's row, so that the rail runs down past the text.
BESIDE_THE_RAIL = {
    "the name at an arrow": (
        "",
        "    R3 = ControlRelay('R3').unused('contact')\n",
        "    with power(P, ret=N1):\n"
        "        load(R1)\n"
        "        with wire(LS1) as {word}: ...\n"
        "        load(R2)\n"
        "    with power({word}, ret=N1): load(R3)\n",
    ),
    "a motor's description": (
        "",
        "    MTR1 = Motor('MTR1', '{word}').pin(Earth, PE)\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1):\n"
        "            load(R1)\n"
        "            with power(L1, L2, L3): load(MTR1)\n"
        "            load(R2)\n",
    ),
    "the rail's name at an earth mark": (
        "{word} = Rail('{word}', earth=True)\n",
        "    MTR1 = Motor('MTR1').pin(Earth, {word})\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1):\n"
        "            load(R1)\n"
        "            with power(L1, L2, L3): load(MTR1)\n"
        "            load(R2)\n",
    ),
    "a bracket's name": (
        "",
        "    CB1 = Breaker('CB1', poles=3)\n    MTR1 = Motor('MTR1').pin(Earth, PE)\n",
        "    with power(P, ret=N1):\n"
        "        with wire(LS1):\n"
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
    text += "".join(f"    R{n} = ControlRelay('R{n}').unused('contact')\n" for n in (1, 2))
    text += devices + 'with Sheet("S"):\n' + rows
    text = text.replace("{word}", word)
    assert not [f for f in ferrule.build(_record(text)).findings if f.level == "error"]
    check_text(text)


def test_the_right_rail_past_a_row_too_long_for_the_sheet_stands_clear_of_the_pin_name() -> None:
    # The rail of such a row stands past the frame, a short way right of the coil. The
    # row after it makes the rail run down past the name of the coil's pin, "A2".
    text = RAILS + 'with Location("Main"):\n'
    text += '    S = [LimitSwitch(f"LS{n}") for n in range(1, 21)]\n'
    text += "".join(f"    R{n} = ControlRelay('R{n}').unused('contact')\n" for n in (1, 2))
    text += 'with Sheet("S"):\n    with power(P, ret=N1):\n'
    text += "        with wire(*S):\n            load(R1)\n        load(R2)\n"
    assert not [f for f in ferrule.build(_record(text)).findings if f.level == "error"]
    check_text(text)


def _record(text: str) -> ferrule.RecordedProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.record(path)


# How many composed drawings the usual run lays out. They are the same on every run.
BOUNDED = 150
# How many composed drawings `make test-hypothesis` lays out. The test is split into
# SHARDS tests of MANY // SHARDS each, so that the workers can run them at the same time.
MANY = 2000
SHARDS = 6
# A composed drawing takes long to make, and that is no fault of the strategy.
SLOW = [HealthCheck.too_slow, HealthCheck.data_too_large]


# The errors of a package that a drawing may have: a row or a block taller than a page. The cut
# measures each one on the grid and the page still draws (decisions #156).
TOO_TALL = ("row-not-drawn", "block-too-tall")


def check_grid(text: str) -> None:
    """Draw *text* as a package and assert everything that must hold of its pages.

    The pages of each sheet print as n, n.1, n.2 and so on, in order. The
    pages of each sheet join the pins of the build and no other pins
    (`check_pages`), and they draw every wire of the sheet (`undrawn`).
    The pages of a sheet draw a pin of a block device no more often than
    wires run into it (`drawn_twice`). Each wire into a shared pin is
    drawn by the topmost line that brings it in, and by no other line
    (`shared_faults`). The parts of a block device on rows that follow
    each other on the sheet are one span, in one column, and no line
    enters a span from above or below (`span_faults`, `unspanned`,
    decisions #190). A span splits only where a page ends (`pieces`).
    When the build finds no error, each reference stands by the glyph
    that prints it (`astray`). No text of a page stands on a text or on
    ink where the page had room to keep them apart. Each page draws, and
    with no error nothing on it reaches above the frame or into the
    title band.
    """
    built = ferrule.build(_record(text))
    found = package(built)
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
            assert check_pages(grids, built, sheet) == [], labels
            assert undrawn(grids, built, sheet) == [], labels
            assert shared_faults(grids, built, sheet) == [], labels
            assert drawn_twice(grids, built) == [], labels
            for each in grids:
                assert span_faults(each) == [], each.label
            whole = composed(built, sheet, STYLE)
            assert unspanned(whole, built, sheet, lambda name: boxed(name, STYLE)) == []
            assert pieces(grids, whole) == [], labels
    for page in found.pages:
        # Where a reference stands on a drawing that the build rejects needs no layout rule.
        if not rejected:
            assert astray(page.placed) == [], page.label
        assert [each for each in overlaps(page.placed) if not each.tight] == [], page.label
        scene = draw(built, page)
        assert scene.items, page.label
        if clean:
            assert oracle.outside_frame(scene) == [], page.label


def test_a_fixed_set_of_blocks_from_a_bank_draws_as_a_package_that_checks_clean() -> None:
    # The blocks from a bank sense inputs of a PLC and start rows from its outputs, so their
    # pages hold spans (decisions #190). Some run onto several pages.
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
        check_grid(text)

    run()


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=SLOW)
@given(text=drawings())
def test_every_composed_drawing_draws_as_a_package_that_checks_clean(shard: int, text: str) -> None:
    check_grid(text)


def test_the_generator_makes_a_few_hundred_drawings() -> None:
    assert 200 <= len(generated()) <= 700
