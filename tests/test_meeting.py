"""Several devices of one location that feed one screw of a device in another location.

Two contactors of the panel feed one motor in the field, with no overload after them. The build
joins the contactors with jumpers in the panel and runs one set of wires to the motor
(`ferrule.jumpers`). test_chain.py tests the wires of a `chain()`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest
from crossed import cross
from test_build import build_all
from test_resolve import reverse, shuffle

import ferrule
from ferrule import resolve as resolve_module
from ferrule.built import BuiltProject
from ferrule.grid.nets import check_pages
from ferrule.grid.page import draw, package
from ferrule.iolist import io_list
from ferrule.project import RecordedProject
from ferrule.svg import svg

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
from ferrule.parts import Pin
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
PANEL, FIELD = Location("Panel"), Location("Field")
"""
RAILS = {"L1", "L2", "L3", "P", "N", "PE"}

Wires = set[tuple[str, str]]


def drawing(panel: str, field: str, rows: str, types: str = "") -> str:
    """Return a drawing file with the devices *panel* and *field* in their locations."""

    def block(head: str, body: str) -> str:
        return head + "".join(f"    {line}\n" for line in body.splitlines())

    parts = (block("with PANEL:\n", panel), block("with FIELD:\n", field))
    return HEAD + types + "".join(parts) + block('with Sheet("S"):\n', rows)


def contactors(*tags: str) -> str:
    return "\n".join(f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags)


def relays(*tags: str) -> str:
    """Return relays whose contacts the rows use."""
    return "\n".join(f'{tag} = ControlRelay("{tag}").spare("coil")' for tag in tags)


def switches(*tags: str, options: str = "") -> str:
    return "\n".join(f'{tag} = LimitSwitch("{tag}"{options})' for tag in tags)


MOTOR = 'M1 = Motor("M1").pin(Earth, PE)'
LAMP = 'PL1 = PilotLight("PL1").pin(Return, N)'
COIL = 'R1 = ControlRelay("R1").pin(Return, N).spare("contact")'
STRIP = 'TB = Strip("TB", T=Terminals(3, wires=5))'
FORWARD = "with power(L1, L2, L3), wire(F.poles): load(M1)\n"
REVERSE = "with power(L3, L2, L1), wire(R.poles): load(M1)\n"
THIRD = "with power(L1, L2, L3), wire(S.poles): load(M1)\n"
ON_K1 = "with power(P), wire(K1): load(PL1)\n"
ON_K2 = "with power(P), wire(K2): load(PL1)\n"
POLES = (("2T1", "T1"), ("4T2", "T2"), ("6T3", "T3"))


def poles(*links: str) -> Wires:
    """Return the wires of all three phases for links such as "F>M1" and "R>F"."""
    found: Wires = set()
    for link in links:
        a, b = link.split(">")
        found |= {(f"{a}:{pole}", f"{b}:{lead if b == 'M1' else pole}") for pole, lead in POLES}
    return found


REVERSING = drawing(contactors("F", "R"), MOTOR, FORWARD + REVERSE)
FLOATS = drawing(
    COIL,
    switches("FS1", "FS2"),
    "with power(P), wire(FS1.no): load(R1)\nwith power(P), wire(FS2.no): load(R1)",
)
TWO_CONTACTS = drawing(relays("K1", "K2"), LAMP, ON_K1 + ON_K2)
# A relay contact whose output screw accepts one wire.
ONE_WIRE = '@dataclass(kw_only=True)\nclass OneWire(Pushbutton, contacts="NO"):\n    out = Pin("14", wires=1)\n'

# A relay whose contact accepts three wires on its output screw.
THREE_WIRES = (
    '@dataclass(kw_only=True)\nclass ThreeWires(ControlRelay):\n    out = Pin("14", wires=3)\n'
)
PL2 = LAMP.replace("PL1", "PL2")
# K2 feeds both lamps, so the contacts meet at two screws that share K2:14.
TWO_LAMPS = (
    "with power(P), wire(K1): load(PL1)\n"
    "with power(P), wire(K2):\n    load(PL1)\n    load(PL2)\n"
    "with power(P), wire(K3): load(PL2)\n"
)

# Each drawing whose devices meet, with its wires that have no rail at either end.
MEET: dict[str, tuple[str, Wires]] = {
    "two contactors": (REVERSING, poles("F>M1", "R>F")),
    "three contactors": (
        drawing(contactors("F", "R", "S"), MOTOR, FORWARD + REVERSE + THIRD),
        poles("F>M1", "R>F", "S>R"),
    ),
    "four contactors": (
        drawing(
            contactors("F", "R", "S", "T"),
            MOTOR,
            FORWARD + REVERSE + THIRD + THIRD.replace("S.", "T."),
        ),
        poles("F>M1", "R>F", "S>R", "T>S"),
    ),
    # The name order counts the numbers, so M2 comes before M10.
    "names with numbers": (
        drawing(
            contactors("K10", "K2"),
            MOTOR,
            FORWARD.replace("F.", "K10.") + REVERSE.replace("R.", "K2."),
        ),
        poles("K2>M1", "K10>K2"),
    ),
    "two contacts and a lamp": (TWO_CONTACTS, {("K1:14", "PL1:X1"), ("K2:14", "K1:14")}),
    "two contactors with an overload each": (
        drawing(
            contactors("F", "R")
            + "".join(f'\nO{n} = Overload("O{n}").spare("95", "96", "97", "98")' for n in (1, 2)),
            MOTOR,
            FORWARD.replace("F.poles", "F.poles, O1.poles")
            + REVERSE.replace("R.poles", "R.poles, O2.poles"),
        ),
        {("F:2T1", "O1:1L1"), ("F:4T2", "O1:3L2"), ("F:6T3", "O1:5L3")}
        | {("R:2T1", "O2:1L1"), ("R:4T2", "O2:3L2"), ("R:6T3", "O2:5L3")}
        | poles("O1>M1", "O2>O1"),
    ),
    "a soft starter and its bypass contactor": (
        drawing(
            contactors("F")
            + '\nS = SoftStarter("S").pin(Return, N).spare("ST", "Run").pin({"A1": P})',
            MOTOR,
            FORWARD + FORWARD.replace("F.", "S."),
        ),
        poles("F>M1", "S>F"),
    ),
    "two relays in sockets": (
        drawing(
            relays("K1", "K2").replace(").spare(", ").mount(RelaySocket()).spare("),
            LAMP,
            ON_K1 + ON_K2,
        ),
        {("K1:14", "PL1:X1"), ("K2:14", "K1:14")},
    ),
    # K1:14 feeds a coil in the panel too, so it is full. The jumper goes on from the coil.
    "a contact that feeds a coil too": (
        drawing(
            relays("K1", "K2") + "\n" + COIL,
            LAMP,
            "with power(P), wire(K1):\n    load(PL1)\n    load(R1)\n" + ON_K2,
        ),
        {("K1:14", "PL1:X1"), ("K1:14", "R1:A1"), ("K2:14", "R1:A1")},
    ),
    # K1:14 feeds another lamp in the field, so it has no room for a second jumper. It goes last,
    # and no jumper starts at the lamp.
    "a contact that feeds another lamp too": (
        drawing(
            relays("K1", "K2"),
            LAMP + "\n" + LAMP.replace("PL1", "PL2"),
            "with power(P), wire(K1):\n    load(PL1)\n    load(PL2)\n" + ON_K2,
        ),
        {("K2:14", "PL1:X1"), ("K1:14", "K2:14"), ("K1:14", "PL2:X1")},
    ),
    # One wire goes to each lamp, and K2:14 has a jumper to each of the other contacts.
    "a contact that feeds two lamps": (
        drawing(relays("K1", "K2", "K3"), LAMP + "\n" + PL2, TWO_LAMPS),
        {("K1:14", "PL1:X1"), ("K2:14", "K1:14"), ("K2:14", "K3:14"), ("K3:14", "PL2:X1")},
    ),
    "a contactor that feeds two motors": (
        drawing(
            contactors("F", "R", "S"),
            MOTOR + "\n" + MOTOR.replace("M1", "M2"),
            FORWARD
            + "with power(L1, L2, L3), wire(R.poles):\n    load(M1)\n    load(M2)\n"
            + THIRD.replace("M1", "M2"),
        ),
        poles("F>M1", "R>F", "R>S") | {(f"S:{pole}", f"M2:{lead}") for pole, lead in POLES},
    ),
    # Two branches of an Or feed the button, and the button feeds the coil. The Or joins the
    # branches one after the other, so one wire goes to the contacts.
    "two branches that end at a button": (
        drawing(
            relays("K1", "K2") + "\n" + COIL,
            switches("PB1"),
            "with power(P), wire(Or(PB1.no, K1, K2)): load(R1)",
        ),
        {("K1:14", "PB1:14"), ("K2:14", "K1:14"), ("PB1:14", "R1:A1")},
    ),
    # The Or joins D1 and D2 to K1:14 one after the other, so K1:14 has room for the jumper.
    "a contact with two more beside it in an Or": (
        drawing(
            'K1 = ThreeWires("K1").spare("coil")\nK2 = ThreeWires("K2").spare("coil")',
            LAMP + "\n" + relays("D1", "D2"),
            "with power(P), wire(Or(K1, D1, D2)): load(PL1)\n" + ON_K2,
            THREE_WIRES,
        ),
        {("K1:14", "PL1:X1"), ("K2:14", "K1:14"), ("D1:14", "K1:14"), ("D2:14", "D1:14")},
    ),
    # The lamp has a contact beside it in the field. That wire stays on the lamp.
    "a third contact beside the lamp": (
        drawing(
            relays("K1", "K2"),
            LAMP + "\n" + switches("LS1"),
            ON_K1 + ON_K2 + "with power(P), wire(LS1.no): load(PL1)",
        ),
        {("K1:14", "PL1:X1"), ("K2:14", "K1:14"), ("LS1:14", "PL1:X1")},
    ),
}

# Each drawing whose wires stay as the rows draw them.
STAY: dict[str, str] = {
    # Each switch on the machine has a cable of its own to the panel.
    "two floats and a relay": FLOATS,
    # Each fuse is on the machine, and it feeds no motor.
    "two fuses and a relay": drawing(
        COIL,
        'FU1 = Fuse("FU1")\nFU2 = Fuse("FU2")',
        "with power(P), wire(FU1): load(R1)\nwith power(P), wire(FU2): load(R1)",
    ),
    # Each disconnect is on the machine, and a power supply is no motor.
    "two disconnects and a power supply": drawing(
        'PWS1 = PowerSupply("PWS1", phases=3).spare("+", "-").pin(Earth, PE)',
        'DS1 = Disconnect("DS1")\nDS2 = Disconnect("DS2")',
        "with power(L1, L2, L3), wire(DS1.poles): load(PWS1)\n"
        "with power(L1, L2, L3), wire(DS2.poles): load(PWS1)",
    ),
    # The motor moves its speed switch, and the motor is on the machine.
    "two speed switches and a relay": drawing(
        COIL,
        "\n".join(
            f'M{n} = Motor("M{n}", speed_switch="NO").pin(Earth, PE).spare("windings")'
            for n in (1, 2)
        ),
        "with power(P), wire(M1.speed): load(R1)\nwith power(P), wire(M2.speed): load(R1)",
    ),
    # The second row asks for the same wire and names its screw. The wire stays in either order.
    "a second row that names the screw": drawing(
        relays("K1", "K2"), LAMP, ON_K1 + ON_K2 + 'with power(K2["14"]): load(PL1)\n'
    ),
    # A button in the panel beside a relay: only one of the two is moved by a coil.
    "a contact and a button": drawing(
        relays("K1") + "\n" + switches("PB1"),
        LAMP,
        ON_K1 + "with power(P), wire(PB1.no): load(PL1)",
    ),
    "two contacts and a terminal": drawing(
        relays("K1", "K2") + "\n" + STRIP,
        LAMP,
        (ON_K1 + ON_K2).replace("load(PL1)", "feed(TB[1])") + "with power(TB[1]): load(PL1)",
    ),
    "an overload between": drawing(
        contactors("F", "R") + '\nOL = Overload("OL").spare("95", "96", "97", "98")',
        MOTOR,
        (FORWARD + REVERSE).replace("load(M1)", "feed(OL.poles)")
        + "with power(OL.poles): load(M1)",
    ),
    "all in one location": drawing(contactors("F", "R") + "\n" + MOTOR, "pass", FORWARD + REVERSE),
    "one contact and a contact beside the lamp": drawing(
        relays("K1"),
        LAMP + "\n" + switches("LS1"),
        ON_K1 + "with power(P), wire(LS1.no): load(PL1)",
    ),
    # The row names the screw R:2T1, so its wire stays there.
    "a screw that a row names": drawing(
        contactors("F", "R"),
        MOTOR,
        FORWARD
        + "with power(L3, L2, L1): feed(R.poles)\n"
        + 'with power(R["2T1"], R["4T2"], R["6T3"]): load(M1)',
    ),
    "factory leads": drawing(
        COIL,
        switches("FS1", "FS2", options=', leads={"14": "BLK"}'),
        "with power(P), wire(FS1.no): load(R1)\nwith power(P), wire(FS2.no): load(R1)",
    ),
    "two floats and a terminal": drawing(
        COIL + "\n" + STRIP,
        switches("FS1", "FS2"),
        "with power(P), wire(FS1.no): feed(TB[1])\nwith power(P), wire(FS2.no): feed(TB[1])\n"
        "with power(TB[1]): load(R1)",
    ),
    # No contact has room for a jumper.
    "screws with no room": drawing(
        'K1 = OneWire("K1")\nK2 = OneWire("K2")', LAMP, ON_K1 + ON_K2, ONE_WIRE
    ),
    # Each contact feeds both lamps, so each screw already has two wires.
    "two lamps on two contacts": drawing(
        relays("K1", "K2"),
        LAMP + "\n" + PL2,
        "".join(f"with power(P), wire(K{n}):\n    load(PL1)\n    load(PL2)\n" for n in (1, 2)),
    ),
    # Each screw has room, and the two contacts are joined at the other lamp already. So no two
    # jumpers join K1:14 and K2:14.
    "two lamps on two contacts with room": drawing(
        'K1 = FourWires("K1").spare("coil")\nK2 = FourWires("K2").spare("coil")',
        LAMP + "\n" + PL2,
        "".join(f"with power(P), wire(K{n}):\n    load(PL1)\n    load(PL2)\n" for n in (1, 2)),
        THREE_WIRES.replace("ThreeWires", "FourWires").replace("wires=3", "wires=4"),
    ),
    # K1 and K2 meet at the lamp, and D1 and D2 meet at K1:14. The jumpers of both would move the
    # wire between K1:14 and the lamp.
    "two meetings that would move one wire": drawing(
        'K1 = ThreeWires("K1").spare("coil")\nK2 = ThreeWires("K2").spare("coil")',
        LAMP + "\n" + relays("D1", "D2"),
        "with power(P), wire(Or(K1, D1)) as A: load(PL1)\n"
        "with power(P), wire(Or(A, D2)): load(PL1)\n" + ON_K2,
        THREE_WIRES,
    ),
    # One screw feeds two devices. No two devices meet at a screw.
    "one switch and two relays": drawing(
        COIL + "\n" + COIL.replace("R1", "R2"),
        switches("LS1"),
        "with power(P), wire(LS1.no):\n    load(R1)\n    load(R2)",
    ),
}


def on_screws(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the start and the end of each wire that has no rail at either end."""
    ends = [(str(w.start), str(w.end)) for w in built.wires]
    return [each for each in ends if not RAILS & set(each)]


def codes(built: BuiltProject) -> list[str]:
    """Return the code and the text of each finding but `jumpered`, sorted."""
    return sorted(f"{f.code}: {f.message}" for f in built.findings if f.code != "jumpered")


def unjoined(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the build keep every wire where the rows draw it."""
    monkeypatch.setattr(resolve_module, "join", lambda model: None)


def built_of(tmp_path: Path, text: str) -> BuiltProject:
    return build_all(tmp_path, text)[1]


@pytest.mark.parametrize("name", MEET)
def test_devices_that_meet_are_joined_in_their_own_location(tmp_path: Path, name: str) -> None:
    text, wires = MEET[name]
    built = built_of(tmp_path, text)
    found = on_screws(built)
    assert set(found) == wires
    assert len(found) == len(wires)
    assert [f for f in built.findings if f.level == "error" or f.code == "screw-full"] == []


@pytest.mark.parametrize("name", STAY)
def test_other_wires_stay_as_the_rows_draw_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    built = built_of(tmp_path, STAY[name])
    assert [f for f in built.findings if f.level == "error"] == []
    assert not any(w.joined for w in built.wires)
    unjoined(monkeypatch)
    assert built.wires == built_of(tmp_path, STAY[name]).wires


ORDERS: dict[str, Callable[[RecordedProject], RecordedProject]] = {
    "reversed": reverse,
    "shuffled": lambda project: shuffle(project, 1),
    "shuffled again": lambda project: shuffle(project, 2),
}


@pytest.mark.parametrize(
    ("text", "order"),
    cross({name: text for name, (text, _) in MEET.items()} | STAY, ORDERS),
)
def test_the_order_of_the_rows_changes_no_jumper(
    tmp_path: Path, text: str, order: Callable[[RecordedProject], RecordedProject]
) -> None:
    path, forward = build_all(tmp_path, text)
    other = ferrule.build(order(ferrule.record(path)))
    assert sorted(on_screws(other)) == sorted(on_screws(forward))
    said = [
        sorted(f.message for f in each.findings if f.code == "jumpered")
        for each in (other, forward)
    ]
    assert said[0] == said[1]


def ink(text: str) -> list[str]:
    """Return what the SVG *text* prints, each line and text of it, without the groups that hold them."""
    lines = (line.strip() for line in text.splitlines())
    return sorted(line for line in lines if not line.startswith(("<g", "</g")))


@pytest.mark.parametrize("name", MEET)
def test_the_points_the_numbers_and_the_pages_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    built = built_of(tmp_path, MEET[name][0])
    pages = package(built)
    assert [f for f in pages.findings if f.code in ("page-mismatch", "wire-not-drawn")] == []
    for sheet in built.sheets:
        grids = [p.placed.grid for p in pages.pages if p.number == sheet.number]
        assert check_pages(grids, built, sheet) == []
    unjoined(monkeypatch)
    plain = built_of(tmp_path, MEET[name][0])
    assert built.points == plain.points
    assert [(w.id, w.number, w.point, w.kind, w.color, w.line) for w in built.wires] == [
        (w.id, w.number, w.point, w.kind, w.color, w.line) for w in plain.wires
    ]
    others = package(plain).pages
    # In this drawing the jumper decides which wire a shared line belongs to, so the groups of
    # the SVG differ. The lines and the texts are the same.
    same = ink if name == "names with numbers" else str
    assert [same(svg(draw(built, page))) for page in pages.pages] == [
        same(svg(draw(plain, page))) for page in others
    ]
    # The warnings of the drawing stay too, such as that both contactors must never be on. Only
    # a full screw loses its warning.
    kept = [text for text in codes(plain) if not text.startswith("screw-full")]
    assert codes(built) == kept


def test_the_finding_says_how_to_give_a_device_its_own_wire(tmp_path: Path) -> None:
    built = built_of(tmp_path, REVERSING)
    found = [f for f in built.findings if f.code == "jumpered"]
    assert [(f.level, f.problem) for f in found] == [
        ("info", "The build joins F:2T1 and R:2T1 with jumpers, so one wire goes out to M1:T1."),
        ("info", "The build joins F:4T2 and R:4T2 with jumpers, so one wire goes out to M1:T2."),
        ("info", "The build joins F:6T3 and R:6T3 with jumpers, so one wire goes out to M1:T3."),
    ]
    assert found[0].hint == (
        "to give a device a wire of its own, start that wire at the device's screw, such as with "
        'power(R["2T1"])'
    )


def test_a_contactor_that_leaves_a_locked_meeting(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, MEET["three contactors"][0])
    ferrule.write_lock(built)
    text = drawing(contactors("F", "S"), MOTOR, THIRD + FORWARD)
    again = built_of(tmp_path, text)
    assert set(on_screws(again)) == poles("F>M1", "S>F")
    kept = again.lock_read.keys() & again.lock_wires.keys()
    assert "F:2T1 > M1:T1" in kept
    assert all(again.lock_read[line] == again.lock_wires[line] for line in kept)


# ── beside a full screw and a `chain()` ─────────────────────────────────

# K1:14 feeds three lamps, so it is full. K2 feeds the first lamp too, so the contacts meet there.
FULL = drawing(
    relays("K1", "K2"),
    "\n".join(LAMP.replace("PL1", f"PL{n}") for n in (1, 2, 3)),
    "with power(P), wire(K1):\n    load(PL1)\n    load(PL2)\n    load(PL3)\n" + ON_K2,
)


@pytest.mark.parametrize("block", ["", ", chain()"])
def test_a_screw_with_no_room_for_a_jumper_keeps_its_wires(tmp_path: Path, block: str) -> None:
    text = FULL.replace("wire(K1):", f"wire(K1){block}:")
    built = built_of(tmp_path, text)
    lamps = ("K1:14", "PL1:X1", "PL2:X1", "PL3:X1")
    first = pairwise(lamps) if block else ((lamps[0], lamp) for lamp in lamps[1:])
    assert set(on_screws(built)) == {*first, ("K2:14", "PL1:X1")}
    assert not any(w.joined for w in built.wires)


def test_a_chain_of_one_row_changes_no_wire(tmp_path: Path) -> None:
    text = re.sub(r"wire\((K\d)\):", r"wire(\1), chain():", TWO_CONTACTS)
    assert text.count("chain()") == 2
    plain, built = (on_screws(built_of(tmp_path, each)) for each in (TWO_CONTACTS, text))
    assert built == plain


def lit(*tags: str) -> str:
    """Return a drawing in which the contact of each relay of *tags* feeds one lamp on the door."""
    rows = "".join(f"with power(P), wire({tag}): load(PL1)\n" for tag in tags)
    return drawing(relays(*tags), LAMP, rows)


def test_a_device_that_comes_to_a_locked_meeting_goes_last(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, lit("K5", "K7"))
    ferrule.write_lock(built)
    locked = {("K5:14", "PL1:X1"), ("K7:14", "K5:14")}
    assert set(on_screws(built)) == locked
    again = built_of(tmp_path, lit("K2", "K5", "K7"))
    assert set(on_screws(again)) == locked | {("K2:14", "K7:14")}
    assert all("Take out" not in f.message for f in again.findings)


# ── the lists ───────────────────────────────────────────────────────────


def test_the_io_list_names_each_contact_that_feeds_a_channel(tmp_path: Path) -> None:
    """The input has one wire, and the I/O list still names both relays."""
    plc = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2"): P, Earth: PE})'
    )
    rows = "".join(f"with power(P), wire(K{n}): sense(PLC1.x[1])\n" for n in (1, 2))
    built = built_of(tmp_path, drawing(plc, relays("K1", "K2"), rows))
    assert {pair for pair in on_screws(built) if "PLC1:X1" in pair} == {("K1:14", "PLC1:X1")}
    row = next(row for row in io_list(built) if row[1] == "x[1]")
    assert row[6] == "K1, K2"
