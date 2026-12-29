"""A row names the side of a contact that has both, with `.no` or `.nc`.

The plain name of such a contact leaves open which screw the wire lands on, so it is the finding
`contact-side`. The hint gives both spellings as the user would type them, and the row goes on as
if it said `.no`. A contact with one side keeps its plain name, and so does a selector's.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import package
from ferrule.grid.text import dump
from ferrule.hardware.generic import (
    ControlRelay,
    FloatSwitch,
    Overload,
    Pushbutton,
    Selector,
)
from ferrule.style import PRESETS

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import RS4N_DE
from ferrule.hardware.generic import *
from ferrule.parts import Contact

class OneSide(LimitSwitch):
    contact = Contact(no=("13", "14"), symbol="limit_switch")

P, N = Rail.supply("24V", "0V", volts="24vdc")
MAIN = Location("Main")
with MAIN:
    R1 = ControlRelay("R1", contacts="SPDT").pin(Return, N)
    relay = ControlRelay("CR4", contacts="DPDT").pin(Return, N)
    mixed = ControlRelay("R5", contacts="SPDT NC").pin(Return, N)
    OL1 = Overload("OL1")
    FS1 = FloatSwitch("FS1")
    LS7, LS8, LS9 = OneSide("LS7"), HeldLimitSwitch("LS8"), LimitSwitch("LS9")
    start = Pushbutton("PB2", contacts="NO")
    K1 = Contactor("K1", aux="NO NC NC").pin(Return, N)
    mode = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")
    one = Selector("SS2", positions="OFF ON", contacts="ON")
    R6, R7 = RS4N_DE("R6-9", relays="R6..R9").relays[:2]
    H1 = PilotLight("LT1").pin(Return, N)
with Sheet("S"):
    with power(P):
"""
ROW = "        with wire({}): load(H1)\n"
IDLE = {"unconnected-pin", "device-unused", "contacts-unused", "relay-unused"}
MESSAGE = "a contact with an NO and an NC side, and the row names neither"


def found(folder: Path, rows: str) -> tuple[list[tuple[str, str, str, str]], BuiltProject]:
    """Build *rows* and return the code, message, hint and caret of each finding on them."""
    _, built = build_all(folder, HEAD + rows)
    said = [
        (f.code, f.message, str(f.hint), caret_text(f))
        for f in built.findings
        if f.level != "info" and f.code not in IDLE
    ]
    return said, built


def ends(built: BuiltProject) -> set[tuple[str, str, str | None]]:
    """Return the two ends and the number of each wire."""
    return {(str(w.start), str(w.end), w.number) for w in built.wires}


# ── the plain name of a contact with both sides ─────────────────────────


BOTH = [
    ("R1", "R1.no", "R1.nc"),
    ('R1("3")', 'R1.no("3")', 'R1.nc("3")'),
    ('R1.contact("3")', 'R1.contact.no("3")', 'R1.contact.nc("3")'),
    ('relay.contact[2]("3")', 'relay.contact[2].no("3")', 'relay.contact[2].nc("3")'),
    ('relay.contact["11..14"]', 'relay.contact["11..14"].no', 'relay.contact["11..12"].nc'),
    ("mixed", "mixed.contact[1].no", "mixed.contact[1].nc"),
    ('OL1.trip("7")', 'OL1.trip.no("7")', 'OL1.trip.nc("7")'),
    ("FS1", "FS1.no", "FS1.nc"),
    ("LS9", "LS9.no", "LS9.nc"),
]


@pytest.mark.parametrize(("item", "no", "nc"), BOTH)
def test_a_plain_name_is_one_finding_with_both_spellings(
    tmp_path: Path, item: str, no: str, nc: str
) -> None:
    said, built = found(tmp_path, ROW.format(item))
    assert said == [("contact-side", MESSAGE, f"write {no} or {nc}", item)]
    # The row goes on as if it said `.no`.
    clean, as_no = found(tmp_path, ROW.format(no))
    assert clean == []
    assert ends(built) == ends(as_no)
    # Each spelling of the hint builds, and the other one lands on another screw.
    clean, as_nc = found(tmp_path, ROW.format(nc))
    assert clean == []
    assert ends(as_nc) != ends(as_no)


def test_the_name_in_a_variable_is_the_name_in_the_hint(tmp_path: Path) -> None:
    said, _ = found(
        tmp_path, '        side = relay.contact[1]\n        with wire(side("5")): load(H1)\n'
    )
    assert said == [("contact-side", MESSAGE, 'write side.no("5") or side.nc("5")', 'side("5")')]


def test_each_name_in_a_row_and_in_a_group_has_its_own_finding(tmp_path: Path) -> None:
    said, _ = found(tmp_path, ROW.format("FS1, Or(R1, OL1.trip.nc)"))
    assert {(code, caret) for code, _, _, caret in said} == {
        ("contact-side", "FS1"),
        ("contact-side", "R1"),
    }
    assert len(said) == 2


@pytest.mark.parametrize("second", ["R1.no", "R1.nc", "R1"])
def test_a_plain_name_beside_another_row_gives_no_second_finding(
    tmp_path: Path, second: str
) -> None:
    # Until the row says its side, the build can't know that two rows use one side.
    said, _ = found(tmp_path, ROW.format("R1") + ROW.format(second).replace("H1", "K1"))
    assert {code for code, *_ in said} == {"contact-side"}
    assert len(said) == (2 if second == "R1" else 1)


def test_a_plain_name_where_a_row_starts_or_ends_is_one_finding(tmp_path: Path) -> None:
    for feed, start in (("R1.contact", "R1.nc"), ("R1.contact.nc", "R1")):
        rows = f"        with wire(start): feed({feed})\n    with power({start}): load(H1)\n"
        said, _ = found(tmp_path, rows)
        assert [code for code, *_ in said] == ["contact-side"], feed


def test_a_contact_in_a_pin_names_its_side(tmp_path: Path) -> None:
    rows = "        with wire(start): load(LAMP)\n"
    declared = '    LAMP = PilotLight("LT2").pin(Return, And({}, N))\nwith Sheet("S"):\n'
    for item, codes in (("R1", ["contact-side"]), ("R1.no", []), ("R1.nc", [])):
        text = HEAD.replace('with Sheet("S"):\n', declared.format(item)) + rows
        _, built = build_all(tmp_path, text)
        said = [f for f in built.findings if f.level != "info" and f.code not in IDLE]
        assert [f.code for f in said] == codes, item
        assert [str(f.hint) for f in said] == ["write R1.no or R1.nc"] * len(codes)


# ── the order of `.no`, as of `.nc` ─────────────────────────────────────


@pytest.mark.parametrize(
    ("item", "code", "message", "hint"),
    [
        ('R1("3").no', "side-spelling", ".no after the wire number", 'write R1.no("3")'),
        ("R1.no.no", "side-spelling", ".no twice", "write R1.no"),
        ("R1.no.nc", "side-spelling", ".nc after .no", "write R1.nc or R1.no"),
        ("R1.nc.no", "side-spelling", ".no after .nc", "write R1.no or R1.nc"),
        (
            'relay.contact.no[2]("3")',
            "unknown-part",
            ".no on CR4.contact, which is a family and not one part",
            'write relay.contact[2].no("3")',
        ),
        ("R1.no.contact", "unknown-part", "R1.no has no part 'contact'", "write R1.contact.no"),
        (
            "TB[1].no",
            "nc-point",
            "TB[1] is a terminal, not a contact",
            "remove .no and write TB[1]",
        ),
    ],
)
def test_no_in_the_wrong_place_is_one_finding(
    tmp_path: Path, item: str, code: str, message: str, hint: str
) -> None:
    strip = '    TB = Strip("TB", T=Terminals(2))\nwith Sheet("S"):\n'
    _, built = build_all(tmp_path, HEAD.replace('with Sheet("S"):\n', strip) + ROW.format(item))
    said = [f for f in built.findings if f.level != "info" and f.code not in IDLE]
    assert [(f.code, str(f.hint)) for f in said] == [(code, hint)]
    assert said[0].message == message


# ── a contact with one side ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "item", ["start", "K1.aux[1]", "K1.aux[2].nc", "mixed.contact[2].nc", "R6"]
)
def test_a_contact_with_one_side_keeps_its_name(tmp_path: Path, item: str) -> None:
    # K1 has separate NO and NC contacts. R6 is a relay of a module with an NO contact of its own.
    assert found(tmp_path, ROW.format(item))[0] == []


@pytest.mark.parametrize(
    ("item", "hint"),
    [
        ("start.no", "write start for the normally open contact"),
        ("K1.aux.no", "write K1.aux for the normally open contact"),
        ("R6.no", "write R6 for the normally open contact"),
        (
            "mixed.contact[2].no",
            "R5.contact[2] has no normally open side; use a contact with an NO side",
        ),
    ],
)
def test_no_on_a_contact_with_one_side_is_a_finding(tmp_path: Path, item: str, hint: str) -> None:
    said, _ = found(tmp_path, ROW.format(item))
    assert [(code, text) for code, _, text, _ in said] == [("unknown-part", hint)]


# ── a selector ──────────────────────────────────────────────────────────


def test_a_contact_of_a_selector_has_the_name_of_its_positions(tmp_path: Path) -> None:
    # The name says when the contact is closed, so it takes no side (`tests/test_selectors.py`).
    for item in ("mode.hand", "mode.off_auto", 'mode.auto("4")', "one", "one.on", "one.off"):
        assert found(tmp_path, ROW.format(item))[0] == [], item


# ── what names a contact and no side ────────────────────────────────────


def test_a_spare_and_a_pin_by_terminal_name_no_side(tmp_path: Path) -> None:
    declared = (
        '    R2 = ControlRelay("R2", contacts="DPDT").pin(Return, N).spare("contact[1]")\n'
        '    R2.pin("21", P).spare("22", "24")\nwith Sheet("S"):\n'
    )
    text = HEAD.replace('with Sheet("S"):\n', declared) + "        load(R2)\n" + ROW.format("start")
    _, built = build_all(tmp_path, text)
    assert [f for f in built.findings if "R2" in f.message or f.code == "contact-side"] == []


def test_a_side_that_no_row_uses_gives_no_finding(tmp_path: Path) -> None:
    for item in ("LS9.no", "LS9.nc", "LS8.no", "LS8.nc", "FS1.no", "R1.nc"):
        _, built = build_all(tmp_path, HEAD + ROW.format(item))
        tag = item.split(".")[0]
        about = [f.message for f in built.findings if f.message.startswith((f"{tag}:", f"{tag}."))]
        assert [m for m in about if "contact" in m or not m.startswith(f"{tag}:A")] == [], item


@pytest.mark.parametrize(
    ("wired", "open_pins"),
    [
        ('LS9.pin("13", P).pin("14", H1["X1"])', []),
        ('LS9.pin("21", P).pin("22", H1["X1"])', []),
        ('LS9.pin("13", P)', ["LS9:14"]),
        ('FS1.pin("1", P).pin("4", H1["X1"])', []),
        # Both sides have a wire, so each one needs its other wire too.
        ('LS9.pin("13", P).pin("22", H1["X1"])', ["LS9:14", "LS9:21"]),
        # The common alone doesn't say which side the drawing uses.
        ('FS1.pin("1", P)', ["FS1:4", "FS1:2"]),
    ],
)
def test_a_side_that_no_pin_call_wires_gives_no_finding(
    tmp_path: Path, wired: str, open_pins: list[str]
) -> None:
    _, built = build_all(tmp_path, f"{HEAD}        load(H1)\n{wired}\n")
    said = [f.message.split()[0] for f in built.findings if f.code == "unconnected-pin"]
    assert [pin for pin in said if pin.startswith(("LS9:", "FS1:"))] == open_pins


@pytest.mark.parametrize(
    ("declared", "row", "open_pins", "spares"),
    [
        # A row uses one side, and a wire on the other side needs its other end.
        ('LS9.pin("13", P)', "LS9.nc", "LS9:14", ""),
        ('LS9.pin("21", P)', "LS9.no", "LS9:22", ""),
        ('LS9.pin("13", P).spare("14")', "LS9.nc", "", "LS9:14"),
        ("", "LS9.nc", "", "LS9:13 LS9:14"),
        ("", "LS9.no", "", "LS9:21 LS9:22"),
        ('mode.pin("11", P)', "mode.hand", "SS1:12", "SS1:21 SS1:22 SS1:23 SS1:24"),
        # The common is on both sides, so its wire is none of the other side.
        ('FS1.pin("1", P)', "FS1.no", "", "FS1:2"),
        ('FS1.pin("2", H1["X1"])', "FS1.no", "", ""),
        # `.spare()` on one side of a contact that nothing uses covers the other side of a
        # selector switch only. On a limit switch, the author meant to use the other side.
        ('mode.spare("hand", "auto")', "start", "", "SS1:11 SS1:12 SS1:21 SS1:22"),
        ('one.spare("on")', "start", "", "SS2:11 SS2:12 SS2:13 SS2:14"),
        ('LS9.spare("13", "14")', "start", "LS9:21 LS9:22", "LS9:13 LS9:14"),
        ('LS9.spare("21", "22")', "start", "LS9:13 LS9:14", "LS9:21 LS9:22"),
        ('FS1.spare("1", "2")', "start", "FS1:4", "FS1:1 FS1:2"),
        ('LS9.spare("13")', "start", "LS9:14 LS9:21 LS9:22", "LS9:13"),
        # A changeover contact with a wire on its common can use either side.
        ('FS1.pin("1", P).spare("4")', "start", "FS1:2", "FS1:4"),
        ('FS1.spare("4")', "start", "FS1:1 FS1:2", "FS1:4"),
    ],
)
def test_a_side_needs_all_its_wires_when_it_has_one(
    tmp_path: Path, declared: str, row: str, open_pins: str, spares: str
) -> None:
    _, built = build_all(tmp_path, f"{HEAD}{ROW.format(row)}{declared}\n")
    tags = ("LS9:", "FS1:", "SS1:", "SS2:")
    said = [f.message.split()[0] for f in built.findings if f.code == "unconnected-pin"]
    assert sorted(pin for pin in said if pin.startswith(tags)) == open_pins.split()
    left = {str(pin) for pin in built.spares}
    assert left >= {*spares.split()}
    assert not left & {*open_pins.split()}


SOCKET = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    relay = ADC_782_2C_24D("CR1").pin(Return, N)
    socket = ADC_782_2C_SKT("SK1")
    relay.mount(socket)
    H1 = PilotLight("LT1").pin(Return, N)
with Sheet("S"):
    with power(P):
        load(relay)
        load(H1)
"""


@pytest.mark.parametrize("on", ["relay", "socket"])
@pytest.mark.parametrize(
    ("pins", "open_pins"),
    [
        ('.pin("11", P).pin("14", H1["X1"])', []),
        ('.pin("11", P).pin("12", H1["X1"])', []),
        ('.pin("14", H1["X1"])', ["11"]),
        ('.pin("11", P)', ["12", "14"]),
    ],
)
def test_a_wire_on_the_socket_is_a_wire_on_the_relay(
    tmp_path: Path, on: str, pins: str, open_pins: list[str]
) -> None:
    _, built = build_all(tmp_path, f"{SOCKET}{on}{pins}\n")
    said = [f.message.split()[0] for f in built.findings if f.code == "unconnected-pin"]
    assert sorted(pin.partition(":")[2] for pin in said) == open_pins


def test_a_feed_on_the_wrong_side_is_one_finding(tmp_path: Path) -> None:
    for fed, started in (("LS9.no", "LS9.nc"), ("mode.hand", "mode.off_auto")):
        rows = f"        feed({fed})\n    with power({started}): load(H1)\n"
        _, built = build_all(tmp_path, HEAD + rows)
        said = [f for f in built.findings if f.message.startswith(("LS9", "SS1:"))]
        assert said == [], fed
        assert [f.code for f in built.findings].count("not-fed") == 1


# ── the stock limit switch ──────────────────────────────────────────────


def test_a_switch_of_your_own_with_one_side_keeps_its_plain_name(tmp_path: Path) -> None:
    said, built = found(tmp_path, ROW.format('LS7("3")'))
    assert said == []
    assert {str(w.end) for w in built.wires} >= {"LS7:13"}


@pytest.mark.parametrize("side", ["no", "nc"])
@pytest.mark.parametrize("tie", ["Joins", "Jumper"])
def test_a_pin_that_the_device_joins_to_the_other_side_is_a_common(
    tmp_path: Path, tie: str, side: str
) -> None:
    text = f"""from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, {tie}
class Micro(Device):
    contact = Contact(no=("13", "14"), nc=("21", "22"), symbol="limit_switch")
    com = {tie}("13", "21")
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1, R1 = Micro("LS1"), ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.{side}): load(R1)
"""
    _, built = build_all(tmp_path, text)
    assert [f.message for f in built.findings if f.level != "info"] == []


@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("tag", ["LS8", "LS9"])
@pytest.mark.parametrize(("side", "pins"), [("no", ["13", "14"]), ("nc", ["21", "22"])])
def test_the_page_draws_each_side_of_a_limit_switch(
    tmp_path: Path, tag: str, side: str, pins: list[str], way: str
) -> None:
    said, built = found(tmp_path, ROW.format(f"{tag}.{side}"))
    assert said == []
    result = package(built, PRESETS[way])
    assert result.findings == ()
    grid = result.pages[0].placed.grid
    (glyph,) = [each for each in grid.glyphs if each.device == tag]
    symbol = "limit_switch_held" if tag == "LS8" else "limit_switch"
    assert (glyph.symbol, glyph.nc) == (symbol, side == "nc")
    printed = {text.text for put in result.pages[0].placed.puts for text in put.texts}
    assert printed >= {tag, *pins}


# ── what prints a contact back ──────────────────────────────────────────


def test_the_repr_and_the_printout_name_the_side(capsys: pytest.CaptureFixture[str]) -> None:
    with ferrule.Location("Main"):
        relay = ControlRelay("CR1", contacts="DPDT")
        level = FloatSwitch("FS1")
        trip = Overload("OL1").trip
        start = Pushbutton("PB1", contacts="NO NC")
        mode = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")
    assert repr(relay.contact[2].no("3")) == '<CR1.contact[2].no("3")>'
    assert repr(trip.no) == "<OL1.trip.no>"
    names = {}
    for device in (relay, level, start, mode):
        print(device)
        names[device.tag] = [line.split()[-1] for line in capsys.readouterr().out.splitlines()[1:]]
    assert names == {
        "CR1": [
            "load(CR1)",
            *("CR1.contact[1].no", "CR1.contact[1].nc"),
            *("CR1.contact[2].no", "CR1.contact[2].nc"),
        ],
        "FS1": ["FS1.no", "FS1.nc"],
        "PB1": ["PB1", "PB1.nc"],
        "SS1": ["SS1.hand", "SS1.off_auto", "SS1.auto", "SS1.hand_off"],
    }


def test_the_text_of_a_page_names_the_side(tmp_path: Path) -> None:
    for item, name in (
        ("R1.no", "R1.no"),
        ("R1.nc", "R1.nc"),
        ("start", "PB2"),
        ("mode.hand", "SS1"),
    ):
        _, built = found(tmp_path, ROW.format(item))
        page = package(built, PRESETS["us"]).pages[0]
        assert f"-{name}[" in dump(page.placed.grid), item
