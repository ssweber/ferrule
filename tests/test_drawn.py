"""Every wire of the build is drawn. A path of drawn lines and names joins its two ends.

`oracle.undrawn_wires` reads the laid-out sheets and the built project, and
never the point or the wire that the layout gives a line. The tests below
run it over each wire of Tumbler, the pump and the probe drawings of
`tests/test_ladder.py`. They also take out the lines of each wire in turn,
and the check must then report that wire. `check()` of
`tests/test_shapes.py` runs it over every generated and composed drawing.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import oracle
import pytest
from test_build import TUMBLER, build_text
from test_ladder import PROBES

import ferrule
from ferrule.built import BuiltProject
from ferrule.ladder import draw_sheet
from ferrule.layout import Placements, layout
from ferrule.scene import Group, Item, Line, Scene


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
BANK = "a bank return shows its screw (Sam, 2026-12-09); the layout does not draw it yet"
SCREW_NAME = (
    "a block from one of several screws on one point shows its screw (follows Sam's"
    " ruling of 2026-12-09); the layout does not draw it yet"
)
TERMINAL = (
    "a return on a terminal shows its screw (Sam, 2026-12-09); the layout does not draw it yet"
)
RETURN_ON_PIN = (
    "a return on another part's pin shows that pin (Sam, 2026-12-09); the layout ends it at"
    " the rail's name"
)
RETURN_ON_CORE = (
    "a return on a cable core shows that core (Sam, 2026-12-09); the layout ends it at the"
    " rail's name"
)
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
    "screws, a .pin() to the second minus screw, in a block with ret=": {"PS1:-2>R1:A2": PIN_ONLY},
    "screws, a .pin() to the second of two joined screws": {"D1:3>R2:A2": PIN_ONLY},
    "screws, a bank in a loop through a jumpered run": {"TB:1>R5:13": PIN_ONLY},
    "screws, a fed part feeds the second pin of a run in a loop": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a jumpered run in a loop": {"R1:A2>R5:1": PIN_ONLY, "R5:2>R1:A2": PIN_ONLY},
    "screws, a loop leaves from the pin that the row feeds": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a loop through two terminals": {"TB:1>R1:A1": SCREW_NAME, "TB:2>R2:A1": SCREW_NAME},
    "screws, a ring of joined screws, and each has its own ret=": {
        "D2:3>D1:3": PIN_ONLY,
        "D1:3>D2:2": PIN_ONLY,
    },
    "screws, a row feeds the second pin of a run in a loop": {"R1:A1>R5:13": PIN_ONLY},
    "screws, a terminal fed from the second of two joined screws": {"TB:1>R2:A2": PIN_ONLY},
    "screws, a terminal in a loop through a jumpered run": {"R1:A1>R5:13": PIN_ONLY},
    "screws, returns that name each other, and a .pin() on a rail": {"N1>R1:A2": PIN_ONLY},
    "screws, rows from both minus screws of a supply": {
        "PS1:->R1:A2": SCREW_NAME,
        "PS1:-2>R2:A2": SCREW_NAME,
    },
    "screws, three rows in a loop that a .pin() feeds": {"P>R1:A1": PIN_ONLY},
    "screws, two joined screws pinned to each other": {"D1:2>D1:3": PIN_ONLY},
    "strips, joined by a wire": {"TB:1>TB:3": SCREW_NAME, "TB:3>R1:A1": SCREW_NAME},
    "strips, motor": {"TB:7>MTR1:E": MOTOR_EARTH},
    "strips, supply": {"TB:1>LS1:1": SCREW_NAME, "TB:7>R2:A2": BANK, "TB:8>R1:A2": BANK},
    "cables, cable type, and one row for two cores": {
        "CBL3:BU>PRS1:BU": RETURN_ON_CORE,
        "CBL4:BU>PRS2:BU": RETURN_ON_CORE,
    },
    "cables, prox": {"CBL3:BU>PRS1:BU": RETURN_ON_CORE},
    "cables, start and pin": {"CBL1:2>R1:A2": RETURN_ON_CORE},
    "cables, two prox on one return core": {
        "CBL3:BU>PRS1:BU": RETURN_ON_CORE,
        "CBL3:BU>PRS2:BU": RETURN_ON_CORE,
    },
    "screws, .pin() on a screw": {"R1:A2>R2:A2": RETURN_ON_PIN},
    "screws, a .pin() feeds the second pin of a run in a loop": {
        "R1:A2>R5:1": RETURN_ON_PIN,
        "R5:4>R1:A2": RETURN_ON_PIN,
    },
    "screws, a .pin() of a device declared first": {"R2:A2>R1:A2": RETURN_ON_PIN},
    "screws, a loop leaves from the pin that a .pin() feeds": {
        "R1:A2>R5:1": RETURN_ON_PIN,
        "R5:2>R1:A2": RETURN_ON_PIN,
    },
    "screws, a loop of returns through a bank": {"TB:3>R1:A2": BANK, "R1:A2>R2:A2": RETURN_ON_PIN},
    "screws, a loop of two returns through a jumpered run that a ret= feeds": {
        "R1:A2>R5:1": RETURN_ON_PIN,
        "R5:4>R2:A2": RETURN_ON_PIN,
        "R2:A2>R1:A2": RETURN_ON_PIN,
    },
    "screws, a loop through a jumpered run that a ret= feeds": {
        "R1:A2>R5:1": RETURN_ON_PIN,
        "R5:2>R1:A2": RETURN_ON_PIN,
    },
    "screws, three .pin()s in a loop that a ret= feeds": {
        "R2:A2>R3:A2": RETURN_ON_PIN,
        "R1:A2>R2:A2": RETURN_ON_PIN,
        "R3:A2>R1:A2": RETURN_ON_PIN,
    },
    "return on a terminal": {"TB:2>R1:A2": TERMINAL, "R1:A2>R2:A2": RETURN_ON_PIN},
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
TEXTS = sorted(SOURCES)


def _probe(name: str, folder: Path) -> tuple[BuiltProject, Placements]:
    built = build_text(folder, SOURCES[name], "panel.py")[1]
    return built, layout(built)


@pytest.mark.parametrize("name", TEXTS)
def test_each_wire_of_each_probe_is_drawn_but_the_known_gaps(tmp_path: Path, name: str) -> None:
    found = oracle.undrawn_wires(*_probe(name, tmp_path))
    assert sorted(line.split(": ")[0] for line in found) == sorted(PROBE_GAPS.get(name, {}))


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
