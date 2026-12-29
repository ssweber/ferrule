"""A row with a mistake at a part still has a page that draws the part.

A mistake is a finding, and it never stops the drawing with a Python error
(issue #575). The rows here bring one line too many or one too few to each
part of `ferrule.hardware.generic` that a row can end at. Other rows name a
part with the symbol of a transformer where it can't stand. That symbol
draws a lead only at a pin that the build names.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_build import build_all
from test_same_answer import DECLARED, SHIPPED
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import Package, draw, package
from ferrule.hardware import generic
from ferrule.parts import Input, Load, Part, Through
from ferrule.project import DeviceRec
from ferrule.style import Style
from ferrule.svg import svg

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input, Source, Through, Transform
class Windings(Device):
    first = Transform("H1", "H2", symbol="transformer")
    second = Transform("H3", "H4", symbol="transformer")
    line = Through(("1", "2"), ("3", "4"), symbol="transformer")
    signal = Input("5", "6", symbol="transformer")
    low = Source("X1", "X2", symbol="transformer")
with Location("Panel"):
    L1, L2, L3, N = Rail.supply("L1", "L2", "L3", "N", volts="480/277vac")
    R1 = ControlRelay("R1")
"""
RAILS = ("L1", "L2", "L3", "N")


def drawing(declared: str, *rows: str) -> str:
    """Return a drawing of the device X1, which *declared* makes, with *rows* on one sheet."""
    return f'{HEAD}    X1 = {declared}\nwith Sheet("S"):\n' + "".join(f"    {r}\n" for r in rows)


def pages_of(built: BuiltProject, style: Style) -> Package:
    """Return the pages of *built* after a check that each one draws and shows each wire whole."""
    pages = package(built, style)
    assert "page-mismatch" not in {f.code for f in pages.findings}
    assert all(svg(draw(built, page)) for page in pages.pages)
    return pages


def ends(rec: DeviceRec) -> list[tuple[str, range]]:
    """Return each end that a row can write for *rec*, with "{}" for the lines, and the counts it takes.

    A load with one pin and one `Return` pin takes one line or two.

    One part of each family is enough, such as one of 16 inputs.
    """
    parts: dict[str, tuple[str, Part]] = {}
    for name, part in rec.parts.items():
        parts.setdefault(name.partition("[")[0], (name, part))
    found = []
    for name, part in parts.values():
        match part:
            case Load():
                verb, takes = "load", len(part.ins)
                most = 2 if takes == len(part.returns) == 1 else takes
            case Input():
                verb, takes = "sense", len(part.pin_names)
                most = takes
            case Through(poles=[_, *_]):
                verb, takes = "feed", len(part.poles)
                most = takes
            case _:
                continue
        # The primary of a transformer has no name of its own in a row, only the name of its device.
        text = rec.tag if part.default and verb == "load" else rec.part_text(name)
        text += rec.side_mark(name, False)
        found.append((f"with power({{}}): {verb}({text})", range(takes, most + 1)))
    return found


@pytest.mark.parametrize(
    ("name", "more", "count", "style"),
    cross(
        {name: name for name in sorted(SHIPPED) if name in generic.__all__},
        {"one line too many": 1, "one line too few": -1},
        {"one row": 1, "two rows": 2},
        WAYS,
    ),
)
def test_a_part_with_the_wrong_number_of_lines_is_drawn(
    tmp_path: Path, name: str, more: int, count: int, style: Style
) -> None:
    declared = DECLARED.get(name, f'{name}("X1")')
    path = tmp_path / "parts.py"
    path.write_text(drawing(declared, "pass"), encoding="utf-8")
    recs = [rec for rec in ferrule.record(path).devices if rec.tag == "X1"]
    for row, takes in (end for rec in recs for end in ends(rec)):
        # A row brings at least one line.
        if (brings := takes[-1 if more > 0 else 0] + more) in range(1, len(RAILS) + 1):
            text = drawing(declared, *[row.format(", ".join(RAILS[:brings]))] * count)
            built = build_all(tmp_path, text)[1]
            assert [f.code for f in built.findings].count("line-count") == count, row
            pages_of(built, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("rails", ["L1", "L1, L2, L3"])
def test_each_row_to_a_transformer_names_its_pins(tmp_path: Path, rails: str, style: Style) -> None:
    declared = DECLARED["Transformer"]
    text = drawing(declared, *[f"with power({rails}): load(X1)"] * 2)
    pages = pages_of(build_all(tmp_path, text)[1], style)
    glyphs = [g for page in pages.pages for g in page.placed.grid.glyphs if g.device == "X1"]
    assert [[first for first, _ in glyph.pins] for glyph in glyphs] == [["H1", "H2"]] * 2


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    ("code", "row"),
    [
        ("wrong-verb", "with power(L1, L2): sense(X1.first)"),
        ("wrong-verb", "with power(L1, L2): feed(X1.first)"),
        ("wrong-verb", "with power(L1, L2): load(X1.signal)"),
        ("not-through", "with power(L1, L2), wire(X1.first): load(X1.second)"),
        ("not-source", "with power(X1.first): load(X1.second)"),
        ("not-through", "with power(L1), wire(X1.low): load(R1)"),
        ("line-count", "with power(L1), wire(X1.line): load(R1)"),
        ("not-fed", "with power(X1.line): load(X1.first)"),
        ("no-nc", "with power(L1, L2), wire(X1.line.nc): load(X1.first)"),
    ],
)
def test_a_part_where_it_cannot_stand_is_drawn(
    tmp_path: Path, code: str, row: str, style: Style
) -> None:
    built = build_all(tmp_path, drawing('Windings("X1")', row))[1]
    assert code in {f.code for f in built.findings}
    pages_of(built, style)
