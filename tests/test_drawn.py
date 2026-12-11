"""Every wire of the build is drawn. A path of drawn lines and names joins its two ends.

`oracle.undrawn_wires` reads the laid-out sheets and the built project, and
never the point or the wire that the layout gives a line. The tests below
run it over each wire of Tumbler, the pump and the probe drawings of
`tests/test_ladder.py`. They also take out the lines of each wire in turn,
and the check must then report that wire. `check()` of
`tests/test_shapes.py` runs it over every generated and composed drawing.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import oracle
import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from test_build import TUMBLER, build_text
from test_ladder import PROBES
from test_ret import panel

import ferrule
from ferrule import rungs
from ferrule.built import BuiltProject
from ferrule.ladder import draw_sheet
from ferrule.layout import Placements, layout
from ferrule.scene import Group, Item, Line, Scene, Text


def _tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Placements]:
    built = _tumbler()
    placements = layout(built)
    assert placements.findings == ()
    return built, placements


@pytest.fixture(scope="module")
def undrawn(tumbler: tuple[BuiltProject, Placements]) -> dict[str, str]:
    """Return the line that the oracle reports for each wire of Tumbler that it finds undrawn."""
    return {line.split(": ")[0]: line for line in oracle.undrawn_wires(*tumbler)}


@pytest.mark.parametrize("wire", [wire.id for wire in _tumbler().wires])
def test_each_wire_of_tumbler_is_drawn(undrawn: dict[str, str], wire: str) -> None:
    assert wire not in undrawn, undrawn[wire]


def test_every_wire_of_the_pump_is_drawn() -> None:
    built = ferrule.build(ferrule.record(TUMBLER.parent.parent / "pump" / "pump.py"))
    assert oracle.undrawn_wires(built, layout(built)) == []


# Hypothesis composed this drawing. Its build has errors: the header `wire(T1)` names a point,
# and CB1's outputs are open. The build still has the wires L1, L2 and L3 to MTR1 and MTR2.
# The sheet joins Z1 to L1 alone, so no drawn path reaches V and W of either motor.
LOAD_AFTER_A_BLOCK_FROM_ITS_NAME = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="A row whose header names a point is an error. The sheet draws that row's name with"
    " one line, and a block that starts from the name has three.",
)
def test_each_wire_of_a_block_from_the_name_of_a_row_that_names_a_point_is_drawn(
    tmp_path: Path,
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(LOAD_AFTER_A_BLOCK_FROM_ITS_NAME, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    placements = layout(built)
    # The expected failure is the assert below. A block set aside is another fault.
    if placements.findings:
        raise RuntimeError([found.concise() for found in placements.findings])
    assert oracle.undrawn_wires(built, placements) == []


def test_a_wire_whose_line_the_sheet_leaves_out_is_reported(
    tumbler: tuple[BuiltProject, Placements], undrawn: dict[str, str]
) -> None:
    # Sheet 4 draws LS1:2 to PLC1:X1 as one level line. Without it, LS1:2 joins nothing.
    built, placements = tumbler
    wire = "LS1:2>PLC1:X1"
    sheets = tuple(
        replace(plan, wires=tuple(w for w in plan.wires if w.wire != wire))
        for plan in placements.sheets
    )
    found = oracle.undrawn_wires(built, replace(placements, sheets=sheets))
    assert sorted(found) == sorted(
        [f"{wire}: no drawn path joins LS1:2 to PLC1:X1", *undrawn.values()]
    )


# Why a probe drawing has a wire that no sheet draws.
PIN_ONLY = "No sheet draws a wire that only a `.pin()` asks for."
PE_BOND = "No sheet draws the bond from 0 V to the earth screw of PS1."
MOTOR_EARTH = "No sheet draws a motor's earth lead to a bank or a cable core."
DEFECT = "The layout draws this probe wrong, as its name says."

# The wires of the probe drawings that no sheet draws, by probe, each with the reason. A probe
# that is not listed has none.
PROBE_GAPS = {
    "cables, group in an And and an Or": {
        "P>C1:A1": PIN_ONLY,
        "N1>C1:A2": PIN_ONLY,
        "P>C2:A1": PIN_ONLY,
        "N1>C2:A2": PIN_ONLY,
    },
    "cables, motor": {"CBL2:GNYE>MTR1:E": MOTOR_EARTH},
    "cables, or of three lines": {
        "P>C1:A1": PIN_ONLY,
        "N1>C1:A2": PIN_ONLY,
        "P>C2:A1": PIN_ONLY,
        "N1>C2:A2": PIN_ONLY,
    },
    "column, a rail between terminals": {"PE>MTR2:E": PIN_ONLY},
    "column, terminals then a rail": {"PE>MTR2:E": PIN_ONLY},
    "defect, a nested block with a ret= of its own": {"PE>MTR1:E": DEFECT, "PE>MTR2:E": DEFECT},
    "defect, a row whose first body item is a block": {"PE>MTR1:E": DEFECT, "PE>MTR2:E": DEFECT},
    "defect, an or whose branches all start at points": {
        "PE>MTR1:E": DEFECT,
        "PE>MTR2:E": DEFECT,
    },
    "or, nested": {"N1>R2:A2": PIN_ONLY},
    "or, two in series": {"N1>R2:A2": PIN_ONLY},
    "rails, a terminal on a named rail between rails": {"PE>MTR2:E": PIN_ONLY},
    "rails, terminals on named rails then a rail": {"PE>MTR2:E": PIN_ONLY},
    "rails, two terminals on named rails, two rows": {"N1>R1:A2": PIN_ONLY, "N1>R2:A2": PIN_ONLY},
    "screws, .pin() between two screws of one device": {
        "R1:A1>R1:1": PIN_ONLY,
        "N1>R1:2": PIN_ONLY,
    },
    "screws, .pin() of two pins on one screw": {"R1:A2>R5:1": PIN_ONLY, "R1:A2>R5:2": PIN_ONLY},
    "screws, 0 V bonded to the earth screw of its supply": {"PS1:PE>PS1:-": PE_BOND},
    "screws, a bank in a loop through a jumpered run": {"TB:1>R5:13": PIN_ONLY},
    "screws, a fed part feeds the second pin of a run in a loop": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a jumpered run in a loop": {"R1:A2>R5:1": PIN_ONLY, "R5:2>R1:A2": PIN_ONLY},
    "screws, a loop leaves from the pin that the row feeds": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a ring of joined screws, and each has its own ret=": {
        "D2:3>D1:3": PIN_ONLY,
        "D1:3>D2:2": PIN_ONLY,
    },
    "screws, a row feeds the second pin of a run in a loop": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a terminal in a loop through a jumpered run": {"R1:A1>R5:13": PIN_ONLY},
    "screws, returns that name each other, and a .pin() on a rail": {"N1>R1:A2": PIN_ONLY},
    "screws, three rows in a loop that a .pin() feeds": {"P>R1:A1": PIN_ONLY},
    "screws, two joined screws pinned to each other": {"D1:2>D1:3": PIN_ONLY},
    "strips, motor": {"TB:7>MTR1:E": MOTOR_EARTH},
}

# A `ret=` that names a pin draws the wire from that pin to the rail. So a wire that another
# row draws too stays drawn when the lines that the layout gives it are taken out.
TWICE = "A `ret=` that names a pin draws this wire a second time."

# The wires that stay drawn when the lines that the layout gives them are taken out.
DRAWN_ELSEWHERE = {
    ("screws, a chain back to its own start", "N1>R1:A2"): (
        "R1 is placed twice, and both coils return to N1."
    ),
    ("screws, returns that name each other, and a .pin() on a rail", "R1:A2>R2:A2"): TWICE,
    ("screws, returns that name each other, and one that names a rail", "R1:A2>R2:A2"): TWICE,
    ("screws, two rings of ret=, and one starts from the other", "R1:A2>R2:A2"): TWICE,
    ("screws, a block from a bank across three pages", "P>TB:1"): (
        "A terminal keeps the number of the wire that feeds it, so the bank's point is numbered"
        " P whatever the bank's name. The arrow at the foot of the first page prints P, and the"
        " oracle joins each name by its first word, so the arrow joins the rail P."
    ),
    ("screws, a nested block from a bank under a rail", "P>TB:1"): (
        "R2's line runs from the rail P through TB-1, so it draws the feed's wire a second time."
    ),
}

# A clean drawing of the review: an Or branch from X, and a row that names X with two
# terminals in it. The branch must not join the lines of that row to each other.
BRANCH_FROM_A_ROW_WITH_TERMINALS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
P, N1 = Rail("P"), Rail("N1")
with MAIN:
    TB = Strip("TB", [Terminals(4, wires=4)])
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").pin(Return, N1).unused("contact")
    R2 = ControlRelay("R2").pin(Return, N1).unused("contact")
with Sheet("S"):
    with power(P):
        with wire(LS1, TB[1], TB[2]) as X:
            load(R2)
    with power(P):
        with wire(Or(X, LS2)):
            load(R1)
"""

# As above, with a second Or row that starts from X. The two names X are two hubs, and a path
# never goes in at one and out at the other.
TWO_BRANCHES_FROM_A_ROW_WITH_TERMINALS = BRANCH_FROM_A_ROW_WITH_TERMINALS.replace(
    '    LS2 = LimitSwitch("LS2")\n',
    '    LS2 = LimitSwitch("LS2")\n    LS3 = LimitSwitch("LS3")\n'
    '    R3 = ControlRelay("R3").pin(Return, N1).unused("contact")\n',
) + ("    with power(P):\n        with wire(Or(X, LS3)):\n            load(R3)\n")

# A clean drawing of the review: R1 returns to a plain terminal, and R2 returns to R1. The name
# N1 at the end of each return stands for the rail, so it must not join the two returns.
RETURN_ON_A_TERMINAL = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    TB = Strip("TB", [Terminals(4, wires=4)])
    R1 = ControlRelay("R1").pin(Return, TB[2]).unused("contact")
    R2 = ControlRelay("R2").pin(Return, R1["A2"]).unused("contact")
with Sheet("S"):
    with power(N1): feed(TB[2])
    with power(P):
        load(R1)
        load(R2)
    with power(R2["A2"]): feed(TB[2])
"""

# The probes that `tests/test_ladder.py` writes as text, and the drawings above. The other
# probes are Tumbler and the pump.
SOURCES = {name: source for name, source in PROBES.items() if isinstance(source, str)}
SOURCES["branch from a row with terminals"] = BRANCH_FROM_A_ROW_WITH_TERMINALS
SOURCES["two branches from a row with terminals"] = TWO_BRANCHES_FROM_A_ROW_WITH_TERMINALS
SOURCES["return on a terminal"] = RETURN_ON_A_TERMINAL

# Drawings where a line starts or ends at one screw of several on a point (decisions #179), and
# the text that each must print. A strip or a cable always gives its screw in a rail's name.
_RELAY = 'R{n} = ControlRelay("R{n}").unused("contact")'
_R1, _R2 = _RELAY.format(n=1), _RELAY.format(n=2)
_BANK = 'TB = Strip("TB", [Bank("P", 3), Bank("N", 8)])'
_SWITCHES = 'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")'
_SUPPLY = (
    "class Supply(Device):\n"
    '    inp = Transform("L", "N", default=True)\n'
    '    pos = Source("+")\n'
    '    neg = Source("-", minus=True)\n'
    '    n2 = Pin("-2")\n'
    '    jn = Joins("-", "-2")\n'
    'PS1 = Supply("PS1")'
)
_TO_R1 = _R2.replace(".unused", '.pin(Return, R1["A2"]).unused')
_BANK_RET = "with power(N1): feed(TB.N)\nwith power(P, ret=TB.N):\n    load(R1)\n    load(R2)"
_ODD = (
    "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
    'class Lamp(Device):\n    lamp = Load("X1", Return("X2"))\n'
    'class Relay(Device):\n    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(nc=("21", "22"), default=True)\n'
    'P, N = Rail("P"), Rail("N")\n'
    'with Location("Main"):\n'
    '    TB = Strip("TB", [Bank("N", 4)])\n'
    '    LS1 = LimitSwitch("LS1")\n    K1 = Relay("K1")\n    LT1 = Lamp("LT1")\n'
    '    LT1.pin("X2", And(~K1, TB.N))\n'
    'with Sheet("S"):\n'
    "    with power(N): feed(TB.N)\n"
    "    with power(P, ret=TB.N):\n        with wire(LS1): load(K1)\n"
    "    with power(P, ret=TB.N):\n        load(LT1)\n"
)
SHOWN = {
    # R2's return lands on R1:A2, and R1's on the rail.
    "screws, a return to another load under a rail": (
        panel(f"{_R1}\n{_TO_R1}", "with power(P, ret=N1):\n    load(R1)\n    load(R2)"),
        ["R1 A2 / N1"],
    ),
    "screws, a return to another load under a bank": (
        panel(f"{_BANK}\n{_R1}\n{_TO_R1}", _BANK_RET),
        ["R1 A2 / N1", "TB-4 / N1"],
    ),
    "screws, a return to the second minus screw of a supply": (
        panel(
            f'{_SUPPLY}\n{_R1}.pin(Return, PS1["-2"])\n{_R2}',
            "with power(P, N1): load(PS1)\n"
            "with power(PS1.pos, ret=PS1.neg):\n    load(R1)\n    load(R2)",
        ),
        ["PS1 -2 / 2", "PS1 - / 2"],
    ),
    # The block starts at a terminal symbol that stands for the pin -2 of PS1.
    "screws, a block from the second minus screw of a supply": (
        panel(
            f"{_SUPPLY}\n{_R1}\n{_R2}",
            'with power(P, N1): load(PS1)\nwith power(PS1["-2"], ret=PS1.pos):\n'
            "    load(R1)\n    load(R2)",
        ),
        ["PS1 -2"],
    ),
    "screws, an odd return through a contact to a bank": (_ODD, ["TB / N", "TB-2"]),
    "screws, two loads from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n    load(R2)",
        ),
        ["TB-1", "TB-2"],
    ),
    "screws, an Or row from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}\n{_SWITCHES}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n"
            "    with wire(Or(LS1, LS2)): load(R2)",
        ),
        ["TB-1", "TB-2"],
    ),
    "screws, one load returns to a bank": (
        panel(
            f"{_BANK}\n{_R1}", "with power(N1): feed(TB.N)\nwith power(P, ret=TB.N):\n    load(R1)"
        ),
        ["TB-4 / N1"],
    ),
    "screws, two loads return to a bank": (
        panel(f"{_BANK}\n{_R1}\n{_R2}", _BANK_RET),
        ["TB / N1", "TB-4", "TB-5"],
    ),
    # The build lands R1 on TB-1 and the nested block's R2 on TB-2, so the rail names the tag
    # alone, and each line draws its own terminal.
    "screws, a nested block from a bank": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n    load(R1)\n"
            "    with power(TB.P, ret=N2):\n        load(R2)",
        ),
        ["TB / P", "TB-1", "TB-2"],
    ),
    # The nested block's line comes from the rail P, and the build lands R2 on TB-1. The feed
    # prints TB-1 once, and R2's line prints it again.
    "screws, a nested block from a bank under a rail": (
        panel(
            f"{_BANK}\n{_R1}\n{_R2}",
            "with power(P, ret=N1):\n    feed(TB.P)\n    load(R1)\n    with power(TB.P):\n"
            "        load(R2)",
        ),
        ["TB-1", "TB-1"],
    ),
}

# A block from a bank with one child of each kind: a row, a load, a sense and a feed with no
# row, an `Or` row, and two nested blocks, the second with a `ret=` of its own. The build gives
# the two branches of the `Or` a terminal each, because TB-3 has room for one more wire only.
EVERY_KIND = "screws, a block from a bank with a child of each kind"
SHOWN[EVERY_KIND] = (
    "from ferrule.hardware.automationdirect import *\n"
    + panel(
        'TB = Strip("TB", [Bank("P", 10), Bank("N", 4)])\n'
        'TB2 = Strip("TB2", [Terminals(2)])\n'
        'PLC1 = Click("PLC1", "PLC", part="C0-10DD2E-D").unused()\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, 6))
        + "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, 4)),
        "with power(P): feed(TB.P)\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1): load(R1)\n"
        "    load(R2)\n"
        "    sense(PLC1.x[1])\n"
        "    feed(TB2[1])\n"
        "    with wire(Or(LS2, LS3)): load(R3)\n"
        "    with power(TB.P):\n"
        "        load(R4)\n"
        "    with power(TB.P, ret=N2):\n"
        "        load(R5)",
    ),
    ["TB-1", "TB-1", "TB-2", "TB-2", "TB-3", "TB-3", "TB-4", "TB-4", "TB-5"],
)

# A block from a bank of twenty loads runs onto two more pages. The build lands two loads on
# each terminal from TB-2 to TB-10, and the last load on TB-11. Each load's line draws its
# terminal on every page, as on the first.
ACROSS_PAGES = "screws, a block from a bank across three pages"
SHOWN[ACROSS_PAGES] = (
    panel(
        'TB = Strip("TB", [Bank("P", 30), Bank("N", 6)])\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, 21)),
        "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n"
        + "".join(f"    load(R{n})\n" for n in range(1, 21)),
    ),
    ["TB-1", "TB-1", *(f"TB-{n}" for n in range(2, 11) for _ in range(2)), "TB-11"],
)
SOURCES.update({name: source for name, (source, _) in SHOWN.items()})
TEXTS = sorted(SOURCES)


def _probe(name: str, folder: Path) -> tuple[BuiltProject, Placements]:
    built = build_text(folder, SOURCES[name], "panel.py")[1]
    return built, layout(built)


@pytest.mark.parametrize("name", TEXTS)
def test_each_wire_of_each_probe_is_drawn_but_the_known_gaps(tmp_path: Path, name: str) -> None:
    found = oracle.undrawn_wires(*_probe(name, tmp_path))
    assert sorted(line.split(": ")[0] for line in found) == sorted(PROBE_GAPS.get(name, {}))


def _texts(item: Item) -> list[str]:
    """Return every text that *item* prints."""
    if isinstance(item, Text):
        return [item.text]
    if isinstance(item, Group):
        return [text for child in item.items for text in _texts(child)]
    return []


@pytest.mark.parametrize("name", sorted(SHOWN))
def test_each_line_shows_the_screw_that_the_build_lands_it_on(tmp_path: Path, name: str) -> None:
    built, placements = _probe(name, tmp_path)
    printed = [
        text
        for plan in placements.sheets
        for item in draw_sheet(built, plan).items
        for text in _texts(item)
    ]
    expected = SHOWN[name][1]
    for text in expected:
        assert printed.count(text) >= expected.count(text), (text, printed)


def test_each_child_of_a_block_from_a_bank_shows_its_terminal(tmp_path: Path) -> None:
    # Every child of the block starts at the terminal of TB that the build lands its wire on.
    # The child's line draws that terminal left of the child's first part, unless the line
    # comes straight from the terminal that starts the block, TB-1.
    built, placements = _probe(EVERY_KIND, tmp_path)
    assert oracle.undrawn_wires(built, placements) == []
    (plan,) = placements.sheets
    # The first pin of each child: the row, the load, the sense, the feed, the two branches of
    # the `Or`, and the loads of the nested blocks.
    children = ["LS1:1", "R2:A1", "PLC1:X1", "TB2:1", "LS2:1", "LS3:1", "R4:A1", "R5:A1"]
    terminals = {w.end: w.start for w in built.wires if w.start.startswith("TB:")}
    assert set(children) <= set(terminals)
    for child in children:
        part = next(
            p for p in plan.parts if any(pin.pin == child for line in p.ref.pins for pin in line)
        )
        screw = terminals[child]
        if screw == "TB:1":
            continue
        assert any(
            other.name == screw and other.ys[0] == part.ys[0] and other.x < part.x
            for other in plan.parts
        ), (child, screw)


@st.composite
def bank_blocks(draw: st.DrawFn) -> str:
    """Return a drawing with one block from a bank, made of children that Hypothesis picks.

    Each child is one of these:

    - a row, or a load, a sense or a feed with no row
    - a row that starts from an output of the PLC
    - a row that runs from a terminal of TB2 into an output of the PLC, which brings a wire
      of its own into V1
    - an `Or` row, with two or three branches, where a branch may be an `And` of two
      switches
    - a nested block, with or without a `ret=` of its own, that holds children of the same
      kinds, up to two levels deep

    Up to 30 children make some blocks run onto more pages.
    """
    counts = {"R": 0, "LS": 0, "X": 0, "Y": 0, "TB2": 0}

    def next_tag(kind: str) -> str:
        counts[kind] += 1
        return f"{kind}{counts[kind]}"

    def child(depth: int) -> list[str]:
        kinds = ["load", "row", "or", "sense", "output", "terminal output", "feed"]
        kind = draw(st.sampled_from(kinds + (["power", "power ret"] if depth else [])))
        if (
            kind == "sense"
            and counts["X"] >= 8
            or kind in ("output", "terminal output")
            and counts["Y"] >= 6
            or kind in ("feed", "terminal output")
            and counts["TB2"] >= 8
        ):
            kind = "load"
        match kind:
            case "load":
                return [f"load({next_tag('R')})"]
            case "row":
                return [f"with wire({next_tag('LS')}): load({next_tag('R')})"]
            case "or":
                branches = []
                for _ in range(draw(st.integers(2, 3))):
                    if draw(st.booleans()):
                        branches.append(next_tag("LS"))
                    else:
                        branches.append(f"And({next_tag('LS')}, {next_tag('LS')})")
                return [f"with wire(Or({', '.join(branches)})): load({next_tag('R')})"]
            case "sense":
                return [f"sense(PLC1.x[{next_tag('X')[1:]}])"]
            case "output":
                return [f"with wire(PLC1.y[{next_tag('Y')[1:]}]): load({next_tag('R')})"]
            case "terminal output":
                terminal, output = next_tag("TB2")[3:], next_tag("Y")[1:]
                return [f"with wire(TB2[{terminal}], PLC1.y[{output}]): load({next_tag('R')})"]
            case "feed":
                return [f"feed(TB2[{next_tag('TB2')[3:]}])"]
            case _:
                ret = ", ret=N2" if kind == "power ret" else ""
                body = [line for _ in range(draw(st.integers(1, 3))) for line in child(depth - 1)]
                return [f"with power(TB.P{ret}):", *(f"    {line}" for line in body)]

    body = [line for _ in range(draw(st.integers(1, 30))) for line in child(2)]
    return bank("".join(f"{line}\n" for line in body))


def bank(children: str) -> str:
    """Return a drawing with one block from a bank, as `bank_blocks()` makes it, that holds *children*.

    *children* are the lines of the block, each indented as at the top
    of a file. The drawing declares each relay and each switch that they
    name.
    """
    relays = max((int(n) for n in re.findall(r"\bR(\d+)\b", children)), default=0)
    switches = max((int(n) for n in re.findall(r"\bLS(\d+)\b", children)), default=0)
    devices = (
        'TB = Strip("TB", [Bank("P", 80), Bank("N", 4)])\n'
        'TB2 = Strip("TB2", [Terminals(8)])\n'
        'PLC1 = Click("PLC1", "PLC", part="C0-10DD2E-D").unused()\n'
        + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, relays + 1))
        + "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, switches + 1))
    )
    sheet = "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n"
    return "from ferrule.hardware.automationdirect import *\n" + panel(
        devices, sheet + "".join(f"    {line}\n" for line in children.splitlines())
    )


def _bank_block_is_drawn(text: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        built = build_text(Path(folder), text, "panel.py")[1]
    assert oracle.undrawn_wires(built, layout(built)) == []


# How many blocks from a bank the usual run lays out. They are the same on every run.
FEW_BLOCKS = 10


def test_a_fixed_set_of_blocks_from_a_bank_is_drawn() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test, as in tests/test_shapes.py.
    @settings(max_examples=FEW_BLOCKS, derandomize=True, database=None, deadline=None)
    @given(bank_blocks())
    @example(SOURCES[EVERY_KIND])
    @example(SOURCES[ACROSS_PAGES])
    def run(text: str) -> None:
        _bank_block_is_drawn(text)

    run()


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(bank_blocks())
def test_every_block_from_a_bank_is_drawn(text: str) -> None:
    _bank_block_is_drawn(text)


def test_a_block_from_a_bank_that_starts_with_a_nested_block_runs_onto_a_page() -> None:
    # Hypothesis found this drawing with `bank_blocks()`. The block's lines on its first page
    # start at TB-1 to TB-5, so the rail there names the tag alone, "TB / P". On the second
    # page R6 and R7 both start at TB-6, so the rail names "TB-6 / P".
    switches = "".join(f'LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, 13))
    ors = [", ".join(f"And(LS{n}, LS{n + 1})" for n in range(k, k + 6, 2)) for k in (1, 7)]
    _bank_block_is_drawn(
        panel(
            'TB = Strip("TB", [Bank("P", 80), Bank("N", 4)])\n'
            + "".join(f"{_RELAY.format(n=n)}\n" for n in range(1, 8))
            + switches,
            "with power(P): feed(TB.P)\nwith power(TB.P, ret=N1):\n"
            "    with power(TB.P):\n"
            f"        with wire(Or({ors[0]})): load(R1)\n"
            f"        with wire(Or({ors[1]})): load(R2)\n"
            "        load(R3)\n"
            "    load(R4)\n    load(R5)\n"
            "    with power(TB.P):\n        load(R6)\n"
            "    with power(TB.P):\n        load(R7)",
        )
    )


def _retext(item: Item, old: str, new: str) -> Item:
    """Return *item* with each text *old* written as *new*."""
    if isinstance(item, Text) and item.text == old:
        return replace(item, text=new)
    if isinstance(item, Group):
        return replace(item, items=tuple(_retext(child, old, new) for child in item.items))
    return item


# A probe, a name that it prints, the same name with a wrong screw, and what the oracle reports
# then: the wires that the sheet leaves undrawn, and the name (decisions #179).
WRONG_SCREWS = [
    # R1's Return pin is pinned to R2:A2 and to TB:3, so its line ends at "R2 A2, TB-3 / N1".
    (
        "screws, a loop of returns through a bank",
        "R2 A2, TB-3 / N1",
        "R2 A2, TB-4 / N1",
        ["R2 A2, TB-4 / N1", "TB:3>R1:A2"],
    ),
    # Two blocks start from the two minus screws of PS1, and each rail's name gives its screw.
    (
        "screws, rows from both minus screws of a supply",
        "PS1 -2 / 2",
        "PS1 - / 2",
        ["PS1 - / 2", "PS1:-2>R2:A2"],
    ),
    # A screw on another point than the name's.
    ("screws, one load returns to a bank", "TB-4 / N1", "TB-4 / P", ["TB-4 / P", "TB:4>R1:A2"]),
    # A screw that no wire from the lines at the name ends at.
    ("screws, one load returns to a bank", "TB-4 / N1", "TB-4, TB-6 / N1", ["TB-4, TB-6 / N1"]),
    # The two returns land on TB-4 and TB-5, and each line draws its terminal. No wire from
    # the lines at a rail that gives TB-7 ends there.
    ("screws, two loads return to a bank", "TB / N1", "TB-7 / N1", ["TB-7 / N1"]),
]


@pytest.mark.parametrize(("probe", "old", "new", "reported"), WRONG_SCREWS)
def test_a_name_that_gives_the_wrong_screw_is_reported(
    tmp_path: Path, probe: str, old: str, new: str, reported: list[str]
) -> None:
    built, placements = _probe(probe, tmp_path)
    scenes = {plan.label: draw_sheet(built, plan) for plan in placements.sheets}
    assert oracle.undrawn_wires(built, placements, scenes) == []
    assert any(repr(old) in repr(scene) for scene in scenes.values())
    wrong = {
        label: replace(scene, items=tuple(_retext(item, old, new) for item in scene.items))
        for label, scene in scenes.items()
    }
    found = oracle.undrawn_wires(built, placements, wrong)
    assert sorted(line.split(": ")[0] for line in found) == sorted(reported)


def test_a_return_through_the_wrong_terminal_of_a_bank_is_reported(tmp_path: Path) -> None:
    # The `ret=` of the block is the bank TB.N, and the build lands R1:A2 on TB:4 and R2:A2 on
    # TB:5. The line from R1 draws TB-4 before the rail "TB / N1" (decisions #179). The feed of
    # TB.N draws TB-4 too, higher on the page, and keeps its name.
    built, placements = _probe("screws, two loads return to a bank", tmp_path)
    assert oracle.undrawn_wires(built, placements) == []
    (plan,) = placements.sheets
    fours = [part for part in plan.parts if part.name == "TB:4"]
    assert len(fours) == 2
    lower = max(fours, key=lambda part: part.ys[0])
    parts = tuple(replace(part, name="TB:9") if part is lower else part for part in plan.parts)
    sheets = (replace(plan, parts=parts),)
    found = oracle.undrawn_wires(built, replace(placements, sheets=sheets))
    assert [line.split(": ")[0] for line in found] == ["TB:4>R1:A2"]


def test_a_wire_that_ends_at_a_bank_prints_the_tag_and_the_bank(tmp_path: Path) -> None:
    # The bank P has one terminal, so the build ends LS2's wire at the bank and reports
    # `strip-too-small`. The symbol on LS2's line prints "TB-P".
    text = panel(
        'TB = Strip("TB", [Bank("P", 1)])\n'
        'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")\n'
        f"{_R1}\n{_R2}",
        "with power(P): feed(TB.P)\nwith power(P, ret=N1):\n"
        "    with wire(TB.P, LS1): load(R1)\n    with wire(TB.P, LS2): load(R2)",
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert "TB:P>LS2:1" in {wire.id for wire in built.wires}
    assert "strip-too-small" in {finding.code for finding in built.findings}
    placements = layout(built)
    printed = [
        text
        for plan in placements.sheets
        for item in draw_sheet(built, plan).items
        for text in _texts(item)
    ]
    assert printed.count("TB-P") == 1
    assert "TB.P" not in printed


def _old_landing(
    walk: rungs._Walk,
    pins: Sequence[str],
    wire: str | None,
    ret: rungs._Ret | None,
    point: str | None,
) -> rungs._Landing:
    """Run each return on the block's point into the rail, and end each other at its point's name."""
    if ret is not None and rungs._same(point, ret.point):
        return rungs._Landing("rail")
    return rungs._Landing("end", None, walk._name(point) or "?")


def _old_rail_text(
    walk: rungs._Walk, tag: str, pin: str | None, point: str | None, name: str
) -> tuple[str, frozenset[str]]:
    """Name a rail by its tag and its point's name, such as "TB / N1", and give no screw."""
    return f"{tag} / {name}", frozenset()


_EVERY_KIND_OLD = [
    "TB:2>PLC1:X1",
    "TB:2>R2:A1",
    "TB:3>LS2:1",
    "TB:3>TB2:1",
    "TB:4>LS3:1",
    "TB:4>R4:A1",
    "TB:5>R5:A1",
]
_ACROSS_PAGES_OLD = [f"TB:{(n + 2) // 2}>R{n}:A1" for n in range(2, 21)]
# The pins of the branches of the `Or` of EVERY_KIND.
_BRANCHES = {"LS2:1", "LS2:2", "LS3:1", "LS3:2"}

# What the oracle reports for each drawing of SHOWN when the layout draws it without the rule
# of decisions #179: by the drawing, and by the part of the rule that is left out. With
# "starts", no line draws the screw that it starts from. With "or", only the branches of an
# `Or` leave it out. With "all", no line or rail's name gives a screw either, and each return
# on the block's point runs into the rail.
OLD_RULE = {
    # The rail "TB / P" gives no screw, so neither line meets the wire into its first pin.
    ("screws, a nested block from a bank", "starts"): ["TB:1>R1:A1", "TB:2>R2:A1"],
    ("screws, a nested block from a bank", "all"): ["TB:1>R1:A1", "TB:2>R2:A1"],
    # R2's line meets the feed's line only at the rail P, which joins neither to the other.
    ("screws, a nested block from a bank under a rail", "starts"): ["TB:1>R2:A1"],
    ("screws, a nested block from a bank under a rail", "all"): ["TB:1>R2:A1"],
    ("screws, a return to another load under a bank", "all"): ["R1:A2>R2:A2", "TB:4>R1:A2"],
    # Both returns run into the rail N1, which joins neither to the other.
    ("screws, a return to another load under a rail", "all"): ["R1:A2>R2:A2"],
    # The block starts at a terminal symbol for PS1:-2 with or without the rule, so the layout
    # draws the same lines. The text of the symbol comes from `ferrule.ladder`.
    ("screws, a block from the second minus screw of a supply", "all"): [],
    ("screws, a return to the second minus screw of a supply", "all"): [
        "PS1:-2>R1:A2",
        "PS1:->R2:A2",
    ],
    ("screws, an Or row from a bank", "starts"): ["TB:2>LS1:1", "TB:2>LS2:1"],
    ("screws, an Or row from a bank", "all"): ["TB:2>LS1:1", "TB:2>LS2:1"],
    ("screws, an odd return through a contact to a bank", "all"): ["TB:1>K1:A2", "TB:2>K1:22"],
    ("screws, one load returns to a bank", "all"): ["TB:4>R1:A2"],
    ("screws, two loads from a bank", "starts"): ["TB:2>R2:A1"],
    ("screws, two loads from a bank", "all"): ["TB:2>R2:A1"],
    ("screws, two loads return to a bank", "all"): ["TB:4>R1:A2", "TB:5>R2:A2"],
    (EVERY_KIND, "starts"): _EVERY_KIND_OLD,
    (EVERY_KIND, "all"): _EVERY_KIND_OLD,
    # TB-3 and TB-4 stand on other lines of the sheet. The line down from TB-1 at the top of
    # the block shows TB-1, so a branch that starts from it does not reach them.
    (EVERY_KIND, "or"): ["TB:3>LS2:1", "TB:4>LS3:1"],
    # Every load but R1, on each of the three pages.
    (ACROSS_PAGES, "starts"): _ACROSS_PAGES_OLD,
    (ACROSS_PAGES, "all"): _ACROSS_PAGES_OLD,
}


@pytest.mark.parametrize(("probe", "left_out"), sorted(OLD_RULE))
def test_a_drawing_without_the_screw_rule_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, probe: str, left_out: str
) -> None:
    built = build_text(tmp_path, SOURCES[probe], "panel.py")[1]
    assert oracle.undrawn_wires(built, layout(built)) == []
    lead = rungs._Walk._lead
    monkeypatch.setattr(
        rungs._Walk,
        "_lead",
        lambda walk, pins, ends: (
            lead(walk, pins, ends)
            if left_out == "or" and not {pin.pin for pin in pins} <= _BRANCHES
            else ends
        ),
    )
    if left_out == "all":
        monkeypatch.setattr(rungs._Walk, "_landing", _old_landing)
        monkeypatch.setattr(rungs._Walk, "_rail_text", _old_rail_text)
    found = oracle.undrawn_wires(built, layout(built))
    assert sorted(line.split(": ")[0] for line in found) == sorted(OLD_RULE[probe, left_out])


def test_each_drawing_of_shown_is_drawn_without_the_screw_rule() -> None:
    assert {probe for probe, left_out in OLD_RULE if left_out == "all"} == set(SHOWN)


def _without_figures(scene: Scene) -> Scene:
    kept = tuple(i for i in scene.items if not (isinstance(i, Group) and i.classes == ("figure",)))
    return replace(scene, items=kept)


def _kept(built: BuiltProject, placements: Placements, name: str) -> list[str]:
    """Return each wire that stays drawn when the sheets leave out the lines that it has.

    A wire whose ends a figure draws stays drawn, because the reader can
    follow the stubs of the figure. The check finds the wire again when the
    figures are left out too.
    """
    scenes = {plan.label: draw_sheet(built, plan) for plan in placements.sheets}
    bare = {label: _without_figures(scene) for label, scene in scenes.items()}
    base = oracle.undrawn_wires(built, placements, scenes)
    kept: list[str] = []
    for wire in built.wires:
        if any(line.startswith(f"{wire.id}:") for line in base):
            continue
        if not any(w.wire == wire.id for plan in placements.sheets for w in plan.wires):
            continue
        sheets = tuple(
            replace(plan, wires=tuple(w for w in plan.wires if w.wire != wire.id))
            for plan in placements.sheets
        )
        cut = replace(placements, sheets=sheets)

        def reported(found: dict[str, Scene], cut: Placements = cut, wire: str = wire.id) -> bool:
            return any(
                line.startswith(f"{wire}:") for line in oracle.undrawn_wires(built, cut, found)
            )

        if reported(scenes):
            continue
        if (name, wire.id) not in DRAWN_ELSEWHERE and reported(bare):
            continue
        kept.append(wire.id)
    return kept


@pytest.mark.parametrize("name", TEXTS)
def test_a_wire_without_its_lines_is_reported_on_each_probe(tmp_path: Path, name: str) -> None:
    expected = sorted(wire for (probe, wire) in DRAWN_ELSEWHERE if probe == name)
    assert sorted(_kept(*_probe(name, tmp_path), name)) == expected


def test_a_wire_without_its_lines_is_reported_on_tumbler_and_the_pump(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    assert _kept(*tumbler, "tumbler") == []
    pump = ferrule.build(ferrule.record(TUMBLER.parent.parent / "pump" / "pump.py"))
    assert _kept(pump, layout(pump), "pump") == []


def test_a_terminal_of_a_figure_with_no_stub_is_reported(
    tumbler: tuple[BuiltProject, Placements], undrawn: dict[str, str]
) -> None:
    # Only the figure of PLC1 draws C1, with a stub to the name 0vdc. Without the stub, C1
    # joins nothing.
    built, placements = tumbler
    scenes = {plan.label: draw_sheet(built, plan) for plan in placements.sheets}

    def strip(item: Item) -> Item:
        if not isinstance(item, Group):
            return item
        if item.classes == ("pin",) and ("pin", "PLC1:C1") in item.data:
            kept = tuple(s for s in item.items if not (isinstance(s, Line) and s.role == "line"))
            return replace(item, items=kept)
        return replace(item, items=tuple(strip(child) for child in item.items))

    scenes["4"] = replace(scenes["4"], items=tuple(strip(item) for item in scenes["4"].items))
    found = oracle.undrawn_wires(built, placements, scenes)
    assert sorted(found) == sorted(
        ["0vdc>PLC1:C1: no drawn path joins 0vdc to PLC1:C1", *undrawn.values()]
    )
