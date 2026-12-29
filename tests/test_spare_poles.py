"""A row passes its lines through the poles of a part that `.spare()` leaves in use.

`Disconnect("K1").spare("3..6")` is a three-pole switch with one pole in
use. Each drawing of `DRAWINGS` builds with no error, and the pages of each
style draw it with no fault.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import test_shapes as shapes
from test_build import build_text, caret_text, found
from test_resolve import reverse
from texts import printed
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.coils import Coils
from ferrule.grid.page import package
from ferrule.style import PRESETS

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Pin, Through
P, N = Rail.supply("P", neutral="N", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
"""
LAMP = 'H1 = PilotLight("H1")'
TRANSFORMER = 'T1 = Transformer("T1", primary="480vac", secondary="24vac").spare("X1", "X2")'
LAST_TWO = '.spare("3L2", "4T2", "5L3", "6T3")'
IN_ROW = "    with power(P, ret=N):\n        with wire(K1): load(H1)\n"
TWO_LINES = "    with power(L1, L2):\n        with wire(K1): load(T1)\n"
MOTOR_ROW = "    with power(L1, L2, L3):\n        with wire(K1): load(M1)\n"


def drawing(devices: str, rows: str) -> str:
    """Return a drawing with *devices*, one on each line, in one location and *rows* on one sheet."""
    declared = "".join(f"    {line}\n" for line in devices.splitlines())
    return f'{HEAD}with Location("Main"):\n{declared}with Sheet("S"):\n{rows}'


def one_pole(switch: str) -> str:
    """Return a drawing whose one row passes *switch* and lights a lamp."""
    return drawing(f"K1 = {switch}\n{LAMP}", IN_ROW)


def two_poles(spare: str) -> str:
    """Return a drawing whose row of two lines passes K1, with the pins *spare* spare."""
    return drawing(
        f'K1 = Disconnect("K1").spare({spare})\n{TRANSFORMER}',
        TWO_LINES,
    )


CABLE = f"""{HEAD}MAIN, FIELD = Location("Main"), Location("Field")
W1 = Cable("W1", cores=["BK", "WH"], ends=(MAIN, FIELD))
with MAIN: K1 = Disconnect("K1").spare("3..6")
with FIELD: H1 = PilotLight("H1").pin("X2", W1.WH)
with Sheet("S"):
    with power(N): feed(W1.WH)
    with power(P):
        with wire(K1, W1.BK): load(H1)
"""

# Each drawing, and the wires at the poles of its switches.
DRAWINGS: dict[str, tuple[str, set[tuple[str, str]]]] = {
    "disconnect": (
        one_pole('Disconnect("K1").spare("3..6")'),
        {("P", "K1:1"), ("K1:2", "H1:X1")},
    ),
    "fused disconnect": (
        one_pole('FusedDisconnect("K1", amps=2).spare("1..4")'),
        {("P", "K1:5"), ("K1:6", "H1:X1")},
    ),
    "breaker": (
        one_pole('Breaker("K1", poles=3, amps=2).spare("1", "2", "5", "6")'),
        {("P", "K1:3"), ("K1:4", "H1:X1")},
    ),
    "overload": (
        one_pole(f'Overload("K1"){LAST_TWO}.spare("trip")'),
        {("P", "K1:1L1"), ("K1:2T1", "H1:X1")},
    ),
    "contactor": (
        drawing(f'K1 = Contactor("K1"){LAST_TWO}\n{LAMP}', f"{IN_ROW}        load(K1)\n"),
        {("P", "K1:1L1"), ("K1:2T1", "H1:X1"), ("P", "K1:A1"), ("N", "K1:A2")},
    ),
    "overload on a contactor": (
        drawing(
            f'OL1 = Overload("OL1"){LAST_TWO}.spare("97", "98")\n'
            f'K1 = Contactor("K1").mount(OL1){LAST_TWO}\n{LAMP}',
            "    with power(P, ret=N):\n"
            "        with wire(K1, OL1): load(H1)\n"
            "        with wire(OL1.trip.nc): load(K1)\n",
        ),
        {
            ("P", "K1:1L1"),
            ("OL1:2T1", "H1:X1"),
            ("P", "OL1:95"),
            ("OL1:96", "K1:A1"),
            ("N", "K1:A2"),
        },
    ),
    "poles 1 and 2": (
        two_poles('"5..6"'),
        {("L1", "K1:1"), ("L2", "K1:3"), ("K1:2", "T1:H1"), ("K1:4", "T1:H2")},
    ),
    "poles 1 and 3": (
        two_poles('"3", "4"'),
        {("L1", "K1:1"), ("L2", "K1:5"), ("K1:2", "T1:H1"), ("K1:6", "T1:H2")},
    ),
    "poles 2 and 3": (
        two_poles('"1..2"'),
        {("L1", "K1:3"), ("L2", "K1:5"), ("K1:4", "T1:H1"), ("K1:6", "T1:H2")},
    ),
    "Or of two switches": (
        drawing(
            f'K1 = Disconnect("K1").spare("3..6")\nK2 = Disconnect("K2").spare("1..4")\n{LAMP}',
            "    with power(P, ret=N):\n        with wire(Or(K1, K2)): load(H1)\n",
        ),
        {("P", "K1:1"), ("P", "K2:5"), ("K2:6", "K1:2"), ("K1:2", "H1:X1")},
    ),
    "a feed and a power": (
        drawing(
            f'K1 = Disconnect("K1").spare("3..6")\n{LAMP}',
            "    with power(P): feed(K1)\n    with power(K1, ret=N): load(H1)\n",
        ),
        {("P", "K1:1"), ("K1:2", "H1:X1")},
    ),
    "a cable after the switch": (
        CABLE,
        {("P", "K1:1"), ("K1:2", "W1:BK"), ("W1:BK", "H1:X1"), ("N", "W1:WH"), ("W1:WH", "H1:X2")},
    ),
}


def ends(built: BuiltProject) -> set[tuple[str, str]]:
    """Return the two ends of each wire of *built*, without the return of the lamp H1."""
    return {printed((w.start, w.end)) for w in built.wires} - {("N", "H1:X2")}


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_row_passes_the_poles_that_are_not_spare(tmp_path: Path, name: str) -> None:
    text, wires = DRAWINGS[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert not built.errors
    assert ends(built) == wires


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", DRAWINGS)
def test_the_pages_draw_the_poles_in_use(name: str, way: str) -> None:
    shapes.check_grid(DRAWINGS[name][0], WAYS[way])


@pytest.mark.parametrize("name", DRAWINGS)
def test_the_order_of_the_file_changes_nothing(tmp_path: Path, name: str) -> None:
    path, built = build_text(tmp_path, DRAWINGS[name][0], "panel.py")
    turned = ferrule.build(reverse(ferrule.record(path)))
    assert not turned.errors
    # The rows of one point may chain its wires in another order, so the test compares the pins.
    pins = [{pin for wire in ends(each) for pin in wire} for each in (built, turned)]
    assert pins[0] == pins[1]


def test_a_spare_after_the_rows_counts(tmp_path: Path) -> None:
    text = one_pole('Disconnect("K1")') + 'K1.spare("3..6")\n'
    _, built = build_text(tmp_path, text, "panel.py")
    assert not built.errors
    assert ends(built) == DRAWINGS["disconnect"][1]


def test_the_symbol_has_the_pins_of_the_poles_in_use(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, DRAWINGS["poles 1 and 3"][0], "panel.py")
    (page,) = package(built, PRESETS["us"]).pages
    (glyph,) = [each for each in page.placed.grid.glyphs if each.device == "K1"]
    assert glyph.lines == 2
    assert glyph.pins == (("1", "2"), ("5", "6"))


def test_the_contact_list_of_a_contactor_has_every_pole(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, DRAWINGS["contactor"][0], "panel.py")
    listed = [(each.pins, each.free) for each in Coils(built).listed("K1", "coil")]
    assert listed == [
        (("1L1", "2T1"), False),
        (("3L2", "4T2"), True),
        (("5L3", "6T3"), True),
    ]


def test_the_current_is_on_the_pole_in_use(tmp_path: Path) -> None:
    text = one_pole('Breaker("K1", poles=3, amps=2).spare("3..6")')
    text = text.replace('PilotLight("H1")', 'PilotLight("H1", ma=500)')
    _, built = build_text(tmp_path, text, "panel.py")
    assert not built.errors
    (guard,) = built.protections
    assert [(pole.part, pole.amps) for pole in guard.poles] == [("2", 0.5), ("4", 0), ("6", 0)]


# A plug with two poles in a socket. The socket has a tag, so its screws have names of their own.
SOCKET = """\
class Skt(Device):
    a, b, c, d = Pin("a"), Pin("b"), Pin("c"), Pin("d")
    seat = Attach("a", "b", "c", "d", kind="two-pole")
class Plug(Device):
    poles = Through(("1", "2"), ("3", "4"), symbol="disconnect", default=True)
    plug = Attach("1", "2", "3", "4", kind="two-pole", plug=True)
"""


@pytest.mark.parametrize("spare", ["socket", "plug"])
def test_a_spare_of_a_socket_covers_the_pole_in_it(tmp_path: Path, spare: str) -> None:
    on = 'X1.spare("c", "d")' if spare == "socket" else 'K1.spare("3", "4")'
    text = drawing(f'X1 = Skt("X1")\nK1 = Plug("K1").mount(X1)\n{on}\n{LAMP}', IN_ROW).replace(
        "P, N =", f"{SOCKET}P, N ="
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert not built.errors
    assert ends(built) == {("P", "X1:a"), ("X1:b", "H1:X1")}


# ── mistakes ──────────────────────────────────────────────────────

MOTOR = 'M1 = Motor("M1").pin(Earth, PE)'
NO_FEED = 'nothing else connects K1["2"]'


FIX = "or make .spare() name both pins of each pole that the row does not use, and no other pole"
OTHERS = "because .spare() names the others, "


@pytest.mark.parametrize(
    ("spare", "poles", "why"),
    [("", 3, ""), ('.spare("3", "5")', 3, ""), ('.spare("3..5")', 2, OTHERS)],
)
def test_a_row_with_too_few_lines(tmp_path: Path, spare: str, poles: int, why: str) -> None:
    text = one_pole(f'Disconnect("K1"){spare}')
    path, built = build_text(tmp_path, text, "panel.py")
    error = found(built.findings, "line-count", path, 13)
    said = f"takes {poles} poles, {why}and the row brings 1 line"
    assert (caret_text(error), error.frames[0].label) == ("K1", said)
    assert error.hint == f"start the row from {poles} lines, {FIX}"


@pytest.mark.parametrize("given", [2, 3])
def test_a_row_with_too_many_lines_has_one_finding(tmp_path: Path, given: int) -> None:
    rows = MOTOR_ROW if given == 3 else TWO_LINES
    load = MOTOR if given == 3 else TRANSFORMER
    text = drawing(f'K1 = Disconnect("K1").spare("3..6")\n{load}', rows)
    _, built = build_text(tmp_path, text, "panel.py")
    (error,) = built.errors
    assert error.code == "line-count"
    assert error.frames[0].label == f"takes 1 pole, {OTHERS}and the row brings {given} lines"
    # A load needs a return, so a row from one line can't do without ret=.
    assert error.hint == f"start the row from 1 line and write the other side in ret=, {FIX}"


def test_the_hint_for_a_feed_from_two_lines_names_no_return(tmp_path: Path) -> None:
    text = drawing('K1 = Disconnect("K1").spare("3..6")', "    with power(L1, L2): feed(K1)\n")
    _, built = build_text(tmp_path, text, "panel.py")
    (error,) = [f for f in built.errors if f.code == "line-count"]
    assert error.hint == f"start the row from 1 line, {FIX}"


def test_the_hint_for_a_row_that_has_a_return_names_no_other(tmp_path: Path) -> None:
    text = drawing(
        f'K1 = Disconnect("K1").spare("3..6")\n{LAMP}',
        "    with power(L1, L2, ret=N), wire(K1): load(H1)\n",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    (error,) = [f for f in built.errors if f.code == "line-count"]
    assert error.hint == f"start the row from 1 line, {FIX}"


def test_the_hint_for_a_row_that_ends_in_a_feed_names_no_return(tmp_path: Path) -> None:
    devices = 'K1 = Disconnect("K1").spare("3..6")\nTB = Strip("TB", A=Bank(2))'
    text = drawing(devices, "    with power(L1, L2), wire(K1): feed(TB.A)\n")
    _, built = build_text(tmp_path, text, "panel.py")
    (error,) = [f for f in built.errors if f.code == "line-count"]
    assert error.hint == f"start the row from 1 line, {FIX}"


def test_the_nc_side_of_a_changeover_has_its_own_spare_poles(tmp_path: Path) -> None:
    relay = """\
class Changeover(Device):
    poles = Contact(
        no=(("11", "14"), ("21", "24")), nc=(("11", "12"), ("21", "22")), default=True
    )
"""
    text = one_pole('Changeover("K1").spare("14", "21", "22", "24")').replace(
        "wire(K1)", "wire(K1.nc)"
    )
    _, built = build_text(tmp_path, text.replace("P, N =", f"{relay}P, N ="), "panel.py")
    assert not built.errors
    assert ends(built) == {("P", "K1:11"), ("K1:12", "H1:X1")}


@pytest.mark.parametrize(
    ("spare", "wrong"),
    [("", ["1", "2", "3", "4", "5", "6"]), ('"3"', ["3"]), ('"3", "5"', ["3", "5"])],
)
def test_a_spare_screw_of_a_pole_in_use_is_an_error(
    tmp_path: Path, spare: str, wrong: list[str]
) -> None:
    text = drawing(f'K1 = Disconnect("K1").spare({spare})\n{MOTOR}', MOTOR_ROW)
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(f.code, f.frames[0].label) for f in built.errors] == [
        ("spare-connected", f"K1:{pin} is connected") for pin in wrong
    ]


def test_a_pin_from_a_pole_with_no_feed_leads_to_the_row(tmp_path: Path) -> None:
    devices = 'K1 = Disconnect("K1").pin("1", P).spare("3..6")\n'
    devices += 'H1 = PilotLight("H1").pin("X1", K1["2"]).pin("X2", N)'
    text = drawing(devices, "    pass\n")
    _, built = build_text(tmp_path, text, "panel.py")
    (error,) = built.errors
    assert (error.code, error.frames[0].label) == ("not-fed", NO_FEED)
    assert error.hint == "end a row on the part with feed(K1)"
    text = drawing(devices, "    with power(P): feed(K1)\n")
    _, built = build_text(tmp_path, text, "panel.py")
    assert not built.errors
    assert ends(built) == DRAWINGS["disconnect"][1]
