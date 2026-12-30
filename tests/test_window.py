"""A wire passes through the window of a sensor whole: `with power(L1, L2, L3), wire(CB3, CT2): load(M1)`.

`windows.py` holds the drawings. Each one is built with its windows and
without them, and the two builds are the same. `WRONG` lists what the
build reports, with the code, the message, the caret and the fix of each.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from any_lock import write_any_lock
from crossed import cross
from test_build import caret_text
from test_resolve import resolved, reverse
from test_shapes import check_grid
from ways import WAYS
from windows import DEVICES, HEAD, PASSED, SECONDARY, WINDOWS, bare, drawing

import ferrule
from ferrule.bom import bom_csv
from ferrule.built import BuiltProject, BuiltRow, BuiltWindow, windows_of
from ferrule.fieldlist import field_list_csv
from ferrule.grid import compose
from ferrule.grid.cells import NAME_KINDS, Glyph, Grid, cells_of
from ferrule.grid.mismatch import mismatches
from ferrule.grid.nets import check
from ferrule.grid.page import Page, package
from ferrule.ids import TerminalId, WireId
from ferrule.iolist import io_list_csv
from ferrule.lock import read_lock
from ferrule.style import Style
from ferrule.terminallist import terminal_list_csv
from ferrule.wirelist import wire_list_csv


def build(tmp_path: Path, text: str) -> BuiltProject:
    """Build *text*. The recorder may report mistakes in it."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def reported(built: BuiltProject) -> list[str]:
    """Return the code of each error and each warning of *built*."""
    return [f.code for f in built.findings if f.level != "info"]


def wires_of(built: BuiltProject) -> dict[tuple[str, str], str | None]:
    """Return the number of each wire of *built*, by its two ends."""
    return {(str(w.start), str(w.end)): w.number for w in built.wires}


def data(built: BuiltProject) -> dict[str, Any]:
    """Return *built* as plain data, without its findings and the rows of its sheets."""
    return {k: v for k, v in built.as_dict().items() if k not in ("findings", "sheets")}


def rows_of(built: BuiltProject) -> list[BuiltRow]:
    """Return each wire header of *built*, in the order of the file."""
    found: list[BuiltRow] = []

    def walk(blocks: Any) -> None:
        for block in blocks:
            if isinstance(block, BuiltRow):
                found.append(block)
            walk(getattr(block, "body", ()))

    for sheet in built.sheets:
        walk(sheet.blocks)
    return found


# ── The build ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", PASSED)
def test_a_window_changes_no_point_no_wire_and_no_list(tmp_path: Path, name: str) -> None:
    passed, plain = (
        build(tmp_path, WINDOWS[name]),
        build(tmp_path, bare(PASSED[name])),
    )
    assert reported(passed) == []
    # Without the row, only the window that stays empty is reported.
    assert set(reported(plain)) == {"unconnected-window"}
    assert data(passed) == data(plain)
    # A list starts with one note. The one of *plain* counts its errors, and the one of *passed*
    # says that it is a draft.
    passed.draft_note = ""
    for text in (wire_list_csv, field_list_csv, terminal_list_csv, bom_csv, io_list_csv):
        assert text(passed) == text(plain).split(" may be wrong.\n")[-1]


@pytest.mark.parametrize("name", PASSED)
def test_the_order_of_the_file_changes_nothing_that_a_window_decides(
    tmp_path: Path, name: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(WINDOWS[name], encoding="utf-8")
    forward = ferrule.build(ferrule.record(path))
    assert resolved(ferrule.build(reverse(ferrule.record(path)))) == resolved(forward)


def test_the_wire_through_a_window_is_one_wire_with_one_number(tmp_path: Path) -> None:
    built = build(tmp_path, WINDOWS["three phases in a header inside another"])
    wires = wires_of(built)
    assert [wires[f"CB3:{n}", f"MTR1:T{k}"] for n, k in ((2, 1), (4, 2), (6, 3))] == [
        "T1",
        "T2",
        "T3",
    ]
    # The sensor has a wire on each screw of its secondary, and no other.
    assert [ends for ends in wires if "CT2" in str(ends)] == [
        ("CT2:X1", "PM2:I1"),
        ("CT2:X2", "PM2:I2"),
    ]


def test_a_header_lists_each_window_in_its_place(tmp_path: Path) -> None:
    row = rows_of(build(tmp_path, WINDOWS["two sensors on one wire"]))[0]
    assert [getattr(item, "device", "") for item in row.items] == ["CB3", "CT2", "CT5", "OL1"]
    window = row.items[1]
    assert isinstance(window, BuiltWindow)
    assert (window.part, window.line) == ("line", None)
    assert [str(wire) for wire in window.wires] == [
        "CB3:2>OL1:1L1",
        "CB3:4>OL1:3L2",
        "CB3:6>OL1:5L3",
    ]


def test_a_group_lists_each_sensor_with_its_line_and_the_wire_of_that_line(tmp_path: Path) -> None:
    (sheet,) = [s for s in build(tmp_path, WINDOWS["a sensor on each line"]).sheets if s.blocks]
    found = [(w.device, w.line, [str(wire) for wire in w.wires]) for _, w in windows_of(sheet)]
    assert found == [
        ("CT1", 0, ["OL1:2T1>TB1:1"]),
        ("CT3", 1, ["OL1:4T2>TB1:2"]),
        ("CT4", 2, ["OL1:6T3>TB1:3"]),
    ]


def test_a_window_adds_nothing_to_the_lock(tmp_path: Path) -> None:
    built = build(tmp_path, WINDOWS["terminals and a cable"])
    write_any_lock(built, tmp_path / "with.lock")
    write_any_lock(build(tmp_path, bare(PASSED["terminals and a cable"])), tmp_path / "bare.lock")
    text = (tmp_path / "with.lock").read_text(encoding="utf-8")
    assert text == (tmp_path / "bare.lock").read_text(encoding="utf-8")
    assert "CT2.line" not in text
    assert read_lock(tmp_path / "with.lock").findings == []


def test_the_name_of_a_switch_with_a_window_and_a_contact_needs_the_part(tmp_path: Path) -> None:
    devices = (
        'with MAIN: CS1 = CurrentSwitch("CS1"); LT1, LT2 = PilotLight("LT1"), PilotLight("LT2")'
    )
    rows = (
        "    with power(P, ret=N), wire({}): load(LT1)\n"
        "    with power(P, ret=N), wire(CS1.contact): load(LT2)\n"
    )
    text = f'{HEAD}{devices}\nwith Sheet("S"):\n{rows}'
    built = build(tmp_path, text.format("CS1.line"))
    assert reported(built) == []
    assert wires_of(built)["P", "LT1:X1"] == "P"
    assert ("CS1:14", "LT2:X1") in wires_of(built)
    assert "no-default" in reported(build(tmp_path, text.format("CS1")))


@pytest.mark.parametrize("verb", ["load", "feed"])
def test_a_row_that_ends_on_the_name_of_a_sensor_says_where_the_line_goes(
    tmp_path: Path, verb: str
) -> None:
    text = (
        f'{HEAD}with MAIN: CT1 = CurrentTransformer("CT1"); LT1 = PilotLight("LT1"); '
        'PM1 = Meter("PM1")\nwith Sheet("S"):\n'
        "    with power(P, ret=N)ROW\n    with power(CT1): sense(PM1.current)\n"
    )
    built = build(tmp_path, text.replace("ROW", f": load(LT1); {verb}(CT1)"))
    assert reported(built) == ["wrong-verb"]
    (found,) = [f for f in built.findings if f.level != "info"]
    place = "name it in the wire() header of the row whose line it measures, with "
    assert found.hint == f"{place}wire(CT1), or start from it with power(CT1)"
    assert reported(build(tmp_path, text.replace("ROW", ", wire(CT1): load(LT1)"))) == []


@pytest.mark.parametrize(
    ("kind", "verb", "codes"),
    [
        # sense() on a transformer starts from its secondary, and says nothing of its window.
        ("CurrentTransformer", "sense", ["unconnected-window", "wrong-verb"]),
        # The name of a switch means its contact.
        ("CurrentSwitch", "load", ["unconnected-window", "wrong-verb"]),
        ("CurrentSwitch", "sense", ["unconnected-window", "wrong-verb"]),
    ],
)
def test_a_window_keeps_its_finding_when_no_hint_names_it(
    tmp_path: Path, kind: str, verb: str, codes: list[str]
) -> None:
    text = f'{HEAD}with MAIN: X1 = {kind}("X1")\nwith Sheet("S"):\n    with power(P, ret=N): {verb}(X1)\n'
    assert sorted(reported(build(tmp_path, text))) == codes


TRANSDUCER = (
    f"{HEAD}with MAIN: CT3 = CurrentTransducer("
    '"CT3", "Valve current", ma=85, signal="4..20ma"); PM1 = Meter("PM1")\n'
    'with FIELD: SV1 = GasValve("SV1")\nwith Sheet("S"):\n'
    "    with power(P, ret=N):\n        load(CT3)\n        with wire(CT3.line): load(SV1)\n"
    "    with power(CT3.out): sense(PM1.current)\n"
)
SWITCH = (
    f'{HEAD}with MAIN: CS1 = CurrentSwitch("CS1", "Lamp current"); LT1, LT2 = PilotLight("LT1"), '
    'PilotLight("LT2")\nwith Sheet("S"):\n'
    "    with power(P, ret=N), wire(CS1.line): load(LT1)\n"
    "    with power(P, ret=N), wire(CS1.contact): load(LT2)\n"
)
# A type that lists a window beside a coil, a contact and a signal, and that has a figure.
BLOCK = (
    f"{HEAD}from ferrule.parts import Contact, Load, Return, Source, Supply, Window\n"
    "class Monitor(Device):\n"
    '    drawn_as = "block"\n'
    "    line = Window()\n"
    '    power = Load(Supply("L"), Return("N"), default=True)\n'
    '    trip = Contact(no=("11", "14"))\n'
    '    out = Source("I+", "I-")\n'
    'with MAIN: CB3 = Breaker("CB3", "Pump", poles=3); PM1 = Meter("PM1"); '
    'K1 = ControlRelay("CR1").spare("contact"); GF = Monitor("GFR1", "Leakage")\n'
    'with FIELD: M1 = Motor("MTR1", "Pump").pin(Earth, PE)\nwith Sheet("S"):\n'
    "    with power(L1, L2, L3), wire(CB3, GF.line): load(M1)\n"
    "    with power(P, ret=N):\n        load(GF)\n        with wire(GF.trip): load(K1)\n"
    "    with power(GF.out): sense(PM1.current)\n"
)


def test_a_transducer_has_a_supply_an_output_and_a_window(tmp_path: Path) -> None:
    built = build(tmp_path, TRANSDUCER)
    assert reported(built) == []
    assert {("CT3:4", "PM1:I1"), ("CT3:3", "PM1:I2")} <= set(wires_of(built))


def test_a_grounded_secondary_is_an_earth_bond(tmp_path: Path) -> None:
    rows = PASSED["three phases to a motor"] + '\nwith power(CT2["X2"]): feed(PE)'
    built = build(tmp_path, drawing(rows))
    assert reported(built) == []
    assert [str(bond.point) for bond in built.bonds] == ["CT2:X2"]


def test_a_spare_sensor_needs_no_wire_through_its_window(tmp_path: Path) -> None:
    text = f'{HEAD}with MAIN: CT1 = CurrentTransformer("CT1").spare()\nwith Sheet("S"): pass\n'
    assert reported(build(tmp_path, text)) == []


LAMPS = """\
with power(P), wire(CB1) as p1: pass
with power(p1, ret=N){}: load(LT1)
with power(p1, ret=N):
    load(LT2)
    load(LT3)
"""


def test_a_chain_leaves_out_the_wire_that_alone_passes_a_window(tmp_path: Path) -> None:
    chained = build(tmp_path, drawing(LAMPS.format("")))
    assert {("LT1:X1", "LT2:X1"), ("LT2:X1", "LT3:X1")} <= set(wires_of(chained))
    # A wire from LT1 to LT2 would bring the current of LT2 and LT3 through the window too.
    passed = build(tmp_path, drawing(LAMPS.format(", wire(CT1)")))
    assert reported(passed) == []
    assert {("CB1:2", "LT1:X1"), ("CB1:2", "LT2:X1"), ("LT2:X1", "LT3:X1")} <= set(wires_of(passed))


# The rows after one breaker, by the sensor that the two loads of each pass through.
SETS = {
    "CT1": "with power(lamps, ret=N), wire(CT1):\n    load(LT1)\n    load(LT2)\n",
    "CT3": "with power(lamps, ret=N), wire(CT3):\n    load(LT3)\n    load(LT4)\n",
    "none": "with power(lamps, ret=N):\n    load(LT3)\n    load(LT4)\n",
    "one": "with power(lamps, ret=N): load(LT3)\n",
}


@pytest.mark.parametrize("first", [True, False], ids=["CT1 first", "CT1 last"])
@pytest.mark.parametrize(
    ("other", "path"),
    [("CT3", " and to LT3:X1, LT4:X1"), ("none", " and to LT3:X1, LT4:X1"), ("one", "")],
)
def test_the_wires_through_the_same_windows_are_a_chain_of_their_own(
    tmp_path: Path, other: str, path: str, first: bool
) -> None:
    rows = [SETS["CT1"], SETS[other]] if first else [SETS[other], SETS["CT1"]]
    built = build(
        tmp_path, drawing("with power(P), wire(CB1) as lamps: pass\n" + "".join(rows).rstrip())
    )
    assert reported(built) == []
    wires = {("CB1:2", "LT1:X1"), ("LT1:X1", "LT2:X1"), ("CB1:2", "LT3:X1")}
    if path:
        wires.add(("LT3:X1", "LT4:X1"))
    assert wires <= set(wires_of(built))
    if first:
        (chained,) = [f.message for f in built.findings if f.code == "chained"]
        assert f"CB1:2 is chained to LT1:X1, LT2:X1{path}." in chained


def test_the_order_of_the_rows_does_not_decide_which_wires_through_a_window_are_chained(
    tmp_path: Path,
) -> None:
    # LT1 and LT2 accept one wire each, so no chain through CT1 fits. Then no wire moves.
    small = (
        'with MAIN: CB1 = Hub("CB1"); LT1, LT2 = Small("LT1"), Small("LT2")\n'
        'with MAIN: LT3 = PilotLight("LT3"); LT4 = PilotLight("LT4")\n'
    )
    types = (
        "from ferrule.parts import Contact, Load, Pin, Return\n"
        "class Hub(Device):\n"
        '    poles = Contact(no=(Pin("1"), Pin("2", wires=3)), default=True)\n'
        "class Small(Device):\n"
        '    lamp = Load(Pin("X1", wires=1), Return("X2"), symbol="lamp", default=True)\n'
    )
    found = []
    for sets in (("CT1", "CT3"), ("CT3", "CT1")):
        rows = "with power(P), wire(CB1) as lamps: pass\n" + "".join(SETS[n] for n in sets)
        sheet = "".join(f"    {row}\n" for row in rows.splitlines())
        sensors = "".join(f"{DEVICES[n]}\n" for n in ("CT1", "CT3"))
        meters = "".join(f"    {SECONDARY[n]}\n" for n in ("CT1", "CT3"))
        built = build(tmp_path, f'{HEAD}{types}{small}{sensors}with Sheet("S"):\n{sheet}{meters}')
        found.append((reported(built), set(wires_of(built))))
    assert found[0] == found[1]
    assert found[0][0] == ["screw-full"]


PARALLEL = {
    "two breakers": (
        "with power(L1, L2, L3), wire(Or(CB3, CB4), CT2):\n    load(M1)\n    load(M2)",
        {("CB3:2", "MTR1:T1"), ("MTR1:T1", "MTR2:T1")},
    ),
    "two contacts": (
        "with power(P, ret=N), wire(Or(K1.contact[1], K1.contact[2]), CT1):\n"
        "    load(LT1)\n    load(LT2)\n    load(LT3)\nwith power(P, ret=N): load(K1)",
        {("CR1:14", "LT1:X1"), ("LT1:X1", "LT2:X1"), ("LT2:X1", "LT3:X1")},
    ),
    "three contacts": (
        "with power(P, ret=N), wire(Or(K1.contact[1], K1.contact[2], K1.contact[3]), CT1):\n"
        "    load(LT1)\n    load(LT2)\nwith power(P, ret=N): load(K1)",
        {
            ("CR1:24", "CR1:14"),
            ("CR1:34", "CR1:24"),
            ("CR1:14", "LT1:X1"),
            ("LT1:X1", "LT2:X1"),
        },
    ),
}


@pytest.mark.parametrize(("rows", "wires"), PARALLEL.values(), ids=PARALLEL)
def test_the_loads_after_two_parallel_switches_and_a_window_are_chained(
    tmp_path: Path, rows: str, wires: set[tuple[str, str]]
) -> None:
    # The wires between the switches pass no window, so they are no part of the chain of the loads.
    built = build(tmp_path, drawing(rows))
    assert reported(built) == []
    assert wires <= set(wires_of(built))


def test_a_chain_does_not_go_on_from_the_far_end_of_a_wire_through_a_window(tmp_path: Path) -> None:
    rows = (
        "with power(P, ret=N), wire(CB1):\n    load(LT1)\n    load(LT2)\n    load(LT3)\n"
        'with power(LT1["X1"], ret=N){}: load(LT4)'
    )
    chained = build(tmp_path, drawing(rows.format("")))
    assert ("LT4:X1", "LT2:X1") in wires_of(chained)
    # The chain ends at LT1, so only the current of LT4 passes the window.
    passed = build(tmp_path, drawing(rows.format(", wire(CT1)")))
    assert reported(passed) == []
    wires = {("CB1:2", "LT2:X1"), ("LT2:X1", "LT3:X1"), ("LT3:X1", "LT1:X1"), ("LT1:X1", "LT4:X1")}
    assert wires <= set(wires_of(passed))


# ── The findings ──────────────────────────────────────────────────────

FED = "with power(L1, L2, L3), wire(CB3): load(M1)"
PASS = "with power(L1, L2, L3), wire(CB3, (CT1, ..., ...)): load(M1)"

# The rows of each wrong form, then the code, the message, the caret and the fix.
DOTS = "not in parentheses beside a sensor, in a wire() header"
DOTS_FIX = (
    "... is for a line that goes straight past a sensor around another line of the row: "
    "with power(L1, L2, L3), wire((CT1, ..., ...)): load(M1)"
)
MIXED = (
    "a group with a sensor has a sensor or ... for each line. Write (CT1, ..., ...), "
    "and name everything else before or after that group"
)
OTHER = "not the window of a sensor, and this group has one"
ENTRIES = "write a sensor for each line, or ... for a line that goes straight on"
NESTED = "parentheses or brackets inside parentheses"
FLAT = "remove the inner parentheses or brackets"
WRONG = {
    "a window that nothing passes": (
        FED + "\n# CT1",
        (
            "unconnected-window",
            "no line passes through CT1.line",
            'CurrentTransformer("CT1", "Pump current")',
            "name it in the wire() header of the row whose line it measures: "
            "with power(L4), wire(CT1.line): ...",
        ),
    ),
    "a window in a ret=": (
        f"{PASS}\nwith power(P, ret=CT1.line): load(LT1)",
        (
            "window-point",
            "a window, and ret= names the point where a wire ends",
            "CT1.line",
            "pass the line through it in a wire() header, with wire(CT1.line): ...",
        ),
    ),
    "a window in a jumper": (
        f"{PASS}\nwith power(P): feed(TB1[1])\nwith power(TB1[1]), wire(CT1): feed(TB1[2])\n"
        "with power(TB1[2], ret=N): load(LT1)",
        (
            "window-jumper",
            "the jumper from TB1:1 to TB1:2 passes through this window",
            "CT1",
            "end the row on a terminal of another strip, or name the sensor in the row that runs "
            "to the load",
        ),
    ),
    "a window in three jumpers": (
        f"{PASS}\nwith power(L1, L2, L3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1, 2, 3]), wire(CT2): feed(TB1[4, 5, 6])\n"
        "with power(TB1[4, 5, 6]): load(M2)",
        (
            "window-jumper",
            "the jumper from TB1:1 to TB1:4 passes through this window",
            "CT2",
            "end the row on a terminal of another strip, or name the sensor in the row that runs "
            "to the load",
        ),
    ),
    "a window before an Or of names": (
        "with power(P), wire(K1.contact[1]) as A: pass\n"
        "with power(P), wire(K1.contact[2]) as B: pass\n"
        "with power(P, ret=N), wire(CT1, Or(A, B)): load(LT1)\nwith power(P, ret=N): load(K1)",
        (
            "unconnected-window",
            "no wire of the row passes through this window",
            "CT1",
            "name it between two places that a wire of the row joins. An Or of named points starts "
            "lines of its own, so name the sensor after it: wire(Or(A2, B2), CT1)",
        ),
    ),
    "a window at the end of a branch": (
        "with power(P, ret=N), wire(Or(And(K1.contact[1], CT1), K1.contact[2])): load(LT1)\n"
        "with power(P, ret=N): load(K1)",
        (
            "window-branch",
            "a window at the end of a branch of an Or",
            "CT1",
            "the branches meet on one screw, so no wire of this branch alone passes there. Write "
            "the window before a part of the branch, such as And(CT1, K2), or after the Or to "
            "measure the current of every branch",
        ),
    ),
    "a wire number on a window": (
        'with power(L1, L2, L3), wire(CB3, CT2("T1,T2,T3")): load(M1)',
        (
            "label-window",
            "wire number on a window, and the wire only passes through it",
            'CT2("T1,T2,T3")',
            'write the number on the part that the wire leaves, such as CB3("T1")',
        ),
    ),
    "a window in load()": (
        f"{PASS}\nwith power(P, ret=N): load(CT1.line)",
        (
            "wrong-verb",
            "a window, and load() takes only a Load or a Transform",
            "CT1.line",
            "pass the line through it in a wire() header, with wire(CT1.line): ...",
        ),
    ),
    "too few entries": (
        "with power(L1, L2, L3), wire(CB3, (..., CT1)): load(M1)",
        (
            "line-count",
            "has an entry for 2 lines, and the row brings 3 lines",
            "(..., CT1)",
            ENTRIES,
        ),
    ),
    "too many entries": (
        "with power(P, ret=N), wire(CB1, (CT1, ..., ...)): load(LT1)",
        (
            "line-count",
            "has an entry for 3 lines, and the row brings 1 line",
            "(CT1, ..., ...)",
            ENTRIES,
        ),
    ),
    "more sensors than lines": (
        "with power(P, ret=N), wire(CB1, (CT1, CT1)): load(LT1)",
        (
            "line-count",
            "has an entry for 2 lines, and the row brings 1 line",
            "(CT1, CT1)",
            ENTRIES,
        ),
    ),
    "a core beside a sensor": (
        "with power(L1, L2, L3), wire(CB3, (CT1, W1.BK, W1.GY)): load(M1)",
        ("bad-item", OTHER, "W1.BK", MIXED),
    ),
    "a terminal beside a sensor": (
        "with power(L1, L2, L3), wire(CB3, (CT1, ..., TB1[3])): load(M1)",
        ("bad-item", OTHER, "TB1[3]", MIXED),
    ),
    "the secondary of a sensor in a group": (
        "with power(L1, L2, L3), wire(CB3, (CT1.secondary, ..., ...)): load(M1)",
        ("bad-item", OTHER, "CT1.secondary", MIXED.replace("CT1", "CT1.line")),
    ),
    "a screw of a sensor in a group": (
        'with power(L1, L2, L3), wire(CB3, (CT1["X1"], ..., ...)): load(M1)',
        ("bad-item", OTHER, 'CT1["X1"]', MIXED.replace("CT1", "CT1.line")),
    ),
    "a group in a group": (
        "with power(L1, L2, L3), wire(CB3, ((CT1, ..., ...),)): load(M1)",
        ("bad-item", NESTED, "((CT1, ..., ...),)", FLAT),
    ),
    "a sensor and a line in a group in a group": (
        "with power(L1, L2, L3), wire(CB3, ((CT1, ...), ...)): load(M1)",
        ("bad-item", NESTED, "((CT1, ...), ...)", FLAT),
    ),
    "three sensors in a group in a group": (
        "with power(L1, L2, L3), wire(CB3, ((CT1, CT3, CT4),)): load(M1)",
        ("bad-item", NESTED, "((CT1, CT3, CT4),)", FLAT),
    ),
    "a .nc in a group": (
        "with power(L1, L2, L3), wire(CB3, (CT1.nc, ..., ...)): load(M1)",
        ("no-nc", ".nc on a part that is not a contact", "CT1.nc", "remove .nc and write CT1"),
    ),
    "a window at the end of each branch": (
        "with power(P, ret=N), wire(Or(And(K1.contact[1], CT1), And(K1.contact[2], CT3))):"
        " load(LT1)\nwith power(P, ret=N): load(K1)",
        (
            "window-branch",
            "a window at the end of a branch of an Or",
            "CT1",
            "the branches meet on one screw, so no wire of this branch alone passes there. Write "
            "the window before a part of the branch, such as And(CT1, K2), or after the Or to "
            "measure the current of every branch",
        ),
    ),
    "a spare window": (
        'CT1.spare("line")\nwith power(P, ret=N): load(LT1)',
        (
            "unknown-pin",
            "CurrentTransformer has no pin or part 'line'",
            '"line"',
            "use a pin (X1, X2) or a part (secondary)",
        ),
    ),
    "a ... beside cores": (
        f"{PASS}\nwith power(L1, L2, L3), wire((..., W1.BK, W1.GY)): load(M2)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a ... of its own": (
        "with power(L1, L2, L3), wire(CB3, CT2, ...): load(M1)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a sensor in brackets": (
        f"{PASS}\nwith power(L1, L2, L3), wire(CB4, [CT1, ..., ...]): load(M2)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a ... in a power()": (
        f"{PASS}\nwith power(L1, ..., ...), wire(CB4): load(M2)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a ... in a ret=": (
        f"{PASS}\nwith power(P, ret=...), wire(CB1): load(LT1)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a ... in a feed()": (
        f"{PASS}\nwith power(L1, L2, L3), wire(CB4): feed((TB1[1], ..., ...))",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a ... in a branch": (
        f"{PASS}\nwith power(P, ret=N): load(K1)\n"
        "with power(P, ret=N), wire(Or(K1.contact[1], ...)): load(LT1)",
        ("stray-dots", DOTS, "...", DOTS_FIX),
    ),
    "a window with .nc": (
        "with power(L1, L2, L3), wire(CB3, CT2.nc): load(M1)",
        ("no-nc", ".nc on a part that is not a contact", "CT2.nc", "remove .nc and write CT2"),
    ),
}


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_use_of_a_window_is_one_error_with_the_text_to_write(
    tmp_path: Path, name: str
) -> None:
    rows, (code, label, caret, fix) = WRONG[name]
    built = build(tmp_path, drawing(rows))
    found = [f for f in built.findings if f.level != "info"]
    assert [f.code for f in found] == [code], "\n".join(map(str, found))
    assert label in str(found[0])
    assert caret_text(found[0]) == caret
    assert str(found[0].hint) == fix


def test_a_row_that_ends_on_nothing_has_no_finding_about_its_sensor(tmp_path: Path) -> None:
    rows = "with power(L1, L2, L3), wire(OL1, (CT1, ..., ...)): ..."
    assert set(reported(build(tmp_path, drawing(rows)))) == {"open-wire", "unconnected-pin"}


AFTER = "There it measures all the current in the wire to that part: "
BEFORE = f"name the sensor before the last part of this header. {AFTER}"
INSTEAD = (
    "remove {}. Start each row that used it where this row starts, and name the sensor in its "
    f"header. Or name the sensor before a part. {AFTER}"
)
SHEET = "#SHEET"
# The rows of each sensor before a name, then the names, the sensor, and the header that the hint
# writes. When the header has no part, the rows with the first fix of the hint follow.
NAMED = {
    "three names": (
        "with power(L1, L2, L3), wire(CB3, CT2) as (A, B, C): ...\n"
        "with power(A, B, C): load(M1)\nwith power(A, B, C): load(M2)",
        ("(A, B, C)", "CT2", "CT2, CB3"),
    ),
    "a group and rows of one line": (
        "with power(L1, L2, L3), wire(CB3, (CT1, CT3, ...)) as (A, B, C): ...\n"
        "with power(A, ret=N1): load(LT1)\nwith power(B, ret=N1): load(LT2)\n"
        "with power(C, ret=N1): load(LT3)",
        ("(A, B, C)", "(CT1, CT3, ...)", "(CT1, CT3, ...), CB3"),
    ),
    "a header with two parts": (
        "with power(L1, L2, L3), wire(CB3, OL1, (CT1, ..., CT3)) as (A, B, C): ...\n"
        "with power(A, B, C): load(M1)",
        ("(A, B, C)", "(CT1, ..., CT3)", "CB3, (CT1, ..., CT3), OL1"),
    ),
    "an And with a part": (
        "with power(P), wire(CB1, And(K1.contact[1], CT1)) as A: ...\n"
        "with power(A, ret=N): load(LT1)\nwith power(P, ret=N): load(K1)",
        ("A", "CT1", "CB1, CT1, And(K1.contact[1])"),
    ),
    "a name that an Or joins": (
        "with power(P), wire(K1.contact[1], CT1) as A: ...\n"
        "with power(P), wire(K1.contact[2]) as B: ...\n"
        "with power(P, ret=N), wire(Or(A, B)): load(LT1)\nwith power(P, ret=N): load(K1)",
        ("A", "CT1", "CT1, K1.contact[1]"),
    ),
    "a name beside a body": (
        "with power(P, ret=N), wire(CB1, CT1) as A: load(LT1)\nwith power(A, ret=N): load(LT2)",
        ("A", "CT1", "CT1, CB1"),
    ),
    "a name beside a body that a later sheet uses": (
        "with power(L1, L2, L3), wire(CB3, (CT1, ..., ...)) as (A, B, C): load(M1)\n"
        f"{SHEET}\nwith power(A, B, C): load(M2)",
        ("(A, B, C)", "(CT1, ..., ...)", "(CT1, ..., ...), CB3"),
    ),
    "a return after a breaker": (
        "with power(N), wire(CB1, CT1) as back: feed(TB1[1])\n"
        "with power(P, ret=back): load(LT1)\nwith power(P, ret=TB1[1]): load(LT2)",
        ("back", "CT1", "CT1, CB1"),
    ),
    "a name after a terminal": (
        "with power(P), wire(CB1, TB1[1], CT1) as A: ...\nwith power(A, ret=N): load(LT1)",
        ("A", "CT1", "CB1, CT1, TB1[1]"),
    ),
    "a phase of a rail": (
        "with power(L1), wire(CT1) as A1: ...\nwith power(A1, L2, L3), wire(CB3): load(M1)",
        ("A1", "CT1", "CT1, CB1"),
        "with power(L1, L2, L3), wire((CT1, ..., ...), CB3): load(M1)",
    ),
    "a phase of a terminal": (
        "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1]), wire(CT1) as A1: ...\n"
        "with power(A1, TB1[2], TB1[3]): load(M1)",
        ("A1", "CT1", "CT1, CB1"),
        "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1, 2, 3]), wire((CT1, ..., ...)): load(M1)",
    ),
    "a return": (
        "with power(N), wire(CT1) as back: feed(TB1[1])\n"
        "with power(P, ret=back): load(LT1)\nwith power(P, ret=TB1[1]): load(LT2)",
        ("back", "CT1", "CT1, CB1"),
        "with power(N), wire(CT1): feed(TB1[1])\n"
        "with power(P, ret=N), wire(CT1): load(LT1)\nwith power(P, ret=TB1[1]): load(LT2)",
    ),
    "a rail that a later sheet uses": (
        f"with power(P, ret=N), wire(CT1) as A: load(LT1)\n{SHEET}\n"
        "with power(A, ret=N): load(LT2)",
        ("A", "CT1", "CT1, CB1"),
        f"with power(P, ret=N), wire(CT1): load(LT1)\n{SHEET}\n"
        "with power(P, ret=N), wire(CT1): load(LT2)",
    ),
    "a supply output": (
        "with power(L1, L2, L3): load(PS1)\nwith power(D, ret=D0), wire(CT1) as A: load(LT1)\n"
        "with power(A, ret=D0): load(LT2)",
        ("A", "CT1", "CT1, CB1"),
        "with power(L1, L2, L3): load(PS1)\nwith power(D, ret=D0), wire(CT1): load(LT1)\n"
        "with power(D, ret=D0), wire(CT1): load(LT2)",
    ),
    "a line and its neutral": (
        "with power(P, N), wire((..., CT1)) as (A, B): feed(TB1[1, 2])\n"
        "with power(TB1[1], ret=TB1[2]): load(LT1)\nwith power(A, ret=B): load(LT2)",
        ("(A, B)", "(..., CT1)", "(..., CT1), CB1"),
        "with power(P, N), wire((..., CT1)): feed(TB1[1, 2])\n"
        "with power(TB1[1], ret=TB1[2]): load(LT1)\n"
        "with power(P, ret=N), wire(CT1): load(LT2)",
    ),
    "a .pin()": (
        'with power(P, ret=N), wire(CT1) as A: load(LT1)\nLT2.pin("X1", A)\nLT2.pin("X2", N)',
        ("A", "CT1", "CT1, CB1"),
        "with power(P, ret=N), wire(CT1): load(LT1)\nwith power(P, ret=N), wire(CT1): load(LT2)",
    ),
    "a return in a .pin()": (
        "with power(N), wire(CT1) as back: feed(TB1[1])\nwith power(P, ret=TB1[1]): load(LT2)\n"
        "LT1.pin(Return, back)\nwith power(P): load(LT1)",
        ("back", "CT1", "CT1, CB1"),
        "with power(N), wire(CT1): feed(TB1[1])\nwith power(P, ret=TB1[1]): load(LT2)\n"
        "with power(P, ret=N), wire(CT1): load(LT1)",
    ),
    "a header inside another": (
        "with power(P, ret=N), wire(K1.contact[1]):\n    with wire(CT1) as A: load(LT1)\n"
        "    with power(A): load(LT2)\nwith power(P, ret=N): load(K1)",
        ("A", "CT1", "CT1, CB1"),
    ),
    "an Or with a branch from a point": (
        "with power(P), wire(CB1) as A: ...\n"
        "with power(P), wire(Or(A, K1.contact[1]), CT1) as B: ...\n"
        "with power(B, ret=N): load(LT1)\nwith power(P, ret=N): load(K1)",
        ("B", "CT1", "Or(A, K1.contact[1]), CT1, CB2"),
    ),
}


def sheets(rows: str) -> str:
    """Return the drawing of *rows*, with a second sheet after the line `#SHEET`."""
    return drawing(rows).replace(f"    {SHEET}\n", 'with Sheet("T"):\n')


@pytest.mark.parametrize("name", NAMED)
def test_a_name_never_follows_a_sensor(tmp_path: Path, name: str) -> None:
    rows, (names, caret, header), *_ = NAMED[name]
    built = build(tmp_path, sheets(rows))
    (found,) = [f for f in built.findings if f.level == "error"]
    assert (found.code, caret_text(found)) == ("window-name", caret)
    assert f"no part between this sensor and {names}" in str(found)
    # The hint ends with a part that the drawing does not have when the header has none.
    added = header[-3:] in ("CB1", "CB2") and header[-3:] not in rows
    lead = INSTEAD.format(names) if added else BEFORE
    assert str(found.hint) == f"{lead}with wire({header}) as {names}: ..."


@pytest.mark.parametrize("name", NAMED)
def test_the_hint_of_a_sensor_before_a_name_makes_a_drawing_with_no_finding(
    tmp_path: Path, name: str
) -> None:
    rows, (names, _, header), *instead = NAMED[name]
    end = rows.index(f") as {names}:")
    start = rows.rindex("wire(", 0, end)
    typed = f"{rows[:start]}wire({header}{rows[end:]}"
    for fixed in (typed, *instead):
        # The hint leaves the kind of the part to the user, so CB1 has a pole for each line.
        poles = f'"Lights", poles={names.count(",") + 1}'
        built = build(tmp_path, sheets(fixed).replace('"Lights", poles=1', poles))
        assert (reported(built), reported_pages(built)) == ([], []), fixed


def test_a_dots_on_a_pin_is_an_error(tmp_path: Path) -> None:
    rows = f"{PASS}\nLT1.pin(Return, ...)\nwith power(P): load(LT1)"
    built = build(tmp_path, drawing(rows))
    # As after any `.pin()` with no point, the pin itself is reported too.
    assert sorted(reported(built)) == ["stray-dots", "unconnected-pin"]


def test_a_pin_on_a_window_is_an_error(tmp_path: Path) -> None:
    text = drawing(f"{PASS}\nwith power(P): feed(TB1[1])").replace(
        'with Sheet("S")',
        'with MAIN: LT9 = PilotLight("LT9").pin("X2", CT1.line).pin("X1", TB1[1])\nwith Sheet("S")',
    )
    built = build(tmp_path, text)
    # As after any `.pin()` with no point, the pin itself is reported too.
    assert reported(built) == ["window-point", "unconnected-pin"]


# ── The page ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("text", "style"), cross(WINDOWS, WAYS))
def test_a_row_through_a_window_draws_as_a_package_that_checks_clean(
    text: str, style: Style
) -> None:
    check_grid(text, style)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    "text", [SWITCH, TRANSDUCER, BLOCK], ids=["a current switch", "a transducer", "a block"]
)
def test_a_sensor_with_another_output_draws_as_a_package_that_checks_clean(
    text: str, way: str
) -> None:
    check_grid(text, WAYS[way])


def pages(built: BuiltProject, way: str = "us") -> list[Page]:
    """Return the pages of the ladder sheets of *built*, whose package has no error and no warning."""
    found = package(built, WAYS[way])
    assert [str(f) for f in found.findings if f.level != "info"] == []
    return [page for page in found.pages if page.placed.grid.glyphs]


def reported_pages(built: BuiltProject) -> list[str]:
    """Return each error and warning of the pages of *built*."""
    return [str(f) for f in package(built).findings if f.level != "info"]


def loops(grid: Grid) -> list[Glyph]:
    """Return each loop around lines of *grid*."""
    return [glyph for glyph in grid.glyphs if glyph.kind == "window"]


@pytest.mark.parametrize(
    ("name", "way"), cross({name: name for name in WINDOWS}, {w: w for w in WAYS})
)
def test_a_loop_stands_around_each_line_that_passes_and_the_line_is_not_cut(
    tmp_path: Path, name: str, way: str
) -> None:
    built = build(tmp_path, WINDOWS[name])
    drawn: dict[str, set[WireId]] = {}
    for page in pages(built, way):
        grid = page.placed.grid
        for glyph in loops(grid):
            for line, at in enumerate(cells_of(glyph)):
                cell = grid.cells[at]
                assert (cell.token, cell.sides, cell.ports) == ("wire", "EW", ())
                come, go = grid.link(at, "W"), grid.link(at, "E")
                assert come is not None and come == go and come.wires
                if glyph.loop in (None, line):
                    drawn.setdefault(glyph.device or "", set()).update(come.wires)
    wanted: dict[str, set[WireId]] = {}
    for sheet in built.sheets:
        for _, window in windows_of(sheet):
            assert window.wires
            wanted.setdefault(window.device, set()).update(window.wires)
    assert drawn == wanted


# What stands on the track of each loop, from left to right, without the names.
ORDER = {
    "a window before the breaker": ["CT2 CB3 MTR1"],
    "a window between two parts": ["CB3 CT2 OL1 MTR1"],
    "rows from a bank": ["TB3:2 CT1 CB1 LT2", "TB3:1 CT1 LT1"],
    "rows from a bank through a window alone": ["TB3:1 CT1 CB1 LT1", "TB3:2 CT1 LT2"],
    "a bank in the header": ["CB1 CT1 TB3:1 LT1"],
    "branches from a bank": ["TB3:1 CT1 CR1 LT1", "TB3:2 CT1 CR1"],
    "a bank and an Or": ["CB1 TB3:1 CT1 CR1 LT1", "TB3:2 CT1 CR1"],
    "a branch that starts at a bank": ["TB3:1 CT1 CR1"],
    "a bank and three rows": ["TB3:1 CT1 CR1 LT1", "TB3:2 CT1 CR1 LT2", "CT1 CR1 CR1"],
    "two loads from a bank": ["TB3:1 CT1 LT1", "TB3:2 CT1 LT2"],
    "a window before a contact and a branch from a bank": ["CT1 CR1 LT1"],
    "a bank and a row through a window": ["TB3:1 CT1 CR1 LT1"],
}


@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("name", ORDER)
def test_a_loop_stands_where_the_header_names_the_sensor(
    tmp_path: Path, name: str, way: str
) -> None:
    (page,) = pages(build(tmp_path, WINDOWS[name]), way)
    grid, glyphs = page.placed.grid, page.placed.grid.glyphs

    def named(glyph: Glyph) -> str:
        """Return the tag of *glyph*, or the terminal that it draws."""
        port = grid.cells[glyph.track, glyph.column].w
        return str(port.pin) if port and isinstance(port.pin, TerminalId) else glyph.text

    found = []
    for loop in loops(grid):
        on = [g for g in glyphs if g.track == loop.track and g.kind not in NAME_KINDS]
        found.append(" ".join(named(g) for g in sorted(on, key=lambda g: g.column)))
    assert sorted(found) == sorted(ORDER[name])


def test_the_check_reports_a_wire_on_the_wrong_side_of_a_loop_and_a_missing_loop(
    tmp_path: Path,
) -> None:
    built = build(tmp_path, WINDOWS["two sensors on two wires"])
    (sheet,) = [sheet for sheet in built.sheets if sheet.blocks]
    found = compose.grid(built, sheet)
    assert check(found, built, sheet) == []

    def renamed(tags: dict[str, str]) -> Grid:
        """Return *found* with the loop of each key of *tags* under the tag beside it."""
        glyphs = tuple(
            replace(glyph, device=tags.get(glyph.device or "", glyph.device))
            if glyph.kind == "window"
            else glyph
            for glyph in found.glyphs
        )
        return replace(found, glyphs=glyphs)

    swapped = check(renamed({"CT5": "CT2", "CT2": "CT5"}), built, sheet)
    sides = [(tag, side) for tag in ("CT5", "CT2") for side in ("inside", "outside")]
    assert {(f.kind, f.text) for f in swapped} == {
        ("misplaced", f"{side} the loop of {tag}.line") for tag, side in sides
    }
    # Each of the three wires of each window is on the wrong side of two loops.
    assert len(swapped) == 12
    (warning,) = mismatches(built, sheet, (renamed({"CT5": "CT2"}),))
    assert "CT5.line is not drawn" in warning.message
    assert "the wire from L1 to CB3:1 is drawn inside the loop of CT2.line" in warning.message
    assert "Name the sensor in each row, and in each branch of an Or" in str(warning.hint)


@pytest.mark.parametrize(
    ("rows", "far"),
    [
        pytest.param(
            "with power(P): feed(TB3.P)\nwith power(TB3.P, ret=N), wire(CT1):\n"
            "    load(LT1)\n    load(LT2)",
            "LT2:X1",
            id="two loads",
        ),
        pytest.param(
            "with power(P, ret=N): load(K1)\n"
            "with power(P, ret=N), wire(TB3.P, CT1, Or(K1.contact[1], K1.contact[2])): load(LT1)",
            "CR1:23",
            id="an Or",
        ),
    ],
)
def test_one_loop_before_several_terminals_of_a_bar_has_a_warning(
    tmp_path: Path, rows: str, far: str
) -> None:
    text = drawing(rows)
    built = build(tmp_path, text)
    assert reported(built) == []
    (found,) = [f for f in package(built).findings if f.level != "info"]
    assert (found.code, found.level) == ("page-mismatch", "warning")
    assert f"the wire from TB3:2 to {far} is drawn outside the loop of CT1.line" in found.message
    assert "Name the sensor in each row, and in each branch of an Or" in str(found.hint)
    # It points at the row that names the sensor.
    (line,) = [n for n, row in enumerate(text.splitlines(), 1) if "wire(" in row and "CT1" in row]
    assert found.where.line == line


@pytest.mark.parametrize(
    ("rows", "said"),
    [
        pytest.param(
            "with power(P):\n    with wire(CB1) as A: ...\nwith power(P, ret=N):\n"
            "    with wire(Or(A, K1.contact[1]), CT1):\n"
            "        with wire(TB1[1], Or(And(A, K1.contact[2]), K1.contact[3])): load(LT2)\n"
            "with power(P, ret=N): load(K1)",
            "the wire from CB1:2 to TB1:1 is drawn outside the loop of CT1.line",
            id="on both sides",
        ),
        pytest.param(
            "with power(P, ret=N), wire(CB1) as A:\n"
            "    with wire(CT1, Or(And(A, K1.contact[1]), K1.contact[2])): load(LT2)\n"
            "with power(P, ret=N): load(K1)",
            "the wire from CB1:2 to CR1:13 is drawn inside the loop of CT1.line",
            id="after the loop",
        ),
    ],
)
def test_a_name_in_an_or_after_a_loop_has_a_warning(tmp_path: Path, rows: str, said: str) -> None:
    built = build(tmp_path, drawing(rows))
    assert reported(built) == []
    (found,) = [f for f in package(built).findings if f.level != "info"]
    assert (found.code, found.level) == ("page-mismatch", "warning")
    assert said in found.message


@pytest.mark.parametrize("way", WAYS)
def test_a_row_of_several_pages_draws_each_loop_once(tmp_path: Path, way: str) -> None:
    contacts = ", ".join(f"R{i}.contact, CT{i}" for i in range(1, 15))
    text = (
        f"{HEAD}with MAIN:\n"
        + "".join(
            f'    R{i} = ControlRelay("CR{i}").spare("coil"); '
            f'CT{i} = CurrentTransformer("CT{i}").spare("secondary")\n'
            for i in range(1, 15)
        )
        + '    LT1 = PilotLight("LT1")\n'
        + f'with Sheet("S"):\n    with power(P, ret=N), wire({contacts}): load(LT1)\n'
    )
    check_grid(text, WAYS[way])
    found = pages(build(tmp_path, text), way)
    assert len(found) > 1
    drawn = [str(glyph.device) for page in found for glyph in loops(page.placed.grid)]
    assert sorted(drawn) == sorted(f"CT{i}" for i in range(1, 15))


@pytest.mark.parametrize("way", WAYS)
def test_the_loop_and_the_secondary_each_print_where_the_other_stands(
    tmp_path: Path, way: str
) -> None:
    built = build(tmp_path, WINDOWS["three phases to a motor"])
    (page,) = pages(built, way)
    placed = page.placed
    said: dict[str, list[str]] = {}
    for entry in placed.entries:
        glyph = getattr(entry.at, "glyph", None)
        if glyph is not None and placed.grid.glyphs[glyph].device == "CT2":
            said.setdefault(placed.grid.glyphs[glyph].kind, []).append(entry.text)
    tag, description, reference = said["window"]
    assert (tag, description) == ("CT2", "Leakage")
    assert reference.startswith("(2-")
    # The secondary prints its tag, its two screws and the place of the loop.
    (back,) = [text for text in said["source"] if text.startswith("(2-")]
    assert back != reference
    assert {"CT2", "X1", "X2"} < set(said["source"])


def test_the_loop_of_a_current_switch_names_its_contact_with_a_small_contact(
    tmp_path: Path,
) -> None:
    (page,) = pages(build(tmp_path, SWITCH))
    placed = page.placed
    marks = {
        placed.grid.glyphs[glyph].part: entry.mark
        for entry in placed.entries
        if entry.layer == "references" and (glyph := getattr(entry.at, "glyph", None)) is not None
    }
    assert marks == {"line": "no", "contact": None}


@pytest.mark.parametrize("name", WRONG)
def test_a_page_with_a_fault_still_draws_the_row_of_the_window(name: str) -> None:
    check_grid(drawing(WRONG[name][0]))


@pytest.mark.parametrize("way", WAYS)
def test_three_sensors_of_a_group_stand_side_by_side_with_their_texts(
    tmp_path: Path, way: str
) -> None:
    (page,) = pages(build(tmp_path, WINDOWS["a sensor on each line"]), way)
    placed = page.placed
    found = sorted(loops(placed.grid), key=lambda glyph: glyph.column)
    assert [(g.device, g.loop, g.lines) for g in found] == [
        ("CT1", 0, 3),
        ("CT3", 1, 3),
        ("CT4", 2, 3),
    ]
    assert len({g.track for g in found}) == 1
    assert len({g.column for g in found}) == 3
    for glyph in found:
        index = placed.grid.glyphs.index(glyph)
        texts = [e.text for e in placed.entries if getattr(e.at, "glyph", None) == index]
        assert texts[:2] == [glyph.device, glyph.description]
        assert texts[2].startswith("(2-")
