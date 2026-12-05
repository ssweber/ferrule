"""Every shape of drawing that the generator below makes lays out with no short and no loose end.

The generator combines a block's source, an item of a row, the item's
place in the row's body and the number of lines. The named shapes below it
are drawings that reviews of the layout found wrong. The layout itself
raises `Short` when it would draw a short. A drawing with an error finding
must still lay out with no short, so that the user sees the findings on
the sheet.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest
import test_ladder as ladder

import ferrule
from ferrule.layout import layout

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


def generated() -> dict[str, str]:
    """Return every drawing of the generator, by a name that says what it combines."""
    found = {}
    for source, item, position, n in itertools.product(SOURCES, ITEMS, POSITIONS, (1, 3)):
        if n not in ITEMS[item] or n not in SOURCES[source]:
            continue
        found[f"{source}, {item}, {position}, {n} lines"] = _drawing(source, item, position, n)
    return found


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
}

# The shapes that the layout cannot draw yet. Design §5 lists them among the limits.
CANNOT: set[str] = set()


def _cases() -> list[object]:
    cases: list[object] = []
    for name, text in {**generated(), **{k: drawing(v) for k, v in SHAPES.items()}}.items():
        marks = [pytest.mark.xfail(strict=True)] if name in CANNOT else []
        cases.append(pytest.param(text, id=name, marks=marks))
    return cases


@pytest.mark.parametrize("text", _cases())
def test_the_shape_lays_out_with_no_short_and_no_loose_end(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    # A drawing with an error finding must still lay out with no short, so that the user sees
    # the findings on the sheet. Its lines may end in the air where the build left a pin open.
    placements = layout(built)
    probe = (built, placements)
    ladder.test_the_sheet_never_draws_a_short(probe)
    if any(f.level == "error" for f in built.findings):
        return
    ladder.test_no_line_ends_in_the_air(probe)
    ladder.test_no_line_crosses_a_text(probe)
    ladder.test_no_text_covers_another_text_or_another_part(probe)
    ladder.test_every_pin_of_every_part_is_on_the_grid_on_the_sheet(probe)
    ladder.test_each_dot_sits_on_lines_of_its_own_point(probe)
    ladder.test_a_level_line_hops_over_each_upright_line_that_it_crosses(probe)
    for wire, lines in ladder.pieces(built).items():
        assert ladder.one_piece(lines), f"{wire} is drawn in more than one piece"


def test_the_generator_makes_a_few_hundred_drawings() -> None:
    assert 200 <= len(generated()) <= 700
