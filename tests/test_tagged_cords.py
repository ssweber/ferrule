"""A cordset or an extension with a tag of its own draws as one without a tag (decisions #235).

Each drawing here has a cordset or an extension. The tests give each of
these a tag and compare the pages. The wire list names the tags, and no
page prints one.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import page_checks
import pytest
import test_shapes as shapes
from once import premade_rules
from test_build import build_text
from test_cable_drawing import PLUGS
from test_grid import ladders
from test_spares import SENSORS, ZIPLINK
from test_strips import build_any, wires

from ferrule.built import BuiltCords, BuiltProject
from ferrule.grid import compose
from ferrule.grid.nets import check_pages
from ferrule.grid.page import draw, package
from ferrule.ids import NodeId, PinId
from ferrule.scene import Group, Text
from ferrule.style import PRESETS

# A call that declares a cordset, an extension or a receptacle with no tag.
UNTAGGED = re.compile(
    r'\b(?<!class )(Cordset|M12Cord|OtherCord|Extension|M12Ext|M12Receptacle)\((?!")'
)


def tagged(text: str) -> str:
    """Return the drawing *text* with a tag on each cordset and each extension that has none."""
    count = itertools.count(1)

    def named(found: re.Match[str]) -> str:
        last = text[found.end()] == ")"
        return f'{found[0]}"CB{next(count)}"{"" if last else ", "}'

    return UNTAGGED.sub(named, text)


# The colours of this cordset differ from those of the sensor, and its BK is on another pin.
OTHER = SENSORS.replace(
    '    part = "CD12"', '    part = "CD12"\n    colours = {1: "RD", 2: "WH", 3: "BK", 4: "OG"}'
)
NOTE = '\n    CORD.spare("WH", note="cut")'
DRAWINGS = {
    **{
        name: text
        for name, text in {
            name: shapes.drawing(rows) for name, rows in (shapes.SHAPES | shapes.SHEETS).items()
        }.items()
        if UNTAGGED.search(text)
    },
    "a cordset, an extension in a receptacle and a ZIPLink": PLUGS,
    "a spare lead": SENSORS.format(more=""),
    "a spare lead with a note": SENSORS.format(more=NOTE),
    "a cordset of other colours": OTHER.replace("{more}", ""),
    "a lead that a .pin() wires": SENSORS.format(more='\n    CORD.pin("BU", N)'),
    "a noted cordset beside a ZIPLink": ZIPLINK.replace(
        '    PX1 = Prox18("PX1", "Part").mount(M12Cord()).spare("WH", note="cut")',
        '    CORD = M12Cord()\n    PX1 = Prox18("PX1", "Part").mount(CORD)' + NOTE,
    ),
}


def texts(built: BuiltProject, preset: str) -> list[list[tuple[str, float, float]]]:
    """Return the texts of each ladder page of *built*, each with its place."""

    def of(items: object) -> list[tuple[str, float, float]]:
        assert isinstance(items, (list, tuple))
        out: list[tuple[str, float, float]] = []
        for item in items:
            if isinstance(item, Group):
                out += of(item.items)
            elif isinstance(item, Text):
                out.append((item.text, round(item.x, 3), round(item.y, 3)))
        return out

    style = PRESETS[preset]
    return [sorted(of(draw(built, page, style).items)) for page in package(built, style).pages]


def test_the_drawings_include_the_composed_ones_with_a_cordset() -> None:
    assert {"prox on an extension in a receptacle"} < DRAWINGS.keys()
    assert len(DRAWINGS) >= 9


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_tag_on_a_cordset_changes_no_text_of_a_page(tmp_path: Path, name: str) -> None:
    """The pages have the same texts at the same places, and only the wire list has the tags."""
    plain = build_any(tmp_path, DRAWINGS[name])[1]
    built = build_any(tmp_path, tagged(DRAWINGS[name]))[1]
    assert [f.code for f in plain.findings] == [f.code for f in built.findings]
    assert [w.number for w in plain.wires] == [w.number for w in built.wires]
    for preset in sorted(PRESETS):
        assert texts(built, preset) == texts(plain, preset)
        style = PRESETS[preset]
        pages = package(built, style)
        assert page_checks.package_faults(built, pages, style) == []
        for sheet in ladders(built):
            grids = [p.placed.grid for p in pages.pages if p.number == sheet.number]
            assert check_pages(grids, built, sheet) == []
            assert premade_rules(grids, built) == []
    ends = {end for wire in wires(built) for end in wire[:2]}
    assert any(re.match(r"CB\d+:", end) for end in ends), ends


def _old_rule(built: BuiltProject) -> dict[NodeId, BuiltCords]:
    """Return the cables that draw cores when the id of the pin alone decides."""
    return {
        pin: cords
        for d in built.devices
        for name, cords in d.cords.items()
        if cords.lands != (pin := PinId(d.tag, name))
    }


def test_the_page_checks_report_a_cordset_drawn_as_cores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, tagged(SENSORS.format(more="")), "panel.py")[1]
    style = PRESETS["us"]
    assert page_checks.core_faults(built, package(built, style)) == []
    monkeypatch.setattr(compose, "drawn_cords", _old_rule)
    faults = page_checks.core_faults(built, package(built, style))
    assert set(faults) == {"page 2 draws cores of CB1's M12Cord, which ends in no module"}


def test_a_ziplink_cable_with_a_tag_keeps_its_cores(tmp_path: Path) -> None:
    text = PLUGS.replace("ZL_C0_CBL20()", 'ZL_C0_CBL20("CBL1")')
    built = build_text(tmp_path, text, "panel.py")[1]
    (capsule,) = [
        g for p in package(built).pages for g in p.placed.grid.glyphs if g.cable is not None
    ]
    assert (capsule.cable, capsule.device) == ("ZL_C0_CBL20", "CBL1")
    assert len(capsule.parts) == 20
    assert page_checks.package_faults(built, package(built), PRESETS["us"]) == []
