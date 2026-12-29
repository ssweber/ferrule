"""`.spare()`: its notes, the `draw_spares` setting, and the contact sets that need no `.spare()`.

A note says what to do with a spare conductor: a core of a field cable, or
a lead of a cordset. The pages print it by the cable's capsule or under the
sensor, whether they draw the other spares or not.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import page_checks
import page_drawings as pages
import pytest
from once import premade_rules, spares_once
from test_build import build_text
from test_strips import build_any
from texts import without_ratings
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.grid.cells import CAPSULES
from ferrule.grid.nets import check_pages
from ferrule.grid.page import Package, package
from ferrule.parts import Contact, Pin

W4 = 'W4 = Cable("W4", "6C", cores=["BK", "WH", "RD", "GN", "BU", "OR"], ends=(PANEL, FIELD))\n{more}'
TWO_ROWS = pages.cable_rows("W4", ["BK", "WH"])
SENSORS = """\
from ferrule import *
from ferrule.hardware.generic import *

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12"

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    R1 = ControlRelay("R1")
    CORD = M12Cord()
    PX1 = Prox18("PX1", "Part").mount(CORD){more}
with Sheet("S"):
    with power(P, ret=N):
        with wire(PX1): load(R1)
"""


# A cable with its one wired core on the last of three lines, where no capsule fits.
MOTOR = """\
from ferrule import *
from ferrule.hardware.generic import *

PANEL, FIELD = Location("Panel"), Location("Field")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
W4 = Cable("W4", "6C", cores=["BK", "WH", "RD"], ends=(PANEL, FIELD)){more}
with PANEL:
    CB1 = Breaker("CB1", poles=3)
    TB1 = Strip("TB1", T=Terminals(3))
with FIELD:
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1, (TB1[1], TB1[2], W4.BK)): load(MTR1)
"""


PIGTAIL = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    R1 = ControlRelay("R1")
    PX1 = Sensor("PX1", "Part", contacts="NO NC").spare("WH", note="cut")
with Sheet("S"):
    with power(P, ret=N):
        with wire(PX1): load(R1)
"""


# A noted cable, a noted cordset and the free pins of a ZIPLink cable on one sheet. A `.pin()`
# wires the free pin X3, so its line goes on to a name.
ZIPLINK = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12"

PANEL, FIELD = Location("Panel"), Location("Field")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
W4 = Cable("W4", "4C", cores=["BK", "WH", "RD", "GN"], ends=(PANEL, FIELD)).spare("RD", note="cut")
OPEN = ("X4", "C2", "X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4", "V2")
with PANEL:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare("ETH", "24vdc", "0V", *OPEN)
    PLC1.spare("Y5", "Y6", "C0")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
    R1 = ControlRelay("R1")
with FIELD:
    LS1 = LimitSwitch("LS1")
    PX1 = Prox18("PX1", "Part").mount(M12Cord()).spare("WH", note="cut")
with Sheet("S"):
    with power(P, ret=N):
        with wire(W4.BK, LS1.no, W4.WH): sense(PLC1.x[1])
        with wire(PX1): sense(PLC1.x[2])
        load(R1)
    PLC1.pin("C1", N).pin("X3", P)
"""


def cable(more: str, rows: str = TWO_ROWS) -> str:
    """Return a drawing of a cable W4 of six cores on *rows*, with *more* after its declaration."""
    return pages.cables(W4.format(more=more), rows)


# Each drawing, and the notes that its pages print.
NOTED = {
    "two notes and two plain spares": (
        cable('W4.spare("RD", note="cut").spare("OR", note="wrap, heat shrink")\n'),
        ["RD cut", "OR wrap, heat shrink"],
    ),
    "one note on cores named in two calls": (
        cable('W4.spare("OR", note="cut")\nW4.spare("RD", note="cut")\n'),
        ["RD, OR cut"],
    ),
    "a note on every spare": (
        cable('W4.spare("RD", "GN", "BU", "OR", note="cut")\n'),
        ["RD, GN, BU, OR cut"],
    ),
    "one core in a row and the rest with a note": (
        cable(
            'W4.spare("WH", "RD", "GN", "BU", "OR", note="cut")\n', pages.cable_rows("W4", ["BK"])
        ),
        ["WH, RD, GN, BU, OR cut"],
    ),
    "a cable split by a row of a relay": (
        cable(
            'W4.spare("RD", note="cut")\n',
            pages.cable_rows("W4", ["BK"])
            + "        load(R9)\n"
            + pages.cable_rows("W4", ["WH"], first=2),
        ),
        ["RD cut"],
    ),
    "a cable on the last line of a row": (
        MOTOR.format(more='.spare("RD", note="cut")'),
        ["RD cut"],
    ),
    "a lead by the sensor": (SENSORS.format(more='.spare("WH", note="cut")'), ["WH cut"]),
    "a lead of a pigtail": (PIGTAIL, ["WH cut"]),
    "a lead by the cordset": (
        SENSORS.format(more='\n    CORD.spare("WH", note="cut")'),
        ["WH cut"],
    ),
    "the free pins of a ZIPLink by a cable and a sensor": (ZIPLINK, ["RD cut", "WH cut"]),
    "a cordset with no note": (SENSORS.format(more=""), []),
}


def checked(built: BuiltProject, preset: str, draw_spares: bool) -> Package:
    """Return the pages of *built* with `draw_spares` set, after the rules on every drawing."""
    style = replace(STYLES[preset], draw_spares=draw_spares)
    found = package(built, style)
    grids = [page.placed.grid for page in found.pages]
    assert page_checks.package_faults(built, found, style) == []
    assert spares_once(grids, built, draw_spares) == []
    assert premade_rules(grids, built, draw_spares) == []
    for sheet in built.sheets:
        drawn = [page.placed.grid for page in found.pages if page.number == sheet.number]
        assert check_pages(drawn, built, sheet, draw_spares) == []
    return found


def words(found: Package) -> list[str]:
    return [e.text for page in found.pages for e in page.placed.entries if e.text]


@pytest.mark.parametrize("draw_spares", [True, False], ids=["spares on", "spares off"])
@pytest.mark.parametrize("preset", sorted(STYLES))
@pytest.mark.parametrize("name", sorted(NOTED))
def test_the_pages_print_each_note_once_with_the_spares_on_or_off(
    tmp_path: Path, name: str, preset: str, draw_spares: bool
) -> None:
    text, notes = NOTED[name]
    built = build_any(tmp_path, text)[1]
    assert [f.code for f in built.findings if f.level == "error"] == []
    found = checked(built, preset, draw_spares)
    assert found.findings == ()
    glyphs = [g for page in found.pages for g in page.placed.grid.glyphs]
    plain = [line for g in glyphs for line in g.notes if line.endswith(" spare")]
    assert [line for g in glyphs for line in g.notes if line not in plain] == notes
    assert all(words(found).count(note) == 1 for note in notes)
    # With no room for a capsule at the core, the noted core's stub has a capsule with the note.
    if not draw_spares and name != "a cable on the last line of a row":
        assert not any("spare" in word for word in words(found))


def test_a_note_takes_the_place_of_the_stubs(tmp_path: Path) -> None:
    built = build_any(tmp_path, NOTED["two notes and two plain spares"][0])[1]
    assert [(n.tag, n.text, n.cores) for n in built.notes] == [
        ("W4", "cut", ("RD",)),
        ("W4", "wrap, heat shrink", ("OR",)),
    ]
    for draw_spares, spares in ((True, ("GN", "BU")), (False, ())):
        found = checked(built, "us", draw_spares)
        (capsule,) = [g for g in found.pages[0].placed.grid.glyphs if g.symbol in CAPSULES]
        assert capsule.spares == spares
        assert words(found).count("spare") == len(spares)


def test_with_the_spares_off_a_lone_core_has_no_capsule_and_a_cordset_no_line(
    tmp_path: Path,
) -> None:
    built = build_any(tmp_path, cable("", pages.cable_rows("W4", ["BK"])))[1]
    for draw_spares in (True, False):
        glyphs = checked(built, "us", draw_spares).pages[0].placed.grid.glyphs
        assert any(g.symbol in CAPSULES for g in glyphs) is draw_spares
    built = build_any(tmp_path, SENSORS.format(more=""))[1]
    assert "WH spare" in words(checked(built, "us", True))
    assert "WH spare" not in words(checked(built, "us", False))


def test_a_note_that_no_sheet_prints_is_a_warning(tmp_path: Path) -> None:
    rows = "        with wire(TB1[1]): load(R1)\n"
    built = build_any(tmp_path, cable('W4.spare("RD", note="cut")\n', rows))[1]
    (warning,) = [f for f in package(built).findings if f.code == "note-not-drawn"]
    assert warning.level == "warning"
    assert warning.problem == 'no page prints the note "RD cut" of W4'
    assert warning.hint == "name a core of W4 in a wire() header, or remove note= from .spare()"


def test_the_note_of_a_cordset_with_a_tag_prints_under_its_sensor(tmp_path: Path) -> None:
    text = SENSORS.replace("M12Cord()", 'M12Cord("CB")')
    text = text.format(more='\n    CORD.spare("WH", note="cut")')
    found = package(build_any(tmp_path, text)[1])
    held = [(g.device, g.notes) for p in found.pages for g in p.placed.grid.glyphs if g.notes]
    assert held == [("PX1", ("WH cut",))]
    assert "note-not-drawn" not in [f.code for f in found.findings]


# Each note that no page prints, with the line that it would print and the fix.
LEFT_OUT = {
    "a sensor that only .pin() wires": (
        '    PX1 = Prox18("PX1", "Part").mount(M12Cord())'
        '.pin("BN", P).pin("BU", N).spare("BK").spare("WH", note="cut")\n',
        '"WH cut" of PX1',
        "name PX1 in a row",
    ),
    "a pigtail that only .pin() wires": (
        '    PX1 = Sensor("PX1", "Part", contacts="NO NC")'
        '.pin("BN", P).pin("BU", N).spare("BK").spare("WH", note="cut")\n',
        '"WH cut" of PX1',
        "name PX1 in a row",
    ),
    "a cordset on no sensor": (
        '    CB = M12Cord("CB").spare("WH", "BN", "BU", note="cut").pin("BK", P)\n',
        '"BN, WH, BU cut" of CB',
        "mount CB on a device that a row names",
    ),
}


@pytest.mark.parametrize("draw_spares", [True, False], ids=["spares on", "spares off"])
@pytest.mark.parametrize("name", sorted(LEFT_OUT))
def test_a_note_on_a_lead_that_no_page_prints_is_a_warning(
    tmp_path: Path, name: str, draw_spares: bool
) -> None:
    device, note, fix = LEFT_OUT[name]
    head, _ = SENSORS.split("    CORD = ")
    rows = 'with Sheet("S"):\n    with power(P, ret=N): load(R1)\n'
    built = build_any(tmp_path, head + device + rows)[1]
    assert built.errors == []
    found = checked(built, "us", draw_spares)
    (warning,) = [f for f in found.findings if f.code == "note-not-drawn"]
    assert warning.problem == f"no page prints the note {note}"
    assert warning.hint == f"{fix}, or remove note= from .spare()"
    assert warning.where.line == (head + device).count("\n")


# ── Findings ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "code", "words"),
    [
        (cable('W4.spare("RD", note="")\n'), "text-value", "the note is empty"),
        (cable('W4.spare("RD", note="  ")\n'), "text-value", "the note is empty"),
        (cable('W4.spare("RD", note=5)\n'), "text-value", "5 is not text"),
        (cable("W4.spare()\n"), "pin-what", "names no core"),
        (cable('W4.spare("YE")\n'), "unknown-part", "no core marked"),
        (cable("W4.spare(W4.RD)\n"), "pin-what", "a core, not its marking"),
        (cable("W4.spare(None)\n"), "pin-what", "can't name a core"),
        (cable('W4.spare("BK", note="cut")\n'), "spare-connected", "W4.BK is connected"),
        (
            cable('W4.spare("RD", note="cut").spare("RD", note="wrap")\n'),
            "spare-note",
            "W4.RD has two notes",
        ),
        (
            SENSORS.format(more='.spare("WH", note="cut")\n    CORD.spare("WH", note="wrap")'),
            "spare-note",
            "has two notes",
        ),
        (
            SENSORS.format(more='\n    R1.spare("contact", note="cut")'),
            "spare-note",
            "take no note",
        ),
        (
            SENSORS.format(more='\n    TB1 = Strip("TB1", T=Terminals(2)).spare(1, note="cut")'),
            "spare-note",
            "a terminal takes no note",
        ),
    ],
)
def test_a_mistake_in_a_spare_is_one_finding(
    tmp_path: Path, text: str, code: str, words: str
) -> None:
    built = build_any(tmp_path, text)[1]
    (found,) = [f for f in built.findings if f.level == "error"]
    assert found.code == code
    assert words in str(found)
    assert found.hint


NAMED = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Load, Pin
class Lamp(Device):
    feed = Load("1", "2")
    spare = Pin("4")

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    L1 = Lamp("L1").pin("4", P)
with Sheet("S"):
    with power(P, ret=N): load(L1)
"""


def test_a_part_called_spare_is_a_finding_and_not_a_crash(tmp_path: Path) -> None:
    built = build_any(tmp_path, NAMED)[1]
    (found,) = [f for f in built.findings if f.code == "part-name"]
    assert (found.level, found.where.line) == ("error", 6)
    assert "a part can't be called 'spare'" in found.message
    assert "L1:4" in {str(w.start) for w in built.wires} | {str(w.end) for w in built.wires}


def test_a_load_called_spare_is_one_finding_for_every_device_of_the_type(tmp_path: Path) -> None:
    text = NAMED.replace('    feed = Load("1", "2")\n    spare = Pin("4")', '    spare = Load("1")')
    text = text.replace('Lamp("L1").pin("4", P)', 'Lamp("L1"); L2 = Lamp("L2")')
    built = build_any(tmp_path, text)[1]
    (found,) = [f for f in built.findings if f.code == "part-name"]
    assert found.where.line == 5


def test_a_part_called_spare_outside_a_recording_is_an_error_of_python() -> None:
    with pytest.raises(TypeError, match="can't be called 'spare'"):
        type("Lamp", (Device,), {"spare": Pin("4"), "contact": Contact(no=("1", "2"))})


# ── A contact set that no row uses ────────────────────────────────────

RELAY = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load

class TwoSets(Device):
    coil = Load("A1", Return("A2"))
    one = Contact(no=("11", "14"), nc=("11", "12"), default=True)
    two = Contact(no=("21", "24"), nc=("21", "22"))

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    R1 = TwoSets("R1"){more}
    R2 = ControlRelay("R2")
with Sheet("S"):
    with power(P, ret=N):
        load(R1.coil)
        with wire(R1.one.no): load(R2)
"""


@pytest.mark.parametrize(
    ("more", "open_pins", "spare"),
    [
        ("", [], "R1:21 R1:22 R1:24"),
        ('.spare("two")', [], "R1:21 R1:22 R1:24"),
        ('.pin("21", P)', ["R1:22", "R1:24"], ""),
        # 24 is on the NO side alone, so the drawing uses that side, and 22 is spare.
        ('.pin("24", P)', ["R1:21"], "R1:22"),
    ],
    ids=["nothing written", "marked", "its common wired", "its NO pin wired"],
)
def test_only_a_contact_set_with_a_wire_needs_its_other_pins_marked(
    tmp_path: Path, more: str, open_pins: list[str], spare: str
) -> None:
    built = build_any(tmp_path, RELAY.format(more=more))[1]
    found = [f.message.split()[0] for f in built.findings if f.code == "unconnected-pin"]
    assert sorted(found) == open_pins
    spares = {str(pin) for pin in built.spares}
    assert spares & {"R1:21", "R1:22", "R1:24"} == {*spare.split()}


def test_a_coil_and_a_plc_point_still_need_a_connection_or_a_spare(tmp_path: Path) -> None:
    text = RELAY.format(more="\n    R3 = ControlRelay('R3')").replace(
        "with wire(R1.one.no)", "with wire(R1.one.no, R3.contact)"
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert {f.message for f in built.findings if f.code == "unconnected-pin"} == {
        "R3:A1 is unconnected",
        "R3:A2 (Return) is unconnected",
    }
    text = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1")
with Sheet("S"):
    with power(P): sense(PLC1.x[1])
"""
    built = ferrule.build(_recorded(tmp_path, text))
    unconnected = {f.message for f in built.findings if f.code == "unconnected-pin"}
    assert any(text.startswith("PLC1:Y1") for text in unconnected), unconnected


def _recorded(tmp_path: Path, text: str) -> ferrule.project.RecordedProject:
    path = tmp_path / "plc.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.record(path)


# A block on K1's coil pin carries the coil's wire through its contact. Nothing uses the contact.
OVER_COIL = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Load, Through

class Seq(Device):
    inner = Contact(no=("A1", "B1"))
    bot = Attach("A1", kind="coil1", plug=True)
class K(Device):
    coil = Load("A1", Return("A2"))
    pole = Through("1", "2")
    top = Attach("A1", kind="coil1")

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    K1 = K("K1"){more}.pin("A2", N)
    R2 = ControlRelay("R2")
with Sheet("S"):
    with power(P, ret=N):
        with wire(K1.pole): load(R2)
"""


@pytest.mark.parametrize(
    ("more", "open_pin"),
    [("", "K1:A1"), ('.mount(Seq("Q1"))', "Q1:B1")],
    ids=["no block", "a block with an idle contact"],
)
def test_an_idle_contact_never_makes_a_coil_spare(tmp_path: Path, more: str, open_pin: str) -> None:
    built = build_any(tmp_path, OVER_COIL.format(more=more))[1]
    found = [f.message for f in built.findings if f.code == "unconnected-pin"]
    assert found == [f"{open_pin} is unconnected"]
    assert not {"K1:A1", "Q1:A1", "Q1:B1"} & {str(pin) for pin in built.spares}


# ── A wired part whose contacts nothing uses ──────────────────────────

OVERLOAD = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Main"):
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    OL1 = Overload("OL1"){trip}
    C1 = Contactor("C1"){more}
    M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1, OL1): load(M1)
    with power(P, ret=N):
{row}
"""
NO_TRIP = "OL1.poles is in a row, and OL1.trip is in none. A trip of OL1 would stop nothing"


@pytest.mark.parametrize(
    ("trip", "more", "row", "expected"),
    [
        ("", "", "load(C1)", [("contacts-unused", NO_TRIP)]),
        ("", "", "with wire(OL1.trip.nc): load(C1)", []),
        ('.spare("trip")', "", "load(C1)", []),
        (
            "",
            ".mount(OL1)",
            "load(C1)",
            [("guard-not-in-series", "OL1.trip.nc is not in series with C1.coil")],
        ),
    ],
    ids=["forgotten", "in a row", "marked spare", "mounted on its contactor"],
)
def test_an_overload_whose_trip_contact_nothing_uses(
    tmp_path: Path, trip: str, more: str, row: str, expected: list[tuple[str, str]]
) -> None:
    text = OVERLOAD.format(trip=trip, more=more, row="        " + row)
    built = build_any(tmp_path, text)[1]
    assert [(f.code, f.message) for f in without_ratings(built.findings)] == expected
    if expected == [("contacts-unused", NO_TRIP)]:
        assert built.findings[0].level == "warning"
        assert 'declare OL1.spare("trip")' in (built.findings[0].hint or "")


BY_PIN = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load

class TwoSets(Device):
    moves = {{"coil": ("one", "two")}}
    coil = Load("A1", Return("A2"))
    one = Contact(no=("11", "14"))
    two = Contact(no=("21", "24"))
class TwoCoils(Device):
    moves = {{"a": ("one",), "b": ("two",)}}
    a = Load("A1", Return("A2"))
    b = Load("B1", Return("B2"))
    one = Contact(no=("11", "14"))
    two = Contact(no=("21", "24"))

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    R1 = {device}
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        {row}
"""
PINNED = '.pin("A1", P).pin("A2", N)'


@pytest.mark.parametrize(
    ("device", "row", "expected"),
    [
        (
            'ControlRelay("R1")' + PINNED,
            "load(R2)",
            ["R1.coil is wired, and R1.contact is in no row"],
        ),
        ('ControlRelay("R1")' + PINNED, "with wire(R1.contact): load(R2)", []),
        ('ControlRelay("R1")' + PINNED + '.spare("contact")', "load(R2)", []),
        ('ControlRelay("R1")' + PINNED + '.pin("13", P).spare("14")', "load(R2)", []),
        ('TwoSets("R1")' + PINNED, "with wire(R1.two): load(R2)", []),
        (
            'TwoCoils("R1")' + PINNED + '.pin("B1", P).pin("B2", N)',
            "with wire(R1.one): load(R2)",
            ["R1.b is wired, and R1.two is in no row"],
        ),
    ],
    ids=["unused", "in a row", "marked", "pinned", "one of two used", "only the other coil's used"],
)
def test_a_coil_that_only_pin_wires_and_whose_contacts_nothing_uses(
    tmp_path: Path, device: str, row: str, expected: list[str]
) -> None:
    built = build_any(tmp_path, BY_PIN.format(device=device, row=row))[1]
    assert [(f.code, f.message) for f in built.findings] == [
        ("contacts-unused", message) for message in expected
    ]


# ── Idle contacts, unused contacts and unused devices ─────────────────

THREE = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load

class TwoSets(Device):
    moves = {{"coil": ("one", "two")}}
    coil = Load("A1", Return("A2"), default=True)
    one = Contact(no=("11", "14"), nc=("11", "12"))
    two = Contact(no=("21", "24"), nc=("21", "22"))

with Location("Main"):
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    H1 = ControlRelay("H1").spare("contact")
    M1 = Motor("M1").pin(Earth, PE)
    Q1 = Breaker("Q1", poles=3)
    {device}
with Sheet("S"):
    with power(L1, L2, L3):
        with wire({motor}): load(M1)
    with power(P, ret=N):
        {row}
        load(H1)
"""
CONTACTOR = 'C1 = Contactor("C1", aux="NO")'
TWO_SETS = 'R1 = TwoSets("R1")'
OVERLOAD_ALONE = 'OL1 = Overload("OL1")'
# Each device with its motor row, its control row and the findings.
HOOKED_UP: dict[str, tuple[str, str, str, list[str]]] = {
    "a contactor with its poles used": (CONTACTOR, "Q1, C1", "load(C1)", []),
    "a contactor with its aux used": (
        CONTACTOR + '.spare("poles")',
        "Q1",
        "load(C1)\n        with wire(C1.aux): load(H1)",
        [],
    ),
    "a contactor with an idle block": (
        CONTACTOR + '.mount(AuxBlock("AB1", aux="NO NC"))',
        "Q1, C1",
        "load(C1)",
        [],
    ),
    "a relay with one set used": (
        TWO_SETS,
        "Q1",
        "load(R1)\n        with wire(R1.one.no): load(H1)",
        [],
    ),
    "an overload with its NC side used": (
        OVERLOAD_ALONE,
        "Q1, OL1",
        "with wire(OL1.trip.nc): load(H1)",
        [],
    ),
    "a contactor with no contact used": (
        CONTACTOR,
        "Q1",
        "load(C1)",
        ["contacts-unused", *["unconnected-pin"] * 6],
    ),
    "a relay with no contact used": (TWO_SETS, "Q1", "load(R1)", ["contacts-unused"]),
    "an overload with no contact used": (
        OVERLOAD_ALONE,
        "Q1, OL1",
        "pass",
        ["contacts-unused"],
    ),
    "a contactor with nothing hooked up": (CONTACTOR, "Q1", "pass", ["device-unused"]),
    "a relay with nothing hooked up": (TWO_SETS, "Q1", "pass", ["device-unused"]),
    "an overload with nothing hooked up": (OVERLOAD_ALONE, "Q1", "pass", ["device-unused"]),
    "a socketed relay with nothing hooked up": (
        'R1 = ControlRelay("R1").mount(RelaySocket())',
        "Q1",
        "pass",
        ["unconnected-pin"] * 4,
    ),
    "a contactor and its block with nothing hooked up": (
        CONTACTOR + '.mount(AuxBlock("AB1", aux="NO NC"))',
        "Q1",
        "pass",
        ["device-unused", "device-unused"],
    ),
}


@pytest.mark.parametrize("name", sorted(HOOKED_UP))
def test_an_idle_contact_needs_something_hooked_up(tmp_path: Path, name: str) -> None:
    device, motor, row, expected = HOOKED_UP[name]
    if "load(H1)" in row:
        row = row.replace("load(H1)", "load(H2)")
        device += '\n    H2 = ControlRelay("H2").spare("contact")'
    text = THREE.format(device=device, motor=motor, row=row)
    built = build_any(tmp_path, text)[1]
    assert [f.code for f in without_ratings(built.findings)] == expected


C1_PINS = ["1L1", "3L2", "5L3", "A1", "A2 (Return)", "13", "14"]
OL1_PINS = ["2T1", "4T2", "6T3", "95", "96", "97", "98"]


@pytest.mark.parametrize(
    ("motor", "row", "expected"),
    [
        ("Q1", "pass", [f"C1:{p}" for p in C1_PINS] + [f"OL1:{p}" for p in OL1_PINS]),
        ("Q1, C1", "load(C1)", [f"OL1:{p}" for p in OL1_PINS]),
    ],
    ids=["neither is hooked up", "only the contactor is hooked up"],
)
def test_an_overload_with_nothing_hooked_up_on_a_contactor_reports_each_pin(
    tmp_path: Path, motor: str, row: str, expected: list[str]
) -> None:
    device = CONTACTOR + '.mount(Overload("OL1"))'
    built = build_any(tmp_path, THREE.format(device=device, motor=motor, row=row))[1]
    found = [f.message for f in built.findings if f.code == "unconnected-pin"]
    assert sorted(found) == sorted(f"{pin} is unconnected" for pin in expected)


# ── Outputs that `unconnected-pin` covers ─────────────────────────────

OUTPUTS = """from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    {device}
    H1 = ControlRelay("H1").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        load(H1)
"""


@pytest.mark.parametrize(
    ("device", "outputs"),
    [
        (
            'PLC1 = C0_10DD2E_D("PLC1").pin("24vdc", P).pin("0V", N).spare("x[1..8]", "C1", "C2")',
            [f"PLC1:Y{n}" for n in range(1, 7)],
        ),
        ('PX1 = Sensor("PX1").pin("BN", P).pin("BU", N)', ["PX1:BK"]),
    ],
    ids=["a PLC", "a sensor"],
)
def test_an_output_with_no_wire_is_one_finding(
    tmp_path: Path, device: str, outputs: list[str]
) -> None:
    built = build_any(tmp_path, OUTPUTS.format(device=device))[1]
    open_pins = [f.message for f in built.findings if f.code == "unconnected-pin"]
    assert {f"{pin} is unconnected" for pin in outputs} <= set(open_pins)
    assert "contacts-unused" not in [f.code for f in built.findings]
