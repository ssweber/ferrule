"""The data that a renderer reads: sheets, rows, symbols, blocks, leads, `.pin()` entries and cables.

The Tumbler cases compare the built project with what tumbler.py writes.
The other cases build short drawing files.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from test_build import TUMBLER, build_text
from test_wirelist import without_supply_terminals
from texts import printed

import ferrule
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltDevice,
    BuiltEnd,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltWindow,
    _plain,
)
from ferrule.ids import NodeId, PinId, RailId, WireId
from ferrule.project import RecordedProject


def text(item: BuiltItem) -> str:
    """Return *item* written much as a row writes it, with its wire numbers or supply names."""
    match item:
        case BuiltRailRef():
            return item.name
        case BuiltPointRef():
            return str(item.name)
        case BuiltPartRef() | BuiltBankRef():
            return item.text + (f'("{",".join(item.labels)}")' if item.labels else "")
        case BuiltLines():
            return f"({', '.join(text(p) for p in item.places)})"
        case BuiltBranches():
            return f"{item.kind.title()}({', '.join(text(i) for i in item.items)})"
        case BuiltGround():
            return item.name
        case BuiltWindow():
            return f"{item.device}.{item.part}"


def shape(block: BuiltPower | BuiltRow | BuiltEnd) -> Any:
    """Return *block* and its body as nested lists of text."""
    match block:
        case BuiltPower():
            ret = "" if block.ret is None else f", ret={text(block.ret)}"
            head = f"power({', '.join(text(s) for s in block.sources)}{ret})"
            return [head, [shape(b) for b in block.body]]
        case BuiltRow():
            names = ", ".join(str(p.name) for p in block.points)
            head = f"wire({', '.join(text(i) for i in block.items)})"
            head += f" as {names}" if block.points else ""
            return [head, [shape(b) for b in block.body]]
        case BuiltEnd():
            return f"{block.kind}({text(block.item)})"


def sheets(built: BuiltProject) -> list[Any]:
    return [[s.number, s.title, list(s.show), [shape(b) for b in s.blocks]] for s in built.sheets]


# What tumbler.py writes on each sheet. A supply name is written on the supply's output, as
# PWS1.pos("24vdc"), because a row names the part and the label.
TUMBLER_SHEETS = [
    [
        2,
        "AC Power",
        [],
        [
            ["power(L1, L2, L3)", ["feed((TB1[2], TB1[4], TB1[6]))"]],
            [
                "power(TB1.L1, TB1.L2, TB1.L3)",
                [
                    ['wire(C1, OL1("L4,L5,L6"))', ["load(MTR1)"]],
                    ['wire(C2, OL2("L7,L8,L9"))', ["load(MTR2)"]],
                ],
            ],
            [
                "power((TB1[1], TB1[3], TB1[5]))",
                [
                    [
                        'wire(CB1("L10,L11,L12")) as L10, L11, L12',
                        ["load(PWS1)", ["power(L10, L12)", ["load(T1)"]]],
                    ]
                ],
            ],
            [
                'power(T1.x1("24vac-A"), T1.x2("24vac-B"))',
                ["feed((TB3.A, TB3.B))"],
            ],
        ],
    ],
    [
        3,
        "DC & TB Blocks",
        ["TB1", "TB2", "TB3"],
        [['power(PWS1.pos("24vdc"), PWS1.neg("0vdc"))', ["feed((TB2.P, TB2.N))"]]],
    ],
    [
        4,
        "PLC Inputs",
        [],
        [
            [
                "power(TB2.P)",
                [
                    [
                        'wire(cbl1[1], FU1("20"))',
                        [
                            ['wire(LS1("1"), cbl1[3])', ["sense(PLC1.x[1])"]],
                            ['wire(LS2("2"), cbl1[4])', ["sense(PLC1.x[2])"]],
                        ],
                    ],
                    ['wire(R4.contact("3"))', ["sense(PLC1.x[3])"]],
                    ['wire(LS4("4"))', ["sense(PLC1.x[4])"]],
                    ['wire(C1.aux("5"))', ["sense(PLC1.x[5])"]],
                    ['wire(C2.aux("6"))', ["sense(PLC1.x[6])"]],
                ],
            ]
        ],
    ],
    [
        5,
        "PLC Outputs",
        [],
        [
            [
                "power(TB2.P)",
                [
                    ['wire(PLC1.y[1]("9"))', ["load(R5)"]],
                    ['wire(PLC1.y[2]("10"))', ["load(R6)"]],
                    ['wire(PLC1.y[3]("11"))', ["load(R7)"]],
                    ['wire(PLC1.y[4]("12"))', ["load(R8)"]],
                ],
            ]
        ],
    ],
    [6, "PLC - Therm Card", [], [['power(TH1("22,21"))', ["sense(AI2.tc[1])"]]]],
    [
        7,
        "Control",
        [],
        [
            [
                "power(TB3.A, ret=TB3.B)",
                [
                    ['wire(R5("13"), ~OL1.trip("17"))', ["load(C1)"]],
                    ['wire(R6("14"), ~OL2.trip("18"))', ["load(C2)"]],
                    ['wire(R7("15")) as CALL_HEAT', []],
                ],
            ],
            ["power(TB2.P)", [['wire(R8("16")) as HORN', []]]],
        ],
    ],
    [
        8,
        "HMI",
        [],
        [
            ["power(TB2.P, ret=TB5[2])", [["wire(cbl2[1], TB5[1])", ["load(HMI1)"]]]],
            ["power(HORN, ret=TB5[3])", [["wire(cbl2[3], TB5[4])", ["load(AS1)"]]]],
            ["power(TB2.N)", [["wire(cbl2[2])", ["feed(TB5[2])"]]]],
            ["power(PE)", [["wire(cbl2[4], TB5.PE1)", ["feed(HMI1.earth)"]]]],
        ],
    ],
    [
        9,
        "Burner Loop",
        [],
        [
            [
                "power(CALL_HEAT, ret=TB3.B)",
                [
                    [
                        'wire(TB4[1], LS3("24"), TB4[2])',
                        [
                            "load(R4.coil)",
                            [
                                'wire(MTR2.speed("25"), TB4[3], ~TS1("26"), TB4[4], cbl1[5], ~TS2)',
                                ["load(R3.call)"],
                            ],
                        ],
                    ]
                ],
            ],
            ['power(R3.valve("8"), ret=R3["A2"])', ["load(SV1)"]],
            ["power(TB3.B)", ["feed(cbl1[2])"]],
            ["power(PE)", [["wire(cbl1[9])", ["feed(GND[1])"]]]],
        ],
    ],
    [10, "Cables", ["cbl1", "cbl2"], []],
]


@pytest.fixture(scope="module")
def built() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


def device(built: BuiltProject, tag: str) -> BuiltDevice:
    return next(d for d in built.devices if d.tag == tag)


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_lists_its_sheets_in_order_with_their_rows(built: BuiltProject) -> None:
    assert sheets(built) == TUMBLER_SHEETS
    # Sheet 1 is the drawing index, and no `number=` states a number.
    assert {s.origin for s in built.sheets} == {"derived"}


def test_each_block_points_at_the_line_that_writes_it(built: BuiltProject) -> None:
    (control,) = [s for s in built.sheets if s.title == "Control"]
    assert control.line == 190
    assert [b.line for b in control.blocks] == [191, 196]
    first = control.blocks[0]
    assert [b.line for b in first.body] == [192, 193, 194]
    row = first.body[0]
    assert isinstance(row, BuiltRow)
    assert [b.line for b in row.body] == [192]
    assert Path(control.file).resolve() == TUMBLER.resolve()


def test_each_as_name_lists_the_points_that_it_names(built: BuiltProject) -> None:
    names = {p.id: p.as_names for p in built.points}

    def ends(
        block: BuiltPower | BuiltRow | BuiltEnd,
    ) -> list[tuple[str | None, tuple[NodeId, ...]]]:
        if isinstance(block, BuiltEnd):
            return []
        own = [(p.name, p.points) for p in block.points] if isinstance(block, BuiltRow) else []
        return own + [e for b in block.body for e in ends(b)]

    found = [e for s in built.sheets for b in s.blocks for e in ends(b)]
    assert [name for name, _ in found] == ["L10", "L11", "L12", "CALL_HEAT", "HORN"]
    for name, points in found:
        assert len(points) == 1
        assert name in names[points[0]]


def test_each_part_has_the_symbol_that_its_type_writes(built: BuiltProject) -> None:
    symbols = {(d.tag, p.name): p.symbol for d in built.devices for p in d.parts}
    assert {
        key: symbols[key]
        for key in [
            ("C1", "coil"),
            ("C1", "poles"),
            ("OL1", "trip"),
            ("PLC1", "x[1]"),
            ("PLC1", "y[1]"),
            ("R5-8", "coil[1]"),
            ("TH1", "junction"),
            ("SV1", "coil"),
            ("FU1", "poles"),
            ("CB1", "poles"),
        ]
    } == {
        ("C1", "coil"): "coil",
        ("C1", "poles"): "power_contact",
        ("OL1", "trip"): "overload_contact",
        ("PLC1", "x[1]"): "plc_input",
        ("PLC1", "y[1]"): "plc_output",
        # The coil of R5-8's first relay, an RB105_DE, which is a ControlRelay.
        ("R5-8", "coil[1]"): "coil",
        ("TH1", "junction"): "thermocouple",
        ("SV1", "coil"): "valve",
        ("FU1", "poles"): "fuse",
        ("CB1", "poles"): "breaker",
    }
    # A part whose type writes no symbol= has the default of its role.
    assert symbols[("C1", "aux[5]")] == "contact"
    assert symbols[("PWS1", "pos")] == "source"


def test_a_block_is_drawn_on_the_first_sheet_whose_rows_name_it(built: BuiltProject) -> None:
    # Sam ruled that a block is drawn where it is used first.
    assert {d.tag: d.sheet for d in built.devices if d.drawn_as == "block"} == {
        "PWS1": 2,  # load(PWS1) on AC Power
        "PLC1": 4,  # sense(PLC1.x[1]) on PLC Inputs
        "AI2": 6,  # sense(AI2.tc[1]) on PLC - Therm Card
        "R5-8": 5,  # load(R5) on PLC Outputs, before its contacts on Control
        "HMI1": 8,  # load(HMI1) on HMI. The HMI is drawn as a block.
    }
    # A device that is not a block has no sheet of its own.
    assert {d.sheet for d in built.devices if d.drawn_as is None} == {None}


def places(built: BuiltProject, wire: str) -> list[list[tuple[str, int | None, int]]]:
    """Return the places of each end of *wire*: kind, sheet and line."""
    (found,) = [w for w in built.wires if str(w.id) == wire]
    return [[(p.kind, p.sheet, p.line) for p in end] for end in found.places]


def line(text: str) -> int:
    """Return the number of the line of tumbler.py that holds *text*."""
    lines = TUMBLER.read_text(encoding="utf-8").splitlines()
    (number,) = [n for n, each in enumerate(lines, 1) if text in each]
    return number


def test_each_end_of_a_wire_lists_the_places_that_put_it_there(built: BuiltProject) -> None:
    # The row on Burner Loop draws both ends, and the end at R5-8:11 also comes
    # from the CALL_HEAT name of the Control sheet, whose block draws its line and its arrow.
    row = ("row", 9, line("with wire(TB4[1], LS3"))
    assert places(built, "R5-8:11>TB4:1") == [[("as", 7, line("as CALL_HEAT")), row], [row]]
    # A ret= puts both ends of its wire on its own place.
    ret = ("ret", 7, line("with power(TB3.A, ret=TB3.B)"))
    assert places(built, "TB3:4>C1:A2") == [[ret], [ret]]
    # The row that ends at R3:A2 draws the end there of the wire from R3 to SV1.
    ret = ("ret", 9, line("with power(R3.valve"))
    assert places(built, "R3:A2>SV1:2") == [[("row", 9, line("load(R3.call)")), ret], [ret]]
    # A .pin() is on no sheet, so it is drawn with the rows that name its own pin: the coils of
    # R5-8 on the sheet of the outputs, whose Return pins are its jumpered commons.
    rows = [("row", 5, line(f"load(R{n})")) for n in (5, 6, 7, 8)]
    assert places(built, "TB2:9>R5-8:1") == [[*rows, ("pin", None, line('.pin("1..4"'))]] * 2
    # No row names an earth pin, nor V2 and C0, which no row uses.
    for wire in ("PE>PWS1:PE", "PE>MTR1:E", "TB2:P>PLC1:V2", "TB2:N>PLC1:C0"):
        assert {str(w.id): w.sheets for w in built.wires}[wire] == (), wire


HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
"""


@pytest.mark.parametrize("screw", ['LS1["14"]', 'R1["A1"]'])
def test_a_screw_that_a_power_of_another_sheet_names_is_drawn_on_that_sheet(
    tmp_path: Path, screw: str
) -> None:
    # The row on sheet A names the screw with its own wires only.
    text = f"""{HEAD}
with Sheet("A"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
with Sheet("B"):
    with power({screw}, ret=N1): load(R2)
"""
    project = ferrule.record(write(tmp_path, text))
    built = ferrule.build(project)
    (wire,) = [w for w in built.wires if w.end == PinId("R2", "A1")]
    assert wire.sheets == (3,)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path


def test_lead_colors_are_listed_by_pin(built: BuiltProject) -> None:
    assert {d.tag: d.leads for d in built.devices if d.leads} == {
        "MTR2": {"1": "WHT/BRN", "2": "BRN/WHT"},
        "R3": {"2": "White/Purple"},
        "LS3": {"1": "ORG/BRN", "2": "WHT/ORG"},
        "TS1": {"1": "VLT", "2": "VLT"},
        "TS2": {"2": "Purple"},
    }


def test_pin_entries_are_listed_with_their_targets(built: BuiltProject) -> None:
    def pins(tag: str) -> list[tuple[str, tuple[str, ...], str, bool, int]]:
        return [
            (p.what, p.pins, "" if p.target is None else text(p.target), p.jumpered, p.line)
            for p in device(built, tag).pinned
        ]

    assert pins("PLC1") == [
        ('("C1", "C2", "C0")', ("C1", "C2", "C0"), "TB2.N", False, 109),
        ('("V1", "V2")', ("V1", "V2"), "TB2.P", False, 109),
        ('"0V"', ("0V",), 'PWS1.neg("0vdc")', False, 109),
        ('"24vdc"', ("24vdc",), 'PWS1.pos("24vdc")', False, 109),
        ("Earth", ("GRD",), "PE", False, 109),
    ]
    assert pins("R5-8") == [
        ('"1..4"', ("1", "2", "3", "4"), "TB2.N", True, 118),
        ('("15", "14", "13")', ("15", "14", "13"), "TB3[2]", True, 119),
    ]
    assert pins("LS4") == [("Return", ("BU",), "TB2.N", False, 135)]
    assert pins("LS1") == []


def test_cables_are_listed_with_their_ends_and_cores(built: BuiltProject) -> None:
    assert [(c.tag, c.description, c.link, c.ends, c.cores, c.shield) for c in built.cables] == [
        ("cbl1", None, False, ("MainPanel", "Tumbler"), tuple("123456789"), None),
        ("cbl2", None, False, ("MainPanel", "HMIPanel"), ("1", "2", "3", "4"), None),
        ("eth1", "Cat6 patch", True, ("PLC1.ethernet", "HMI1.ethernet"), (), None),
    ]
    assert [c.line for c in built.cables] == [87, 88, 149]


def test_the_built_project_round_trips_through_json(built: BuiltProject) -> None:
    data = built.as_dict()
    back = json.loads(json.dumps(data))
    assert back == json.loads(json.dumps(back))
    assert [s["title"] for s in back["sheets"]][:2] == ["AC Power", "DC & TB Blocks"]
    first = back["sheets"][0]["blocks"][0]
    assert first["kind"] == "power"
    assert first["sources"][0] == {"name": "L1", "kind": "rail"}
    assert first["body"][0]["kind"] == "feed"
    second = back["sheets"][0]["blocks"][1]
    assert second["sources"][0]["kind"] == "bank"
    assert second["body"][0]["kind"] == "wire"
    assert second["body"][0]["body"][0]["kind"] == "load"
    plc1 = next(d for d in back["devices"] if d["tag"] == "PLC1")
    assert plc1["drawn_as"] == "block"
    assert plc1["pinned"][4]["target"] == {"name": "PE", "kind": "rail"}
    assert back["cables"][2]["ends"] == ["PLC1.ethernet", "HMI1.ethernet"]


class _Pair(NamedTuple):
    point: NodeId
    wire: WireId


def test_the_json_of_the_built_project_prints_each_id_as_its_text() -> None:
    # `as_dict()` reads each field through `_plain`. A NamedTuple keeps its type and its fields.
    wire = WireId(PinId("R1", "A1"), RailId("L1"))
    value = {
        RailId("L1"): [_Pair(RailId("L1"), wire)],
        "pins": (PinId("R1", "A1"), None),
        "at": BuiltPinAt(PinId("R1", "A1"), PinId("R1", "A1"), wire),
    }
    found = _plain(value)
    assert found == {
        "L1": [("L1", "R1:A1>L1")],
        "pins": ("R1:A1", None),
        "at": {"pin": "R1:A1", "point": "R1:A1", "wire": "R1:A1>L1"},
    }
    assert type(found["L1"][0]) is _Pair
    assert json.loads(json.dumps(found))["at"]["wire"] == "R1:A1>L1"


def render_data(built: BuiltProject) -> dict[str, Any]:
    """Return the data that a renderer reads, without file names and the lines of declarations.

    Devices, cables and strips are keyed by their tags, and the `.pin()`
    entries of a device are sorted, because these lists follow the order of
    the declarations.
    """
    data = built.as_dict()

    def plain(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items() if k != "file"}
        if isinstance(value, list | tuple):
            return [plain(v) for v in value]
        return value

    return {
        "sheets": plain(data["sheets"]),
        "devices": {
            d["tag"]: plain(
                [
                    d["parts"],
                    d["drawn_as"],
                    d["sheet"],
                    d["leads"],
                    sorted(
                        json.dumps(plain({**p, "line": 0}), sort_keys=True) for p in d["pinned"]
                    ),
                ]
            )
            for d in data["devices"]
        },
        "cables": {c["tag"]: plain({**c, "line": 0}) for c in data["cables"]},
        "strips": {s["tag"]: plain({**s, "line": 0}) for s in data["strips"]},
    }


def test_reordering_declarations_gives_the_same_result(tmp_path: Path) -> None:
    lines = TUMBLER.read_text(encoding="utf-8").splitlines(keepends=True)
    assert lines[122] == "with MACH:\n"
    assert lines[142] == "with HMIP:\n"
    # Declare the HMI panel before the machine. The two blocks swap places, so the rows
    # keep their lines.
    swapped = "".join(lines[:122] + lines[142:148] + lines[122:142] + lines[148:])
    path = tmp_path / "tumbler.py"
    # The order of the .pin()s may change which terminal of a bank a wire gets, until the lock
    # holds it. So both builds read the lock of the first one.
    ferrule.write_lock(build_text(tmp_path, "".join(lines))[1])
    built = ferrule.build(ferrule.record(path))
    path.write_text(swapped, encoding="utf-8")

    def reordered() -> RecordedProject:
        project = ferrule.record(path)
        assert project.findings == []
        project.pin_decls.reverse()
        project.spare_decls.reverse()
        project.cables.reverse()
        return project

    mixed = ferrule.build(reordered())
    assert [d.tag for d in mixed.devices][-3:] != [d.tag for d in built.devices][-3:]
    assert render_data(built) == render_data(mixed)
    # Without the lock, only the terminals of the supplies may differ.
    free = ferrule.build(reordered(), lock=tmp_path / "none" / "ferrule.lock")
    assert sorted(without_supply_terminals(free)) == sorted(without_supply_terminals(built))


# ── short drawings ──────────────────────────────────────────────────────

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    OL1 = Overload("OL1").spare("97", "98", "2T1", "4T2", "6T3")
    C1 = Contactor("C1").mount(OL1).spare("1L1", "3L2", "5L3")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
"""


def test_a_pin_on_an_as_point_is_listed_in_that_points_row(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
with Sheet("S1"):
    with power(L1):
        with wire(LS1, LS2): load(C1)
with Sheet("S2"):
    with power(N):
        with wire(~OL1.trip) as C1_RET: ...
    C1.pin(Return, C1_RET)
""",
        "panel.py",
    )
    assert built.findings == []
    row = built.sheets[1].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    assert row.pinned == (PinId("C1", "A2"),)
    (pin,) = device(built, "C1").pinned
    assert (pin.what, pin.pins, pin.line) == ("Return", ("A2",), 16)
    assert isinstance(pin.target, BuiltPointRef)
    assert pin.target == row.points[0]
    assert pin.target.name == "C1_RET"
    first = built.sheets[0].blocks[0].body[0]
    assert isinstance(first, BuiltRow)
    assert first.pinned == ()


def test_or_and_and_lines_keep_their_shape(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    LS3 = LimitSwitch("LS3")
    TB1 = Strip("TB1", T=Terminals(3))
with Sheet("S"):
    with power(L1, ret=N):
        comment("Run")
        with wire(Or(LS1, And(LS2, LS3)), ~OL1.trip): load(C1)
    with power(L1, L1, L1):
        with wire(TB1[1, 2, 3]): feed(C1.poles)
""",
        "panel.py",
    )
    blocks = [shape(b) for b in built.sheets[0].blocks]
    assert blocks == [
        ["power(L1, ret=N)", [["wire(Or(LS1, And(LS2, LS3)), ~OL1.trip)", ["load(C1)"]]]],
        ["power(L1, L1, L1)", [["wire((TB1[1], TB1[2], TB1[3]))", ["feed(C1.poles)"]]]],
    ]
    row = built.sheets[0].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    assert row.comment == "Run"
    landing = built.sheets[0].blocks[1].body[0]
    assert isinstance(landing, BuiltRow)
    (lines,) = landing.items
    assert isinstance(lines, BuiltLines)
    # A strip names each separate terminal by its number in brackets.
    assert [(p.device, p.part) for p in lines.places] == [
        ("TB1", "[1]"),
        ("TB1", "[2]"),
        ("TB1", "[3]"),
    ]


SHEETS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("A"{a}):
    with power(L1, ret=N):
        with wire(LS1): load(R1)
with Sheet("B"{b}):
    ...
with Sheet("C"{c}):
    ...
"""


@pytest.mark.parametrize(
    ("numbers", "expected"),
    [
        (("", "", ""), [(2, "derived"), (3, "derived"), (4, "derived")]),
        (("", ", number=3", ""), [(2, "derived"), (3, "stated"), (4, "derived")]),
        (("", ", number=10", ""), [(2, "derived"), (10, "stated"), (11, "derived")]),
        ((", number=5", "", ""), [(5, "stated"), (6, "derived"), (7, "derived")]),
        (("", "", ", number=20"), [(2, "derived"), (3, "derived"), (20, "stated")]),
    ],
)
def test_sheets_without_number_count_up_from_the_sheet_before(
    tmp_path: Path, numbers: tuple[str, str, str], expected: list[tuple[int, str]]
) -> None:
    a, b, c = numbers
    _, built = build_text(tmp_path, SHEETS.format(a=a, b=b, c=c), "panel.py")
    assert [(s.number, s.origin) for s in built.sheets] == expected
    assert built.findings == []


def test_a_derived_sheet_number_that_another_sheet_states_is_reported(tmp_path: Path) -> None:
    # A takes 2, and B states 2 too. C counts on from B, to 3.
    _, built = build_text(tmp_path, SHEETS.format(a="", b=", number=2", c=""), "panel.py")
    assert [(s.number, s.origin) for s in built.sheets] == [
        (2, "derived"),
        (2, "stated"),
        (3, "derived"),
    ]
    (finding,) = built.findings
    assert finding.code == "sheet-number"
    assert finding.level == "error"
    assert [(f.where.line, f.label) for f in finding.frames] == [
        (8, "without number=, this sheet is 2"),
        (11, "'B' is 2 too"),
    ]
    assert finding.hint == "give one of these sheets a number= that no other sheet has"


def test_a_derived_sheet_number_that_a_later_sheet_states_is_reported(tmp_path: Path) -> None:
    # A states 5 and B counts up to 6, which C states.
    path = tmp_path / "panel.py"
    path.write_text(SHEETS.format(a=", number=5", b="", c=", number=6"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [(s.number, s.origin) for s in built.sheets] == [
        (5, "stated"),
        (6, "derived"),
        (6, "stated"),
    ]
    (finding,) = built.findings
    assert [(f.where.line, f.label) for f in finding.frames] == [
        (11, "without number=, this sheet is 6"),
        (13, "'C' is 6 too"),
    ]
    assert finding.hint == "give one of these sheets a number= that no other sheet has"


def test_two_sheets_without_number_that_clash_give_one_finding_on_the_later(
    tmp_path: Path,
) -> None:
    # A and B take 2 and 3. C states 2, lower than B, so D counts up to 3 as well.
    text = SHEETS.format(a="", b="", c=", number=2") + 'with Sheet("D"):\n    ...\n'
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(s.number, s.origin) for s in built.sheets] == [
        (2, "derived"),
        (3, "derived"),
        (2, "stated"),
        (3, "derived"),
    ]
    assert [[(f.where.line, f.label) for f in found.frames] for found in built.findings] == [
        [(8, "without number=, this sheet is 2"), (13, "'C' is 2 too")],
        [(15, "without number=, this sheet is 3"), (11, "'B' is 3 too")],
    ]


@pytest.mark.parametrize(
    ("numbers", "lines"),
    [
        ((", number=1", "", ""), [8]),
        (("", ", number=1", ""), [11]),
        # The 1 is never kept, so two of them are not "stated twice".
        (("", ", number=1", ", number=1"), [11, 13]),
    ],
)
def test_sheet_1_is_the_cover_and_cannot_be_stated(
    tmp_path: Path, numbers: tuple[str, str, str], lines: list[int]
) -> None:
    a, b, c = numbers
    path = tmp_path / "panel.py"
    path.write_text(SHEETS.format(a=a, b=b, c=c), encoding="utf-8")
    project = ferrule.record(path)
    assert [(f.code, f.where.line, f.frames[0].label, f.hint) for f in project.findings] == [
        (
            "sheet-number",
            line,
            "sheet 1 is the cover",
            "write a whole number from 2 up, such as number=3, or leave number= out",
        )
        for line in lines
    ]
    built = ferrule.build(project)
    assert [(s.number, s.origin) for s in built.sheets] == [
        (2, "derived"),
        (3, "derived"),
        (4, "derived"),
    ]


def test_a_wrong_sheet_number_counts_up_and_can_clash(tmp_path: Path) -> None:
    # number=0 is wrong, so A counts up to 2, which B states.
    path = tmp_path / "panel.py"
    path.write_text(SHEETS.format(a=", number=0", b=", number=2", c=""), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [(s.number, s.origin) for s in built.sheets] == [
        (2, "derived"),
        (2, "stated"),
        (3, "derived"),
    ]
    assert [(f.code, f.where.line, f.frames[0].label) for f in built.findings] == [
        ("sheet-number", 8, "0 is not a sheet number"),
        ("sheet-number", 8, "without number=, this sheet is 2"),
    ]


@pytest.mark.parametrize(
    ("value", "label"),
    [
        ("0", "0 is not a sheet number"),
        ("-2", "-2 is not a sheet number"),
        ('"3"', "'3' is not a sheet number"),
        ("2.0", "2.0 is not a sheet number"),
        ("True", "True is not a sheet number"),
    ],
)
def test_a_sheet_number_that_is_not_a_whole_number_from_2_is_reported(
    tmp_path: Path, value: str, label: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHEETS.format(a="", b=f", number={value}", c=""), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert (finding.code, finding.where.line, finding.frames[0].label) == (
        "sheet-number",
        11,
        label,
    )
    assert finding.hint == "write a whole number from 2 up, such as number=3, or leave number= out"
    built = ferrule.build(project)
    assert [(s.number, s.origin) for s in built.sheets] == [
        (2, "derived"),
        (3, "derived"),
        (4, "derived"),
    ]


def test_a_sheet_number_stated_twice_is_reported_and_kept_on_both(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHEETS.format(a=", number=5", b="", c=", number=5"), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert finding.code == "sheet-number"
    assert [(f.where.line, f.label) for f in finding.frames] == [
        (13, "sheet 5 is stated twice"),
        (8, "'A' states it first"),
    ]
    assert finding.hint == "give each sheet its own number, or leave number= out"
    built = ferrule.build(project)
    assert [(s.number, s.origin) for s in built.sheets] == [
        (5, "stated"),
        (6, "derived"),
        (5, "stated"),
    ]


CABLE = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
CBL1 = Cable("CBL1", "Prox", cores=["BN", "BU", "BK"], ends=(MAIN, FIELD), shield={shield})
with FIELD:
    PRS1 = Sensor("PRS1")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(CBL1.BN, PRS1, CBL1.BK): load(R1)
    with power(N): feed(CBL1.BU)
PRS1.pin(Return, CBL1.BU)
"""


def test_a_cable_lists_the_location_where_its_shield_is_grounded(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CABLE.format(shield="MAIN"), "panel.py")
    (cable,) = built.cables
    assert (cable.ends, cable.cores, cable.shield) == (
        ("Main", "Field"),
        ("BN", "BU", "BK"),
        "Main",
    )


@pytest.mark.parametrize(
    ("shield", "label", "hint"),
    [
        (
            '"Main"',
            "'Main' is not a Location",
            "name the Location where the drain is grounded, such as shield=MAIN",
        ),
        (
            'Location("Other")',
            "Other is not at either end of the cable",
            "ground the drain at Main or at Field, the two ends of the cable",
        ),
    ],
)
def test_a_wrong_shield_is_reported_and_the_cable_has_none(
    tmp_path: Path, shield: str, label: str, hint: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(CABLE.format(shield=shield), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert (finding.code, finding.where.line, finding.frames[0].label) == (
        "cable-shield",
        5,
        label,
    )
    assert finding.hint == hint
    (cable,) = ferrule.build(project).cables
    assert cable.shield is None


def test_a_link_takes_a_shield_at_the_location_of_either_port(tmp_path: Path) -> None:
    text = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import HMI
MAIN, HMIP = Location("Main"), Location("HMIPanel")
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1")
with HMIP:
    HMI1 = HMI("HMI1")
eth1 = Cable("eth1", ends=(PLC1.ethernet, HMI1.ethernet), shield=HMIP)
"""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    assert [f.code for f in project.findings] == []
    (cable,) = ferrule.build(project).cables
    assert cable.shield == "HMIPanel"


# ── the pins and points of each part in a row ───────────────────────────


def find_row(built: BuiltProject, line: int) -> BuiltRow:
    """Return the row that *line* writes."""

    def rows(block: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltRow]:
        if isinstance(block, BuiltEnd):
            return []
        own = [block] if isinstance(block, BuiltRow) else []
        return own + [r for b in block.body for r in rows(b)]

    return next(r for s in built.sheets for b in s.blocks for r in rows(b) if r.line == line)


def pins(built: BuiltProject, ref: BuiltItem | BuiltPower | BuiltRow | BuiltEnd) -> list[Any]:
    """Return the pins of each line of a part, with the wire number of each pin's point."""
    item = ref.item if isinstance(ref, BuiltEnd) else ref
    assert isinstance(item, BuiltPartRef | BuiltBankRef)
    names: dict[NodeId | None, str | None] = {p.id: p.name for p in built.points}
    return [[(str(at.pin), names.get(at.point)) for at in line] for line in item.pins]


def test_each_part_in_a_row_lists_its_pins_and_their_points(built: BuiltProject) -> None:
    # Control: with wire(R5("13"), ~OL1.trip("17")): load(C1)
    row = find_row(built, line("with wire(R5("))
    contact, trip = row.items
    assert pins(built, contact) == [[("R5-8:13", "24vac-A"), ("R5-8:9", "13")]]
    # The NC side of the trip contact is 95-96 (README). Its NO side, 97-98, is spare.
    assert pins(built, trip) == [[("OL1:95", "13"), ("OL1:96", "17")]]
    (coil,) = row.body
    # A load with one input runs on to its Return pin, which ret= lands on 24vac-B.
    assert pins(built, coil) == [[("C1:A1", "17"), ("C1:A2", "24vac-B")]]
    # A supply output lists its one pin.
    (dc,) = [s for s in built.sheets if s.title == "DC & TB Blocks"]
    assert pins(built, dc.blocks[0].sources[0]) == [[("PWS1:+", "24vdc")]]
    # A terminal that a row names lists the terminal.
    terminal = find_row(built, line("with wire(TB4[1], LS3")).items[0]
    assert pins(built, terminal) == [[("TB4:1", "15")]]
    # Each line of a three-pole part lists its own pole.
    assert pins(built, find_row(built, line("with wire(C1, OL1(")).items[0]) == [
        [("C1:1L1", "L1"), ("C1:2T1", None)],
        [("C1:3L2", "L2"), ("C1:4T2", None)],
        [("C1:5L3", "L3"), ("C1:6T3", None)],
    ]


LATCH = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Load


@dataclass(kw_only=True)
class LatchingRelay(Device):
    coils = Load("A1", "B1", Return("A2"), default=True)


P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    K1 = LatchingRelay("K1").pin(Return, N)
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P):
        with wire(LS1("1")) as SET: ...
        with wire(LS2("2")) as RESET: ...
    with power(SET, RESET): load(K1)
    with power(P, ret=N):
        with wire(LS3("3")): load(R1)
"""


def test_each_input_of_a_load_lists_the_return_pin_that_they_share(tmp_path: Path) -> None:
    # Sam ruled that the line of each input lists its Return pin, also a pin that the inputs share.
    _, built = build_text(tmp_path, LATCH, "panel.py")
    assert built.findings == []
    _, block, _ = built.sheets[0].blocks
    (latch,) = block.body
    assert pins(built, latch) == [
        [("K1:A1", "1"), ("K1:A2", "N")],
        [("K1:B1", "2"), ("K1:A2", "N")],
    ]
    # A load with one input runs on to its Return pin.
    (coil,) = find_row(built, 26).body
    assert pins(built, coil) == [[("R1:A1", "3"), ("R1:A2", "N")]]
    # The wire list has one wire to the shared pin.
    assert [
        (w.number, str(w.start), str(w.end))
        for w in built.wires
        if "K1:A2" in (str(w.start), str(w.end))
    ] == [("N", "N", "K1:A2")]


def test_a_pin_on_a_block_is_left_out_of_the_row_of_its_point(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3)
L2, L3 = Rail.supply("L2", "L3", volts="480vac")
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(N):
        with wire(LS1) as EARTHY: ...
PWS1.pin(Earth, EARTHY)
""",
        "panel.py",
    )
    row = find_row(built, 15)
    assert row.points[0].name == "EARTHY"
    # A renderer draws the pin of a block with the block, so the row does not list it.
    assert row.pinned == ()
    (pin,) = device(built, "PWS1").pinned
    assert (pin.pins, pin.target) == (("PE",), row.points[0])


def test_a_block_that_no_row_names_has_no_sheet(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3", "+", "-")
PE = Rail.earth("PE")
PWS1.pin(Earth, PE)
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1, LS2): load(C1)
""",
        "panel.py",
    )
    # A .pin() places no block, so PWS1 is on no sheet, and the build says so.
    assert device(built, "PWS1").sheet is None
    (finding,) = [f for f in built.findings if f.code == "block-sheet"]
    assert (finding.level, finding.where.line, finding.message) == (
        "warning",
        10,
        "no row names PWS1 and no show= lists it",
    )
    assert finding.hint == "list PWS1 in the show= of the sheet where it should be drawn"


def test_show_places_a_block_that_only_pin_reaches(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3", "-")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("A"):
    with power(L1, ret=N):
        with wire(LS1): load(C1)
with Sheet("B"):
    with power(L1):
        with wire(LS2) as OUT: ...
with Sheet("C", show=[PWS1]):
    with power(OUT, ret=N): load(R1)
PWS1.pin("+", OUT)
""",
        "panel.py",
    )
    # B makes OUT, which PWS1 is pinned to, but only show= places a block that no row names.
    assert device(built, "PWS1").sheet == 4
    assert "block-sheet" not in {f.code for f in built.findings}


def test_a_block_with_some_pins_spare_and_no_sheet_is_reported(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """    PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3", "+", "-")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1, LS2): load(C1)
""",
        "panel.py",
    )
    assert [(f.code, f.where.line) for f in built.findings if f.code == "block-sheet"] == [
        ("block-sheet", 10)
    ]


def test_a_block_that_only_show_names_keeps_its_sheet(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """    PWS1 = PowerSupply("PWS1", phases=3)
with Sheet("S", show=[PWS1]):
    with power(L1, ret=N):
        with wire(LS1, LS2): load(C1)
""",
        "panel.py",
    )
    assert device(built, "PWS1").sheet == 2
    found = [(f.code, f.where.line) for f in built.findings]
    assert ("device-unused", 10) in found
    assert "block-sheet" not in {code for code, _ in found}


def test_a_block_that_nothing_uses_gets_device_unused_only(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    PWS1 = PowerSupply("PWS1", phases=3)
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1, LS2): load(C1)
""",
        "panel.py",
    )
    codes = {f.code for f in built.findings}
    assert "device-unused" in codes
    assert "block-sheet" not in codes


def test_a_block_that_a_row_names_stays_on_that_sheet(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3)
L2, L3 = Rail.supply("L2", "L3", volts="480vac")
with Sheet("A"):
    with power(N):
        with wire(LS1) as EARTHY: ...
with Sheet("B"):
    with power(L1, L2, L3): load(PWS1)
PWS1.pin(Earth, EARTHY)
""",
        "panel.py",
    )
    # A row on B names PWS1, and the .pin() to a point on A places nothing.
    assert device(built, "PWS1").sheet == 3


SHOWN = (
    PANEL
    + """\
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3)
L2, L3 = Rail.supply("L2", "L3", volts="480vac")
with Sheet("A"):
    with power(L1, L2, L3): load(PWS1)
with Sheet("B"{b}):
    with power(L1, ret=N):
        with wire(LS1): load(C1)
with Sheet("C"{c}):
    ...
"""
)


def test_show_places_a_block_on_its_sheet_over_first_use(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SHOWN.format(b="", c=", show=[PWS1]"), "panel.py")
    # A row on A names PWS1, but C's show= decides.
    assert device(built, "PWS1").sheet == 4
    assert built.sheets[2].show == ("PWS1",)


def test_a_block_shown_on_two_sheets_is_reported_and_the_first_places_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHOWN.format(b=", show=[PWS1]", c=", show=[PWS1]"), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert finding.code == "show-item"
    assert [(f.where.line, f.label) for f in finding.frames] == [
        (17, "PWS1 is shown twice"),
        (14, "'B' shows it first"),
    ]
    assert finding.hint == "list PWS1 in the show= of one sheet"
    built = ferrule.build(project)
    assert device(built, "PWS1").sheet == 3
    assert [sheet.show for sheet in built.sheets] == [(), ("PWS1",), ()]


def test_a_block_listed_twice_in_one_show_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHOWN.format(b="", c=", show=[PWS1, PWS1]"), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert (finding.code, finding.message, finding.hint) == (
        "show-item",
        "PWS1 is listed twice",
        "list PWS1 once",
    )
    assert ferrule.build(project).sheets[2].show == ("PWS1",)


# The names in the file differ from the tags, so a hint must repeat what the file writes.
NAMED = SHOWN.replace(
    "L2, L3 = ",
    '    psu = PowerSupply("PWS9")\n    tb = Strip("TB-2")\n    strips = [Strip("TB3")]\n'
    '    plc = C0_10DD2E_D("PLC1", "PLC")\n'
    'cbl = Cable("CBL1", cores=2, ends=(MAIN, Location("Field")))\nL2, L3 = ',
).replace("import *", "import *\nfrom ferrule.hardware.automationdirect import *", 1)


@pytest.mark.parametrize(
    ("listed", "tag", "hint", "show"),
    [
        ("tb, psu, tb", "TB-2", "list tb once", ("TB-2", "PWS9")),
        ("cbl, cbl, cbl", "CBL1", "list cbl once", ("CBL1",)),
        ("strips[0], strips[0]", "TB3", "list strips[0] once", ("TB3",)),
        ("tb, cbl", "", "", ("TB-2", "CBL1")),
    ],
)
def test_a_strip_or_a_cable_listed_twice_in_one_show_is_reported_and_drawn_once(
    tmp_path: Path, listed: str, tag: str, hint: str, show: tuple[str, ...]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(NAMED.format(b="", c=f", show=[{listed}]"), encoding="utf-8")
    project = ferrule.record(path)
    again = listed.count(",") + 1 - len(show)
    assert [(f.code, f.message, f.hint) for f in project.findings] == [
        ("show-item", f"{tag} is listed twice", hint)
    ] * again
    # The caret stands under the item that the list has again.
    line = path.read_text("utf-8").splitlines()[project.sheets[-1].where.line - 1]
    for each in project.findings:
        (frame,) = each.frames
        assert frame.token == hint.split()[1] and frame.token in line
    assert ferrule.build(project).sheets[-1].show == show


def test_two_sheets_may_show_one_strip_and_one_cable(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    show = ", show=[tb, cbl]"
    path.write_text(NAMED.format(b=show, c=show), encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == []
    assert [s.show for s in ferrule.build(project).sheets[-2:]] == [("TB-2", "CBL1")] * 2


@pytest.mark.parametrize(
    ("item", "text"),
    [
        ("psu", "PWS9"),
        ("tb", "TB-2"),
        ("cbl", "CBL1"),
        ("strips[0]", "TB3"),
        ("plc.outputs", "PLC1.outputs"),
    ],
)
@pytest.mark.parametrize("gap", ["", "\n    "], ids=["one-line", "own-line"])
def test_one_item_in_show_with_no_list_is_reported_and_shown(
    tmp_path: Path, item: str, text: str, gap: str
) -> None:
    def shown(name: str, written: str) -> tuple[Any, list[list[str]]]:
        path = tmp_path / f"{name}.py"
        path.write_text(NAMED.format(b="", c=f",{gap} show={written}"), encoding="utf-8")
        project = ferrule.record(path)
        return project.findings, [[x.tag for x in s.show] for s in project.sheets]

    findings, sheets = shown("bare", item)
    assert shown("listed", f"[{item}]") == ([], sheets)
    assert sheets == [[], [], [text]]
    (finding,) = findings
    assert (finding.code, finding.message, finding.hint) == (
        "show-item",
        "show= takes a list",
        f"write show=[{item}]",
    )
    (frame,) = finding.frames
    line = (tmp_path / "bare.py").read_text(encoding="utf-8").splitlines()[frame.where.line - 1]
    assert f" show={item}" in line
    assert frame.token == item


@pytest.mark.parametrize("item", ["TB1", "CBL1", "PLC1.y"])
def test_a_loop_over_a_strip_a_cable_or_a_family_ends(tmp_path: Path, item: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        "from ferrule import *\nfrom ferrule.hardware.automationdirect import *\n"
        'MAIN = Location("Main")\nwith MAIN:\n    TB1 = Strip("TB1")\n'
        '    PLC1 = C0_10DD2E_D("PLC1", "PLC")\n'
        'CBL1 = Cable("CBL1", cores=2, ends=(MAIN, Location("Field")))\n'
        f"for each in {item}: ...\n",
        encoding="utf-8",
    )
    with pytest.raises(TypeError, match="not iterable"):
        ferrule.record(path)


@pytest.mark.parametrize("item", ["LS1.contact", '"PWS1"', "None", "5"])
def test_one_item_that_a_sheet_cannot_show_gets_one_finding(tmp_path: Path, item: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHOWN.format(b="", c=f", show={item}"), encoding="utf-8")
    (finding,) = ferrule.record(path).findings
    assert (finding.code, finding.message) == ("show-item", "not a strip, a cable or a device")


# ── strips ──────────────────────────────────────────────────────────────


def test_tumbler_lists_its_strips_with_the_point_of_each_terminal(built: BuiltProject) -> None:
    names: dict[NodeId | None, str | None] = {p.id: p.name for p in built.points}
    strips = {
        s.tag: (
            s.location,
            [(t.marking, t.part, t.bank, names.get(t.point)) for t in s.terminals],
        )
        for s in built.strips
    }
    assert strips == {
        # ferrule numbers TB1, TB2 and TB3, and sheet 3 of the PDF has other numbers (README). The
        # box of the 480 V machine has this many terminals for each supply.
        "TB1": (
            "MainPanel",
            [
                ("1", "L1", "L1", "L1"),
                ("2", "L1", "L1", "L1"),
                ("3", "L2", "L2", "L2"),
                ("4", "L2", "L2", "L2"),
                ("5", "L3", "L3", "L3"),
                ("6", "L3", "L3", "L3"),
            ],
        ),
        "TB2": (
            "MainPanel",
            [(str(n), "P", "P", "24vdc") for n in range(1, 7)]
            + [(str(n), "N", "N", "0vdc") for n in range(7, 11)],
        ),
        "TB3": (
            "MainPanel",
            [(str(n), "A", "A", "24vac-A") for n in (1, 2)]
            + [(str(n), "B", "B", "24vac-B") for n in range(3, 7)],
        ),
        "TB4": (
            "MainPanel",
            [
                ("1", "[1]", None, "15"),
                ("2", "[2]", None, "24"),
                ("3", "[3]", None, "25"),
                ("4", "[4]", None, "26"),
            ],
        ),
        "GND": ("Tumbler", [("1", "[1]", None, "PE")]),
        # The second ground block is empty, so nothing connects it.
        "TB5": (
            "HMIPanel",
            [
                ("PE1", "PE1", None, "PE"),
                ("PE2", "PE2", None, None),
                ("1", "[1]", None, "24vdc"),
                ("2", "N", "N", "0vdc"),
                ("3", "N", "N", "0vdc"),
                ("4", "[4]", None, "16"),
            ],
        ),
        # The terminal module of the box (README), in the order of its terminals 1 to 20. PLC1 has no
        # pin at terminal 16. The spare points have no name.
        "ZL1": (
            "MainPanel",
            [
                (marking, f"[{n}]", None, name)
                for n, (marking, name) in enumerate(
                    [
                        *(("C2", "0vdc"), ("X5", "5"), ("X6", "6"), ("X7", None), ("X8", None)),
                        *(
                            ("Y4", "12"),
                            ("V2", "24vdc"),
                            ("Y5", None),
                            ("Y6", None),
                            ("C0", "0vdc"),
                        ),
                        *(("C1", "0vdc"), ("X1", "1"), ("X2", "2"), ("X3", "3"), ("X4", "4")),
                        *(("16", None), ("V1", "24vdc"), ("Y1", "9"), ("Y2", "10"), ("Y3", "11")),
                    ],
                    1,
                )
            ],
        ),
    }


def test_a_strip_lists_its_banks_combs_and_terminals(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        PANEL
        + """\
    R1 = ControlRelay("R1").spare("contact")
    TB = Strip("TB", P=Bank(2), J=Comb(), Q=Bank(2), T=Terminals(2))
with Sheet("S"):
    with power(L1, ret=N):
        with wire(TB.P, LS1, TB[5]): load(R1)
""",
        "panel.py",
    )
    (strip,) = built.strips
    names: dict[NodeId | None, str | None] = {p.id: p.name for p in built.points}
    assert [(t.marking, t.part, t.bank, names.get(t.point)) for t in strip.terminals] == [
        ("1", "P", "P", "L1"),
        ("2", "P", "P", "L1"),
        ("3", "Q", "Q", "L1"),
        ("4", "Q", "Q", "L1"),
        # The row names terminal 5. Terminal 6 is free.
        ("5", "[5]", None, "1"),
        ("6", "[6]", None, None),
    ]
    assert strip.combs == (("P", "Q"),)
    assert pins(built, find_row(built, 14).items[2]) == [[("TB:5", "1")]]


def test_a_bank_in_a_row_lists_the_terminals_that_the_build_picked(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    LS1 = LimitSwitch("LS1")
    TB1 = Strip("TB1", T=Terminals(2), P=Bank(3))
with Sheet("S"):
    with power(L1, ret=N):
        with wire(TB1.P, LS1): load(R1)
        with wire(TB1.P): load(R2)
""",
        "panel.py",
    )
    ends = printed({(w.start, w.end) for w in built.wires})
    assert {("L1", "TB1:3"), ("TB1:3", "LS1:13"), ("TB1:4", "R2:A1")} <= ends
    # Each row's bank lists the terminal that the wire list gives its wires.
    assert pins(built, find_row(built, 12).items[0]) == [[("TB1:3", "L1")]]
    assert pins(built, find_row(built, 13).items[0]) == [[("TB1:4", "L1")]]


def bank_refs(built: BuiltProject, bank: str) -> list[BuiltRef]:
    """Return every part in the sheets and the `.pin()` entries on TB1's *bank*, whole or not."""

    def walk(value: Any) -> Iterator[BuiltRef]:
        if isinstance(value, BuiltPartRef | BuiltBankRef):
            yield value
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            for f in dataclasses.fields(value):
                yield from walk(getattr(value, f.name))
        elif isinstance(value, list | tuple):
            for each in value:
                yield from walk(each)

    found = walk([built.sheets, [d.pinned for d in built.devices]])
    return [r for r in found if (r.device, r.part) == ("TB1", bank)]


def wire_ends(built: BuiltProject, bank: str) -> set[str]:
    """Return how the wire list writes each end of a wire on TB1's *bank*."""
    (strip,) = [s for s in built.strips if s.tag == "TB1"]
    names = {f"TB1:{t.marking}" for t in strip.terminals if t.bank == bank} | {f"TB1:{bank}"}
    return {str(end) for w in built.wires for end in (w.start, w.end) if str(end) in names}


BANKS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    TB1 = Strip("TB1", A=Terminals(2), P=Bank(4), J=Comb(), Q=Bank(4), S=Bank(4), J2=Comb(), T=Bank(4), U=Bank(4))
    K1 = RelayModule("K1").spare("1..16")
with Sheet("S"):
    # A comb feeds bank P from Q, and bank S from T. No row feeds bank U.
    with power(L1, ret=N):
        with wire(LS3): feed(TB1.Q)
        with wire(LS4): feed(TB1.T)
"""


@pytest.mark.parametrize(
    ("case", "banks"),
    [
        (
            # A power() source.
            """\
    with power(TB1.P, ret=N):
        with wire(LS1): load(R1)
        with wire(LS2): load(R2)
""",
            ["P"],
        ),
        (
            # Two sources in parentheses.
            """\
    with power((TB1.P, TB1.S)): feed((TB1[1], TB1[2]))
""",
            ["P", "S"],
        ),
        (
            # ret=.
            """\
    with power(L1, ret=TB1.P):
        with wire(LS1): load(R1)
        with wire(LS2): load(R2)
""",
            ["P"],
        ),
        (
            # A .pin() target.
            """\
R1.pin("A1", TB1.P)
R1.pin("A2", N)
""",
            ["P"],
        ),
        (
            # A jumpered .pin().
            'K1.pin("1..4", TB1.P, jumpered=True)\n',
            ["P"],
        ),
        (
            # An Or that joins its branches onto a bank.
            """\
    with power(L1, ret=N):
        with wire(Or(And(LS1, TB1.P), And(LS2, TB1.S))): load(R1)
""",
            ["P", "S"],
        ),
        (
            # An Or whose branches end on a named terminal of the bank and on the bank whole.
            """\
    with power(L1, ret=N):
        with wire(Or(And(LS1, TB1[19]), And(LS2, TB1.U)), LS5): load(R1)
""",
            ["U"],
        ),
        (
            # The same, with the branches the other way round.
            """\
    with power(L1, ret=N):
        with wire(Or(And(LS2, TB1.U), And(LS1, TB1[19])), LS5): load(R1)
""",
            ["U"],
        ),
        (
            # The same, with a load straight after the Or.
            """\
    with power(L1, ret=N):
        with wire(Or(And(LS1, TB1[19]), And(LS2, TB1.U))): load(R1)
""",
            ["U"],
        ),
    ],
    ids=[
        "power",
        "parentheses",
        "ret",
        "pin",
        "jumpered",
        "or",
        "or-spot",
        "or-spot-last",
        "or-load",
    ],
)
def test_a_bank_named_whole_lists_the_terminals_of_the_wire_list(
    tmp_path: Path, case: str, banks: list[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(BANKS + case, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    for bank in banks:
        refs = bank_refs(built, bank)
        (ref,) = [r for r in refs if isinstance(r, BuiltBankRef)]
        whole = {str(pick.terminal) for pick in ref.picks}
        # Its cell draws the terminal of its first pick.
        assert [line[0].pin for line in ref.pins] == [ref.picks[0].terminal]
        # A terminal that a row names, such as TB1[3], lists its own wires.
        listed = whole | {
            str(at.pin) for r in refs if r is not ref for line in r.pins for at in line
        }
        assert listed == wire_ends(built, bank)
        # The build picked a terminal for each wire on the bank named whole.
        assert f"TB1:{bank}" not in whole


ONE_BANK = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    TB1 = Strip("TB1", T=Terminals(2), P=Bank(SIZE))
with Sheet("S"):
    with power(L1, ret=N):
"""


def test_a_full_bank_lists_the_bank_for_each_wire_that_got_no_terminal(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        ONE_BANK.replace("SIZE", "1")
        + """\
        with wire(TB1.P, LS1): load(R1)
        with wire(TB1.P): load(R2)
        with wire(TB1.P): load(R3)
""",
        encoding="utf-8",
    )
    built = ferrule.build(ferrule.record(path))
    rows = [
        {str(pick.terminal) for pick in ref.picks}
        for ref in bank_refs(built, "P")
        if isinstance(ref, BuiltBankRef)
    ]
    # The bank's one terminal takes the first row. The wire list writes the bank for the others.
    assert rows == [{"TB1:3"}, {"TB1:P"}, {"TB1:P"}]
    assert wire_ends(built, "P") == {"TB1:3", "TB1:P"}


def test_a_bank_lists_the_wires_that_leave_through_its_rows_as_point(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        ONE_BANK.replace("SIZE", "4")
        + """\
        with wire(TB1.P) as FED: ...
    with power(FED, ret=N):
        with wire(LS1): load(R1)
        with wire(LS2): load(R2)
""",
        encoding="utf-8",
    )
    built = ferrule.build(ferrule.record(path))
    (ref,) = bank_refs(built, "P")
    assert isinstance(ref, BuiltBankRef)
    # The row's own wire and the two that leave through FED, each with its terminal.
    assert [(str(pick.terminal), str(pick.wire)) for pick in ref.picks] == [
        ("TB1:3", "L1>TB1:3"),
        ("TB1:3", "TB1:3>LS1:13"),
        ("TB1:4", "TB1:4>LS2:13"),
    ]
    assert wire_ends(built, "P") == {"TB1:3", "TB1:4"}


PIN_TARGET = (
    PANEL
    + """\
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1, LS2): load(C1)
        with wire(LS1): load(R1)
R2.pin(Return, N)
R2.pin("A1", {target})
"""
)


def test_a_pin_target_on_a_screw_lists_the_screws_pin(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PIN_TARGET.format(target='R1["A1"]'), "panel.py")
    entry = next(p for p in device(built, "R2").pinned if p.pins == ("A1",))
    assert isinstance(entry.target, BuiltPartRef)
    (line,) = entry.target.pins
    assert line == (BuiltPinAt(PinId("R1", "A1"), device(built, "R1").points["A1"]),)


def test_a_pin_target_that_is_not_a_point_is_reported_and_has_no_pins(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(PIN_TARGET.format(target="R1.coil"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert "pin-target" in {f.code for f in built.findings}
    entry = next(p for p in device(built, "R2").pinned if p.pins == ("A1",))
    assert entry.target is None


# ── stated text that is not text ────────────────────────────────────────

TEXTS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
CBL1 = Cable("CBL1", {cable}, cores=2, ends=(MAIN, FIELD))
with MAIN:
    R1 = ControlRelay("R1", {device}).spare("contact")
with FIELD:
    LS1 = LimitSwitch("LS1", leads={{"in": {lead}}})
with Sheet({title}):
    with power(P, ret=N):
        comment({comment})
        with wire(CBL1[1], LS1({label}), CBL1[2]): load(R1)
"""
GOOD = {
    "cable": '"Prox"',
    "device": '"Run"',
    "lead": '"RED"',
    "title": '"S"',
    "comment": '"Run"',
    "label": '"7"',
}


@pytest.mark.parametrize(
    ("field", "value", "line", "label", "hint"),
    [
        ("title", "5", 10, "5 is not text", 'write the text in quotes, such as Sheet("PLC")'),
        ("title", "object()", 10, None, 'write the text in quotes, such as Sheet("PLC")'),
        (
            "comment",
            "object()",
            12,
            None,
            'write the text in quotes, such as comment("Door open")',
        ),
        (
            "lead",
            "5",
            9,
            "5 is not text",
            'write the text in quotes, such as leads={"in": "WHT/BRN"}',
        ),
        (
            "cable",
            "5",
            5,
            "5 is not text",
            'write the text in quotes, such as Cable("CBL1", "Prox", ...)',
        ),
        (
            "device",
            "5",
            7,
            "5 is not text",
            'write the text in quotes, such as ControlRelay("R1", "Door")',
        ),
    ],
)
def test_stated_text_that_is_not_text_is_reported_and_left_out(
    tmp_path: Path, field: str, value: str, line: int, label: str | None, hint: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(TEXTS.format(**{**GOOD, field: value}), encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = project.findings
    assert (finding.code, finding.where.line, finding.hint) == ("text-value", line, hint)
    if label is not None:
        assert finding.frames[0].label == label
    built = ferrule.build(project)
    row = built.sheets[0].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    stated = {
        "title": built.sheets[0].title,
        "lead": device(built, "LS1").leads,
        "cable": built.cables[0].description,
        "device": device(built, "R1").description,
        "comment": row.comment,
    }
    assert stated == {
        "title": "S",
        "lead": {"13": "RED"},
        "cable": "Prox",
        "device": "Run",
        "comment": "Run",
        field: {"13": None} if field == "lead" else None,
    }
    json.dumps(built.as_dict())


def test_a_wire_number_that_is_not_text_or_a_whole_number_is_one_finding_and_left_out(
    tmp_path: Path,
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(TEXTS.format(**{**GOOD, "label": "object()"}), encoding="utf-8")
    project = ferrule.record(path)
    built = ferrule.build(project)
    wrong = [f for f in built.findings if f.where.line == 13]
    assert [(f.code, f.hint) for f in wrong] == [
        ("text-value", 'write the wire number in quotes, such as C1("17")')
    ]
    row = built.sheets[0].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    ls1 = row.items[1]
    assert isinstance(ls1, BuiltPartRef)
    assert ls1.labels == ()


def test_a_wire_number_written_as_a_whole_number_is_read_as_its_digits(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TEXTS.format(**{**GOOD, "label": "7"}), "panel.py")
    row = built.sheets[0].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    ls1 = row.items[1]
    assert isinstance(ls1, BuiltPartRef)
    assert ls1.labels == ("7",)


NAMES = """\
from ferrule import *
from ferrule.hardware.generic import *
Project({project})
MAIN, FIELD = Location({location}), Location("Field")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
CBL1 = Cable({cable}, cores=2, ends=(MAIN, FIELD))
with MAIN:
    R1 = ControlRelay({device}).spare("contact")
    TB1 = Strip({strip}, T=Terminals(2))
with FIELD:
    LS1 = LimitSwitch("LS1", leads={{{lead}: "RED"}})
with Sheet("S"):
    with power(P, ret=N):
        with wire(TB1[1], CBL1[1], LS1, CBL1[2]): load(R1)
"""
GOOD_NAMES = {
    "project": '"Proj"',
    "location": '"Main"',
    "cable": '"CBL1"',
    "device": '"R1"',
    "strip": '"TB1"',
    "lead": '"in"',
}


@pytest.mark.parametrize("value", ["5", "object()"])
@pytest.mark.parametrize(
    ("field", "line", "example"),
    [
        ("project", 3, 'Project("Tumbler")'),
        ("location", 4, 'Location("Main")'),
        ("cable", 6, 'Cable("CBL1", ...)'),
        ("device", 8, 'ControlRelay("R1")'),
        ("strip", 9, 'Strip("TB1")'),
        ("lead", 11, 'leads={"1": "WHT/BRN"}'),
    ],
)
def test_a_name_that_is_not_text_is_reported_and_stands_in_as_text(
    tmp_path: Path, field: str, line: int, example: str, value: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(NAMES.format(**{**GOOD_NAMES, field: value}), encoding="utf-8")
    project = ferrule.record(path)
    wrong = [f for f in project.findings if f.code == "text-value"]
    assert [(f.where.line, f.hint) for f in wrong] == [
        (line, f"write the name in quotes, such as {example}")
    ]
    built = ferrule.build(project)
    names = {
        "project": built.project,
        "location": built.strips[0].location,
        "cable": built.cables[0].tag,
        "device": built.devices[0].tag,
        "strip": built.strips[0].tag,
    }
    assert all(isinstance(name, str) for name in names.values())
    if field in names:
        assert names[field].startswith("<")
    else:
        # A key that is not text names no pin, so the color is left out.
        assert device(built, "LS1").leads == {}
    json.dumps(built.as_dict())


@pytest.mark.parametrize(
    ("field", "line", "example"),
    [
        ("cable", 6, 'Cable("CBL1", ...)'),
        ("device", 8, 'ControlRelay("R1")'),
        ("strip", 9, 'Strip("TB1")'),
    ],
)
def test_a_tag_with_a_colon_is_a_warning_and_the_build_keeps_it(
    tmp_path: Path, field: str, line: int, example: str
) -> None:
    # The tag with its colon left out is the good tag, so the hint's example is that tag.
    tag = {"cable": "CBL:1", "device": "R:1", "strip": "TB:1"}[field]
    path = tmp_path / "panel.py"
    path.write_text(NAMES.format(**{**GOOD_NAMES, field: f'"{tag}"'}), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    (found,) = built.findings
    assert (found.code, found.level, found.where.line) == ("name-colon", "warning", line)
    assert (found.frames[0].token, found.frames[0].label) == (
        f'"{tag}"',
        f"a colon makes '{tag}' read like a pin",
    )
    assert found.hint.startswith(f"write the name without a colon, such as {example}. ")
    tags = {"cable": built.cables[0].tag, "device": built.devices[0].tag}
    assert {**tags, "strip": built.strips[0].tag}[field] == tag


def test_a_symbol_that_is_not_text_is_refused() -> None:
    from ferrule.parts import Load

    with pytest.raises(TypeError, match="a symbol is named in quotes"):
        Load("A1", "A2", symbol=5)  # ty: ignore[invalid-argument-type]


def test_a_type_that_draws_a_device_some_other_way_is_refused() -> None:
    from ferrule.device import Device

    with pytest.raises(TypeError, match="drawn_as: 'blocks' is not a way to draw a device"):

        class Odd(Device):
            drawn_as = "blocks"  # ty: ignore[invalid-assignment]


JOINS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    CB2 = Breaker("CB2", poles=3)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(4, wires=4))
with Sheet("S"):
"""


def ors(built: BuiltProject) -> list[BuiltBranches]:
    """Return every `Or` of the wire headers of *built*, each before the `Or`s inside it."""
    found: list[BuiltBranches] = []

    def item(each: BuiltItem) -> None:
        if isinstance(each, BuiltBranches):
            if each.kind == "or":
                found.append(each)
            for inner in each.items:
                item(inner)

    def body(block: BuiltPower | BuiltRow | BuiltEnd) -> None:
        if isinstance(block, BuiltRow):
            for each in block.items:
                item(each)
        if not isinstance(block, BuiltEnd):
            for child in block.body:
                body(child)

    for sheet in built.sheets:
        for block in sheet.blocks:
            body(block)
    return found


def test_an_or_names_the_point_that_each_line_leaves_it_on(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        JOINS
        + """\
    with power(P, ret=N1):
        with wire(Or(LS1, LS2), LS3): load(R1)
""",
        "panel.py",
    )
    (found,) = ors(built)
    # The line leaves from the end of the first branch, and LS3's first pin is on that point.
    assert found.leaves == (0,)
    assert printed(found.points) == ("LS1:14",)
    row = built.sheets[0].blocks[0].body[0]
    assert isinstance(row, BuiltRow)
    after = row.items[1]
    assert isinstance(after, BuiltPartRef)
    assert str(after.pins[0][0].point) == "LS1:14"


def test_an_or_inside_a_branch_names_the_point_of_the_or_that_joins_its_terminals(
    tmp_path: Path,
) -> None:
    _, built = build_text(
        tmp_path,
        JOINS
        + """\
    with power(P, ret=N1):
        with wire(Or(LS1, And(LS2, Or(TB[1], TB[2]))), LS3): load(R1)
""",
        "panel.py",
    )
    outer, inner = ors(built)
    # The inner Or ends on separate terminals, so the outer Or joins each of them.
    assert inner.leaves == (None,)
    assert printed(inner.joins) == (("TB:1>LS1:14", "TB:2>LS1:14"),)
    assert printed(outer.points) == printed(inner.points) == ("LS1:14",)


def test_an_or_names_no_point_for_a_line_that_only_a_left_out_branch_brings(
    tmp_path: Path,
) -> None:
    _, built = build_text(
        tmp_path,
        JOINS
        + """\
    with power(P, ret=N1):
        with wire(LS2) as X2: load(R2)
    with power(P, ret=N1):
        with wire(Or(X2, CB2)): load(R1)
""",
        "panel.py",
    )
    assert "line-count" in {f.code for f in built.findings}
    (found,) = ors(built)
    # The build leaves the breaker's three lines out of the join. `points` has an entry for
    # each line of `joins`, and the build joins no end on lines two and three.
    assert len(found.joins) == 3
    assert printed(found.points) == ("LS2:14", None, None)
    assert json.dumps(built.as_dict())


def test_an_or_inside_a_bypassing_branch_names_no_point(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        JOINS
        + """\
    with power(P, ret=N1):
        with wire(Or(LS1, Or(TB[1], TB[2])), LS3): load(R1)
""",
        "panel.py",
    )
    assert "bypassed" in {f.code for f in built.findings}
    outer, inner = ors(built)
    # The outer Or leaves the branch of terminals out, so no join of the build is on them.
    assert printed(outer.points) == ("LS1:14",)
    assert inner.points == (None,)


def test_an_or_inside_a_branch_dropped_for_its_line_count_names_no_point(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path,
        """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    CB3 = Breaker("CB3", poles=3)
    R1 = ControlRelay("R1").spare("contact")
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1, Or(LS2, And(CB3, Or(TB[1, 2, 3], TB[4, 5, 6])))): load(R1)
""",
        "panel.py",
    )
    assert "line-count" in {f.code for f in built.findings}
    outer, inner = ors(built)
    # The outer Or keeps only its branch of one line, so it joins none of the terminals.
    assert printed(outer.points) == ("LS2:14", None, None)
    assert inner.points == (None, None, None)
