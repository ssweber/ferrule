"""The color of each wire: from the shop table, from `color=`, and in the wire list and on the pages."""

from __future__ import annotations

from pathlib import Path

import pytest
import test_shapes as shapes
from test_build import TUMBLER, caret_text, found
from test_grid import SAMPLED_SHAPES, SHAPES
from test_strips import build_any
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.colors import CIRCUITS as KINDS
from ferrule.colors import Color, NoColor, ShopColors, read_color
from ferrule.config import preset
from ferrule.connect import collect
from ferrule.data import nfpa_colors
from ferrule.details import NONE_STATED, Details, LineValues
from ferrule.grid.page import draw, package
from ferrule.hardware import generic
from ferrule.lock import Lock
from ferrule.parts import Load, Return, Transform
from ferrule.project import Element, RecordedProject
from ferrule.resolve import resolve
from ferrule.svg import svg
from ferrule.wire_colors import wire_colors
from ferrule.wirelist import wire_list, wire_list_csv

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
PE = Rail.earth("PE")
"""

# A 24 VDC supply that nobody bonds to earth, three relays and three limit switches.
PANEL = (
    HEAD
    + """\
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    FU1 = Fuse("FU1")
    R1, R2, R3 = (ControlRelay(f"R{i}").spare("13", "14") for i in (1, 2, 3))
with FIELD: LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
with Sheet("Power"):
    with power(L1, ret=N): load(PS1)
"""
)
ROWS = """\
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V), wire(FU1("10")), chain():
        with wire(LS1.no("1")): load(R1)
        with wire(LS2.no("14", color="ORG")): load(R2)
        with wire(LS3.no("3")): load(R3)
"""


def built_of(tmp_path: Path, text: str) -> BuiltProject:
    return build_any(tmp_path, text)[1]


def colors(built: BuiltProject) -> dict[str, set[str]]:
    """Return the colors of the wires of each number in the wire list."""
    listed: dict[str, set[str]] = {}
    for row in wire_list(built):
        listed.setdefault(row.number, set()).add(row.color)
    return listed


def ends(built: BuiltProject) -> dict[tuple[str, str], str]:
    """Return the color of each wire of the wire list, by its two ends."""
    return {(row.start, row.end): row.color for row in wire_list(built)}


def color_codes(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the level of each finding about a color or a number."""
    codes = {"text-value", "two-colors", "label-point", "label-endpoint", "label-empty"}
    return [
        (f.code, f.level)
        for f in built.findings
        if f.code in codes or f.code.startswith("color-") or f.level == "error"
    ]


def page_texts(built: BuiltProject, way: str) -> list[str]:
    """Return the SVG text of each page of *built* in the style *way*."""
    return [svg(draw(built, page)) for page in package(built, WAYS[way]).pages]


# ── Reading a color ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "printed"),
    [
        ("ORG", "ORG"),
        ("orange", "ORG"),
        ("OG", "ORG"),
        (" Orange ", "ORG"),
        ("grey", "GRY"),
        ("VLT", "VIO"),
        ("Purple", "VIO"),
        ("WHT/BLU", "WHT/BLU"),
        ("White-Blue", "WHT/BLU"),
        ("White/Purple", "WHT/VIO"),
        ("GNYE", "GRN/YEL"),
        ("BLUE", "BLU"),
    ],
)
def test_each_form_of_a_color_reads_as_one_color(text: str, printed: str) -> None:
    read = read_color(text)
    assert isinstance(read, Color)
    assert str(read) == printed


@pytest.mark.parametrize(
    ("text", "near"),
    [
        ("ORNGE", ("ORG",)),
        ("WHTE/BLEU", ("WHT/BLU",)),
        ("BRN ORG YEL", ("BRN,ORG,YEL",)),
        ("RED 18AWG", ("RED",)),
        ("White Blue", ("WHT,BLU",)),
        ("18", ()),
        ("", ()),
        ("RED/RED", ("RED",)),
        ("RED/BLU/GRN", ()),
    ],
)
def test_text_that_is_no_color_gives_the_nearest_ones(text: str, near: tuple[str, ...]) -> None:
    read = read_color(text)
    assert isinstance(read, NoColor)
    assert read.near == near


# ── The color of a circuit ──────────────────────────────────────────────


def test_the_nfpa_colors_are_those_of_the_table() -> None:
    shop = nfpa_colors()
    assert (shop.named, shop.places) == ({}, {})
    assert {name: str(shop.of(name)) for name in KINDS} == {
        "earth": "GRN",
        "neutral": "WHT",
        "grounded_dc": "WHT/BLU",
        "power": "BLK",
        "ac_control": "RED",
        "dc_control": "BLU",
        "outside_ac": "ORG",
        "outside_dc": "ORG/BLU",
        "outside_neutral": "WHT/ORG",
    }


def test_a_wire_keeps_the_color_of_its_circuit_through_fuses_and_contacts(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + ROWS.replace(', color="ORG"', ""))
    assert color_codes(built) == []
    assert colors(built) == {
        "L1": {"BLK"},
        "N": {"WHT"},
        "PE": {"GRN"},
        "24vdc": {"BLU"},
        "0vdc": {"BLU"},
        **{number: {"BLU"} for number in ("10", "1", "14", "3")},
    }


def test_a_bonded_supply_has_a_grounded_conductor(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + ROWS + "PS1.pin('-', PE)\n")
    assert colors(built)["0vdc"] == {"WHT/BLU"}
    assert colors(built)["24vdc"] == {"BLU"}


SMALL = """\
with MAIN: R1 = ControlRelay("R1").spare("13", "14")
with FIELD: LS1 = LimitSwitch("LS1")
with Sheet("S"):
    with power(A, ret=B), wire(LS1.no("1")): load(R1)
"""


@pytest.mark.parametrize(
    ("supply", "listed"),
    [
        # A relay alone doesn't make 120 VAC a power circuit.
        ('Rail.supply("A", neutral="B", volts="120vac")', ("RED", "WHT", "RED")),
        ('Rail.supply("A", neutral="B", volts="24vdc")', ("BLU", "WHT/BLU", "BLU")),
        ('Rail.supply("A", "B", volts="24vdc")', ("BLU", "BLU", "BLU")),
        ('Rail.supply("A", "B", volts="24vdc", color="ORG")', ("ORG", "ORG", "ORG")),
        ('Rail.supply("A", "B", volts="24vdc", color="ORG, WHT/ORG")', ("ORG", "WHT/ORG", "ORG")),
        # One color is for the lines. The neutral keeps the shop color.
        ('Rail.supply("A", neutral="B", volts="120vac", color="ORG")', ("ORG", "WHT", "ORG")),
        (
            'Rail.supply("A", neutral="B", volts="120vac", color="ORG,WHT/ORG")',
            ("ORG", "WHT/ORG", "ORG"),
        ),
        # The build can't tell the kind of a supply with no voltage, and reports no color.
        ('Rail.supply("A", neutral="B")', ("", "", "")),
        ('Rail.supply("A", neutral="B", color="ORG")', ("ORG", "", "ORG")),
    ],
)
def test_the_lines_and_the_neutral_of_a_supply(
    tmp_path: Path, supply: str, listed: tuple[str, str, str]
) -> None:
    built = built_of(tmp_path, HEAD + f"A, B = {supply}\n" + SMALL)
    assert color_codes(built) == []
    found_colors = colors(built)
    assert [found_colors[name] for name in ("A", "B", "1")] == [{color} for color in listed]


def test_the_lines_of_a_supply_have_their_colors_in_the_order_of_the_tags(tmp_path: Path) -> None:
    text = """\
P1, P2, P3 = Rail.supply("P1", "P2", "P3", volts="480vac", color="BRN,ORG,YEL")
with MAIN: C1 = Contactor("C1").spare("A1", "A2")
with FIELD: M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(P1, P2, P3), wire(C1("4,5,6")): load(M1)
"""
    listed = colors(built_of(tmp_path, HEAD + text))
    assert [listed[n] for n in ("P1", "P2", "P3", "4", "5", "6")] == [
        {"BRN"},
        {"ORG"},
        {"YEL"},
        {"BRN"},
        {"ORG"},
        {"YEL"},
    ]


# Each drawing states no color, so each color comes from the loads of the point.
LOADS = {
    # A supply can have a power circuit and a control circuit. The review found wire 4 black.
    "a relay on a line of a motor": (
        """\
A, B, C, NN = Rail.supply("A", "B", "C", neutral="NN", volts="208y/120vac")
with MAIN:
    C1 = Contactor("C1").spare("A1", "A2")
    K1 = ControlRelay("K1").spare("13", "14")
with FIELD:
    M1 = Motor("M1").pin(Earth, PE)
    LS4 = LimitSwitch("LS4")
with Sheet("S"):
    with power(A, B, C), wire(C1("5,6,7")): load(M1)
    with power(A, ret=NN), wire(LS4.no("4")): load(K1)
""",
        # Line A feeds the relay too, and it is still a power conductor.
        {
            "4": "RED",
            "5": "BLK",
            "6": "BLK",
            "7": "BLK",
            "B": "BLK",
            "C": "BLK",
            "A": "BLK",
            "NN": "WHT",
        },
    ),
    "a relay on the line of a power supply": (
        """\
A, B = Rail.supply("A", neutral="B", volts="120vac")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    FU1 = Fuse("FU1")
    R1, R2 = ControlRelay("R1").spare("13", "14"), ControlRelay("R2").spare("13", "14")
with FIELD: LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
with Sheet("S"):
    with power(A, ret=B):
        with wire(FU1("1")): load(PS1)
        with wire(LS1.no("2")): load(R1)
    with power(DC_24V, ret=DC_0V), wire(LS2.no("3")): load(R2)
""",
        {"1": "BLK", "2": "RED", "3": "BLU", "A": "BLK", "B": "WHT", "24vdc": "BLU"},
    ),
    "a motor behind the contact of a relay, on 24 VDC": (
        """\
from ferrule.device import Device
from ferrule.parts import Load
class DcMotor(Device):
    takes = {"hp": ("size", "windings")}
    windings = Load("+", Return("-"), symbol="motor", default=True)
A, B = Rail.supply("A", "B", volts="24vdc")
with MAIN: R1 = ControlRelay("R1")
with FIELD: LS1, M1 = LimitSwitch("LS1"), DcMotor("M1")
with Sheet("S"):
    with power(A, ret=B):
        with wire(LS1.no("1")): load(R1)
        with wire(R1("2")): load(M1)
""",
        {"1": "BLU", "2": "BLK", "A": "BLK", "B": "BLK"},
    ),
    # The drive can give the heater 480 VAC.
    "a load behind a drive whose output is a range": (
        """\
from ferrule.device import Device
from ferrule.parts import Load
class Heater(Device):
    takes = {"watts": ("draw", "element")}
    element = Load("1", "2", "3", symbol="box", default=True)
P1, P2, P3 = Rail.supply("P1", "P2", "P3", volts="480vac")
with MAIN: VFD1 = Drive("VFD1", volts_in="480vac", volts_out="100..480vac").pin(Earth, PE)
with FIELD: H1 = Heater("H1", watts=5000)
with Sheet("S"):
    with power(P1, P2, P3): load(VFD1)
    with power(VFD1.output): load(H1)
""",
        {"P1": "BLK", "P2": "BLK", "P3": "BLK", "1": "BLK", "2": "BLK", "3": "BLK"},
    ),
    "a motor behind the contact of a relay, on a transformer": (
        """\
A, B = Rail.supply("A", "B", volts="480vac")
with MAIN:
    T1 = Transformer("T1", primary="480vac", secondary="120vac")
    X1, X2 = T1.x1("X1"), T1.x2("X2")
    T1.pin("X2", PE)
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    FU1 = Fuse("FU1")
    R1, R2 = ControlRelay("R1").spare("13", "14"), ControlRelay("R2").spare("13", "14")
with FIELD: LS1 = LimitSwitch("LS1")
with Sheet("S"):
    with power(A, B): load(T1)
    with power(X1, ret=X2):
        with wire(LS1.no("1")): load(R1)
        with wire(FU1("2")): load(PS1)
    with power(DC_24V, ret=DC_0V): load(R2)
""",
        # The input of a power supply is black on a secondary, as it is on a line.
        {"1": "RED", "2": "BLK", "A": "BLK", "X1": "BLK", "X2": "WHT"},
    ),
}


@pytest.mark.parametrize("case", LOADS)
def test_the_loads_of_a_point_decide_between_power_and_control(tmp_path: Path, case: str) -> None:
    text, listed = LOADS[case]
    built = built_of(tmp_path, HEAD + text)
    assert [f.message for f in built.findings if f.level == "error"] == []
    each = colors(built)
    assert {number: each[number] for number in listed} == {n: {c} for n, c in listed.items()}


def test_a_point_that_two_colors_reach_has_none_and_no_finding(tmp_path: Path) -> None:
    text = """\
A, B, X = Rail.supply("A", "B", neutral="X", volts="120/240vac", color="BLK,RED")
with MAIN: R1 = ControlRelay("R1").spare("13", "14")
with FIELD: LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
with Sheet("S"):
    with power(A, ret=X), wire(LS1.no("1")) as LAMP: load(R1)
    with power(B), wire(LS2.no): feed(LAMP)
"""
    built = built_of(tmp_path, HEAD + text.replace("feed(LAMP)", "load(R1)"))
    assert colors(built)["1"] == {""}
    assert not [f for f in built.findings if "color" in f.code]


# ── An exception beside a number ────────────────────────────────────────


def test_an_exception_covers_every_wire_with_its_number_and_no_other(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + ROWS)
    assert color_codes(built) == []
    assert colors(built)["14"] == {"ORG"}
    assert [colors(built)[n] for n in ("10", "1", "3", "24vdc")] == [{"BLU"}] * 4


def test_an_exception_does_not_go_on_past_the_next_contact(tmp_path: Path) -> None:
    rows = """\
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("1", color="ORG"), LS2.no("2")): load(R1)
"""
    listed = colors(built_of(tmp_path, PANEL + rows))
    assert (listed["1"], listed["2"]) == ({"ORG"}, {"BLU"})


@pytest.mark.parametrize(
    "part", ["R9.no", "R9.nc", "R9.contact.no", "R9.contact.nc", "R9.contact[1].nc"]
)
def test_with_no_number_the_build_picks_one(tmp_path: Path, part: str) -> None:
    text = PANEL + 'with MAIN: R9 = ControlRelay("R9", contacts="SPDT")\n' + ROWS
    built = built_of(tmp_path, text.replace('LS3.no("3")', f'{part}(color="orange")'))
    (row,) = [row for row in wire_list(built) if row.end == "R3:A1"]
    assert (row.number, row.color) == ("15", "ORG")
    assert not [f for f in built.findings if f.code.startswith(("label", "color"))]


def test_a_color_on_a_pin_covers_its_own_wire_and_no_other(tmp_path: Path) -> None:
    text = PANEL.replace('neg("0vdc")', 'neg("0vdc", color="BLK")')
    built = built_of(tmp_path, text + ROWS + 'R1.pin("A2", DC_0V, color="BRN")\n')
    assert color_codes(built) == []
    listed = [row for row in wire_list(built) if row.number == "0vdc"]
    assert [row.color for row in listed if "R1:A2" in (row.start, row.end)] == ["BRN"]
    assert {row.color for row in listed if "R1:A2" not in (row.start, row.end)} == {"BLK"}


@pytest.mark.parametrize(
    "bond", ["PS1.pin('-', PE, color='GRN/YEL')", "PS1.pin({'-': PE}, color='GRN/YEL')"]
)
def test_a_color_on_a_bond_stays_on_the_bond(tmp_path: Path, bond: str) -> None:
    built = built_of(tmp_path, PANEL + ROWS + bond + "\n")
    assert color_codes(built) == []
    assert colors(built)["0vdc"] == {"WHT/BLU"}
    bonds = {row.color for row in wire_list(built) if "PS1:-" in (row.start, row.end)}
    assert "GRN/YEL" in bonds
    # The wire to the earth pin of the supply comes from another .pin().
    assert {row.color for row in wire_list(built) if "PS1:PE" in (row.start, row.end)} == {"GRN"}


def test_a_color_on_a_jumpered_pin_covers_the_wire_that_feeds_the_jumper(tmp_path: Path) -> None:
    rows = """\
from ferrule.hardware.automationdirect import RS4N_DE
with MAIN: R9 = RS4N_DE("R9").pin("1..4", DC_0V, jumpered=True, color="BRN")
"""
    built = built_of(tmp_path, PANEL + rows + ROWS)
    listed = {row.end: row.color for row in wire_list(built) if row.number == "0vdc"}
    assert {end for end, color in listed.items() if color == "BRN"} == {"R9:1"}


def test_a_color_on_a_switched_return_covers_the_wires_that_the_pin_makes(tmp_path: Path) -> None:
    rows = ROWS.replace(
        "    with power(DC_24V, ret=DC_0V), wire(FU1", "    with power(DC_24V), wire(FU1"
    )
    pins = """\
with MAIN: R9 = ControlRelay("R9")
R1.pin("A2", And(R9.contact, DC_0V), color="BRN")
R2.pin("A2", DC_0V)
R3.pin("A2", DC_0V)
R9.spare("A1", "A2")
"""
    built = built_of(tmp_path, PANEL + pins + rows)
    brown = {frozenset(e) for e, color in ends(built).items() if color == "BRN"}
    assert len(brown) == 2
    assert any("R1:A2" in wire for wire in brown)
    assert any({"R9:13", "R9:14"} & wire for wire in brown if "R1:A2" not in wire)


def test_two_pins_that_color_one_wire_are_a_warning(tmp_path: Path) -> None:
    text = PANEL + ROWS
    text += 'R1.pin("A2", DC_0V, color="BRN")\nR1.pin(Return, DC_0V, color="BLK")\n'
    built = built_of(tmp_path, text)
    (warning,) = [f for f in built.findings if f.code == "two-colors"]
    assert "BLK at one place and BRN at another" in warning.problem


def test_the_color_of_a_supply_output_goes_on_and_prints_on_no_page(tmp_path: Path) -> None:
    text = PANEL.replace('pos("24vdc")', 'pos("24vdc", color="Violet")')
    built = built_of(tmp_path, text + ROWS)
    assert [colors(built)[n] for n in ("24vdc", "10", "1", "14")] == [
        {"VIO"},
        {"VIO"},
        {"VIO"},
        {"ORG"},
    ]
    assert not any("VIO" in page for page in page_texts(built, "us"))


@pytest.mark.parametrize("way", WAYS)
def test_a_page_prints_only_the_color_of_an_exception(tmp_path: Path, way: str) -> None:
    # No zone of a page has the number 114.
    rows = ROWS.replace('"14"', '"114"')
    pages = page_texts(built_of(tmp_path, PANEL + rows), way)
    assert ">114<" in pages[1]
    plain = page_texts(built_of(tmp_path, PANEL + rows.replace(', color="ORG"', "")), way)
    assert plain[0] == pages[0]
    assert not any(f"{code}<" in page for page in plain for code in ("BLU", "BLK", "WHT", "ORG"))


# ── A conductor that a maker made ───────────────────────────────────────


def test_a_factory_lead_has_its_own_color_and_the_page_does_not_print_it(tmp_path: Path) -> None:
    text = PANEL.replace('LimitSwitch("LS2")', 'LimitSwitch("LS2", leads={"14": "White/Purple"})')
    built = built_of(tmp_path, text + ROWS)
    by_end = {(row.start, row.end): row.color for row in wire_list(built)}
    assert by_end["LS2:14", "R2:A1"] == "WHT/VIO"
    assert by_end["LS1:13", "LS2:13"] == "BLU"
    assert not any("VIO" in page or "Purple" in page for page in page_texts(built, "us"))


def test_a_core_of_a_cable_has_its_own_color(tmp_path: Path) -> None:
    text = PANEL.replace(
        "with Sheet",
        'W1 = Cable("W1", cores=["BN", 2], ends=(MAIN, FIELD))\n'
        'with MAIN: TB = Strip("TB", T=Terminals(4))\nwith Sheet',
        1,
    )
    rows = """\
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(TB[1], W1.BN, LS1.no("1"), W1[2], TB[2]): load(R1)
"""
    by_end = {(r.start, r.end): r.color for r in wire_list(built_of(tmp_path, text + rows))}
    assert by_end["TB:1", "W1:BN"] == "BRN"
    # The marking of core 2 does not tell its color.
    assert by_end["LS1:14", "W1:2"] == ""
    assert by_end["TB:2", "R1:A1"] == "BLU"


@pytest.mark.parametrize(
    ("leads", "listed"),
    [
        ('{"14": "Octarine"}', ""),
        ('{"14": "1"}', ""),
        ('{"14": "Blue 1"}', ""),
        ('{"14": "BU"}', "BLU"),
    ],
)
def test_a_lead_whose_marking_is_no_color_has_none(tmp_path: Path, leads: str, listed: str) -> None:
    text = PANEL.replace('LimitSwitch("LS2")', f'LimitSwitch("LS2", leads={leads})')
    built = built_of(tmp_path, text + ROWS.replace(', color="ORG"', ""))
    assert color_codes(built) == []
    assert ends(built)["LS2:14", "R2:A1"] == listed


def test_a_flying_lead_that_a_maker_numbered_has_no_color(tmp_path: Path) -> None:
    text = """\
class AcProx(Sensor2W): labels = {"BN": "1", "BU": "2"}
A, B = Rail.supply("A", neutral="B", volts="120vac")
with FIELD: PX1, PX2 = AcProx("PX1"), Sensor2W("PX2")
with MAIN: R1, R2 = ControlRelay("R1").spare("13", "14"), ControlRelay("R2").spare("13", "14")
with Sheet("S"):
    with power(A, ret=B):
        with wire(PX1("101")): load(R1)
        with wire(PX2("102")): load(R2)
"""
    listed = colors(built_of(tmp_path, HEAD + text))
    assert (listed["101"], listed["102"]) == ({""}, {"BLU"})
    # A lead stays what it is, so no color of a row reaches it.
    built = built_of(tmp_path, HEAD + text.replace('PX1("101")', 'PX1("101", color="YEL")'))
    assert colors(built)["101"] == {""}
    (warning,) = [f for f in built.findings if "color" in f.code]
    assert (warning.code, warning.problem) == (
        "color-unused",
        "Wire 101 is not YEL, because it is the lead PX1:2.",
    )


# ── Findings ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("old", "new", "code", "message"),
    [
        ('"ORG"', '"ORNGE"', "color-unknown", "'ORNGE' is not a color"),
        ('"ORG"', '"none"', "color-unknown", "'none' is not a color"),
        ('"ORG"', "5", "text-value", "5 is not a color"),
        ('"ORG"', '"ORG,BLU"', "color-count", "2 colors for 1 line"),
        ("load(R2)", 'load(R2(color="ORG"))', "color-place", "color on the part that ends"),
        ("power(DC_24V,", 'power(PE(color="ORG"),', "color-place", "color on a rail"),
        (
            "wire(FU1",
            'wire(Or(LS1.no, LS2.no)(color="ORG"), FU1',
            "color-place",
            "color on a group",
        ),
        (
            "with Sheet(",
            'R1.pin({"A1": DC_24V, "A2": DC_0V}, color="BRN,VIO")\nwith Sheet(',
            "color-count",
            "2 colors for 1 line",
        ),
    ],
)
def test_a_mistake_in_a_color_is_a_warning(
    tmp_path: Path, old: str, new: str, code: str, message: str
) -> None:
    assert old in ROWS
    built = built_of(tmp_path, PANEL + ROWS.replace(old, new))
    warning, *_ = [f for f in built.findings if f.code == code]
    assert warning.level == "warning"
    assert message in warning.message
    assert warning.hint
    # Orange is for power from outside the panel, so no hint offers it for a control wire.
    assert code == "color-unknown" or "ORG" not in warning.hint


def test_a_list_of_colors_on_a_pin_is_a_warning_that_says_how_to_state_two(tmp_path: Path) -> None:
    text = 'R1.pin({"A1": DC_24V, "A2": DC_0V}, color="BRN,VIO")\n'
    built = built_of(tmp_path, PANEL + text)
    hints = {f.hint for f in built.findings if f.code == "color-count"}
    assert hints == {"state one color. For two colors, write two .pin() calls"}


@pytest.mark.parametrize(
    ("lead", "near"),
    [
        ("ORNGE", '"ORG"'),
        ("White Blue", '"WHT/BLU"'),
        ("GND", None),
        ("RTD", None),
        ("Blue 1", None),
        ("1", None),
        ("Octarine", None),
    ],
)
def test_a_misspelled_color_of_a_lead_is_a_warning_and_a_marking_is_not(
    tmp_path: Path, lead: str, near: str | None
) -> None:
    text = PANEL.replace('LimitSwitch("LS2")', f'LimitSwitch("LS2", leads={{"14": "{lead}"}})')
    path, built = build_any(tmp_path, text + ROWS.replace(', color="ORG"', ""))
    if near is None:
        assert color_codes(built) == []
        return
    line = next(n for n, row in enumerate(text.splitlines(), 1) if "leads=" in row)
    warning = found(built.findings, "color-unknown", path, line)
    assert (warning.level, warning.message) == ("warning", f"'{lead}' is not a color")
    assert warning.hint.startswith(f"write {near}")
    assert caret_text(warning) == f'"{lead}"'
    assert ends(built)["LS2:14", "R2:A1"] == ""


def test_a_hint_writes_the_name_of_a_colored_supply_output(tmp_path: Path) -> None:
    text = PANEL.replace('neg("0vdc")', 'neg("0vdc", color="BLK")').replace(
        'pos("24vdc")', 'pos("24vdc", color="ORG")'
    )
    built = built_of(tmp_path, text + ROWS + 'R1.pin("A2", DC_24V)\n')
    (error,) = [f for f in built.findings if f.code == "pin-two-points"]
    assert error.hint == (
        "remove A2 from the .pin(), or move the row to a power() whose ret= is DC_24V"
    )


def test_a_list_of_the_wrong_length_on_a_supply_is_a_warning(tmp_path: Path) -> None:
    text = 'A, B = Rail.supply("A", "B", volts="24vdc", color="BRN,ORG,YEL")\n'
    path, built = build_any(tmp_path, HEAD + text + SMALL)
    warning = found(built.findings, "color-count", path, 5)
    assert (warning.level, warning.message) == ("warning", "3 colors for 2 lines")
    assert caret_text(warning) == 'color="BRN,ORG,YEL"'
    assert colors(built)["A"] == {"BLU"}


def test_a_color_that_no_wire_takes_is_a_warning_that_says_why(tmp_path: Path) -> None:
    text = PANEL.replace('LimitSwitch("LS2")', 'Sensor2W("LS2")')
    rows = ROWS.replace("LS2.no(", "LS2(")
    path, built = build_any(tmp_path, text + rows)
    line = PANEL.count("\n") + 4
    warning = found(built.findings, "color-unused", path, line)
    assert warning.level == "warning"
    assert warning.problem == "Wire 14 is BLU and not ORG, because it is the lead LS2:BU."
    assert caret_text(warning) == 'color="ORG"'
    # The lead has the color that the drawing states, so nothing is wrong.
    built = built_of(tmp_path, text + rows.replace("ORG", "Blue"))
    assert color_codes(built) == []


def test_a_number_whose_only_wire_has_the_color_of_a_pin_is_a_warning(tmp_path: Path) -> None:
    rows = """\
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1", color="ORG")) as ONE: ...
R1.pin("A1", ONE, color="BRN")
R1.pin("A2", DC_0V)
"""
    built = built_of(tmp_path, PANEL + rows)
    assert colors(built)["1"] == {"BRN"}
    (warning,) = [f for f in built.findings if f.code == "color-unused"]
    assert warning.problem == (
        "Wire 1 is BRN and not ORG, because a .pin() states another color for it."
    )


def test_a_color_on_an_earth_rail_is_a_warning_that_names_the_shop_table(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + ROWS + 'P2 = Rail.earth("P2", color="GRN/YEL")\n')
    (warning,) = [f for f in built.findings if f.code == "rail-kind"]
    assert warning.level == "warning"
    assert "`earth`" in warning.hint and "[wire_colors]" in warning.hint


def test_none_is_a_color_only_in_the_shop_table(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + ROWS.replace("ORG", "none"))
    (warning,) = [f for f in built.findings if f.code == "color-unknown"]
    assert warning.hint == 'remove color=, because "none" works only in ferrule.toml'


TWICE = """\
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("1", color="ORG")): load(R1)
        with wire(LS2.no("1", color="{}")): load(R1)
"""


def test_two_colors_for_one_number_are_a_warning_that_shows_both(tmp_path: Path) -> None:
    path, built = build_any(tmp_path, PANEL + TWICE.format("BLU"))
    line = PANEL.count("\n") + 4
    warning = found(built.findings, "two-colors", path, line)
    assert warning.level == "warning"
    assert [frame.where.line for frame in warning.frames] == [line, line - 1]
    assert warning.problem == "Wire 1 is BLU at one place and ORG at another."
    assert colors(built)["1"] == {""}


def test_one_color_at_two_places_is_no_finding(tmp_path: Path) -> None:
    built = built_of(tmp_path, PANEL + TWICE.format("Orange"))
    assert not [f for f in built.findings if f.code == "two-colors"]
    assert colors(built)["1"] == {"ORG"}


def test_the_order_of_the_rows_changes_no_color(tmp_path: Path) -> None:
    head, first, second, third = ROWS.rstrip("\n").rsplit("\n", 3)
    turned = "\n".join([head, third, second, first]) + "\n"
    each = [colors(built_of(tmp_path, PANEL + rows)) for rows in (ROWS, turned)]
    assert each[0] == each[1]


# ── The shop table and the wire list ────────────────────────────────────


def test_the_shop_table_changes_the_kinds_that_it_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `uv run pytest` sets this variable, and the draft line of `main()` then says "uv run".
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    (tmp_path / "ferrule.toml").write_text(
        'style = "us"\n[wire_colors]\ndc_control = "gray"\nneutral = "none"\n', encoding="utf-8"
    )
    (tmp_path / "panel.py").write_text(PANEL + ROWS, encoding="utf-8")
    style = preset(tmp_path / "panel.py")
    assert style.findings == ()
    built = ferrule.build(ferrule.record(tmp_path / "panel.py"), colors=style.colors)
    assert [colors(built)[n] for n in ("24vdc", "N", "L1", "14")] == [
        {"GRY"},
        {""},
        {"BLK"},
        {"ORG"},
    ]
    assert main(["build", str(tmp_path / "panel.py")]) == 0
    assert (tmp_path / "panel.wires.csv").read_text(encoding="utf-8") == wire_list_csv(
        built, package(built, style.style)
    )


@pytest.mark.parametrize("case", LOADS)
def test_a_shop_can_use_black_for_every_circuit(tmp_path: Path, case: str) -> None:
    text, listed = LOADS[case]
    (tmp_path / "ferrule.toml").write_text(
        '[wire_colors]\npower = "BLK"\nac_control = "BLK"\ndc_control = "BLK"\n', encoding="utf-8"
    )
    path, _ = build_any(tmp_path, HEAD + text)
    each = colors(ferrule.build(ferrule.record(path), colors=preset(path).colors))
    ungrounded = {number for number, color in listed.items() if color != "WHT"}
    assert {number: each[number] for number in ungrounded} == {n: {"BLK"} for n in ungrounded}


def test_a_wrong_color_in_the_shop_table_is_a_finding_with_the_nearest(tmp_path: Path) -> None:
    (tmp_path / "ferrule.toml").write_text(
        'style = "us"\n[wire_colors]\npower = "BLAK"\nforeign = "ORG"\n', encoding="utf-8"
    )
    style = preset(tmp_path / "panel.py")
    (wrong,) = style.findings
    assert (wrong.code, wrong.where.line, wrong.message) == (
        "config-value",
        3,
        "'BLAK' is not a color",
    )
    assert wrong.hint.startswith('write "BLK"')
    # Only the build knows whether a part names the circuit `foreign`.
    assert style.colors.named == {"foreign": Color("ORG")}
    assert [style.colors.of(name) for name in KINDS] == [nfpa_colors().of(name) for name in KINDS]


def test_a_shop_with_no_colors_leaves_the_column_empty(tmp_path: Path) -> None:
    path, _ = build_any(tmp_path, PANEL + ROWS)
    built = ferrule.build(ferrule.record(path), colors=ShopColors())
    assert {row.color for row in wire_list(built)} == {"", "ORG"}


def test_the_wire_list_of_tumbler_lacks_a_color_only_on_the_thermocouple() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    assert {row.number for row in wire_list(built) if not row.color} == {"22", "21"}
    leads = {row.color for row in wire_list(built) if "/" in row.color}
    assert leads == {"ORG/BRN", "WHT/ORG", "WHT/BRN", "BRN/WHT", "WHT/VIO"}


# ── The reach of a color on a wire that a supply names ──────────────────

REVIEWED = (
    HEAD
    + """\
with MAIN: L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    FU1 = Fuse("FU1")
    R1, R2, R3 = (ControlRelay(f"R{i}").spare("13", "14") for i in (1, 2, 3))
    R9 = ControlRelay("R9").spare("A1", "A2")
    TB = Strip("TB", T=Terminals(8))
with FIELD: LS1, LS2, LS3, LS4 = (LimitSwitch(f"LS{i}") for i in range(1, 5))
with Sheet("Power"):
    with power(L1, ret=N): load(PS1)
"""
)
SPARE = {"device-unused", "unconnected-pin"}
"""The errors of the devices of `REVIEWED` that a drawing leaves out."""

RETURNS = """\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(LS2.no("2")): load(R2)
    with power(DC_24V), wire(LS1.no("1")): load(R1)
R1.pin("A2", {})
"""
UNNAMED = RETURNS.replace("DC_24V", "PS1.pos").replace("DC_0V", "PS1.neg")
ON_AC = RETURNS.replace("DC_24V", "L1").replace("DC_0V", "N")

# Each drawing colors one place. It comes with the wires that have the color, and the color of
# every other wire of the supply that the colored wire ends on.
REACHES = {
    "the last contact": (
        RETURNS.format('And(R9.contact(color="VIO"), DC_0V)'),
        {("0vdc", "R9:14")},
        ("0vdc", "BLU"),
    ),
    "the last of two contacts": (
        RETURNS.format('And(R9.contact, LS3.no(color="VIO"), DC_0V)'),
        {("0vdc", "LS3:14")},
        ("0vdc", "BLU"),
    ),
    "the last contact to a neutral": (
        ON_AC.format('And(R9.contact(color="VIO"), N)'),
        {("N", "R9:14")},
        ("N", "WHT"),
    ),
    "the last of two contacts to a neutral": (
        ON_AC.format('And(R9.contact, LS3.no(color="VIO"), N)'),
        {("N", "LS3:14")},
        ("N", "WHT"),
    ),
    "a number on the last contact": (
        RETURNS.format('And(R9.contact("77", color="VIO"), DC_0V)'),
        {("0vdc", "R9:14")},
        ("0vdc", "BLU"),
    ),
    "a contact before a terminal on the supply": (
        RETURNS.format('And(R9.contact(color="VIO"), TB[1], DC_0V)'),
        {("R9:14", "TB:1")},
        ("0vdc", "BLU"),
    ),
    "a contact before the last one": (
        RETURNS.format('And(R9.contact(color="VIO"), LS3.no, DC_0V)'),
        {("R9:14", "LS3:13")},
        ("0vdc", "BLU"),
    ),
    "the last contact to an output with no name": (
        UNNAMED.format('And(R9.contact(color="VIO"), PS1.neg)'),
        {("PS1:-", "R9:14")},
        ("4", "BLU"),
    ),
    "a .pin() to the supply": (
        RETURNS.format('DC_0V, color="VIO"'),
        {("0vdc", "R1:A2")},
        ("0vdc", "BLU"),
    ),
}


@pytest.mark.parametrize("case", REACHES)
def test_a_color_on_a_supply_covers_only_the_wire_that_it_stands_on(
    tmp_path: Path, case: str
) -> None:
    rows, covered, (supply, rest) = REACHES[case]
    built = built_of(tmp_path, REVIEWED + rows)
    assert {f.code for f in built.findings if f.level == "error"} <= SPARE
    assert not [f for f in built.findings if "color" in f.code]
    violet = {(str(w.start), str(w.end)) for w in built.wires if w.mark == ("VIO",)}
    assert violet == covered
    others = {r.color for r in wire_list(built) if r.number == supply and r.color != "VIO"}
    assert others == {rest}


@pytest.mark.parametrize("case", REACHES)
def test_a_page_marks_only_the_wire_that_a_color_on_a_supply_stands_on(
    tmp_path: Path, case: str
) -> None:
    rows, _, _ = REACHES[case]
    built = built_of(tmp_path, REVIEWED + rows)
    for way in WAYS:
        assert sum(page.count(">VIO<") for page in page_texts(built, way)) == 1


def test_a_pin_and_its_last_contact_with_two_colors_are_a_warning(tmp_path: Path) -> None:
    rows = RETURNS.format('And(R9.contact(color="VIO"), DC_0V), color="BRN"')
    built = built_of(tmp_path, REVIEWED + rows)
    assert ends(built)["0vdc", "R9:14"] == "BRN"
    (warning,) = [f for f in built.findings if f.code == "color-unused"]
    assert warning.problem == (
        "The wire on R9:14 is BRN and not VIO, because a .pin() states another color for it."
    )


# ── The circuit of a load ──────────────────────────────────────────────

HEATER = """\
from ferrule.device import Device
from ferrule.parts import Load
class Heater(Device):
    takes = {"watts": ("draw", "element"), "volts": ("volts", "element")}
    element = Load("1", "2", symbol="box", default=True)
with MAIN: P1, P2 = Rail.supply("P1", "P2", volts="480vac")
with FIELD: H1 = Heater("H1", watts=5000, volts="480vac")
"""
VALVES = """\
with MAIN: MCR1 = Contactor("MCR1").pin("A1", DC_24V).pin("A2", DC_0V)
with FIELD: V1, V2 = GasValve("V1"), GasValve("V2")
with Sheet("S"):
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1")): load(R1)
    with power(DC_24V, DC_24V, DC_24V), wire(MCR1("31,32,33")) as (A, B, C): ...
    with power(A, ret=DC_0V), wire(LS2.no("2")): load(V1)
    with power(B, ret=DC_0V), wire(LS3.no("3")): load(R2)
    with power(C, ret=DC_0V), wire(LS4.no("4")): load(V2)
"""
VALVES_ON_AC = (
    'with MAIN: X1, X2 = Rail.supply("X1", neutral="X2", volts="120vac")\n'
    + VALVES.replace("DC_24V", "X1").replace("DC_0V", "X2")
)
SMALL_HEATER = HEATER.replace("480vac", "24vac").replace("watts=5000", "watts=5")
ON_A_FUSE = """\
with Sheet("S"):
    with power(P1), wire(FU1("50")): feed(TB[1])
    with power(TB[1], P2): load(H1)
"""

CIRCUITS = {
    "valves behind a master contactor": (
        VALVES,
        dict.fromkeys(("31", "2", "32", "3", "33", "4", "24vdc", "0vdc"), "BLU"),
    ),
    "valves behind a master contactor on 120 VAC": (
        VALVES_ON_AC,
        dict.fromkeys(("31", "2", "32", "3", "33", "4", "X1"), "RED"),
    ),
    "a heater behind a solid-state relay": (
        HEATER
        + """\
with MAIN: SSR1 = SolidStateRelay("SSR1", volts="24vdc", amps=25)
with Sheet("S"):
    with power(P1), wire(FU1("50"), SSR1("51")): feed(TB[1])
    with power(TB[1], P2): load(H1)
    with power(DC_24V, ret=DC_0V), wire(LS1.no("1")): load(SSR1)
""",
        {"P1": "BLK", "P2": "BLK", "50": "BLK", "51": "BLK", "1": "BLU", "24vdc": "BLU"},
    ),
    "a heater on a fuse": (
        HEATER + ON_A_FUSE,
        {"P1": "BLK", "P2": "BLK", "50": "BLK"},
    ),
    "a heater behind the contact of a relay": (
        HEATER
        + """\
with Sheet("S"):
    with power(P1), wire(R9.contact("50")): feed(TB[1])
    with power(TB[1], P2): load(H1)
""",
        {"P1": "BLK", "P2": "BLK", "50": "BLK"},
    ),
    "a small load that states nothing": (
        SMALL_HEATER + ON_A_FUSE,
        {"P1": "RED", "P2": "RED", "50": "RED"},
    ),
    "a small load that states power": (
        SMALL_HEATER.replace("default=True)", 'default=True, circuit="power")') + ON_A_FUSE,
        {"P1": "BLK", "P2": "BLK", "50": "BLK"},
    ),
    "a load on 480 VAC that states control": (
        HEATER.replace("default=True)", 'default=True, circuit="control")') + ON_A_FUSE,
        {"P1": "RED", "P2": "RED", "50": "RED"},
    ),
    "a coil on 480 VAC": (
        """\
with MAIN: P1, P2 = Rail.supply("P1", "P2", volts="480vac")
with Sheet("S"):
    with power(P1, ret=P2), wire(LS1.no("50")): load(R1)
""",
        {"P1": "BLK", "P2": "BLK", "50": "BLK"},
    ),
    "a heater and a relay on 120/240 VAC": (
        HEATER.replace(
            'P1, P2 = Rail.supply("P1", "P2", volts="480vac")',
            'P1, P2, PN = Rail.supply("P1", "P2", neutral="PN", volts="120/240vac")',
        ).replace("480vac", "240vac")
        + """\
with Sheet("S"):
    with power(P1), wire(FU1("50")): feed(TB[1])
    with power(TB[1], P2): load(H1)
    with power(P1, ret=PN), wire(LS1.no("60")): load(R1)
""",
        {"P1": "BLK", "P2": "BLK", "50": "BLK", "60": "RED", "PN": "WHT"},
    ),
    "a relay on 250 VDC": (
        """\
with MAIN: P1, P2 = Rail.supply("P1", "P2", volts="250vdc")
with Sheet("S"):
    with power(P1, ret=P2), wire(LS1.no("50")): load(R1)
""",
        {"P1": "BLU", "50": "BLU"},
    ),
    "a relay on 300 VDC": (
        """\
with MAIN: P1, P2 = Rail.supply("P1", "P2", volts="300vdc")
with Sheet("S"):
    with power(P1, ret=P2), wire(LS1.no("50")): load(R1)
""",
        {"P1": "BLK", "50": "BLK"},
    ),
    # The other side of the coil is not wired, so the build knows no voltage across it.
    "a coil with one side on 480 VAC": (
        """\
with MAIN: P1, P2 = Rail.supply("P1", "P2", volts="480vac")
with Sheet("S"):
    with power(P1), wire(LS1.no("50")): load(R1)
""",
        {"50": "BLK"},
    ),
    "a power supply whose class restates its input": (
        """\
from ferrule.parts import Transform
class Brick(PowerSupply):
    input = Transform("L1", Return("L2/N"), symbol="power_supply", default=True)
with MAIN: PS2 = Brick("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
with Sheet("S"):
    with power(L1, ret=N), wire(FU1("50")): load(PS2)
""",
        {"50": "BLK"},
    ),
    "a converter that states control": (
        """\
from ferrule.parts import Transform
class Converter(PowerSupply):
    input = Transform("L1", Return("L2/N"), symbol="box", default=True, circuit="control")
with MAIN: PS2 = Converter("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
with Sheet("S"):
    with power(L1, ret=N), wire(FU1("50")): load(PS2)
""",
        {"50": "RED"},
    ),
}


@pytest.mark.parametrize("case", CIRCUITS)
def test_the_type_of_a_load_says_its_circuit_and_not_what_switches_it(
    tmp_path: Path, case: str
) -> None:
    rows, listed = CIRCUITS[case]
    built = built_of(tmp_path, REVIEWED + rows)
    assert {f.code for f in built.findings if f.level == "error"} <= SPARE
    each = colors(built)
    assert {number: each[number] for number in listed} == {n: {c} for n, c in listed.items()}


def test_each_generic_type_states_a_power_circuit_only_for_a_power_load() -> None:
    stated = {
        name: part.circuit
        for name in generic.__all__
        if isinstance(cls := getattr(generic, name), type)
        for part in vars(cls).values()
        if isinstance(part, Load) and part.circuit is not None
    }
    # The inputs of a power supply and of a transformer are made in define(), as a Transform.
    power = {name: "power" for name in ("Drive", "Motor", "HeatingElement")}
    assert stated == power | {"Potentiometer": "control"}
    assert Transform("L", Return("N")).circuit == "power"


@pytest.mark.parametrize("given", ['"drive_signal"', '"Power"', "5"])
def test_a_circuit_that_no_load_can_be_on_is_a_warning(tmp_path: Path, given: str) -> None:
    text = SMALL_HEATER.replace("default=True)", f"default=True, circuit={given})")
    path, built = build_any(tmp_path, HEAD + text)
    line = (HEAD + text)[: (HEAD + text).index("circuit=")].count("\n") + 1
    warning = found(built.findings, "circuit-unknown", path, line)
    assert warning.level == "warning"
    assert warning.hint == 'write circuit="power" or "control"'
    assert caret_text(warning).startswith("circuit=")


def test_a_wrong_circuit_outside_a_drawing_raises() -> None:
    with pytest.raises(TypeError, match='write circuit="power" or "control"'):
        Load("1", Return("2"), circuit="drive_signal")


# ── A green wire that is not a ground wire ─────────────────────────────


def green(tmp_path: Path, text: str, table: str = "") -> list[tuple[str, str]]:
    """Return the caret and the problem of each `green-not-earth` warning about *text*.

    *table* is the table of the shop colors in ferrule.toml.
    """
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    (tmp_path / "ferrule.toml").write_text(f'style = "us"\n{table}', encoding="utf-8")
    built = ferrule.build(ferrule.record(path), colors=preset(path).colors)
    warnings = [f for f in built.findings if f.code == "green-not-earth"]
    assert all(f.level == "warning" and f.hint and f.where.line for f in warnings)
    return [(caret_text(f), f.problem.partition(",")[0]) for f in warnings]


GREEN_PLACES = {
    "a row": ("", 'color="ORG"', 'color="GRN"', 'color="GRN"', "Wire 14 is GRN"),
    "a stripe": ("", 'color="ORG"', 'color="GNYE"', 'color="GNYE"', "Wire 14 is GRN/YEL"),
    "yellow first": ("", 'color="ORG"', 'color="YEL/GRN"', 'color="YEL/GRN"', "Wire 14 is YEL/GRN"),
    "a pin": (
        'R1.pin("A2", DC_0V, color="GRN")\n',
        "",
        "",
        'color="GRN"',
        "Wire 0vdc is GRN",
    ),
    "a supply output": (
        "",
        'neg("0vdc")',
        'neg("0vdc", color="GRN")',
        'color="GRN"',
        "Wire 0vdc is GRN",
    ),
    "one line of a supply": (
        "",
        'volts="120vac")\n',
        'volts="120vac", color="BLK,GRN")\n',
        'color="BLK,GRN"',
        "Wire N is GRN",
    ),
}


@pytest.mark.parametrize("case", GREEN_PLACES)
def test_a_green_wire_that_is_no_ground_wire_is_a_warning(tmp_path: Path, case: str) -> None:
    more, old, new, caret, problem = GREEN_PLACES[case]
    text = PANEL + ROWS + more
    assert old in text
    assert green(tmp_path, text.replace(old, new, 1)) == [(caret, problem)]


def test_the_warning_about_a_green_wire_cites_the_standard(tmp_path: Path) -> None:
    path, built = build_any(tmp_path, PANEL + ROWS.replace("ORG", "GRN"))
    warning = found(built.findings, "green-not-earth", path, PANEL.count("\n") + 4)
    assert warning.problem == (
        "Wire 14 is GRN, and it is not a ground wire. NFPA 79 2024 13.2.2.1 reserves green for "
        "ground wires."
    )
    assert warning.hint == (
        "write another color, or remove color= so that the build picks one. If this is a ground "
        "wire, connect it to an earth rail"
    )


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        ("draw_spares = false", "false is not a color"),
        ('style = "iec"', "'iec' is not a color"),
    ],
)
def test_a_setting_of_the_pages_below_the_colors_says_to_move_it(
    tmp_path: Path, line: str, problem: str
) -> None:
    toml = tmp_path / "ferrule.toml"
    table = '[wire_colors]\npower = "BLK"\n'
    toml.write_text(f"{table}{line}\n", encoding="utf-8")
    (found,) = [f for f in preset(tmp_path / "panel.py").findings if f.code == "config-value"]
    assert found.message.startswith(problem)
    assert found.hint == (
        f"`{line.split()[0]}` is a setting of the pages. Move its line above `[wire_colors]` and "
        "the other tables of settings. In pyproject.toml, put it under `[tool.ferrule]`. ferrule "
        "ignores this key until you change it"
    )
    # The file is right once the line stands there.
    toml.write_text(f"{line}\n{table}", encoding="utf-8")
    codes = {f.code for f in preset(tmp_path / "panel.py").findings}
    assert codes <= {"style-default"}


@pytest.mark.parametrize("table", ["", '[wire_colors]\nearth = "GRN/YEL"\n'])
def test_a_green_ground_wire_is_right(tmp_path: Path, table: str) -> None:
    # The .pin() on the minus output bonds the supply to earth.
    more = """\
with FIELD: M1 = Motor("M1").pin(Earth, PE, color="GRN")
PS1.pin("-", PE, color="GRN/YEL")
"""
    assert green(tmp_path, PANEL + ROWS + more, table) == []


def test_a_ground_wire_past_a_contact_can_be_green(tmp_path: Path) -> None:
    rows = 'with Sheet("S"):\n    with power(PE), wire(LS1.no("5", color="GRN")): load(R1)\n'
    assert green(tmp_path, PANEL + rows) == []


def test_a_green_lead_and_a_green_core_get_no_warning(tmp_path: Path) -> None:
    text = PANEL.replace(
        'LimitSwitch("LS1")', 'LimitSwitch("LS1", leads={"13": "GN", "14": "GNYE"})'
    )
    rows = """\
W1 = Cable("W1", cores=["GN", "BN"], ends=(MAIN, FIELD))
with MAIN: TB = Strip("TB", T=Terminals(4))
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1.no("1")): load(R1)
        with wire(TB[1], W1.GN, LS2.no("2"), W1.BN, TB[2]): load(R2)
"""
    built = built_of(tmp_path, text + rows)
    assert "GRN" in {row.color for row in wire_list(built) if "W1:GN" in (row.start, row.end)}
    assert green(tmp_path, text + rows) == []


def test_a_wire_with_a_green_stripe_on_another_color_is_no_ground_wire(tmp_path: Path) -> None:
    assert green(tmp_path, PANEL + ROWS.replace("ORG", "WHT/GRN")) == []


def test_a_line_of_the_shop_table_that_makes_wires_green_is_one_warning(tmp_path: Path) -> None:
    table = '[wire_colors]\nac_control = "GRN"\ndc_control = "GRN"\n'
    text = PANEL + ROWS.replace(', color="ORG"', "")
    # No wire of the drawing is on an AC control circuit.
    assert green(tmp_path, text, table) == [("dc_control", "Wire 0vdc is GRN")]
    built = ferrule.build(
        ferrule.record(tmp_path / "panel.py"), colors=preset(tmp_path / "panel.py").colors
    )
    (warning,) = [f for f in built.findings if f.code == "green-not-earth"]
    assert Path(warning.where.file).name == "ferrule.toml"
    assert warning.hint == 'write another color, such as "BLU"'


def test_the_order_of_the_rows_changes_no_warning_about_a_green_wire(tmp_path: Path) -> None:
    rows = ROWS.replace("ORG", "GRN").replace('LS1.no("1")', 'LS1.no("1", color="GRN")')
    head, first, second, third = rows.rstrip("\n").rsplit("\n", 3)
    turned = "\n".join([head, third, second, first]) + "\n"
    each = [sorted(green(tmp_path, PANEL + text)) for text in (rows, turned)]
    assert each[0] == each[1]
    assert [problem for _, problem in each[0]] == ["Wire 1 is GRN", "Wire 14 is GRN"]


def test_a_green_wire_with_two_colors_is_one_warning(tmp_path: Path) -> None:
    rows = TWICE.format("BLU").replace("ORG", "GRN")
    built = built_of(tmp_path, PANEL + rows)
    (warning,) = [f for f in built.findings if "color" in f.code or "green" in f.code]
    assert warning.code == "two-colors"
    # The hint doesn't tell the user to write green.
    assert warning.hint == (
        "keep one color: state the same color for it at both places, or remove one"
    )


def test_a_wire_to_an_earth_pin_on_a_supply_has_only_the_error_of_the_pin(tmp_path: Path) -> None:
    text = PANEL.replace(".pin(Earth, PE)", '.pin(Earth, N, color="GRN")')
    assert green(tmp_path, text + ROWS) == []


# ── The reach of a color over the composed drawings ────────────────────


def _colored(project: RecordedProject) -> list[tuple[Element, set[int]]]:
    """Return each part that a line of *project* leaves, with the nodes that the line leaves from."""
    col = collect(project)
    feeds = {id(el) for el in col.feeds}
    leaves: dict[int, tuple[Element, set[int]]] = {}
    for el, _, end in col.passes:
        if id(el) not in feeds:
            leaves.setdefault(id(el), (el, set()))[1].add(end)
    return list(leaves.values())


def _reach(project: RecordedProject, el: Element, leaves: set[int]) -> tuple[set[int], set[int]]:
    """Return the wires with the color of *el*, and those that the notation covers, by index."""
    el.details = Details(color=LineValues((Color("VIO"),), "VIO", el.where))
    collected = collect(project)
    model = resolve(project, collected, Lock(None))
    el.details = NONE_STATED
    given = wire_colors(model, nfpa_colors())
    supplies = {rail.name for rail in project.rails}
    supplies |= {node.text for node in collected.nodes if node.kind == "supply"}
    # The outputs of a supply. A drawing can leave out their names.
    outputs = {
        collected.pin(rec, pin)
        for rec in project.devices
        if any(part.role == "Transform" for part in rec.parts.values())
        for part in rec.parts.values()
        if part.role == "Source"
        for pin in part.pin_names
    }
    conductors = {
        collected.pin(rec, pin)
        for rec in (*project.devices, *(cable._rec for cable in project.cables))
        for pin, color in rec.conductors.items()
        if color is not None
    }
    covered = set()
    for index, wire in enumerate(model.wires):
        ends = {wire.connection.a, wire.connection.b}
        drawn = wire.drawn or wire.connection
        point = model.points[wire.point]
        if point.name in supplies or (outputs & {*point.nodes} and not point.numbers):
            on = bool({drawn.a, drawn.b} & leaves)
        else:
            on = any(model.point_of.get(node) == wire.point for node in leaves)
        if on and ends.isdisjoint(conductors):
            covered.add(index)
    return {index for index, color in enumerate(given) if color.stated}, covered


@pytest.mark.parametrize("name", SAMPLED_SHAPES)
def test_one_color_covers_the_wires_of_its_notation_in_each_composed_drawing(name: str) -> None:
    project = shapes._record(SHAPES[name])
    for el, leaves in _colored(project):
        given, covered = _reach(project, el, leaves)
        assert given == covered, el.text


@pytest.mark.parametrize("case", REACHES)
def test_one_color_covers_the_wires_of_its_notation_on_a_return(tmp_path: Path, case: str) -> None:
    rows = REACHES[case][0].replace(', color="VIO"', "").replace('(color="VIO")', "")
    (tmp_path / "panel.py").write_text(REVIEWED + rows, encoding="utf-8")
    project = ferrule.record(tmp_path / "panel.py")
    each = [(el, *_reach(project, el, leaves)) for el, leaves in _colored(project)]
    assert each
    for el, given, covered in each:
        assert given == covered != set(), el.text
