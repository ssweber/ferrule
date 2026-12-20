"""A cordset or an extension with a tag of its own draws as one without a tag.

Each drawing here has a cordset or an extension. The tests give each of
these a tag and compare the pages. The wire list names the tags, and no
page prints one.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import replace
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
from ways import STYLES

from ferrule.built import BuiltCords, BuiltProject
from ferrule.grid import compose
from ferrule.grid.nets import check_pages
from ferrule.grid.page import draw, package
from ferrule.ids import NodeId, PinId
from ferrule.scene import Group, Text
from ferrule.style import PRESETS, Style

# A call that declares a cordset, an extension or a receptacle with no tag.
UNTAGGED = re.compile(
    r'\b(?<!class )(Cordset|M12Cord|OtherCord|Extension|M12Ext|M12Receptacle)\((?!")'
)


def tagged(text: str, only: int | None = None) -> str:
    """Return *text* with a tag on each cordset and each extension that has none, or on number *only* of them."""
    count = itertools.count(1)

    def named(found: re.Match[str]) -> str:
        number = next(count)
        if only not in (None, number):
            return found[0]
        last = text[found.end()] == ")"
        return f'{found[0]}"CB{number}"{"" if last else ", "}'

    return UNTAGGED.sub(named, text)


def taggings(text: str) -> list[str]:
    """Return *text* with a tag on every untagged cable, and, for several, with a tag on each one alone."""
    many = len(UNTAGGED.findall(text))
    return [tagged(text), *(tagged(text, n) for n in range(1, many + 1) if many > 1)]


# The colors of this cordset differ from those of the sensor, and its BK is on another pin.
OTHER = SENSORS.replace(
    '    part = "CD12"', '    part = "CD12"\n    colors = {1: "RD", 2: "WH", 3: "BK", 4: "OG"}'
)
NOTE = '\n    CORD.spare("WH", note="cut")'

# A block that starts from a lead of the cordset, or returns to one, on the sensor's sheet or the next.
BLOCKS = """\
from ferrule import *
from ferrule.hardware.generic import *

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12"
class M12Ext(Extension, connector=M12_4):
    part = "EXT12"
class M12Receptacle(Cordset, connector=M12_4):
    part = "RCPT12"

P, N = Rail.supply("P", "N")
with Location("Main"):
    R1, R2 = ControlRelay("R1"), ControlRelay("R2")
{cables}
with Sheet("S"):
    with power(P, ret=N):
        with wire(PX1): load(R1)
{block}
"""
CABLES = {
    "a cordset": '    CORD = M12Cord()\n    PX1 = Prox18("PX1", "Part").mount(CORD)',
    "an extension on a cordset": (
        '    EXT, CORD = M12Ext(), M12Cord()\n    PX1 = Prox18("PX1", "Part").mount([EXT, CORD])'
    ),
    "an extension in a receptacle": (
        "    EXT, CORD = M12Ext(), M12Receptacle()\n"
        '    PX1 = Prox18("PX1", "Part").mount([EXT, CORD])'
    ),
}
STARTS = {
    "a start at the output": '    with power(CORD["BK"], ret=N): load(R2)',
    "a start at the output on the next sheet": (
        'with Sheet("T"):\n    with power(CORD["BK"], ret=N): load(R2)'
    ),
    "a start at the supply lead": '    with power(CORD["BN"], ret=N): load(R2)',
    "a return to the 0 V lead": '    with power(P, ret=CORD["BU"]): load(R2)',
    "a start at a spare lead": '    CORD.pin("WH", P)\n    with power(CORD["WH"], ret=N): load(R2)',
    "a return to a spare lead": '    CORD.pin("WH", N)\n    with power(P, ret=CORD["WH"]): load(R2)',
}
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
    "a cordset of other colors": OTHER.replace("{more}", ""),
    "a lead that a .pin() wires": SENSORS.format(more='\n    CORD.pin("BU", N)'),
    "two extensions on a cordset": SENSORS.replace(
        "\n\nP, N", '\nclass M12Ext(Extension, connector=M12_4):\n    part = "EXT12"\n\nP, N'
    )
    .replace(".mount(CORD)", ".mount([M12Ext(), M12Ext(), CORD])")
    .format(more=""),
    **{
        f"{start} of {cable}": BLOCKS.format(cables=cables, block=block)
        for cable, cables in CABLES.items()
        for start, block in STARTS.items()
    },
    "a start at the extension": BLOCKS.format(
        cables=CABLES["an extension on a cordset"],
        block='    with power(EXT["4"], ret=N): load(R2)',
    ),
    "a noted cordset beside a ZIPLink": ZIPLINK.replace(
        '    PX1 = Prox18("PX1", "Part").mount(M12Cord()).spare("WH", note="cut")',
        '    CORD = M12Cord()\n    PX1 = Prox18("PX1", "Part").mount(CORD)' + NOTE,
    ),
}


def texts(built: BuiltProject, style: Style) -> list[list[tuple[str, float, float]]]:
    """Return the texts of each ladder page of *built* in *style*, each with its place."""

    def of(items: object) -> list[tuple[str, float, float]]:
        assert isinstance(items, (list, tuple))
        out: list[tuple[str, float, float]] = []
        for item in items:
            if isinstance(item, Group):
                out += of(item.items)
            elif isinstance(item, Text):
                out.append((item.text, round(item.x, 3), round(item.y, 3)))
        return out

    return [sorted(of(draw(built, page).items)) for page in package(built, style).pages]


def test_the_drawings_include_the_composed_ones_with_a_cordset() -> None:
    assert {"prox on an extension in a receptacle"} < DRAWINGS.keys()
    assert len(DRAWINGS) >= 9


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_tag_on_a_cordset_changes_no_text_of_a_page(tmp_path: Path, name: str) -> None:
    """The pages have the same texts at the same places, and only the wire list has the tags."""
    plain = build_any(tmp_path, DRAWINGS[name])[1]
    # The start "PX1-BK" on a second sheet draws a chevron on its own text, with no tag in the
    # drawing too. So its pages must only report the same with and without a tag.
    known = page_faults(plain) if "on the next sheet" in name else []
    check_clean(plain, known)
    for text in taggings(DRAWINGS[name]):
        built = build_any(tmp_path, text)[1]
        assert [f.code for f in plain.findings] == [f.code for f in built.findings]
        assert [w.number for w in plain.wires] == [w.number for w in built.wires]
        for style in STYLES.values():
            assert texts(built, style) == texts(plain, style)
        check_clean(built, known)
    built = build_any(tmp_path, tagged(DRAWINGS[name]))[1]
    ends = {end for wire in wires(built) for end in wire[:2]}
    assert any(re.match(r"CB\d+:", end or "") for end in ends), ends


def page_faults(built: BuiltProject) -> list[str]:
    """Return the faults of the pages of *built* in each style of `STYLES`."""
    return [
        fault
        for style in STYLES.values()
        for fault in page_checks.package_faults(built, package(built, style), style)
    ]


def check_clean(built: BuiltProject, known: Sequence[str] = ()) -> None:
    """Check that the pages of *built* have no fault but those of *known*, in each style of `STYLES`."""
    assert page_faults(built) == list(known)
    for style in STYLES.values():
        pages = package(built, style)
        for sheet in ladders(built):
            grids = [p.placed.grid for p in pages.pages if p.number == sheet.number]
            assert check_pages(grids, built, sheet) == []
        assert premade_rules([p.placed.grid for p in pages.pages], built) == []


# Drawings whose cable plugs into a device that is no strip: a sensor's extension into a field
# box, and a ZIPLink cable into a module.
FIELD_BOX = """\
from dataclasses import dataclass
from typing import Any
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Ext(Extension, connector=M12_4):
    part = "EXT12"
@dataclass(kw_only=True)
class BoxBase(Device):
    connector: Any = None
class Box(BoxBase, connector=M12_4):
    v = Pin("24V")
    w = Pin("W1")
    z = Pin("0V")
    s = Pin("S1")
    port = Attach("24V", "W1", "0V", "S1", kind="connector", numbers=("1", "2", "3", "4"))

P, N = Rail.supply("P", "N")
with Location("Main"):
    R1 = ControlRelay("R1")
    BX = Box("BX")
    PX1 = Prox18("PX1").mount([M12Ext(), BX])
    BX.spare("W1")
with Sheet("S"):
    with power(P, ret=N):
        with wire(PX1): load(R1)
"""
MODULE = PLUGS.replace(
    "\nMAIN, MACH",
    """
from ferrule.device import Device
from ferrule.parts import Attach, Pin
class Module(Device):
    def define(self):
        names = [f"T{n}" for n in range(1, 21)]
        parts = {f"t{n}": Pin(f"T{n}") for n in range(1, 21)}
        parts.update(super().define())
        numbers = tuple(str(n) for n in range(1, 21))
        parts["cable"] = Attach(*names, kind="ziplink-20", numbers=numbers)
        return parts

MAIN, MACH""",
).replace('ZL_RTB20("ZL1")', 'Module("ZL1")')
TAGGED_MODULE = MODULE.replace("ZL_C0_CBL20()", 'ZL_C0_CBL20("CB9")')
IN_DEVICES = {
    "an extension in a field box": FIELD_BOX,
    "an extension with a tag in a field box": tagged(FIELD_BOX),
    "a ZIPLink cable in a device": MODULE,
    "a ZIPLink cable with a tag in a device": TAGGED_MODULE,
}
# The cable's tag, its class and the pin of it at each pin of a row.
CORES = {
    "an extension in a field box": {("BX", "M12Ext", "24V"), ("BX", "M12Ext", "S1")},
    "an extension with a tag in a field box": {("CB1", "M12Ext", "1"), ("CB1", "M12Ext", "4")},
    "a ZIPLink cable in a device": {("ZL1", "ZL_C0_CBL20", f"T{n}") for n in (12, 13, 14)},
    "a ZIPLink cable with a tag in a device": {
        ("CB9", "ZL_C0_CBL20", f"P1-{n}") for n in (2, 3, 4)
    },
}


@pytest.mark.parametrize("name", IN_DEVICES)
def test_a_cable_that_plugs_into_a_device_draws_its_cores(tmp_path: Path, name: str) -> None:
    """The cable has its cores on the page, and the sensor prints its own colors."""
    built = build_any(tmp_path, IN_DEVICES[name])[1]
    assert [f for f in built.findings if f.level == "error"] == []
    style = PRESETS["us"]
    pages = package(built, style)
    cores = {
        (glyph.device, glyph.cable, cell.w.pin.pin)
        for page in pages.pages
        for cell in page.placed.grid.cells.values()
        if cell.glyph is not None
        and (glyph := page.placed.grid.glyphs[cell.glyph]).cable is not None
        and cell.w is not None
        and isinstance(cell.w.pin, PinId)
    }
    assert CORES[name] <= cores
    missing = [f for f in page_checks.core_faults(built, pages) if "core" in f.split(",")[0]]
    assert missing == []
    printed = {text for page in texts(built, PRESETS["us"]) for text, _, _ in page}
    assert {"1 BN", "4 BK"} <= printed


@pytest.mark.xfail(
    strict=True, reason="issue #206: nobody has ruled how a page draws a cable in a device"
)
@pytest.mark.parametrize("name", IN_DEVICES)
def test_a_cable_that_plugs_into_a_device_checks_clean(tmp_path: Path, name: str) -> None:
    """The pages have the faults of `FAULTS`, because no ruling says how they should look."""
    check_clean(build_any(tmp_path, IN_DEVICES[name])[1])


_RETURN = [
    "undrawn: the line of N>PX1:BU at N",
    "undrawn: N>PX1:BU",
    "PX1 at track 1 of page 2 has the plugs [('in', 0, 2), ('out', 0, 2), ('return', 0, 2)],"
    " and its cables have []",
]
# The wire of each input, the pin of the card, the cable's pin and the module's terminal.
_INPUTS = [
    ("LS1:14>PLC1:X1", "X1", 2, 12),
    ("PX1:BK>PLC1:X2", "X2", 3, 13),
    ("PX2:BK>PLC1:X3", "X3", 4, 14),
]
# The free pins of the cable: its pin, which is its track but for pin 1, the card's pin and the
# module's terminal.
_FREE = [
    (1, "C1", 11),
    (5, "X4", 15),
    (6, "C2", 1),
    (7, "X5", 2),
    (8, "X6", 3),
    (9, "X7", 4),
    (10, "X8", 5),
    (12, "V1", 17),
    (13, "Y1", 18),
    (14, "Y2", 19),
    (15, "Y3", 20),
    (16, "Y4", 6),
    (17, "V2", 7),
    (18, "Y5", 8),
    (19, "Y6", 9),
    (20, "C0", 10),
]
# The faults of the pages of `IN_DEVICES` that each preset has. `RAIL_FAULTS` lists the other one.
# With no tag on the cable, the line of a row draws the device's pin. With a tag, no page draws that
# pin.
FAULTS = {
    "an extension in a field box": [
        "PX1 on page 2 does not print ['3 BU']: it prints ['PX1:3 BU']",
        *_RETURN,
    ],
    "an extension with a tag in a field box": [
        "no page draws BX:24V, where the cables of PX1:BN end",
        "no page draws BX:S1, where the cables of PX1:BK end",
        "undrawn: P>PX1:BN into BX:24V",
        "misnamed: P>PX1:BN at CB1:1",
        "undrawn: the line of PX1:BK>R1:A1 at R1:A1",
        "undrawn: PX1:BK>R1:A1",
        "false: a line of no wire, of 1 cells",
        "the free pin CB1:3 at track 3 of page 2 reaches ['BX:0V'],"
        " and the build ties it to ['BX:0V', 'PX1:BU']",
        *_RETURN,
    ],
    "a ZIPLink cable in a device": [],
    "a ZIPLink cable with a tag in a device": [
        fault
        for wire, pin, core, terminal in _INPUTS
        for fault in (
            f"no page draws ZL1:T{terminal}, where the cables of PLC1:{pin} end",
            f"undrawn: {wire} into ZL1:T{terminal}",
            f"misnamed: {wire} at CB9:P1-{core}",
            f"undrawn: {wire}",
            "false: a line of no wire, of 1 cells",
        )
    ]
    + [
        f"the free pin CB9:P1-{core} at track {4 if core == 1 else core} of page 2 reaches"
        f" ['PLC1:{pin}'], and the build ties it to ['PLC1:{pin}', 'ZL1:T{terminal}']"
        for core, pin, terminal in _FREE
    ],
}
# No load reaches the `ret=` rail N. Only a style with no foot rail prints its name, with no line.
# That name lists the wire to PLC1:C1. No row draws this wire, and the figure of
# PLC1 gives N at C1 in each preset.
RAIL_FAULTS = {"a ZIPLink cable in a device": ["undrawn: the line of N>PLC1:C1 at N"]}


@pytest.mark.parametrize("preset", STYLES)
@pytest.mark.parametrize("name", IN_DEVICES)
def test_a_cable_that_plugs_into_a_device_has_only_the_known_faults(
    tmp_path: Path, name: str, preset: str
) -> None:
    """A fault that is new on these pages fails here, and not under the xfail above."""
    built, style = build_any(tmp_path, IN_DEVICES[name])[1], STYLES[preset]
    pages = package(built, style)
    found = page_checks.package_faults(built, pages, style)
    for sheet in ladders(built):
        grids = [p.placed.grid for p in pages.pages if p.number == sheet.number]
        found += [f"{fault.kind}: {fault.text}" for fault in check_pages(grids, built, sheet)]
    found += premade_rules([p.placed.grid for p in pages.pages], built)
    lone = RAIL_FAULTS.get(name, []) if style.foot is None else []
    assert sorted(found) == sorted([*FAULTS[name], *lone])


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
    assert set(faults) == {"page 2 draws cores of CB1's M12Cord, which plugs into nothing"}


@pytest.mark.parametrize("name", ["a ZIPLink in a strip", "an extension in a field box"])
def test_the_page_checks_report_cores_that_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    text = PLUGS if name == "a ZIPLink in a strip" else FIELD_BOX
    built = build_any(tmp_path, text)[1]
    monkeypatch.setattr(compose, "drawn_cords", lambda built: {})
    faults = page_checks.core_faults(built, package(replace(built, free_pins=[]), PRESETS["us"]))
    assert any(fault.startswith("no page draws the core ") for fault in faults), faults


def test_a_ziplink_cable_with_a_tag_keeps_its_cores(tmp_path: Path) -> None:
    text = PLUGS.replace("ZL_C0_CBL20()", 'ZL_C0_CBL20("CBL1")')
    built = build_text(tmp_path, text, "panel.py")[1]
    (capsule,) = [
        g for p in package(built).pages for g in p.placed.grid.glyphs if g.cable is not None
    ]
    assert (capsule.cable, capsule.device) == ("ZL_C0_CBL20", "CBL1")
    assert len(capsule.parts) == 20
    assert page_checks.package_faults(built, package(built), PRESETS["us"]) == []
