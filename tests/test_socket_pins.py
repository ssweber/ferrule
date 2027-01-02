"""The pin numbers that a page prints for a relay in a socket whose screws have other numbers.

Nobody finds a screw A1 on a relay module. The wires of a relay in it land on
the screws of the module, and the wire list names those. So the pages, the
findings and `print()` name the same screws, also when the relay and the module
each have a tag.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import page_checks
import pytest
from test_strips import build_any
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.coils import Coils
from ferrule.device import Device
from ferrule.ends import Ends
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Page, draw, package
from ferrule.hardware import automationdirect, generic
from ferrule.ids import PinId, TerminalId
from ferrule.project import DeviceRec
from ferrule.scene import Group, Text

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Capacitance, Load, Pin, Resistance, Return
{classes}
with Location("Panel"):
    V, Z = Rail.supply("V", neutral="Z", volts="24vdc")
    S1 = Selector("S1", positions="OFF ON", contacts="ON")
    L1, L2, L3 = (PilotLight(f"PL{{n}}", volts="24vdc") for n in (1, 2, 3))
    TB = Strip("TB", A=Bank(8))
"""
# The two ways to write a module of four relays, and the code of a screw in each.
NAMED = """\
    mod = RS4N_DE("R1-4", relays="R1..R4").spare("7", "8", "11", "12", "15", "16", "3", "4")
    r1, r2, r3, r4 = mod.relays
"""
MOUNTED = """\
    r1, r2, r3, r4 = (RB105_DE(f"R{n}") for n in range(1, 5))
    mod = RelayModule("R1-4").mount(r1, r2, r3, r4)
    mod.spare("7", "8", "11", "12", "15", "16", "3", "4")
"""
# The first sheet has a start at a screw and the contact list of a coil. The second one
# has a row that goes on from a screw of the first.
ROWS = """\
with Sheet("C"):
    with power(V, ret=Z):
        with wire(S1.on): load(r1)
        with wire(r1): load(L1)
    with power({a1}, ret=Z): load(r2)
with Sheet("D"):
    with power(V), wire(r2): feed(TB.A)
    with power(TB.A, ret=Z): load(L2)
    with power({no}, ret=Z): load(L3)
"""
WAYS = {
    "named by the module": (NAMED, {"a1": 'mod["5"]', "no": 'mod["9"]'}),
    "mounted with a tag of its own": (MOUNTED, {"a1": 'r1["A1"]', "no": 'r1["14"]'}),
}
RELAYS = {"R1", "R2", "R1-4"}


def drawing(devices: str, rows: str, classes: str = "") -> str:
    """Return a drawing with *devices* in the panel, *rows* under them and *classes* above."""
    return HEAD.format(classes=classes) + devices + rows


def texts(built: BuiltProject, page: Page) -> list[str]:
    """Return every text of *page* but the title."""

    def of(items: object) -> Iterator[str]:
        assert isinstance(items, (list, tuple))
        for item in items:
            if isinstance(item, Group):
                yield from of(item.items)
            elif isinstance(item, Text):
                yield item.text

    return sorted(of(draw(built, page).items))


def printed(page: Page, tags: set[str]) -> set[str]:
    """Return the pin numbers that *page* prints beside the symbols of the devices *tags*."""
    put = page.placed
    return {
        entry.text
        for entry in put.entries
        if entry.layer == "pins"
        and isinstance(entry.at, AtSlot)
        and entry.at.name in ("pin", "screw")
        and put.grid.glyphs[entry.at.glyph].device in tags
    }


def listed(built: BuiltProject, tag: str, sheet: int | None = None) -> set[str]:
    """Return the screws of device *tag* in the wire list, on sheet *sheet* or on all of them."""
    return {
        end.pin
        for wire in built.wires
        if sheet is None or sheet in wire.sheets
        for end in (wire.start, wire.end)
        if isinstance(end, PinId) and end.tag == tag
    }


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("way", WAYS)
def test_the_rows_print_the_screws_of_the_wire_list(tmp_path: Path, way: str, style: str) -> None:
    devices, screws = WAYS[way]
    _, built = build_any(tmp_path, drawing(devices, ROWS.format(**screws)))
    whole = package(built, STYLES[style])
    assert page_checks.package_faults(built, whole, STYLES[style]) == []
    assert [*built.findings, *whole.findings] == []
    pages = [page for page in whole.pages if page.number in (2, 3)]
    assert listed(built, "R1-4") == {"5", "1", "13", "9", "6", "2", "14", "10"}
    assert set().union(*(printed(page, RELAYS) for page in pages)) == listed(built, "R1-4")


@pytest.mark.parametrize("style", STYLES)
def test_both_ways_print_the_same_names_and_contact_list(tmp_path: Path, style: str) -> None:
    """The references and the line numbers differ, because only a named relay has them at the module."""
    found = []
    for devices, screws in WAYS.values():
        _, built = build_any(tmp_path, drawing(devices, ROWS.format(**screws)))
        pages = [page for page in package(built, STYLES[style]).pages if page.number in (2, 3)]
        names = {text for page in pages for text in texts(built, page)}
        found.append({text for text in names if text[0] != "(" and not text.isdecimal()})
        (moved,) = [each for held in Coils(built).moved.values() for each in held][:1]
        assert moved.pins == ("13", "9")
    assert found[0] == found[1]
    # A start at a screw names the module, as the wire list does.
    assert "R1-4 5" in found[1]


def test_a_figure_and_an_arrow_print_the_screws(tmp_path: Path) -> None:
    # No row draws R2. A `.pin()` wires it, so it has a figure, and R1's row has an arrow to it.
    text = drawing(
        MOUNTED + '    r2.pin("A1", r1["A1"]).pin("A2", Z).spare("ch")\n',
        'with Sheet("C"):\n'
        "    with power(V, ret=Z):\n"
        "        with wire(S1.on): load(r1)\n"
        "        with wire(r1): load(L1)\n",
    )
    _, built = build_any(tmp_path, text)
    pages = package(built).pages
    (figure,) = [f for page in pages for f in page.figures if f.device == "R2"]
    assert {"6", "2"} <= {t.text for t in figure.texts if t.role == "pin"}
    every = {text for page in pages for text in texts(built, page)}
    assert any(text.startswith("R1-4-6") for text in every)
    assert not any(text.startswith(("R1-A1", "R2-A1")) for text in every)


# Wires that only a `.pin()` makes, at a screw of the module that no row draws, and a row that
# draws another relay of the module.
JUMPERS = {
    "a coil from a coil": 'r2.pin("A1", r1["A1"]).pin("A2", Z).spare("ch")',
    "a contact from a contact": 'r2.pin("13", r1["14"]).spare("coil", "14")',
    "a coil from a button": 'r2.pin("A1", S1["14"]).pin("A2", Z).spare("ch")',
    "a coil from a terminal": 'r2.pin("A1", TB[1]).pin("A2", Z).spare("ch")',
    "three coils": 'r2.pin("A1", r1["A1"]).pin("A2", Z); r3.pin("A1", r2["A1"]).pin("A2", Z)',
    "the returns": 'r2.pin("A2", r1["A2"]).pin("A1", V)',
    "the commons from a terminal": 'mod.pin(("13", "14", "15"), TB[2], jumpered=True)',
}
JUMPER_ROWS = """\
with Sheet("C"):
    with power(V, ret=Z):
        with wire(S1.on): load(r1)
        with wire(r1.ch): load(L1)
        with wire(S1.on, TB[2]): load(L2)
"""
RELAY_PIN = re.compile(r"R[1-4][ :-](?:A1|A2|13|14)\b")


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("jumper", JUMPERS)
def test_only_the_printed_numbers_change(tmp_path: Path, jumper: str, style: str) -> None:
    """The page has the symbols, the figures and the findings that it has with the relay's own numbers."""
    devices = MOUNTED.splitlines(keepends=True)[:2]
    text = drawing("".join(devices) + f"    {JUMPERS[jumper]}\n", JUMPER_ROWS)
    _, built = build_any(tmp_path, text)
    assert built.on_screws
    found = []
    for each in (built, replace(built, on_screws={})):
        whole = package(each, STYLES[style])
        found.append(
            (
                [f.code for f in whole.findings],
                [
                    [(g.symbol, g.device, g.pins) for g in page.placed.grid.glyphs]
                    for page in whole.pages
                    if page.placed is not None
                ],
                [sorted(f.device for f in page.figures) for page in whole.pages],
            )
        )
        if each is built:
            every = [text for page in whole.pages for text in texts(built, page)]
            assert [text for text in every if RELAY_PIN.search(text)] == []
    assert found[0] == found[1]


# A socket whose screws have names of their own. `numbers=` says which pin goes on each.
STATED = """
class Sock(RelaySocket):
    relay = Attach("K1", "K2", "COM", "NC", "NO", kind="relay",
                   numbers=("A1", "A2", "11", "12", "14"))
    module = Attach("K1", "K2", kind="coil")
"""
# One that says nothing, so the pins go on the screws in order.
UNSTATED = """
class Sock(RelaySocket):
    relay = Attach("K1", "K2", "7", "8", kind="relay")
    module = Attach("K1", "K2", kind="coil")
"""
# One with a lamp on the coil's screws, as an RS4N_DE has, and one that states no numbers.
LIT_UNSTATED = """
class Sock(RelaySocket):
    relay = Attach("K1", "K2", "7", "8", kind="relay")
    module = Attach("K1", "K2", kind="coil")
    led = Load("K1", Return("K2"), symbol="box")
"""
# Parts that a person adds across the coil and across the contact.
BLED = UNSTATED + '    bleed = Resistance("K1", "K2")\n'
SNUBBED = UNSTATED + '    snub = Capacitance("7", "8")\n'
LIT = """
class Sock(RelaySocket):
    relay = Attach("K1", "K2", "7", "8", kind="relay", numbers=("A1", "A2", "13", "14"))
    module = Attach("K1", "K2", kind="coil")
    led = Load("K1", Return("K2"), symbol="box")
"""


@pytest.mark.parametrize("tag", ["", '"SK1"'], ids=["the tag of the relay", "its own tag"])
@pytest.mark.parametrize(
    ("socket", "contacts", "contact", "screws"),
    [
        (STATED, "SPDT", "r1.nc", {"K1", "K2", "COM", "NC"}),
        (UNSTATED, "NO", "r1", {"K1", "K2", "7", "8"}),
        (LIT, "NO", "r1", {"K1", "K2", "7", "8"}),
        (LIT_UNSTATED, "NO", "r1", {"K1", "K2", "7", "8"}),
        (BLED, "NO", "r1", {"K1", "K2", "7", "8"}),
        (SNUBBED, "NO", "r1", {"K1", "K2", "7", "8"}),
    ],
    ids=[
        "stated",
        "unstated",
        "with a lamp",
        "with a lamp, unstated",
        "with a resistor",
        "with a snubber",
    ],
)
def test_a_relay_prints_the_screws_of_any_socket(
    tmp_path: Path, tag: str, socket: str, contacts: str, contact: str, screws: set[str]
) -> None:
    text = drawing(
        f'    r1 = ControlRelay("CR1", contacts="{contacts}").mount(Sock({tag}))\n',
        'with Sheet("C"):\n'
        "    with power(V, ret=Z):\n"
        "        with wire(S1.on): load(r1)\n"
        f"        with wire({contact}): load(L1)\n",
        socket,
    )
    _, built = build_any(tmp_path, text)
    assert listed(built, "SK1" if tag else "CR1") == screws
    for style in STYLES.values():
        (page,) = [page for page in package(built, style).pages if page.number == 2]
        assert printed(page, {"CR1"}) == screws


def test_a_socket_with_the_numbers_of_the_relay_changes_no_text(tmp_path: Path) -> None:
    """A socket of an ice cube relay prints the relay's own numbers, so the page names the relay."""
    found = []
    for tag in ("", '"SK1"'):
        text = drawing(
            f'    r1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT({tag}))\n',
            'with Sheet("C"):\n'
            "    with power(V, ret=Z): load(r1)\n"
            '    with power(r1["A1"], ret=Z): load(L1)\n'
            "    with power(V, ret=Z), wire(r1.contact[1].nc): load(L2)\n",
        )
        _, built = build_any(tmp_path, text)
        assert built.on_screws == {}
        (page,) = [page for page in package(built).pages if page.number == 2]
        found.append(texts(built, page))
    assert found[0] == found[1]


# ── the library ─────────────────────────────────────────────────────────


def library(tmp_path: Path) -> list[DeviceRec]:
    """Return a record of each device type of the library that takes no more than a tag."""
    found = []
    for module in (generic, automationdirect):
        for name in module.__all__:
            kind = getattr(module, name)
            if not (isinstance(kind, type) and issubclass(kind, Device)):
                continue
            path = tmp_path / "panel.py"
            path.write_text(
                f"from ferrule import *\nfrom {module.__name__} import {name}\n"
                f'with Location("Panel"): X = {name}("X1")\n',
                encoding="utf-8",
            )
            try:
                project = ferrule.record(path)
            except TypeError:
                continue
            found += [rec for rec in project.devices if rec.tag == "X1" and rec.tagged]
    return found


def pairs(recs: list[DeviceRec]) -> list[tuple[DeviceRec, DeviceRec, str]]:
    """Return each two of *recs* where a plug of the first, with pins, fits a free socket of the second.

    The name of the first such socket comes with them.
    A pre-made cable is left out. The page draws its cores on the lines.
    """

    def faces(rec: DeviceRec, plug: bool) -> dict[str, str]:
        held = [(face.kind, name) for name, face in rec.attach.items() if face.plug == plug]
        free = [(kind, name) for kind, name in held if rec.attach[name].pins]
        return {kind: name for kind, name in reversed(free) if name not in rec.faces}

    return [
        (one, two, sockets[kind])
        for one in recs
        for two in recs
        if not one.premade and not two.premade
        for sockets in [faces(two, False)]
        for kind in faces(one, True)
        if kind in sockets
    ]


# A plug with screws of its own over those of the socket.
OWN_SCREWS = {("Overload", "Contactor")}


def test_every_plug_of_the_library_prints_the_screws_that_its_wires_land_on(
    tmp_path: Path,
) -> None:
    """Each pin of the plug is wired to a terminal, and the figure of the plug is read back."""
    found = pairs(library(tmp_path))
    renumbered = set()
    for plug, socket, face in found:
        pins = {name: n for n, name in enumerate(plug.pins, 1)}
        text = (
            "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
            "from ferrule.hardware.automationdirect import *\n"
            f'with Location("Panel"):\n    TB = Strip("TB", T=Terminals({len(pins)}))\n'
            f'    X = {plug.type}("X1")\n    Y = {socket.type}("Y1").mount({face}=X)\n'
            + "".join(f'    X.pin("{name}", TB[{n}])\n' for name, n in pins.items())
            + 'with Sheet("S", show=[X]): pass\n'
        )
        path, built = build_any(tmp_path, text)
        ends = Ends(built)
        expected = set()
        for name, n in pins.items():
            (wire,) = ends.wires_at(TerminalId("TB", str(n)))
            (end,) = {wire.start, wire.end} - {TerminalId("TB", str(n))}
            assert isinstance(end, PinId)
            # The pole of a contactor prints the screw, such as 2T1. The overload on it has a
            # screw of its own, such as 1L1.
            own = (plug.type, socket.type) in OWN_SCREWS and end.tag == "Y1"
            expected.add(name if own else end.pin)
        (figure,) = {f for page in package(built).pages for f in page.figures if f.device == "X1"}
        printed = {text.text for text in figure.texts if text.role == "pin"}
        assert printed == expected, (plug.type, socket.type)
        if expected != set(pins):
            renumbered.add(socket.type)
    assert ("Overload", "Contactor") in {(one.type, two.type) for one, two, _ in found}
    assert "RelayModule" in renumbered


# ── findings and print() ────────────────────────────────────────────────


def test_a_finding_names_the_screw_and_its_hint_the_pin_of_the_relay(tmp_path: Path) -> None:
    text = drawing(
        MOUNTED + '    r1.pin("A1", r3["A1"])\n',
        'with Sheet("C"):\n    with power(V, ret=Z), wire(S1.on): load(r1)\n',
    )
    _, built = build_any(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "pin-two-points"]
    assert "R1-4:5 is already on S1:14" in found.message
    # The hint names what the file writes, so that the code runs.
    assert "remove A1 from the .pin()" in found.hint


def test_two_returns_name_the_screws(tmp_path: Path) -> None:
    rows = (
        'with Sheet("C"):\n    with power(V, ret=r1["A2"]), wire(S1.on): load(r2)\n'
        "    with power(V, ret=Z), wire(S1.on): load(r2)\n"
    )
    _, built = build_any(tmp_path, drawing(MOUNTED, rows))
    messages = [f.message for f in built.findings]
    assert any("ret= puts R1-4:2 on R1-4:1 in one power()" in text for text in messages)
    assert [text for text in messages if RELAY_PIN.search(text)] == []


def test_print_lists_the_pins_that_a_row_can_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`r2["14"]` is the relay's pin 14, also in a module that has a screw 14 of another relay."""
    build_any(tmp_path, drawing(MOUNTED + "print(r2)\n", ""))
    assert capsys.readouterr().out.splitlines() == [
        "R2  RB105_DE",
        "  coil  A1-A2      load(r2)",
        "  ch    13-14  NO  r2",
    ]


@pytest.mark.parametrize("style", STYLES)
def test_a_coil_with_no_return_ends_at_the_screw(tmp_path: Path, style: str) -> None:
    rows = 'with Sheet("C"):\n    with power(V), wire(S1.on):\n        load(r1)\n        load(r2)\n'
    _, built = build_any(tmp_path, drawing(MOUNTED, rows))
    every = {text for page in package(built, STYLES[style]).pages for text in texts(built, page)}
    assert {"R1-4:1", "R1-4:2"} <= every
    assert [text for text in every if RELAY_PIN.search(text)] == []


@pytest.mark.parametrize("numbers", ["", ', numbers=("1L1", "3L2", "5L3")'], ids=["", "stated"])
def test_an_overload_on_a_contactor_prints_its_own_line_screws(
    tmp_path: Path, numbers: str
) -> None:
    text = (
        HEAD.format(
            classes="class K(Contactor):\n"
            f'    load = Attach("2T1", "4T2", "6T3", kind="iec-3p-load"{numbers})\n'
        )
        + '    L = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
        '    k1, ol = K("K1"), Overload("OL1")\n    k1.mount(ol)\n    M1 = Motor("M1")\n'
        'with Sheet("C"):\n    with power(*L), wire(k1, ol): load(M1)\n'
    )
    _, built = build_any(tmp_path, text)
    (page,) = [page for page in package(built).pages if page.number == 2]
    assert printed(page, {"OL1"}) == {"1L1", "2T1", "3L2", "4T2", "5L3", "6T3"}


def test_a_row_still_names_the_contact_by_the_numbers_of_the_relay(tmp_path: Path) -> None:
    rows = 'with Sheet("C"):\n    with power(V, ret=Z), wire(r1.ch["13..14"]): load(L1)\n'
    _, built = build_any(tmp_path, drawing(MOUNTED, rows))
    assert listed(built, "R1-4") == {"13", "9"}
    assert not [f for f in built.findings if f.code in ("unknown-part", "no-default")]
