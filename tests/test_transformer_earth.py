"""The earth pin of a transformer grounds its core and its case, and a drawing may leave it out.

Issue #510. `ground_rows.py` has the ground row to this pin, among the rows to the
earth pins of other devices.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text
from ways import WAYS

from ferrule.bom import bom_csv
from ferrule.built import BuiltProject
from ferrule.grid.page import Package, draw, package
from ferrule.ids import PinId
from ferrule.svg import svg
from ferrule.terminallist import terminal_list_csv
from ferrule.wirelist import wire_list_csv

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import PH50MLI
from ferrule.hardware.generic import *
from ferrule.hardware.generic import Tap
from ferrule.parts import Pin
class Tapped(Transformer):
    terminals = ("H1", "H2", "H3", "X1", "X2")
    primaries = {480: Tap("H1", "H3"), 240: Tap("H1", "H2")}
class Attribute(Transformer):
    ground = Earth("GND")
class Named(Transformer):
    earth = Earth("GND")
class Listed(Transformer):
    terminals = ("H1", "H2", "X1", "X2", Earth("GND"))
class Defined(Transformer):
    def define(self):
        return {**super().define(), "ground": Earth("GND")}
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    LT1 = PilotLight("LT1")
    X1 = Strip("X1", G=Terminals([1, 2, "PE"]))
    T1 = """

TYPES = ["Transformer", "PH50MLI", "Tapped"]
OWN = ["Attribute", "Named", "Listed", "Defined"]


def drawing(kind: str, pinned: str = "", row: str = "") -> str:
    """Return a drawing of the transformer T1 of type *kind*.

    *pinned* follows its declaration, and *row* stands under the row of its primary.
    """
    made = f'{kind}("T1", "Control power", primary="480vac", secondary="120vac")'
    rows = [
        "with power(L1, L2): load(T1)",
        *filter(None, [row]),
        "with power(T1.x1, ret=T1.x2): load(LT1)",
    ]
    sheet = "".join(f"    {each}\n" for each in rows)
    return f'{HEAD}{made}{pinned}\nwith Sheet("S"):\n{sheet}'


def built_from(tmp_path: Path, text: str) -> BuiltProject:
    return build_text(tmp_path, text, "panel.py")[1]


def earth_stubs(pages: Package) -> list[tuple[str, ...]]:
    """Return the pins at each earth stub of *pages*."""
    return [
        tuple(str(port.pin) for port in stub.pins)
        for page in pages.pages
        for stub in page.placed.grid.stubs
        if stub.name == "earth"
    ]


def said(built: BuiltProject, pages: Package) -> list[str]:
    return [f.message for f in (*built.findings, *pages.findings)]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("kind", TYPES)
def test_an_earth_pin_with_no_wire_is_in_no_finding_no_page_and_no_list(
    tmp_path: Path, kind: str, way: str
) -> None:
    built = built_from(tmp_path, drawing(kind))
    found = package(built, WAYS[way])
    assert [m for m in said(built, found) if "PE" in m] == []
    assert [f.level for f in (*built.findings, *found.findings) if f.level != "info"] == []
    assert earth_stubs(found) == []
    (device,) = [d for d in built.devices if d.tag == "T1"]
    assert "PE" not in device.points
    assert PinId("T1", "PE") not in built.spares
    assert not any("T1:PE" in svg(draw(built, page)) for page in found.pages)
    for listed in (wire_list_csv, terminal_list_csv, bom_csv):
        assert "T1:PE" not in listed(built)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("kind", TYPES)
@pytest.mark.parametrize(
    ("pinned", "row", "before"),
    [
        (".pin(Earth, PE)", "", "PE"),
        ("", "with power(PE): feed(T1.earth)", "PE"),
        ("", "with power(PE), wire(X1.PE): feed(T1.earth)", "X1:PE"),
    ],
    ids=["a .pin()", "a row", "a row through a terminal"],
)
def test_the_earth_pin_is_wired_and_drawn_as_that_of_a_motor(
    tmp_path: Path, kind: str, way: str, pinned: str, row: str, before: str
) -> None:
    built = built_from(tmp_path, drawing(kind, pinned, row))
    found = package(built, WAYS[way])
    assert [f.level for f in (*built.findings, *found.findings) if f.level != "info"] == []
    ends = [{str(w.start), str(w.end)} for w in built.wires]
    assert {before, "T1:PE"} in ends
    # The earth of the case grounds no line of the secondary.
    assert built.bonds == []
    if pinned:
        assert earth_stubs(found) == [("T1:PE",)]
    else:
        (page,) = found.pages
        (end,) = [g for g in page.placed.grid.glyphs if g.kind == "pin"]
        # The line of the row runs up to the symbol, clear of its description.
        assert end.joins is not None
        assert page.placed.grid.glyphs[end.joins].device == "T1"


@pytest.mark.parametrize("way", WAYS)
def test_a_ground_row_stands_clear_of_the_description_of_a_motor_with_a_return(
    tmp_path: Path, way: str
) -> None:
    # The motor has a pin on its right, as the transformer has. So its description is under it.
    text = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Load
class Dc(Device):
    windings = Load("1", Return("2"), symbol="motor", default=True)
    earth = Earth("PE")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"): M1 = Dc("M1", "Conveyor motor")
with Sheet("S"):
    with power(P, ret=N): load(M1)
    with power(PE): feed(M1.earth)
"""
    assert package(built_from(tmp_path, text), WAYS[way]).findings == ()


def test_the_earth_of_the_case_changes_no_finding_about_the_secondary(tmp_path: Path) -> None:
    row = "with power(T1.x2): feed(PE)"
    for rows in ("", row):
        plain, wired = (
            built_from(tmp_path, drawing("Transformer", pinned, rows))
            for pinned in ("", ".pin(Earth, PE)")
        )
        messages = [[f.message for f in built.findings] for built in (plain, wired)]
        assert messages[0] == messages[1]
        assert plain.bonds == wired.bonds
        assert len(wired.bonds) == bool(rows)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("cased", [False, True], ids=["X2 alone", "X2 and the case"])
def test_a_pin_that_grounds_x2_is_no_earth_of_the_case(
    tmp_path: Path, cased: bool, way: str
) -> None:
    pins = '.pin("X2", PE)' + (".pin(Earth, PE)" if cased else "")
    built = built_from(tmp_path, drawing("Transformer", pins))
    found = package(built, WAYS[way])
    assert earth_stubs(found) == ([("T1:PE",)] if cased else [])
    (warning,) = [f for f in found.findings if f.level != "info"]
    assert warning.code == "earth-not-drawn"
    assert warning.message.startswith("no sheet draws the wire from T1:X2 to PE")
    # A ground row to the case still runs up to the symbol, because X2 has no stub there.
    if not cased:
        row = "with power(PE): feed(T1.earth)"
        built = built_from(tmp_path, drawing("Transformer", pins, row))
        (page,) = package(built, WAYS[way]).pages
        (end,) = [g for g in page.placed.grid.glyphs if g.kind == "pin"]
        assert end.joins is not None
        assert page.placed.grid.glyphs[end.joins].symbol == "transformer"


@pytest.mark.parametrize("way", WAYS)
def test_a_pin_that_grounds_x2_at_a_terminal_gives_the_warning_of_the_rail(
    tmp_path: Path, way: str
) -> None:
    row = "with power(PE): feed(X1.PE)"
    found = {}
    for to in ("PE", "X1.PE"):
        text = drawing("Transformer", f'.pin("X2", {to})', row)
        pages = package(built_from(tmp_path, text), WAYS[way])
        (found[to],) = [f for f in pages.findings if f.level != "info" and f.code != "not-started"]
        # The warning names the wire, so no info names it again.
        assert "wire-not-drawn" not in {f.code for f in pages.findings}
    assert {f.code for f in found.values()} == {"earth-not-drawn"}
    assert found["PE"].message.startswith("no sheet draws the wire from T1:X2 to PE")
    assert found["X1.PE"].message.startswith("no sheet draws the wire from T1:X2 to X1:PE")
    row, _, rest = str(found["PE"].hint).partition("The wire list")
    assert rest == " has the wire either way"
    # The row lands on the rail, so the hint says what the terminal loses.
    assert str(found["X1.PE"].hint) == (
        f"{row}The wire list then has it at PE and not at X1:PE. If the wire lands on X1:PE,"
        " keep the .pin()"
    )
    # The page has the wire when the user follows the hint.
    text = drawing("Transformer", "", 'with power(T1["X2"]): feed(PE)')
    assert [f.level for f in package(built_from(tmp_path, text), WAYS[way]).findings] == []


@pytest.mark.parametrize("kind", OWN)
def test_a_class_with_an_earth_pin_of_its_own_has_only_that_one(tmp_path: Path, kind: str) -> None:
    for pinned, row in (
        (".pin(Earth, PE)", ""),
        ("", "with power(PE): feed(T1.earth)"),
    ):
        built = built_from(tmp_path, drawing(kind, pinned, row))
        assert [f.message for f in built.findings if f.level != "info"] == []
        (device,) = [d for d in built.devices if d.tag == "T1"]
        assert "PE" not in device.points
        grounds = [w for w in built.wires if PinId("T1", "GND") in (w.start, w.end)]
        assert len(grounds) == 1


@pytest.mark.parametrize("kind", ["Attribute", "Named", "Defined"])
def test_an_earth_pin_that_a_class_declares_still_has_to_be_connected(
    tmp_path: Path, kind: str
) -> None:
    built = built_from(tmp_path, drawing(kind))
    (error,) = built.errors
    assert error.code == "unconnected-pin"
    assert "T1:GND (Earth) is unconnected" in error.message


@pytest.mark.parametrize(
    ("body", "pinned", "said"),
    [
        ('ground = Pin("PE")', "", ["T1:PE is unconnected"]),
        ('ground = Pin("PE")', '.spare("PE")', []),
        ('terminals = ("H1", "H2", "X1", "X2", "PE")', '.spare("PE")', []),
        ('screen = Shield("PE")', ".pin(Shield, PE)", []),
    ],
)
def test_a_pin_of_the_class_with_the_name_pe_takes_the_place_of_the_optional_earth(
    tmp_path: Path, body: str, pinned: str, said: list[str]
) -> None:
    text = drawing("Own", pinned).replace(
        "L1, L2 = Rail", f"class Own(Transformer):\n    {body}\nL1, L2 = Rail", 1
    )
    built = built_from(tmp_path, text)
    assert [f.message.partition(".")[0] for f in built.errors] == said
    assert "T1" in {d.tag for d in built.devices}
