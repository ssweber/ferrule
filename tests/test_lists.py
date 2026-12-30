"""The terminal list, the field connection list, the I/O list and the page of each wire.

Each list is tested on Tumbler, on the pump and on small drawings.

Tumbler's answer key is the PDF, read through what the other tests already
hold of it. The strip tables of sheets 7 and 8 give the wires on TB4 and
TB5 (examples/tumbler/README.md, "Terminals"). Sheets 4 and 5 give the
wire on each PLC channel (PDF_WIRES in test_wirelist.py). The PDF has no
terminal list, field connection list or I/O list of its own to compare
with.
"""

from __future__ import annotations

import csv
from pathlib import Path

import page_drawings as pages
import pytest
from test_banks import loads
from test_build import build_text
from test_resolve import reverse, shuffle
from test_strips import build_any
from test_wirelist import without_supply_terminals
from texts import without_ratings

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.fieldlist import COLUMNS as FIELD_COLUMNS
from ferrule.fieldlist import field_list, field_list_csv
from ferrule.grid.page import package
from ferrule.iolist import COLUMNS as IO_COLUMNS
from ferrule.iolist import io_list, io_list_csv
from ferrule.project import RecordedProject
from ferrule.terminallist import COLUMNS as TERMINAL_COLUMNS
from ferrule.terminallist import terminal_list, terminal_list_csv
from ferrule.wirelist import wire_list

EXAMPLES = Path(__file__).parent.parent / "examples"
TUMBLER = EXAMPLES / "tumbler" / "tumbler.py"
PUMP = EXAMPLES / "pump" / "pump.py"
NO_LOCK = Path("no-such-folder") / "ferrule.lock"


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER), lock=NO_LOCK)


@pytest.fixture(scope="module")
def pump() -> BuiltProject:
    return ferrule.build(ferrule.record(PUMP), lock=NO_LOCK)


# ── The terminal list ─────────────────────────────────────────────────


def test_tumbler_terminal_list_holds_the_wires_of_the_strip_tables(tumbler: BuiltProject) -> None:
    main, hmi = "MainPanel", "HMIPanel"
    assert [row[:5] for row in terminal_list(tumbler)] == [
        # Core 9 of cbl1 lands on GND, the ground of the machine (README).
        ("GND", "Tumbler", "1", "PE", "cbl1:9"),
        # ferrule numbers TB1, TB2 and TB3. The PDF doesn't say which wire is on which terminal. The
        # feeder and CB1 on TB1 are as in the box of the 480 V machine (README). The box doesn't show
        # which wire of 24vac-A is on which terminal, so TB3-2 for R5-8 is a choice of tumbler.py. The
        # build picks the terminal of each other wire.
        ("TB1", main, "1", "L1", "C2:1L1"),
        ("TB1", main, "1", "L1", "CB1:1L1"),
        ("TB1", main, "2", "L1", "C1:1L1"),
        ("TB1", main, "2", "L1", "L1"),
        ("TB1", main, "3", "L2", "C2:3L2"),
        ("TB1", main, "3", "L2", "CB1:3L2"),
        ("TB1", main, "4", "L2", "C1:3L2"),
        ("TB1", main, "4", "L2", "L2"),
        ("TB1", main, "5", "L3", "C2:5L3"),
        ("TB1", main, "5", "L3", "CB1:5L3"),
        ("TB1", main, "6", "L3", "C1:5L3"),
        ("TB1", main, "6", "L3", "L3"),
        ("TB2", main, "1", "24vdc", "24vdc"),
        ("TB2", main, "1", "24vdc", "cbl1:1"),
        ("TB2", main, "2", "24vdc", "LS4:BN"),
        ("TB2", main, "2", "24vdc", "ZL1:V1"),
        ("TB2", main, "3", "24vdc", "R5-8:16"),
        ("TB2", main, "3", "24vdc", "cbl2:1"),
        ("TB2", main, "4", "24vdc", "R4:11"),
        ("TB2", main, "4", "24vdc", "ZL1:V2"),
        ("TB2", main, "5", "24vdc", "C1:53"),
        ("TB2", main, "6", "24vdc", "C2:53"),
        ("TB2", main, "7", "0vdc", "0vdc"),
        ("TB2", main, "7", "0vdc", "cbl2:2"),
        ("TB2", main, "8", "0vdc", "LS4:BU"),
        ("TB2", main, "8", "0vdc", "ZL1:C0"),
        ("TB2", main, "9", "0vdc", "R5-8:1"),
        ("TB2", main, "9", "0vdc", "ZL1:C1"),
        ("TB2", main, "10", "0vdc", "ZL1:C2"),
        ("TB3", main, "1", "24vac-A", "24vac-A"),
        ("TB3", main, "2", "24vac-A", "R5-8:15"),
        ("TB3", main, "3", "24vac-B", "24vac-B"),
        ("TB3", main, "3", "24vac-B", "cbl1:2"),
        ("TB3", main, "4", "24vac-B", "C1:A2"),
        ("TB3", main, "5", "24vac-B", "C2:A2"),
        ("TB3", main, "6", "24vac-B", "R4:A2"),
        # Sheet 8: 15, 24, 25 and 26 on TB4. Three wires land on TB4-2.
        ("TB4", main, "1", "15", "LS3:1"),
        ("TB4", main, "1", "15", "R5-8:11"),
        ("TB4", main, "2", "24", "LS3:2"),
        ("TB4", main, "2", "24", "MTR2:1"),
        ("TB4", main, "2", "24", "R4:A1"),
        ("TB4", main, "3", "25", "MTR2:2"),
        ("TB4", main, "3", "25", "TS1:1"),
        ("TB4", main, "4", "26", "TS1:2"),
        ("TB4", main, "4", "26", "cbl1:5"),
        # Sheet 7: 24vdc on TB5-1 and 16 on TB5-4. The ground blocks, and AS1's 0 V on TB5-3, are as
        # in the box (README).
        ("TB5", hmi, "PE1", "PE", "HMI1:GND"),
        ("TB5", hmi, "PE1", "PE", "cbl2:4"),
        ("TB5", hmi, "PE2", "", "spare"),
        ("TB5", hmi, "1", "24vdc", "HMI1:+"),
        ("TB5", hmi, "1", "24vdc", "cbl2:1"),
        ("TB5", hmi, "2", "0vdc", "HMI1:-"),
        ("TB5", hmi, "2", "0vdc", "cbl2:2"),
        ("TB5", hmi, "3", "0vdc", "AS1:A2"),
        ("TB5", hmi, "4", "16", "AS1:A1"),
        ("TB5", hmi, "4", "16", "cbl2:3"),
        # The terminal module of the box, which the PDF leaves out (README). Each terminal has the
        # mark of the pin of PLC1 that it is tied to, and they stand in the order of the module.
        ("ZL1", main, "C2", "0vdc", "TB2:10"),
        ("ZL1", main, "X5", "5", "C1:54"),
        ("ZL1", main, "X6", "6", "C2:54"),
        ("ZL1", main, "X7", "", "spare"),
        ("ZL1", main, "X8", "", "spare"),
        ("ZL1", main, "Y4", "12", "R5-8:8"),
        ("ZL1", main, "V2", "24vdc", "TB2:4"),
        ("ZL1", main, "Y5", "", "spare"),
        ("ZL1", main, "Y6", "", "spare"),
        ("ZL1", main, "C0", "0vdc", "TB2:8"),
        ("ZL1", main, "C1", "0vdc", "TB2:9"),
        ("ZL1", main, "X1", "1", "cbl1:3"),
        ("ZL1", main, "X2", "2", "cbl1:4"),
        ("ZL1", main, "X3", "3", "R4:14"),
        ("ZL1", main, "X4", "4", "LS4:BK"),
        ("ZL1", main, "16", "", "spare"),
        ("ZL1", main, "V1", "24vdc", "TB2:2"),
        ("ZL1", main, "Y1", "9", "R5-8:5"),
        ("ZL1", main, "Y2", "10", "R5-8:6"),
        ("ZL1", main, "Y3", "11", "R5-8:7"),
    ]
    # README, "Terminals": the terminals of one wire are a bank with a jumper.
    bars = {row[0] + ":" + row[2]: row[5] for row in terminal_list(tumbler) if row[5]}
    assert bars == {
        **{"TB1:1": "to TB1:2", "TB1:2": "to TB1:1"},
        **{"TB1:3": "to TB1:4", "TB1:4": "to TB1:3"},
        **{"TB1:5": "to TB1:6", "TB1:6": "to TB1:5"},
        **{"TB2:1": "to TB2:2", "TB2:6": "to TB2:5"},
        **{f"TB2:{n}": f"to TB2:{n - 1}, TB2:{n + 1}" for n in range(2, 6)},
        **{"TB2:7": "to TB2:8", "TB2:10": "to TB2:9"},
        **{f"TB2:{n}": f"to TB2:{n - 1}, TB2:{n + 1}" for n in (8, 9)},
        **{"TB3:1": "to TB3:2", "TB3:2": "to TB3:1"},
        **{"TB3:3": "to TB3:4", "TB3:6": "to TB3:5"},
        **{f"TB3:{n}": f"to TB3:{n - 1}, TB3:{n + 1}" for n in (4, 5)},
        **{"TB5:2": "to TB5:3", "TB5:3": "to TB5:2"},
    }


def test_the_terminal_list_shows_a_bar_wherever_the_bom_orders_one(tumbler: BuiltProject) -> None:
    barred = {row[0] + ":" + row[2] for row in terminal_list(tumbler) if row[5]}
    ordered = {row[5] for row in bom(tumbler) if row[1] == "Jumper bars"}
    assert ordered == {*("TB1:L1", "TB1:L2", "TB1:L3", "TB2:P", "TB2:N", "TB3:A", "TB3:B", "TB5:N")}
    assert barred == {
        f"{strip.tag}:{t.marking}" for strip in tumbler.strips for t in strip.terminals if t.bank
    }


def test_the_pump_has_no_strip_so_its_terminal_list_is_the_header(pump: BuiltProject) -> None:
    # The pump is a draft, and this list has nothing that can change.
    assert pump.draft and terminal_list(pump) == []
    assert terminal_list_csv(pump) == ",".join(TERMINAL_COLUMNS) + "\n"


def test_a_bank_names_its_jumper_bars_and_a_spare_past_the_last_wire(tmp_path: Path) -> None:
    built = build_any(tmp_path, loads("A=Bank(4)", 3))[1]
    assert without_ratings(built.findings) == []
    # The Wire column holds only wire numbers. The first row of a terminal names its bars. The
    # bars cover the whole bank, so the spare TB:4 is under one too.
    assert [row[2:] for row in terminal_list(built)] == [
        ("1", "P", "P", "to TB:2"),
        ("1", "P", "R1:A1", ""),
        ("2", "P", "R2:A1", "to TB:1, TB:3"),
        ("3", "P", "R3:A1", "to TB:2, TB:4"),
        ("4", "", "spare", "to TB:3"),
    ]


def test_a_comb_is_in_the_jumper_column_of_both_its_terminals(tmp_path: Path) -> None:
    built = build_any(tmp_path, loads("A=Bank(2), J=Comb(), B=Bank(2)", 2))[1]
    assert without_ratings(built.findings) == []
    # The comb joins TB:2 to TB:3, and the bars join the terminals inside each bank.
    assert [(row[2], row[5]) for row in terminal_list(built) if row[5]] == [
        ("1", "to TB:2"),
        ("2", "to TB:1, TB:3"),
        ("3", "to TB:2, TB:4"),
        ("4", "to TB:3"),
    ]


def test_a_bank_with_repeated_markings_names_the_bars_by_marking(tmp_path: Path) -> None:
    built = build_any(tmp_path, loads('A=Bank(["U", "V", "U"]), T=Terminals(1)', 2))[1]
    assert without_ratings(built.findings) == []
    # Each U is barred to V. The separate terminal after the bank has no bar.
    assert {(row[2], row[5]) for row in terminal_list(built) if row[5] or row[4] == "spare"} == {
        ("U", "to TB:V"),
        ("V", "to TB:U"),
        ("4", ""),
    }


def test_a_full_bank_lists_the_wires_with_no_terminal_under_the_bank(tmp_path: Path) -> None:
    built = build_any(tmp_path, loads("A=Bank(2)", 7))[1]
    assert [f.code for f in built.findings] == ["strip-too-small"]
    rows = [row[2:] for row in terminal_list(built)]
    assert rows[-4:] == [
        ("A", "P", "R4:A1", "to TB:2"),
        ("A", "P", "R5:A1", ""),
        ("A", "P", "R6:A1", ""),
        ("A", "P", "R7:A1", ""),
    ]


def test_a_marking_that_repeats_in_a_bank_lists_every_wire_once(tmp_path: Path) -> None:
    built = build_any(tmp_path, loads("A=Bank([3] * 4)", 7))[1]
    assert without_ratings(built.findings) == []
    rows = terminal_list(built)
    # The build does not say which of the four terminals marked 3 a wire is on.
    assert {row[2] for row in rows} == {"3"}
    assert [row[4] for row in rows] == ["P", *(f"R{n}:A1" for n in range(1, 8))]


# ── A drawing with a cable, a strip with no wires and spare PLC channels ──

EDGE = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

PANEL, FIELD = Location("Panel"), Location("Field")
PE = Rail.earth("PE")
CBL3 = Cable("CBL3", "Prox", cores=["BN", "BU", "BK"], ends=(PANEL, FIELD))

with PANEL:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    PLC1 = (C0_10DD2E_D("PLC1")
            .pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
            .spare("X3", "X4", "X5", "X6", "X7", "X8", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))
    R1 = ControlRelay("R1", "Run").spare("contact")
    TB9 = Strip("TB9", T=Terminals(2))
    TB = Strip("TB", T=Terminals(3), A=Bank(2))
    TB7 = Strip("TB7", T=Terminals(2))
with FIELD:
    LS1 = LimitSwitch("LS1", "Door")
    PRS1 = Sensor("PRS1", "Part present").pin(Return, CBL3.BU)

with Sheet("S"):
    with power(P):
        with wire(TB[1], LS1.no, TB[2]): sense(PLC1.x[1])
        with wire(CBL3.BN, PRS1, CBL3.BK, TB9[1]): sense(PLC1.x[2])
    with power(N): feed(CBL3.BU)
    with power(P, ret=N):
        with wire(PLC1.y[1], TB.A): load(R1)
"""


@pytest.fixture(scope="module")
def edge(tmp_path_factory: pytest.TempPathFactory) -> BuiltProject:
    built = build_text(tmp_path_factory.mktemp("edge"), EDGE, "edge.py")[1]
    assert without_ratings(built.findings) == []
    return built


def test_a_strip_with_no_wires_lists_each_terminal_as_a_spare(edge: BuiltProject) -> None:
    assert [row for row in terminal_list(edge) if row[0] == "TB7"] == [
        ("TB7", "Panel", "1", "", "spare", ""),
        ("TB7", "Panel", "2", "", "spare", ""),
    ]


def test_the_strips_come_in_the_order_of_their_tags(edge: BuiltProject) -> None:
    # TB9 is declared first. TB comes before TB7 and TB7 before TB9.
    assert list(dict.fromkeys(row[0] for row in terminal_list(edge))) == ["TB", "TB7", "TB9"]


def test_a_core_on_a_terminal_is_its_far_end(edge: BuiltProject) -> None:
    assert [row for row in terminal_list(edge) if row[0] == "TB9"] == [
        ("TB9", "Panel", "1", "2", "CBL3:BK", ""),
        ("TB9", "Panel", "1", "2", "PLC1:X2", ""),
        ("TB9", "Panel", "2", "", "spare", ""),
    ]


# ── The field connection list ─────────────────────────────────────────


def test_the_edge_field_list_runs_through_the_cable_cores(edge: BuiltProject) -> None:
    assert field_list(edge) == [
        # A supply's name reaches its supply: 24vdc is PS1:+.
        ("Field", "LS1:13", "24vdc", "", "TB:1", "Panel", "PS1", ""),
        ("Field", "LS1:14", "1", "", "TB:2", "Panel", "PLC1", ""),
        ("Field", "PRS1:BK", "2", "CBL3:BK", "TB9:1", "Panel", "PLC1", ""),
        ("Field", "PRS1:BN", "24vdc", "CBL3:BN", "24vdc", "Panel", "PS1", ""),
        ("Field", "PRS1:BU", "0vdc", "CBL3:BU", "0vdc", "Panel", "PS1", ""),
        ("Panel", "0vdc", "0vdc", "CBL3:BU", "PRS1:BU", "Field", "PRS1", "Part present"),
        ("Panel", "24vdc", "24vdc", "CBL3:BN", "PRS1:BN", "Field", "PRS1", "Part present"),
        # PE has no location, so its wires have one row each, under the end that has one.
        ("Panel", "PLC1:GRD", "PE", "", "PE", "", "", ""),
        ("Panel", "PS1:PE", "PE", "", "PE", "", "", ""),
        ("Panel", "TB9:1", "2", "CBL3:BK", "PRS1:BK", "Field", "PRS1", "Part present"),
        ("Panel", "TB:1", "24vdc", "", "LS1:13", "Field", "LS1", "Door"),
        ("Panel", "TB:2", "1", "", "LS1:14", "Field", "LS1", "Door"),
    ]


# Two cables spliced core to core in a box: CBL1 from the panel to the box, CBL2 on to the field.
SPLICE = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

PANEL, BOX, FIELD = Location("Panel"), Location("Box"), Location("Field")
PE = Rail.earth("PE")
CBL1 = Cable("CBL1", "Home run", cores=["1", "2"], ends=(PANEL, BOX))
CBL2 = Cable("CBL2", "Drop", cores=["1", "2"], ends=(BOX, FIELD))

with PANEL:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    PLC1 = (C0_10DD2E_D("PLC1")
            .pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
            .spare("X2", "X3", "X4", "X5", "X6", "X7", "X8", "Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))
with FIELD:
    LS1 = LimitSwitch("LS1", "Door")

with Sheet("S"):
    with power(P):
        with wire(CBL1["1"], CBL2["1"], LS1.no, CBL2["2"], CBL1["2"]): sense(PLC1.x[1])
"""


def test_a_connection_runs_through_any_number_of_cores(tmp_path: Path) -> None:
    built = build_text(tmp_path, SPLICE, "splice.py")[1]
    assert without_ratings(built.findings) == []
    crossing = [r for r in field_list(built) if r[5]]
    # The Cable column lists the cores from the near end on.
    assert crossing == [
        ("Field", "LS1:13", "24vdc", "CBL2:1, CBL1:1", "24vdc", "Panel", "PS1", ""),
        ("Field", "LS1:14", "1", "CBL2:2, CBL1:2", "PLC1:X1", "Panel", "PLC1", ""),
        ("Panel", "24vdc", "24vdc", "CBL1:1, CBL2:1", "LS1:13", "Field", "LS1", "Door"),
        ("Panel", "PLC1:X1", "1", "CBL1:2, CBL2:2", "LS1:14", "Field", "LS1", "Door"),
    ]
    assert [r for r in io_list(built) if r[1] == "x[1]"] == [
        ("PLC1", "x[1]", "X001", "Door", "X1", "1", "LS1", "Door")
    ]


# A supply that states no output voltage. Its name still stands for its + pin.
NO_VOLTS = """\
from ferrule import *
from ferrule.hardware.generic import *
PANEL, FIELD = Location("Panel"), Location("Field")
PE = Rail.earth("PE")
with PANEL:
    PS1 = PowerSupply("PS1", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    CR1 = ControlRelay("CR1", "Run").spare("contact")
with FIELD:
    LS9 = LimitSwitch("LS9", "Field switch")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS9.no): load(CR1)
"""


def test_a_supply_name_is_where_its_supply_is_with_no_stated_voltage(tmp_path: Path) -> None:
    built = build_text(tmp_path, NO_VOLTS, "novolts.py")[1]
    assert built.point("24vdc").supplies == ()
    assert [r for r in field_list(built) if r[5]] == [
        ("Field", "LS9:13", "24vdc", "", "24vdc", "Panel", "PS1", ""),
        ("Field", "LS9:14", "1", "", "CR1:A1", "Panel", "CR1", "Run"),
        ("Panel", "24vdc", "24vdc", "", "LS9:13", "Field", "LS9", "Field switch"),
        ("Panel", "CR1:A1", "1", "", "LS9:14", "Field", "LS9", "Field switch"),
    ]


# PE is mounted in the panel. The line L9 is declared outside every Location block.
RAILS = """\
from ferrule import *
from ferrule.hardware.generic import *
PANEL, FIELD = Location("Panel"), Location("Field")
(L9,) = Rail.supply("L9")
with PANEL:
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_out="24vdc", phases=3).pin(Earth, PE).pin("L1", L9).spare("L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
with FIELD:
    HMI1 = HMI("HMI1").pin(Earth, PE).spare("ETH")
with Sheet("S"):
    with power(P, ret=N): load(HMI1)
"""


def test_a_wire_to_a_located_rail_crosses_only_from_another_location(tmp_path: Path) -> None:
    built = build_text(tmp_path, RAILS, "rails.py")[1]
    # The lone line is a supply-one-line info: nothing measures a voltage on it.
    assert [f.code for f in without_ratings(built.findings)] == ["supply-one-line"]
    assert {r.name: r.location for r in built.rails} == {"L9": None, "PE": "Panel"}
    assert field_list(built) == [
        ("Field", "HMI1:+", "24vdc", "", "24vdc", "Panel", "PS1", ""),
        ("Field", "HMI1:-", "0vdc", "", "0vdc", "Panel", "PS1", ""),
        # HMI1's earth runs back to the panel's PE. PS1's earth stays in the panel.
        ("Field", "HMI1:FG", "PE", "", "PE", "Panel", "", ""),
        ("Panel", "0vdc", "0vdc", "", "HMI1:-", "Field", "HMI1", ""),
        ("Panel", "24vdc", "24vdc", "", "HMI1:+", "Field", "HMI1", ""),
        ("Panel", "PE", "PE", "", "HMI1:FG", "Field", "HMI1", ""),
        # L9 has no location, so its wire has one row, with no far location.
        ("Panel", "PS1:L1", "L9", "", "L9", "", "", ""),
    ]


def test_the_lines_and_the_neutral_of_a_supply_are_mounted_in_its_block(tmp_path: Path) -> None:
    text = RAILS.replace(
        '(L9,) = Rail.supply("L9")',
        '(L9,) = Rail.supply("L9")\nwith FIELD:\n    UL, UN = Rail.supply("UL", neutral="UN", volts="120vac")',
    )
    built = build_text(tmp_path, text, "supply.py")[1]
    assert "outside-location" not in {f.code for f in built.findings}
    assert {r.name: r.location for r in built.rails} == {
        "L9": None,
        "PE": "Panel",
        "UL": "Field",
        "UN": "Field",
    }


def test_a_rail_keeps_its_location_when_the_file_is_reordered(tmp_path: Path) -> None:
    path = tmp_path / "rails.py"
    path.write_text(RAILS, encoding="utf-8")
    first = ferrule.build(ferrule.record(path))
    project = reverse(ferrule.record(path))
    again = ferrule.build(project)
    assert [f.code for f in without_ratings(again.findings)] == ["supply-one-line"]
    assert {r.name: r.location for r in again.rails} == {"L9": None, "PE": "Panel"}
    assert field_list(again) == field_list(first)


# The rail TB in the field has the tag of the strip TB in the panel. Each keeps its own kind.
STRIP_NAMED = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
PE = Rail.earth("PE")
with FIELD:
    Q, N = Rail.supply("TB", "N", volts="24vac")
    LS1 = LimitSwitch("LS1", "Door")
with MAIN:
    T = Strip("TB", T=Terminals(4))
    R1 = ControlRelay("R1", "Run").spare("contact")
with Sheet("S"):
    with power(Q, ret=N):
        with wire(T[1], LS1.no): load(R1)
"""


def test_a_rail_named_like_a_strip_is_no_terminal_of_the_strip(tmp_path: Path) -> None:
    built = build_text(tmp_path, STRIP_NAMED, "named.py")[1]
    assert without_ratings(built.findings) == []
    # The strip lists its four terminals and nothing more. The rail TB is the far end of TB:1.
    assert terminal_list(built) == [
        ("TB", "Main", "1", "TB", "LS1:13", ""),
        ("TB", "Main", "1", "TB", "TB", ""),
        ("TB", "Main", "2", "", "spare", ""),
        ("TB", "Main", "3", "", "spare", ""),
        ("TB", "Main", "4", "", "spare", ""),
    ]
    # The wire from the rail TB in the field to TB:1 in the panel has a row under each end.
    assert field_list(built) == [
        ("Field", "LS1:13", "TB", "", "TB:1", "Main", "", ""),
        ("Field", "LS1:14", "1", "", "R1:A1", "Main", "R1", "Run"),
        ("Field", "N", "N", "", "R1:A2", "Main", "R1", "Run"),
        ("Field", "TB", "TB", "", "TB:1", "Main", "", ""),
        ("Main", "R1:A1", "1", "", "LS1:14", "Field", "LS1", "Door"),
        ("Main", "R1:A2", "N", "", "N", "Field", "", ""),
        ("Main", "TB:1", "TB", "", "LS1:13", "Field", "LS1", "Door"),
        ("Main", "TB:1", "TB", "", "TB", "Field", "", ""),
    ]


def test_a_supply_output_named_like_a_strip_is_no_terminal_of_the_strip(tmp_path: Path) -> None:
    text = STRIP_NAMED.replace('    Q, N = Rail.supply("TB", "N", volts="24vac")\n', "").replace(
        "with MAIN:\n",
        "with MAIN:\n"
        '    PWS1 = PowerSupply("PWS1", volts_out="24vdc", phases=3).pin(Earth, PE).spare("L1", "L2", "L3")\n'
        '    Q, N = PWS1.pos("TB"), PWS1.neg("0vdc")\n',
    )
    built = build_text(tmp_path, text, "named.py")[1]
    assert without_ratings(built.findings) == []
    assert terminal_list(built) == [
        ("TB", "Main", "1", "TB", "LS1:13", ""),
        ("TB", "Main", "1", "TB", "TB", ""),
        ("TB", "Main", "2", "", "spare", ""),
        ("TB", "Main", "3", "", "spare", ""),
        ("TB", "Main", "4", "", "spare", ""),
    ]
    # The supply's name stands for PWS1:+, in the panel with TB:1.
    assert field_list(built) == [
        ("Field", "LS1:13", "TB", "", "TB:1", "Main", "PWS1", ""),
        ("Field", "LS1:14", "1", "", "R1:A1", "Main", "R1", "Run"),
        ("Main", "PWS1:PE", "PE", "", "PE", "", "", ""),
        ("Main", "R1:A1", "1", "", "LS1:14", "Field", "LS1", "Door"),
        ("Main", "TB:1", "TB", "", "LS1:13", "Field", "LS1", "Door"),
    ]


def test_each_tumbler_connection_is_listed_under_both_of_its_locations(
    tumbler: BuiltProject,
) -> None:
    rows = [r for r in field_list(tumbler) if r[5]]
    there = {(r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows}
    back = {(r[5], r[4], r[2], r[3], r[1], r[0]) for r in rows}
    assert there == back
    assert len(there) == len(rows)


def test_tumbler_field_list_holds_a_wire_to_a_rail_only_where_it_leaves_the_main_panel(
    tumbler: BuiltProject,
) -> None:
    # PE and L1 to L3 are mounted in the main panel, so a wire to them from a pin there, such
    # as PWS1:PE or CB1:1L1, stays in the panel. The earth leads of the motors, of TB5
    # and of the machine leave it.
    rows = field_list(tumbler)
    assert [r for r in rows if not r[5]] == []
    assert {(r[0], r[1], r[4], r[5]) for r in rows if r[2] in ("PE", "L1", "L2", "L3")} == {
        ("HMIPanel", "TB5:PE1", "PE", "MainPanel"),
        ("Tumbler", "GND:1", "PE", "MainPanel"),
        ("Tumbler", "MTR1:E", "PE", "MainPanel"),
        ("Tumbler", "MTR2:E", "PE", "MainPanel"),
        ("MainPanel", "PE", "TB5:PE1", "HMIPanel"),
        ("MainPanel", "PE", "GND:1", "Tumbler"),
        ("MainPanel", "PE", "MTR1:E", "Tumbler"),
        ("MainPanel", "PE", "MTR2:E", "Tumbler"),
    }


def test_tumbler_field_list_holds_each_wire_from_the_main_panel_to_the_machine(
    tumbler: BuiltProject,
) -> None:
    left = {
        (r[2], r[1], r[4]) for r in field_list(tumbler) if r[0] == "MainPanel" and r[5] == "Tumbler"
    }
    assert left == {
        # Sheet 2: the motor leads run straight from the overloads.
        ("L4", "OL1:2T1", "MTR1:U"),
        ("L5", "OL1:4T2", "MTR1:V"),
        ("L6", "OL1:6T3", "MTR1:W"),
        ("L7", "OL2:2T1", "MTR2:U"),
        ("L8", "OL2:4T2", "MTR2:V"),
        ("L9", "OL2:6T3", "MTR2:W"),
        ("PE", "PE", "MTR1:E"),
        ("PE", "PE", "MTR2:E"),
        # Sheet 4: the inputs, FU1 at the machine, and LS4's three leads. The inputs land on the
        # terminal module of the box, ZL1 (README).
        ("24vdc", "TB2:1", "FU1:1L1"),
        ("1", "ZL1:X1", "LS1:2"),
        ("2", "ZL1:X2", "LS2:2"),
        ("24vdc", "TB2:2", "LS4:BN"),
        ("4", "ZL1:X4", "LS4:BK"),
        ("0vdc", "TB2:8", "LS4:BU"),
        # Sheet 5: the thermocouple.
        ("22", "AI2:TC1+", "TH1:1"),
        ("21", "AI2:TC1-", "TH1:2"),
        # Sheet 8: the burner loop through TB4, and the return of R3 and SV1 on 24vac-B.
        ("15", "TB4:1", "LS3:1"),
        ("24", "TB4:2", "LS3:2"),
        ("24", "TB4:2", "MTR2:1"),
        ("25", "TB4:3", "MTR2:2"),
        ("25", "TB4:3", "TS1:1"),
        ("26", "TB4:4", "TS1:2"),
        ("26", "TB4:4", "TS2:1"),
        ("24vac-B", "TB3:3", "R3:A2"),
        # Sheet 9: the ground core of cbl1.
        ("PE", "PE", "GND:1"),
    }


def test_tumbler_field_list_of_the_hmi_panel(tumbler: BuiltProject) -> None:
    # Sheet 7, with the wires of the box of the 480 V machine. PE is mounted in the main panel.
    dc = "C1, C2, PLC1, PWS1, R4, R8", "Rotate, Blower, PLC, SailRelay"
    assert [r for r in field_list(tumbler) if r[0] == "HMIPanel"] == [
        ("HMIPanel", "TB5:1", "24vdc", "cbl2:1", "TB2:3", "MainPanel", *dc),
        ("HMIPanel", "TB5:2", "0vdc", "cbl2:2", "TB2:7", "MainPanel", "PLC1, PWS1, R5", "PLC"),
        ("HMIPanel", "TB5:4", "16", "cbl2:3", "R5-8:12", "MainPanel", "R8", ""),
        ("HMIPanel", "TB5:PE1", "PE", "cbl2:4", "PE", "MainPanel", "", ""),
    ]


def test_a_far_device_is_one_in_the_far_location(tumbler: BuiltProject) -> None:
    rows = {(r[1], r[4]): (r[6], r[7]) for r in field_list(tumbler)}
    # TB4-2 joins LS3 to R4 in the panel and to MTR2 back out at the machine.
    assert rows["LS3:2", "TB4:2"] == ("R4", "SailRelay")
    assert rows["TB4:2", "LS3:2"] == ("LS3", "Sail")
    assert rows["TS1:1", "TB4:3"] == ("", "")


def test_pump_field_list(pump: BuiltProject) -> None:
    rows = [r for r in field_list(pump) if r[0] == "Panel" and r[5]]
    assert rows == [
        ("Panel", "24vdc", "24vdc", "", "LS1:13", "Field", "LS1", "Door closed"),
        ("Panel", "24vdc", "24vdc", "", "LS2:13", "Field", "LS2", "Tank has water"),
        ("Panel", "OL1:2T1", "4", "", "MTR1:T1", "Field", "MTR1", "Pump"),
        ("Panel", "OL1:4T2", "5", "", "MTR1:T2", "Field", "MTR1", "Pump"),
        ("Panel", "OL1:6T3", "6", "", "MTR1:T3", "Field", "MTR1", "Pump"),
        # PE is mounted in the panel, so only the motor's earth lead leaves it.
        ("Panel", "PE", "PE", "", "MTR1:PE", "Field", "MTR1", "Pump"),
        ("Panel", "PLC1:X1", "10", "", "LS1:14", "Field", "LS1", "Door closed"),
        ("Panel", "PLC1:X2", "11", "", "LS2:14", "Field", "LS2", "Tank has water"),
    ]
    assert len(field_list(pump)) == 2 * len(rows)
    # The fixture reads no lock, so the list starts with the line about a draft.
    note, header, *_ = csv.reader(field_list_csv(pump).splitlines())
    assert note == [pump.draft_note] and header == [*FIELD_COLUMNS]


# ── The I/O list ──────────────────────────────────────────────────────


def test_tumbler_io_list_matches_sheets_4_and_5(tumbler: BuiltProject) -> None:
    # Without a nickname file, and with no comment() on a row, a channel's name is the
    # description of what it reaches. The CLICK addresses are X001 and on. The
    # thermocouple card's type states no address.
    assert io_list(tumbler) == [
        ("AI2", "tc[1]", "", "", "TC1+, TC1-", "22, 21", "TH1", ""),
        ("AI2", "tc[2]", "", "", "TC2+, TC2-", "", "spare", ""),
        ("AI2", "tc[3]", "", "", "TC3+, TC3-", "", "spare", ""),
        ("AI2", "tc[4]", "", "", "TC4+, TC4-", "", "spare", ""),
        ("PLC1", "x[1]", "X001", "Door", "X1", "1", "LS1", "Door"),
        ("PLC1", "x[2]", "X002", "Lint", "X2", "2", "LS2", "Lint"),
        ("PLC1", "x[3]", "X003", "SailRelay", "X3", "3", "R4", "SailRelay"),
        ("PLC1", "x[4]", "X004", "Rotate", "X4", "4", "LS4", "Rotate"),
        # The aux blocks' contacts are named on their contactors.
        ("PLC1", "x[5]", "X005", "Rotate", "X5", "5", "C1", "Rotate"),
        ("PLC1", "x[6]", "X006", "Blower", "X6", "6", "C2", "Blower"),
        ("PLC1", "x[7]", "X007", "", "X7", "", "spare", ""),
        ("PLC1", "x[8]", "X008", "", "X8", "", "spare", ""),
        # The common V1 is not a terminal of an output.
        # Each coil has the name that `relays=` gives its relay in R5-8.
        ("PLC1", "y[1]", "Y001", "", "Y1", "9", "R5", ""),
        ("PLC1", "y[2]", "Y002", "", "Y2", "10", "R6", ""),
        ("PLC1", "y[3]", "Y003", "", "Y3", "11", "R7", ""),
        ("PLC1", "y[4]", "Y004", "", "Y4", "12", "R8", ""),
        ("PLC1", "y[5]", "Y005", "", "Y5", "", "spare", ""),
        ("PLC1", "y[6]", "Y006", "", "Y6", "", "spare", ""),
    ]


def test_pump_io_list(pump: BuiltProject) -> None:
    rows = io_list(pump)
    # The row of x[3] has a comment(), and the name is its text.
    assert rows[:4] == [
        ("PLC1", "x[1]", "X001", "Door closed", "X1", "10", "LS1", "Door closed"),
        ("PLC1", "x[2]", "X002", "Tank has water", "X2", "11", "LS2", "Tank has water"),
        ("PLC1", "x[3]", "X003", "Pump running", "X3", "12", "M1", "Pump starter"),
        ("PLC1", "x[4]", "X004", "", "X4", "", "spare", ""),
    ]
    assert ("PLC1", "y[1]", "Y001", "Pump run", "Y1", "13", "CR1", "Pump run") in rows
    assert [r[1] for r in rows if r[6] == "spare"] == [
        *(f"x[{n}]" for n in range(4, 9)),
        *(f"y[{n}]" for n in range(2, 7)),
    ]
    note, header, *_ = csv.reader(io_list_csv(pump).splitlines())
    assert note == [pump.draft_note] and header == [*IO_COLUMNS]


def test_a_channel_reaches_its_device_through_terminals_and_a_core(edge: BuiltProject) -> None:
    rows = {row[1]: row for row in io_list(edge)}
    assert rows["x[1]"] == ("PLC1", "x[1]", "X001", "Door", "X1", "1", "LS1", "Door")
    assert rows["x[2]"] == (
        "PLC1",
        "x[2]",
        "X002",
        "Part present",
        "X2",
        "2",
        "PRS1",
        "Part present",
    )
    assert rows["y[1]"] == ("PLC1", "y[1]", "Y001", "Run", "Y1", "3", "R1", "Run")
    assert rows["x[3]"][6] == "spare"


# A card with isolated relay outputs, which no Group holds, and one input.
NO_GROUP = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input, Through
class Card(Device):
    x = Input("X1")
    y = Through("Y1A", "Y1B")
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
PE = Rail.earth("PE")
with MAIN:
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).spare().pin(Earth, PE)
    DC_0V = PWS1.neg("0vdc")
    LS1 = LimitSwitch("LS1", "Door")
    CR1 = ControlRelay("CR1", "Run").spare("contact")
    IO1 = Card("IO1")
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no): sense(IO1.x)
        with wire(IO1.y): load(CR1)
"""


def test_an_output_that_no_group_holds_is_a_channel(tmp_path: Path) -> None:
    built = build_text(tmp_path, NO_GROUP, "nogroup.py")[1]
    assert built.groups == []
    rows = io_list(built)
    assert [r[:5] for r in rows] == [
        ("IO1", "x", "", "Door", "X1"),
        ("IO1", "y", "", "Run", "Y1A, Y1B"),
    ]
    assert [r[6:] for r in rows] == [("LS1", "Door"), ("CR1", "Run")]


# A card that has only analog outputs, one with a PLC address and one without, beside a drive
# and a power supply that have no channel.
ANALOG_OUT = """\
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
from ferrule.parts import Bus, Input, Source
class Output(PlcModule):
    logic = Bus("cpu", "logic")
    out1 = Source("I1+", "I1-", address="AO1", signal="4..20ma")
    out2 = Source("I2+", "I2-", signal="4..20ma")
class Meter(PlcModule):
    logic = Bus("cpu", "logic")
    ch = Input("CH1+", "CH1-", signal="4..20ma")
with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    P, N = PS1.pos("24V"), PS1.neg("0V")
    PLC1 = C0_10DD2E_D("PLC1").spare("X1..X8", "Y1..Y6", "ETH")
    PLC1.pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
    AO1 = Output("AO1", cpu=PLC1).spare("out2")
    AI1 = Meter("AI1", "Speed meter", cpu=PLC1)
    VFD1 = Drive("VFD1", volts_in="480vac", volts_out="460vac").pin(Earth, PE)
    MTR1 = Motor("MTR1", volts="460vac").pin(Earth, PE)
with Sheet("Outputs", show=[PLC1]):
    comment("Belt speed")
    with power(AO1.out1): sense(AI1.ch)
    with power(L1, L2, L3):
        load(PS1)
        load(VFD1)
    with power(VFD1.output): load(MTR1)
"""


def test_a_card_with_only_analog_outputs_lists_its_channels(tmp_path: Path) -> None:
    built = build_any(tmp_path, ANALOG_OUT)[1]
    assert built.errors == []
    rows = io_list(built)
    assert [row for row in rows if row[0] == "AO1"] == [
        ("AO1", "out1", "AO1", "Belt speed", "I1+, I1-", "1, 2", "AI1", "Speed meter"),
        ("AO1", "out2", "", "", "I2+, I2-", "", "spare", ""),
    ]
    assert {row[0] for row in rows} == {"AI1", "AO1", "PLC1"}


# ── The page of each wire in the wire list ────────────────────────────


def test_a_wire_on_a_page_that_a_cut_made_lists_that_page(tmp_path: Path) -> None:
    built = build_any(tmp_path, pages.panel(pages.block(1, 40), pages.HORN))[1]
    drawn = package(built)
    assert [p.label for p in drawn.pages] == ["2", "2.1", "2.2", "3"]
    page = {row.number: row.page for row in wire_list(built, drawn)}
    assert [page[str(n)] for n in (1, 17, 18, 33, 34, 40, 41)] == [
        "2",
        "2",
        "2.1",
        "2.1",
        "2.2",
        "2.2",
        "3",
    ]
    # The rail P runs down every page, and a wire from it lists the page of its pin.
    rails = {row.end: row.page for row in wire_list(built, drawn) if row.start == "P"}
    assert rails["LS1:13"] == "2"
    assert rails["LS18:13"] == "2.1"
    assert rails["LS40:13"] == "2.2"
    returns = {row.end: row.page for row in wire_list(built, drawn) if row.start == "N1"}
    assert [returns[f"R{n}:A2"] for n in (1, 18, 34)] == ["2", "2.1", "2.2"]


def test_tumbler_wires_keep_their_sheet_and_a_declared_wire_gets_the_page_that_draws_it(
    tumbler: BuiltProject,
) -> None:
    paged = wire_list(tumbler, package(tumbler))
    plain = wire_list(tumbler)
    assert len(paged) == len(plain)
    changed = {(a.start, a.end): b.page for a, b in zip(plain, paged, strict=True) if a != b}
    assert all(a.page == "" for a in plain if (a.start, a.end) in changed)
    assert changed == {
        # PWS1 is on the sheet "Devices".
        ("PE", "PWS1:PE"): "11",
        ("PE", "MTR1:E"): "2",
        ("PE", "MTR2:E"): "2",
        # C1 and C2 stand by the inputs, and C0 and V2 by the outputs.
        ("TB2:9", "ZL1:C1"): "4",
        ("TB2:10", "ZL1:C2"): "4",
        ("TB2:8", "ZL1:C0"): "5",
        ("0vdc", "PLC1:0V"): "4",
        ("TB2:4", "ZL1:V2"): "5",
        ("24vdc", "PLC1:24vdc"): "4",
        ("PE", "PLC1:GRD"): "4",
        ("TB2:9", "R5-8:1"): "5",
        ("TB2:8", "LS4:BU"): "4",
        ("cbl1:2", "R3:A2"): "9",
    }


# Sheet 2 has the names of both rails, and the sheet "Devices", 5, has the figure of PLC1.
SUPPLY_ELSEWHERE = """\
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
    PE = Rail.earth("PE")
    H1, H2 = PilotLight("H1"), PilotLight("H2")
    R1 = ControlRelay("R1").pin("A2", N).spare("contact")
    PLC1 = C0_10DD2E_D("PLC1").spare("X1..X8", "Y2..Y6", "ETH")
    PLC1.pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE})
with Sheet("Lamp"):
    with power(P, ret=N): load(H1)
with Sheet("Outputs"):
    with power(P, ret=N), wire(PLC1.y[1]): load(H2)
with Sheet("Relay"):
    with power(P): load(R1)
"""


def test_a_pinned_wire_lists_the_page_that_draws_its_pin(tmp_path: Path) -> None:
    built = build_text(tmp_path, SUPPLY_ELSEWHERE, "panel.py")[1]
    pages = {row.end: row.page for row in wire_list(built, package(built))}
    pins = ("C1", "C2", "C0", "0V", "V1", "V2", "24vdc", "GRD")
    # A row of sheet 3 draws V1, the common of the output Y1.
    assert {pin: pages[f"PLC1:{pin}"] for pin in pins} == dict.fromkeys(pins, "5") | {"V1": "3"}
    # No figure draws R1, so the page of its wire is the one whose row draws the pin.
    assert pages["R1:A2"] == "4"


# ── All three ─────────────────────────────────────────────────────────


def test_the_lists_do_not_change_when_a_drawing_is_reordered(tmp_path: Path) -> None:
    path = tmp_path / "splice.py"
    path.write_text(SPLICE, encoding="utf-8")
    first = ferrule.build(ferrule.record(path))
    project = reverse(ferrule.record(path))
    again = ferrule.build(project)
    assert field_list(again) == field_list(first)
    assert io_list(again) == io_list(first)


def test_the_lists_do_not_change_when_the_file_is_reordered(tmp_path: Path) -> None:
    def lists(built: BuiltProject) -> tuple[object, ...]:
        return terminal_list(built), field_list(built), io_list(built)

    path = tmp_path / "tumbler.py"
    path.write_text(TUMBLER.read_text(encoding="utf-8"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    # The order may change which terminal of a bank a wire gets, until the lock holds it.
    ferrule.write_lock(built)
    first = lists(built)
    for seed in (None, 3):

        def again(seed: int | None = seed) -> RecordedProject:
            project = ferrule.record(path)
            return reverse(project) if seed is None else shuffle(project, seed)

        assert lists(ferrule.build(again())) == first
        # Without the lock, only the terminals of the supplies may differ.
        free = ferrule.build(again(), lock=NO_LOCK)
        assert sorted(without_supply_terminals(free)) == sorted(without_supply_terminals(built))
        assert io_list(free) == io_list(built)


def test_a_build_with_an_error_marks_each_list_not_clean(tmp_path: Path) -> None:
    text = EDGE.replace(".pin(Return, CBL3.BU)", "")
    built = build_any(tmp_path, text)[1]
    assert [f.code for f in built.errors] == ["unconnected-pin"]
    for text_of in (terminal_list_csv, field_list_csv, io_list_csv):
        assert text_of(built).splitlines()[0] == built.not_clean_note
