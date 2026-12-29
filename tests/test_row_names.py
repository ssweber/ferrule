"""A hint about the side of a contact works when it is typed back, whatever the row writes.

A row can name a contact with a variable, a helper, a lookup or an expression. The hint uses
those words only when they name the contact and nothing else. Otherwise it names the contact
from its device. Each test types the code of the hint in the row again. The build then has no
finding about that contact, and the wires of the row have the same pins and the same numbers as
the contact that the row meant.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_all

HEAD = """\
from types import SimpleNamespace
from ferrule import *
from ferrule.hardware.automationdirect import RS4N_DE
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    door = LimitSwitch("LS1")
    start = Pushbutton("PB1", contacts="NO")
    estop = EStop("ES1")
    relay = ControlRelay("K1", contacts="DPDT")
    mode = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")
    twice = Selector("SS2", positions="HAND OFF AUTO", contacts="HAND HAND")
    C1 = Contactor("C1", aux="NO NO").pin(Return, N)
    trip = Overload("OL1")
    R5, R6, R7, R8 = RS4N_DE("R5-8", relays="R5..R8").relays
    lamp = PilotLight("LT1").pin(Return, N)
off, doors, modes = None, {"door": door}, [mode]
lever, closed, five = mode.hand, estop.nc, door("5")
panel = SimpleNamespace(hand=mode.hand, door=door, five=door("5"), at_five=mode.hand("5"))
violet = {"color": "VIO"}
pole = lambda n: relay.contact[n]
pick = lambda word: getattr(mode, word)
hand = lambda: mode.hand
numbered = lambda contact: contact("5")
with Sheet("S"):
    with power(P):
"""
QUIET = {"unconnected-pin", "device-unused", "contacts-unused", "relay-unused", "rating-missing"}


def built_with(
    folder: Path, item: str
) -> tuple[list[tuple[str, str]], set[tuple[str | None, ...]]]:
    """Return the findings about the row of *item*, and the pins, number and color of its wires."""
    row = item if item.startswith(("load(", "with ")) else f"with wire({item}): load(lamp)"
    _, built = build_all(folder, f"{HEAD}        {row}\n")
    said = [
        (f.code, str(f.hint)) for f in built.findings if f.code not in QUIET and f.level != "info"
    ]
    return said, {(str(w.start), str(w.end), w.number, str(w.color)) for w in built.wires}


def codes_of(hint: str) -> list[str]:
    """Return each code that *hint* says to write."""
    words = re.sub(r"^(write|remove .* and write) ", "", hint)
    words = re.split(r" for its | for the |, or use ", words)[0]
    return re.split(r", or name an N[OC] contact: |, or | or ", words)


SIDES = ["door.no", "door.nc"]
FIFTH = ['door.no("5")', 'door.nc("5")']
NUMBERED = ['relay.contact["21..24"].no("5")', 'relay.contact["21..22"].nc("5")']


@pytest.mark.parametrize(
    ("item", "code", "meant"),
    [
        # contact-side
        ("door if door is not None else off", "contact-side", SIDES),
        ("(it := door)", "contact-side", SIDES),
        ("[door][0]", "contact-side", SIDES),
        ("{'a': door}.get('a')", "contact-side", SIDES),
        ("doors.get('door')", "contact-side", SIDES),
        ("next(iter([door]))", "contact-side", SIDES),
        ("doors['door']", "contact-side", SIDES),
        ("panel.door", "contact-side", SIDES),
        ('door("5")', "contact-side", FIFTH),
        ("five", "contact-side", FIFTH),
        ("panel.five", "contact-side", FIFTH),
        ("numbered(door)", "contact-side", FIFTH),
        ("door(**violet)", "contact-side", ["door.no(**violet)", "door.nc(**violet)"]),
        ("pole(2)", "contact-side", ["relay.contact[2].no", "relay.contact[2].nc"]),
        (
            'pole(2)("5")',
            "contact-side",
            ['relay.contact[2].no("5")', 'relay.contact[2].nc("5")'],
        ),
        ('relay.contact["21..24"]("5")', "contact-side", NUMBERED),
        # side-spelling
        ("~pole(2)", "side-spelling", ["relay.contact[2].nc"]),
        ("~(door if door is not None else off)", "side-spelling", ["door.nc"]),
        ('door("5").nc', "side-spelling", ['door.nc("5")']),
        ("five.nc", "side-spelling", ['door.nc("5")']),
        ('door("5").nc("6")', "side-spelling", ['door.nc("6")']),
        ('door("5").nc(color="VIO")', "side-spelling", ['door.nc("5", color="VIO")']),
        ('door.nc.nc("5")', "side-spelling", ['door.nc("5")']),
        ('door.nc.no("5")', "side-spelling", FIFTH),
        ("closed.nc", "side-spelling", ["estop.nc"]),
        ("~closed", "side-spelling", ["estop.nc"]),
        (
            'relay.contact["21..24"].nc.no',
            "side-spelling",
            ['relay.contact["21..24"].no', 'relay.contact["21..22"].nc'],
        ),
        # side-spelling on a selector switch
        ("pick('hand').nc", "side-spelling", ["mode.off_auto"]),
        ("getattr(mode, 'hand').nc", "side-spelling", ["mode.off_auto"]),
        ("hand().nc", "side-spelling", ["mode.off_auto"]),
        ("~hand()", "side-spelling", ["mode.off_auto"]),
        ("hand().no('5')", "side-spelling", ['mode.hand("5")']),
        ('lever("5").nc', "side-spelling", ['mode.off_auto("5")']),
        ('lever.nc("5")', "side-spelling", ['mode.off_auto("5")']),
        ("panel.hand.nc", "side-spelling", ["mode.off_auto"]),
        ("panel.at_five.nc", "side-spelling", ['mode.off_auto("5")']),
        ("modes[0].hand.nc", "side-spelling", ["mode.off_auto"]),
        ('modes[0].hand("5").nc', "side-spelling", ['mode.off_auto("5")']),
        (
            'twice.hand.nc("5")',
            "side-spelling",
            ['twice.off_auto[1]("5")', 'twice.off_auto[2]("5")'],
        ),
        # no-truth
        ("not pole(2)", "no-truth", ["relay.contact[2].nc"]),
        ('not pole(2)("5")', "no-truth", ['relay.contact[2].nc("5")']),
        ("not five", "no-truth", ['door.nc("5")']),
        ("not hand()", "no-truth", ["mode.off_auto"]),
        # no-nc and no-no
        ('relay.contact["21..24"].nc("5")', "no-nc", NUMBERED),
        ('relay.contact["21..22"]("5")', "no-no", NUMBERED[::-1]),
        ('numbered(start).nc("6")', "no-nc", ['start("6")']),
        ("~numbered(start)", "no-nc", ['start("5")']),
        ("estop", "no-no", ["estop.nc"]),
        ("(estop if door is not None else off)", "no-no", ["estop.nc"]),
        # unknown-part
        ('start.no("5")', "unknown-part", ['start("5")']),
        ('start("5").no', "unknown-part", ['start("5")']),
        ('start.contact("5").no', "unknown-part", ['start("5")']),
        ("R6.no", "unknown-part", ["R6"]),
        ('R6("5").no', "unknown-part", ['R6("5")']),
        ('R6.ch("5").no', "unknown-part", ['R6("5")']),
        ('C1.aux("5")[2]', "unknown-part", ['C1.aux[2]("5")']),
        ('relay.contact.nc[2]("5")', "unknown-part", ['relay.contact[2].nc("5")']),
        ('relay.nc.contact[2]("5")', "unknown-part", ['relay.contact[2].nc("5")']),
        ('pole(1).nc[2]("5")', "unknown-part", ['relay.contact[1].nc("5")']),
    ],
)
def test_the_hint_typed_back_is_the_contact_that_the_row_meant(
    tmp_path: Path, item: str, code: str, meant: list[str]
) -> None:
    said, _ = built_with(tmp_path, item)
    assert [found for found, _ in said] == [code]
    codes = codes_of(said[0][1])
    assert len(codes) == len(meant)
    for typed, right in zip(codes, meant, strict=True):
        again, wires = built_with(tmp_path, typed)
        assert again == [], typed
        assert wires == built_with(tmp_path, right)[1] != set(), typed


@pytest.mark.parametrize(
    "item", ["trip.no", 'trip("5").no', "trip.nc.no", "trip.no.nc", "~trip.no"]
)
def test_a_side_on_the_poles_of_an_overload_is_one_finding(tmp_path: Path, item: str) -> None:
    said, _ = built_with(tmp_path, item)
    side = "no" if item.endswith(".no") and item[0] != "~" else "nc"
    call = '("5")' if '"5"' in item else ""
    assert [code for code, _ in said] == [f"no-{side}"]
    assert said[0][1].endswith(f"or name an {side.upper()} contact: trip.trip.{side}{call}")
    assert built_with(tmp_path, f"trip.trip.{side}{call}")[0] == []


@pytest.mark.parametrize(
    ("item", "call"), [("door", ""), ("five", '("5")'), ("numbered(door)", '("5")')]
)
def test_a_contact_at_the_end_of_a_row_gets_a_hint_with_its_sides(
    tmp_path: Path, item: str, call: str
) -> None:
    said, _ = built_with(tmp_path, f"load({item})")
    ways = [f"with wire(door.{side}{call}): ..." for side in ("no", "nc")]
    assert said == [
        (
            "wrong-verb",
            f"put one of its sides in a wire() header, {' or '.join(ways)}, or end the row on "
            f"it with feed(door.no{call})",
        )
    ]
    for way in ways:
        assert built_with(tmp_path, way.replace("...", "load(lamp)"))[0] == []


def test_the_name_of_a_variable_is_never_part_of_a_contact(tmp_path: Path) -> None:
    # The variable has the name of the contact, and another object holds it.
    said, _ = built_with(tmp_path, "panel.hand.nc")
    assert said == [("side-spelling", "write mode.off_auto")]


def test_a_call_over_several_lines_keeps_the_name_of_the_row(tmp_path: Path) -> None:
    item = "doors['door'](\n            '5',\n            color='VIO',\n        )"
    said, _ = built_with(tmp_path, item)
    ((code, hint),) = said
    assert code == "contact-side"
    typed = codes_of(hint)
    assert [each.split("(")[0] for each in typed] == ["doors['door'].no", "doors['door'].nc"]
    for each, right in zip(typed, ("door.no", "door.nc"), strict=True):
        again, wires = built_with(tmp_path, each)
        assert again == []
        assert wires == built_with(tmp_path, f'{right}("5", color="VIO")')[1] != set()
