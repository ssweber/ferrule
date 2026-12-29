"""The contact list of a coil: which contacts it holds, what each line names, and where it stands.

`content_faults()` checks the lists of a package. It reads which contacts the
pages draw from the pins on the cells, and which contacts are free from
`BuiltProject.spares`, and it calls nothing of `ferrule.coils`. The rules run
over the composed drawings, in each direction of each symbol set. `FREE` holds
the lines of some lists, written out by hand.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace

import pytest
from crossed import cross
from page_checks import cites
from test_build import TUMBLER
from test_label_room import COMPOSED, build
from ways import WAYS

import ferrule
from ferrule import fonts, scene, symbols, xref
from ferrule.built import BuiltProject
from ferrule.drawing import mirrored
from ferrule.frame import Frame
from ferrule.grid.cells import cells_of
from ferrule.grid.layers import AtList, AtSlot
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, Page, package
from ferrule.grid.placed import wires
from ferrule.grid.refs import PART_KINDS
from ferrule.grid.symbol import picture
from ferrule.ids import NodeId, PinId
from ferrule.labels import as_read
from ferrule.scene import Box, Shape, Text
from ferrule.style import PRESETS, Style

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *

Project("Lists")
P, N = Rail.supply("P", "N")
"""

DRAWINGS = {
    "a contactor and its aux block": """
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    M1 = Contactor("M1", "Pump", aux="NO").mount(AuxBlock("AUX1", aux="NO NC"))
    M1.spare("1L1", "3L2", "5L3", "2T1", "4T2", "6T3", "aux[1]")
with Sheet("One"):
    with power(P, ret=N):
        with wire(M1.aux[5]("53")): load(R1)
        load(M1)
""",
    "both sides of a changeover contact": """
with Location("Main"):
    R1 = ControlRelay("R1", contacts="4PDT")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        load(R1)
        with wire(R1.contact[1].no): load(R2)
        with wire(R1.contact[2].nc): load(R3)
""",
    "a long list by each of three coils in a row": """
with Location("Main"):
    R1 = ControlRelay("R1", contacts="4PDT")
    R2 = ControlRelay("R2", contacts="4PDT")
    R3 = ControlRelay("R3", contacts="4PDT")
with Sheet("One"):
    with power(P, ret=N):
        load(R1)
        load(R2)
        load(R3)
""",
    "a timer with instant contacts": """
with Location("Main"):
    TR1 = TimerRelay("TR1", on_delay="5 s", contacts="SPDT")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        load(TR1)
        with wire(TR1.timed.no): load(R2)
        with wire(TR1.contact.nc): load(R3)
""",
    "more coils than one page holds": """
with Location("Main"):
    coils = [ControlRelay(f"R{k}", contacts="DPDT") for k in range(1, 25)]
with Sheet("One"):
    with power(P, ret=N):
        for coil in coils:
            load(coil)
""",
}
LISTS = {name: HEAD + text for name, text in DRAWINGS.items()}
CASES = [*(pytest.param(text, id=name) for name, text in LISTS.items()), *COMPOSED]


@dataclass(frozen=True)
class Line:
    """One line of a list on a page: the coil's glyph, the pins and the references that it prints."""

    page: Page
    glyph: int
    pins: tuple[str, str]
    refs: str
    nc: bool
    texts: tuple[Text, ...]
    shapes: tuple[Shape, ...]

    @property
    def coil(self) -> tuple[str, str]:
        glyph = self.page.placed.grid.glyphs[self.glyph]
        assert glyph.device is not None and glyph.part is not None
        return glyph.device, glyph.part

    def ink(self, style: Style) -> list[Box]:
        """Return the box of each text and of the picture."""
        boxes = [fonts.box(text, style) for text in self.texts]
        return [*boxes, symbols.ink(list(self.shapes), style)]


def lines_of(page: Page) -> list[Line]:
    """Return each line of the lists of *page*, in the order that the page prints them."""
    found = []
    for put in page.placed.puts:
        entry = page.placed.entries[put.entry]
        if isinstance(entry.at, AtList):
            assert entry.contact is not None
            first, last, *refs = put.texts
            text = refs[0].text if refs else ""
            pins = (first.text, last.text)
            found.append(
                Line(page, entry.at.glyph, pins, text, entry.contact.nc, put.texts, put.shapes)
            )
    return found


def coils(built: BuiltProject) -> dict[tuple[str, str], list[str]]:
    """Return the pins that each coil's contacts have, with the common pin of a changeover contact twice."""
    found: dict[tuple[str, str], list[str]] = {}
    for device in built.devices:
        parts = {part.name: part for part in device.parts}
        for mover, moved in device.moves.items():
            if mover in parts and "coil" in parts[mover].symbol:
                pins: list[str] = []
                for name in moved:
                    part = parts[name]
                    pins += part.pins
                    # A contact has two pins on each line, so the pins that lack one are shared.
                    sides = 2 * (len(part.poles) + len(part.nc))
                    shared = {b for a in part.poles for b in a} & {b for a in part.nc for b in a}
                    assert sides == len(part.pins) + len(shared)
                    pins += [printed(device.tag, pin) for pin in shared]
                if pins:
                    found[device.tag, mover] = pins
    return found


def printed(device: str, pin: NodeId) -> str:
    """Return *pin* as the rows print it at a symbol of *device*."""
    return pin.pin if isinstance(pin, PinId) and pin.tag == device else str(pin)


def drawn(
    built: BuiltProject, pages: Package, style: Style
) -> dict[bool, list[tuple[set[str], str]]]:
    """Return the ids of the pins on each line of each symbol of a contact, with the reference to its place.

    The key says whether the symbol is normally closed. The symbol of a pin,
    of an input or of a source can have a pin of a contact. It draws no contact.
    """
    contacts = {
        (device.tag, part.name)
        for device in built.devices
        for part in device.parts
        if part.role == "Through"
    }
    found: dict[bool, list[tuple[set[str], str]]] = {False: [], True: []}
    for page in pages.pages:
        put = page.placed
        for index, glyph in enumerate(put.grid.glyphs):
            if glyph.kind not in PART_KINDS or glyph.device is None:
                continue
            box = put.glyphs[index].box
            for line, (track, column) in enumerate(cells_of(glyph)):
                part = glyph.parts[line] if glyph.parts else glyph.part
                if (glyph.device, part) not in contacts:
                    continue
                ports = put.grid.cells[track, column].ports
                pins = {str(port.pin) for port in ports if port.pin is not None}
                if not pins:
                    continue
                mx, my = put.middle(track if glyph.parts else glyph.track, column)
                middle = (box.x + box.w / 2, box.y + box.h / 2)
                spot = xref.Spot(page.label, *((mx, my) if glyph.parts else middle), my)
                found[glyph.nc].append((pins, xref.cite(spot, style)))
    return found


def ids(line: Line) -> set[str]:
    """Return the id of each pin of *line*. A pin of another tag than the coil's prints as its id."""
    return {pin if ":" in pin else f"{line.coil[0]}:{pin}" for pin in line.pins}


def content_faults(built: BuiltProject, pages: Package, style: Style) -> list[str]:
    """Return each contact that a list lacks or repeats, and each line whose references are wrong."""
    found: list[str] = []
    wanted = coils(built)
    places = drawn(built, pages, style)
    spares = {str(pin) for pin in built.spares}
    for page in pages.pages:
        lists: dict[int, list[Line]] = {}
        for line in lines_of(page):
            lists.setdefault(line.glyph, []).append(line)
        for index, glyph in enumerate(page.placed.grid.glyphs):
            if glyph.kind in PART_KINDS and glyph.part is not None and not glyph.parts:
                need = Counter(wanted.get((glyph.device or "", glyph.part), []))
                have = Counter(pin for line in lists.get(index, []) for pin in line.pins)
                if need != have:
                    found.append(f"{glyph.device}.{glyph.part} lists {have} and moves {need}")
        for line in (line for lines in lists.values() for line in lines):
            at = [text for pins, text in places[line.nc] if pins <= ids(line)]
            wanted_refs = [] if ids(line) & spares else at or [xref.NOT_DRAWN]
            if sorted(cites(line.refs)) != sorted(wanted_refs):
                name = f"{line.coil[0]} {line.pins}"
                found.append(f"{name} reads {line.refs!r}, and it should read {wanted_refs}")
    return found


def room_faults(pages: Package, style: Style) -> list[str]:
    """Return each line of a list that stands on something, or outside the room for the rows."""
    found: list[str] = []
    room = Frame(style).rows
    for page in pages.pages:
        put = page.placed
        listed = {i for i, entry in enumerate(put.entries) if isinstance(entry.at, AtList)}
        found += [
            f"page {page.label}: {each.text.text!r} stands on something"
            for each in overlaps(put)
            if listed & {each.entry, each.other}
        ]
        lines = lines_of(page)
        # What a list must stay clear of: every wire, every symbol, and every other list.
        others = [box for box, _, _ in wires(put)] + [sym.box for sym in put.glyphs]
        others += [figure.ink for figure in page.figures]
        others += [
            symbols.ink(list(each.shapes), style)
            for each in put.puts
            if each.shapes and each.entry not in listed
        ]
        for k, line in enumerate(lines):
            ink = line.ink(style)
            near = [box for other in lines[k + 1 :] for box in other.ink(style)]
            if any(box.meets(other) for box in ink for other in (*others, *near)):
                found.append(f"page {page.label}: the line {line.pins} stands on other ink")
            for box in ink:
                inside = room.x <= box.x and box.x + box.w <= room.x + room.w + 0.01
                inside = inside and room.y <= box.y and box.y + box.h <= room.y + room.h + 0.01
                if not inside:
                    found.append(f"page {page.label}: the line {line.pins} leaves the room")
                    break
    return found


@pytest.mark.parametrize(("text", "way"), cross(CASES, {n: n for n in WAYS}))
def test_the_list_of_each_coil_of_a_composed_drawing(text: str, way: str) -> None:
    """Each contact stands once on its coil's list, names where it is drawn, and has room of its own."""
    built, style = build(text), WAYS[way]
    pages = package(built, style)
    assert content_faults(built, pages, style) == []
    assert room_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LISTS)
def test_the_list_of_each_coil(name: str, way: str) -> None:
    """These drawings have the long lists, so each of them runs in each direction of each set."""
    built, style = build(LISTS[name]), WAYS[way]
    assert built.errors == []
    pages = package(built, style)
    assert any(lines_of(page) for page in pages.pages)
    assert content_faults(built, pages, style) == []
    assert room_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
def test_the_lists_of_tumbler(way: str) -> None:
    built, style = ferrule.build(ferrule.record(TUMBLER)), WAYS[way]
    pages = package(built, style)
    assert {line.coil[0] for page in pages.pages for line in lines_of(page)} == {
        *("C1", "C2", "R4", "R5-8"),
    }
    assert content_faults(built, pages, style) == []
    assert room_faults(pages, style) == []


def listed(name: str, way: str = "us", **settings: object) -> list[tuple[str, str, str]]:
    """Return the pins and the references of each line of the first list of drawing *name*."""
    pages = package(build(LISTS[name]), replace(WAYS[way], **settings))
    lines = [line for page in pages.pages for line in lines_of(page)]
    return [(*line.pins, line.refs) for line in lines if line.coil == lines[0].coil]


def test_a_contactor_lists_the_contacts_of_its_block_and_the_unused_ones() -> None:
    """An unused contact has its pins and its picture, and no text in place of a reference."""
    built = build(LISTS["a contactor and its aux block"])
    pages = package(built, WAYS["us"])
    (m1,) = [
        [(*line.pins, bool(line.refs), line.nc) for line in lines_of(page)][1:]
        for page in pages.pages
        if page.placed.grid.glyphs
    ]
    assert m1 == [
        ("1L1", "2T1", False, False),
        ("3L2", "4T2", False, False),
        ("5L3", "6T3", False, False),
        ("13", "14", False, False),
        ("53", "54", True, False),
        ("61", "62", False, True),
    ]


def test_a_changeover_contact_has_a_line_for_each_side() -> None:
    found = listed("both sides of a changeover contact")
    assert [(a, b, bool(refs)) for a, b, refs in found] == [
        ("11", "14", True),
        ("11", "12", False),
        ("21", "24", False),
        ("21", "22", True),
        ("31", "34", False),
        ("31", "32", False),
        ("41", "44", False),
        ("41", "42", False),
    ]


SOCKETS = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import ADC_782_2C_24D, ADC_782_2C_SKT, RS4N_DE
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Input, Load, Source

Project("Lists")
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    H1 = PilotLight("H1")
"""
ROWS = """\
with Sheet("One"):
    with power(P, ret=N):
"""
OTHER_LABELS = """\
    class Screws(RelaySocket):
        relay = Attach(
            "K1", "K2", "COM", "NO", "NC", kind="relay", numbers=("A1", "A2", "11", "14", "12")
        )
        module = Attach("K1", "K2", kind="coil")
    CR1 = ControlRelay("CR1", contacts="SPDT").mount(Screws())
"""
SHARED = """\
    class Shared(Device):
        coil = Load("A1", Return("A2"), symbol="coil", default=True)
        a = Contact(no=("C", "1"))
        b = Contact(no=("C", "2"))
        common = Input("C")
        moves = {"coil": ("a", "b")}
"""
CR1_ROWS = """\
        load(CR1)
        with wire(CR1.contact[1].no): load(H1)
"""
CR1_LINES = [
    ("11", "14", "drawn"),
    ("11", "12", ""),
    ("41", "44", ""),
    ("41", "42", ""),
]
FREE: dict[str, tuple[str, str, list[tuple[str, str, str]]]] = {
    "a relay with no socket": (
        '    CR1 = ADC_782_2C_24D("CR1")\n',
        CR1_ROWS,
        CR1_LINES,
    ),
    "a relay in its socket": (
        '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT())\n',
        CR1_ROWS,
        CR1_LINES,
    ),
    "a relay in a socket with a tag of its own": (
        '    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT("XS2"))\n',
        CR1_ROWS,
        CR1_LINES,
    ),
    "a relay in a socket with other labels": (
        OTHER_LABELS,
        CR1_ROWS,
        [("COM", "NO", "drawn"), ("COM", "NC", "")],
    ),
    "a relay in a generic socket": (
        '    CR1 = ControlRelay("CR1").mount(RelaySocket())\n',
        "        load(CR1)\n        load(H1)\n",
        [("13", "14", "")],
    ),
    "a relay module with a free channel": (
        '    CR1 = RS4N_DE("CR1").spare("coil[2]", "coil[3]")\n',
        "        load(CR1.coil[4])\n        load(CR1.coil[1])\n"
        "        with wire(CR1.ch[1]): load(H1)\n",
        [("16", "12", ""), ("13", "9", "drawn")],
    ),
    "a contact that `.pin()` wires": (
        '    CR1 = ControlRelay("CR1").pin("13", P).pin("14", N)\n',
        "        load(CR1)\n        load(H1)\n",
        [("13", "14", xref.NOT_DRAWN)],
    ),
    "a relay module whose free channels have jumpered commons": (
        '    CR1 = RS4N_DE("CR1").pin(("13", "14", "15", "16"), P, jumpered=True)\n'
        '    CR1.spare("coil[3]", "coil[4]", "10", "11", "12")\n',
        "        load(CR1.coil[1])\n        load(CR1.coil[2])\n"
        "        with wire(CR1.ch[1]): load(H1)\n",
        [("13", "9", "drawn"), ("14", "10", "")],
    ),
    "a contact with a wire on one pin": (
        '    CR1 = ControlRelay("CR1").pin("13", P).spare("14")\n',
        "        load(CR1)\n        load(H1)\n",
        [("13", "14", "")],
    ),
    "a changeover contact with a wire on its common pin": (
        '    CR1 = ControlRelay("CR1", contacts="SPDT").pin("11", P).spare("12", "14")\n',
        "        load(CR1)\n        load(H1)\n",
        [("11", "14", ""), ("11", "12", "")],
    ),
    "a changeover contact with a wire on its closed side": (
        '    CR1 = ControlRelay("CR1", contacts="SPDT").pin("11", P).pin("12", N).spare("14")\n',
        "        load(CR1)\n        load(H1)\n",
        [("11", "14", ""), ("11", "12", xref.NOT_DRAWN)],
    ),
    "two contacts with one common pin": (
        SHARED + '    CR1 = Shared("CR1").spare("2")\n',
        "        load(CR1)\n        with wire(CR1.a): load(H1)\n",
        [("C", "1", "drawn"), ("C", "2", "")],
    ),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", FREE)
def test_a_contact_has_no_reference_when_one_of_its_pins_is_spare(name: str, way: str) -> None:
    """A joint between a relay and its socket is no wire, so the pins of a free contact there are spare."""
    parts, rows, wanted = FREE[name]
    built, style = build(SOCKETS + parts + ROWS + rows), WAYS[way]
    assert built.errors == []
    pages = package(built, style)
    found = [(line.pins, line.refs) for page in pages.pages for line in lines_of(page)]
    place = [refs for _, refs in found if refs.startswith("(2-")]
    assert found == [
        ((first, last), place[0] if refs == "drawn" else refs) for first, last, refs in wanted
    ]
    assert content_faults(built, pages, style) == []
    assert room_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
def test_the_contact_of_a_block_with_a_tag_of_its_own_names_its_row(way: str) -> None:
    """The labels of the block clash with the contactor's, so the row draws the contact under the block's tag."""
    parts = """\
    M1 = Contactor("M1", aux="NO NO NO NO NO").mount(AuxBlock("AUX1", aux="NO NC"))
    M1.spare("poles")
"""
    rows = "        load(M1)\n        with wire(M1.aux[6].nc): load(H1)\n"
    built, style = build(SOCKETS + parts + ROWS + rows), WAYS[way]
    assert [f.code for f in built.errors] == ["label-clash"]
    pages = package(built, style)
    found = {line.pins: line.refs for page in pages.pages for line in lines_of(page)}
    assert len(found) == 10
    assert re.fullmatch(r"\(2-[\w-]+\)", found.pop(("AUX1:61", "AUX1:62")))
    assert set(found.values()) == {""}
    assert content_faults(built, pages, style) == []
    # With no list, the coil has one line, for the contact 61-62. The contact AUX1:53-54 is
    # spare, so it has no line. Before ferrule had contact lists, it printed a "(not drawn)" for
    # AUX1:53-54 here. The pages with "off" differ from those older pages in one case only: a
    # block keeps its own tag and has a spare contact.
    off = package(built, replace(style, contact_images="off"))
    assert under_the_coil(off, "M1") == [xref.NOT_DRAWN]


@pytest.mark.parametrize("way", WAYS)
def test_a_contact_that_two_coils_list_has_its_reference_in_both_lists(way: str) -> None:
    """The add-on keeps its own tag and has a coil of its own, so R1's coil and that one list its contact."""
    types = """\
    class Screws(RelaySocket):
        relay = Attach("K1", "K2", "COM", "NO", "NC", kind="relay", numbers=("A1", "A2", "11", "14", "12"))
        module = Attach("K1", "K2", kind="coil")
    class Host(ControlRelay):
        top = Attach(kind="add-on")
    class AddOn(Device):
        parts_on_host = True
        plug = Attach(kind="add-on", plug=True)
        release = Load("E1", Return("E2"), symbol="coil")
        contact = Contact(no=("11", "14"))
        moves = {"release": ("contact",)}
    H2 = PilotLight("H2")
    R1 = Host("R1", contacts="SPDT").mount(Screws(), AddOn("AD1"))
"""
    rows = """\
        load(R1)
        load(R1.release)
        with wire(R1.contact[1].no): load(H1)
        with wire(R1.contact[2]): load(H2)
"""
    built, style = build(SOCKETS + types + ROWS + rows), WAYS[way]
    assert built.errors == []
    pages = package(built, style)
    found = [line.refs for page in pages.pages for line in lines_of(page) if line.refs]
    # The contact of R1 in the first row, then that of AD1 in the list of each coil.
    assert len(found) == 3 and found[1] == found[2]
    assert all(refs.startswith("(2-") for refs in found)
    assert content_faults(built, pages, style) == []


def under_the_coil(pages: Package, device: str) -> list[str]:
    """Return the text of each reference that stands under the coil of *device*."""
    return [
        entry.text
        for page in pages.pages
        for entry in page.placed.entries
        if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text
        for glyph in [page.placed.grid.glyphs[entry.at.glyph]]
        if (glyph.device, glyph.part) == (device, "coil")
    ]


# Drawings where another symbol than the contact's has a pin of a contact that the coil moves:
# the declarations, the rows of sheet One, those of sheet Two, the lines of the list, and the
# references under the coil when no coil has a list. "drawn" stands for a place on sheet One.
OTHER_SYMBOLS: dict[str, tuple[str, str, str, list[tuple[str, str, str]], list[str]]] = {
    "a row that starts at a pin of a relay": (
        '    H2 = PilotLight("H2")\n    CR1 = ControlRelay("CR1")\n',
        "        load(CR1)\n        with wire(CR1): load(H1)\n",
        '    with power(CR1["14"], ret=N): load(H2)\n',
        [("13", "14", "drawn")],
        ["drawn"],
    ),
    "a row that starts at a pin of a contactor": (
        '    H2 = PilotLight("H2")\n    CR1 = Contactor("CR1", aux="NO").spare("poles")\n',
        "        load(CR1)\n        with wire(CR1.aux): load(H1)\n",
        '    with power(CR1["14"], ret=N): load(H2)\n',
        [("1L1", "2T1", ""), ("3L2", "4T2", ""), ("5L3", "6T3", ""), ("13", "14", "drawn")],
        ["drawn"],
    ),
    "an input on the common pin": (
        SHARED + '    CR1 = Shared("CR1").pin("1", N).spare("2")\n',
        "        load(CR1)\n        load(H1)\n",
        "    with power(P): sense(CR1.common)\n",
        [("C", "1", xref.NOT_DRAWN), ("C", "2", "")],
        [xref.NOT_DRAWN] * 2,
    ),
    "an input on the common pin of free contacts": (
        SHARED + '    CR1 = Shared("CR1").spare("1", "2")\n',
        "        load(CR1)\n        load(H1)\n",
        "    with power(P): sense(CR1.common)\n",
        [("C", "1", ""), ("C", "2", "")],
        [xref.NOT_DRAWN] * 2,
    ),
    "a source on the common pin": (
        '    H2 = PilotLight("H2")\n'
        + SHARED.replace("Input", "Source")
        + '    CR1 = Shared("CR1").pin("1", P).spare("2")\n',
        "        load(CR1)\n        load(H1)\n",
        "    with power(CR1.common, ret=N): load(H2)\n",
        [("C", "1", xref.NOT_DRAWN), ("C", "2", "")],
        [xref.NOT_DRAWN] * 2,
    ),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", OTHER_SYMBOLS)
def test_only_the_symbol_of_a_contact_draws_it(name: str, way: str) -> None:
    """A pin that a row names, an input and a source draw no contact, on a page with lists or without."""
    parts, one, two, lines, under = OTHER_SYMBOLS[name]
    text = SOCKETS + parts + ROWS + one + 'with Sheet("Two"):\n' + two
    built, style = build(text), WAYS[way]
    assert built.errors == []
    pages = package(built, style)
    found = [(*line.pins, line.refs) for page in pages.pages for line in lines_of(page)]
    assert [(a, b, re.sub(r"^\(2-.*", "drawn", refs)) for a, b, refs in found] == lines
    assert content_faults(built, pages, style) == []
    off = package(built, replace(style, contact_images="off"))
    assert [re.sub(r"^\(2-.*", "drawn", refs) for refs in under_the_coil(off, "CR1")] == under


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    ("name", "marks"),
    {
        "a relay module with a free channel": {"coil[4]": ("figure", True), "ch[1]": (None, True)},
        "a relay module whose free channels have jumpered commons": {
            "coil[2]": ("figure", True),
            "ch[1]": (None, True),
        },
    }.items(),
)
def test_a_coil_whose_contacts_are_free_still_names_the_figure_of_its_device(
    name: str, marks: dict[str, tuple[str | None, bool]], way: str
) -> None:
    """The list has no reference then, so the figure is the one other place where a reader finds the coil."""
    parts, rows, _ = FREE[name]
    pages = package(build(SOCKETS + parts + ROWS + rows), WAYS[way])
    found = {
        glyph.part: (entry.mark, entry.text != xref.NOT_DRAWN)
        for page in pages.pages
        for entry in page.placed.entries
        if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text
        for glyph in [page.placed.grid.glyphs[entry.at.glyph]]
        if glyph.device == "CR1"
    }
    assert found == marks


TWICE = """
with Location("Main"):
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2")
    R3 = ControlRelay("R3")
with Sheet("One"):
    with power(P, ret=N):
        load(R1)
        with wire(R1.contact): load(R2)
with Sheet("Two"):
    with power(P, ret=N):
        with wire(R1.contact): load(R3)
"""


@pytest.mark.parametrize("way", WAYS)
def test_a_contact_on_two_rows_names_both(way: str) -> None:
    """The build reports the second row as an error, and the pages still draw both."""
    built, style = build(HEAD + TWICE), WAYS[way]
    assert [f.code for f in built.errors] == ["contact-twice"]
    pages = package(built, style)
    first, second = cites(next(line for page in pages.pages for line in lines_of(page)).refs)
    assert (first[:3], second[:3]) == ("(2-", "(3-")
    assert content_faults(built, pages, style) == []
    assert room_faults(pages, style) == []


@pytest.mark.parametrize("way", WAYS)
def test_the_references_of_a_contact_on_many_rows_take_more_lines(way: str) -> None:
    count, style = 24, WAYS[way]
    text = TWICE.split('with Sheet("Two")')[0]
    lamps = "".join(f'    L{n} = PilotLight("L{n}")\n' for n in range(count))
    text = text.replace('    R3 = ControlRelay("R3")\n', lamps)
    text += 'with Sheet("Two"):\n    with power(P, ret=N):\n'
    text += "".join(f"        with wire(R1.contact): load(L{n})\n" for n in range(count))
    found = package(build(HEAD + text), style)
    page = found.pages[0].placed
    (put,) = (put for put in page.puts if len(cites(page.entries[put.entry].text)) == count + 1)
    lines = [each.text for each in put.texts if each.role == "xref"]
    assert len(lines) > 1
    assert " ".join(lines) == page.entries[put.entry].text
    assert all(fonts.text_width(line, "xref", style) <= style.comment_width for line in lines)
    assert room_faults(found, style) == []


def test_the_picture_is_the_symbol_of_the_contact() -> None:
    """A timed contact has its timed mark, so its picture has more ink than an instant one."""
    pages = package(build(LISTS["a timer with instant contacts"]), WAYS["us"])
    lines = [line for page in pages.pages for line in lines_of(page) if line.coil[0] == "TR1"]
    timed, timed_nc, instant, instant_nc = (len(line.shapes) for line in lines)
    assert timed > instant and timed_nc > instant_nc


MOVED = ("contact", "power_contact", "on_delay_contact", "off_delay_contact")


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("name", MOVED)
def test_an_iec_picture_has_its_hinge_at_the_left_and_its_blade_over_the_line(
    name: str, nc: bool
) -> None:
    """The left pin of a changeover contact is its common, so the blade hangs there."""
    style = PRESETS["iec"]
    drawn = picture(name, nc, style)
    lines = [shape for shape in drawn.shapes if isinstance(shape, scene.Line)]
    ends = [((line.x1, line.y1), (line.x2, line.y2)) for line in lines]
    # The blade is the one slanted line that starts at the end of the left lead.
    (left,) = [
        max(a[0], b[0]) for a, b in ends if min(a[0], b[0]) == pytest.approx(0) and a[1] == b[1]
    ]
    (right,) = [
        min(a[0], b[0])
        for a, b in ends
        if max(a[0], b[0]) == pytest.approx(drawn.width) and a[1] == b[1]
    ]
    (tip,) = [b for a, b in ends if a == pytest.approx((left, 0)) and b[1] != a[1]]
    assert left < right <= tip[0] + 1e-9
    assert tip[1] < 0
    # The hook of a closed contact stands on the right lead, and the blade reaches past it.
    hooks = [b for a, b in ends if a == pytest.approx((right, 0)) and b[0] == pytest.approx(right)]
    assert [hook[1] < 0 for hook in hooks] == ([True] if nc else [])
    # The mark of a main contact stays on the fixed lead.
    arcs = [shape for shape in drawn.shapes if isinstance(shape, scene.Arc)]
    if name == "power_contact":
        assert [arc.cx > right for arc in arcs] == [True]


def test_the_rows_draw_the_mirror_of_an_iec_picture() -> None:
    """The picture is the symbol of the rows, seen from the other side. An ANSI picture is the symbol itself."""
    iec, us = PRESETS["iec"], PRESETS["us"]
    for style in (iec, us):
        small = replace(style, contact_scale=1.0)
        for name in MOVED:
            for nc in (False, True):
                found = picture(name, nc, small)
                rows = symbols.symbol(name, 1, nc, as_read(style), style.labels)
                back = tuple(mirrored(shape, found.width, nc, style) for shape in found.shapes)
                box = symbols.ink(list(back if style is iec else found.shapes), style)
                assert (box.x, box.y, box.w, box.h) == pytest.approx(
                    (rows.box.x, rows.box.y, rows.box.w, rows.box.h)
                )


@pytest.mark.parametrize("nc", [False, True])
def test_the_blade_of_every_contact_hangs_on_the_pin_that_its_set_says(nc: bool) -> None:
    """`symbols.HINGES` is right for every symbol of the IEC set with a closed form.

    The blade of a closed contact leans under the line. A selector switch has
    a symbol for each position of its lever, and its blade leans by the
    position. No coil moves one, so no list draws it.
    """
    style = as_read(PRESETS["iec"])
    k = style.sizes
    for name, entry in symbols.SYMBOLS["iec"].items():
        if not entry.nc:
            continue
        drawn = symbols.symbol(name, 1, nc, style, style.labels)
        moving = (drawn.width / 2 + k.post, 0)
        blades = [
            line
            for line in drawn.shapes
            if isinstance(line, scene.Line)
            and (line.x1, line.y1) == pytest.approx(moving)
            and line.y2 != 0
        ]
        assert symbols.HINGES["iec"] == "out"
        assert blades, name
        if not name.startswith("selector"):
            assert all((line.y2 > 0) == nc for line in blades), name


@pytest.mark.parametrize("way", WAYS)
def test_a_list_starts_at_the_end_of_its_coils_line(way: str) -> None:
    """On a level page the first line is level with the coil. On an upright one each picture ends at the path."""
    style = WAYS[way]
    pages = package(build(LISTS["a long list by each of three coils in a row"]), style)
    for page in pages.pages:
        put = page.placed
        seen: set[int] = set()
        for line in lines_of(page):
            glyph = put.grid.glyphs[line.glyph]
            end = put.at(AtList(line.glyph))
            picture = symbols.ink(list(line.shapes), style)
            along = [put.flow.spans(box)[0] for box in line.ink(style)]
            assert min(along) > put.flow.along(*end)
            if way.endswith("upright") or way == "iec":
                assert picture.x + picture.w == pytest.approx(put.tracks[glyph.track].at, abs=0.5)
            elif line.glyph not in seen:
                assert line.texts[0].y == pytest.approx(
                    put.tracks[glyph.track].at + style.types["pin"].size / 3
                )
            seen.add(line.glyph)


@pytest.mark.parametrize("way", WAYS)
def test_a_list_longer_than_the_foot_moves_the_return_rail_back(way: str) -> None:
    """The rail then stands as near to the foot as the list allows, and the list keeps the end of the room."""
    built = build(LISTS["a long list by each of three coils in a row"])
    rails: dict[int, float] = {}
    for foot in (4, 40):
        style = replace(WAYS[way], foot=foot)
        pages = package(built, style)
        assert room_faults(pages, style) == []
        (put,) = (page.placed for page in pages.pages if lines_of(page))
        rails[foot] = put.columns[put.grid.rail].mid
        _, last, _, _ = put.flow.spans(Frame(style).rows)
        stands = int(last / style.grid + 1e-9) - foot
        assert round(rails[foot] / style.grid) <= stands
        if foot == 4:
            ends = [
                put.flow.spans(box)[1]
                for page in pages.pages
                for line in lines_of(page)
                for box in line.ink(style)
            ]
            # Less than one unit is free past the list, but for the gap that ends it.
            assert last - max(ends) < 2 * style.grid + style.label_gap
    assert rails[40] < rails[4]


@pytest.mark.parametrize("way", WAYS)
def test_contact_images_off_prints_the_references_under_the_coil(way: str) -> None:
    style = replace(WAYS[way], contact_images="off")
    pages = package(build(LISTS["both sides of a changeover contact"]), style)
    marks = []
    for page in pages.pages:
        put = page.placed
        assert lines_of(page) == []
        for entry in put.entries:
            if entry.mark is not None:
                assert isinstance(entry.at, AtSlot)
                glyph = put.grid.glyphs[entry.at.glyph]
                marks.append((glyph.device, glyph.part, entry.mark))
    assert marks == [("R1", "coil", "no"), ("R1", "coil", "nc")]


def test_no_reference_of_a_contact_stands_twice_on_a_page() -> None:
    """The list takes the place of the references under the coil."""
    pages = package(build(LISTS["both sides of a changeover contact"]), WAYS["us"])
    for page in pages.pages:
        listed = {line.glyph for line in lines_of(page)}
        assert listed
        assert not any(
            entry.layer == "references"
            and isinstance(entry.at, AtSlot)
            and entry.at.glyph in listed
            for entry in page.placed.entries
        )
