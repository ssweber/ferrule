"""Pins that ties connect are one group, and the build judges each group as one pin.

Mounting, a device's jumper and a `Joins` are ties. Two `Joins` that share a
pin, such as `Joins("A2", "M")` and `Joins("M", "B2")`, act as one
`Joins("A2", "M", "B2")`. Each case builds a short drawing
file. test_resolve.py builds the same texts with their rows and declarations
in other orders.
"""

from __future__ import annotations

from itertools import permutations
from pathlib import Path

import pytest
from test_build import build_all, build_text, caret_text, found
from test_fitting import line_of
from test_ret import TS1, lands, messages, panel, point_of
from texts import printed, without_ratings

from ferrule.built import BuiltProject

TYPES = """\
from ferrule.device import Device
from ferrule.parts import Attach, Joins, Jumper, Load, Pin, Source, Through
class Chained(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    mid = Pin("M")
    one = Joins("A2", "M")
    two = Joins("M", "B2")
class ChainedOne(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    mid = Pin("M")
    one = Joins("A2", "M", "B2")
class Looped(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    mid = Pin("M")
    one = Joins("A2", "M")
    two = Joins("M", "B2")
    three = Joins("A2", "B2")
class Bridge(Device):
    a = Through("1", "2")
    b = Through("5", "6")
    mid = Pin("3")
    one = Joins("1", "3")
    two = Joins("3", "5")
class BridgeOne(Device):
    a = Through("1", "2")
    b = Through("5", "6")
    mid = Pin("3")
    one = Joins("1", "3", "5")
class Tapped(Device):
    a = Through("1", "2")
    b = Through("5", "6")
    mid = Pin("3")
    one = Joins("2", "3")
    two = Joins("3", "5")
class TappedOne(Device):
    a = Through("1", "2")
    b = Through("5", "6")
    mid = Pin("3")
    one = Joins("2", "3", "5")
class Fed(Device):
    a = Through("1", "2")
    mid = Pin("3")
    out = Source("S")
    one = Joins("1", "3")
    two = Joins("3", "S")
class FedOne(Device):
    a = Through("1", "2")
    mid = Pin("3")
    out = Source("S")
    one = Joins("1", "3", "S")
class Tail(Device):
    a = Through("1", "2")
    end = Pin("9")
    tie = Joins("2", "9")
class TailJumper(Device):
    a = Through("1", "2")
    end = Pin("9")
    tie = Jumper("2", "9")
class Both(Device):
    coil = Load("V+", Return("0V"), default=True)
    neg = Source("0V")
    other = Load("B1", Return("B2"))
    tie = Joins("0V", "B2")
class Busway(Device):
    c1 = Pin("c1")
    c2 = Pin("c2")
    c3 = Pin("c3")
    tie = Joins("c1", "c2")
    link = Jumper("c2", "c3")
class Pair(Device):
    c1 = Pin("c1")
    c2 = Pin("c2")
    tie = Joins("c1", "c2")
class Carrier(Device):
    coil = Load("A1", Return("A2"), default=True)
    socket = Attach("A2", kind="s1")
class Led(Device):
    led = Load("1", Return("2"))
    plug = Attach("2", kind="s1", plug=True)
class TwoHosts(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    inside = Joins("A2", "B2")
    one = Attach("A2", kind="s1")
    two = Attach("B2", kind="s3")
class LedB(Device):
    led = Load("1", Return("2"))
    plug = Attach("2", kind="s3", plug=True)
class Jumpered(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    m = Pin("M")
    n = Pin("N")
    one = Joins("A2", "M")
    link = Jumper("M", "N")
    two = Joins("N", "B2")
class LedJ(Device):
    led = Load("1", Return("2"))
    extra = Pin("2i")
    tie = Joins("2", "2i")
    plug = Attach("2", kind="s3", plug=True)
class LedJA(Device):
    led = Load("1", Return("2"))
    extra = Pin("2i")
    tie = Joins("2", "2i")
    plug = Attach("2", kind="s1", plug=True)
class JumperHost(Device):
    a = Load("A1", Return("A2"), default=True)
    b = Load("B1", Return("B2"))
    link = Jumper("A2", "B2")
    one = Attach("A2", kind="s1")
    two = Attach("B2", kind="s3")
class Bare(Device):
    led = Load("1", Return("2"))
    plug = Attach("2", kind="s3", plug=True)
    socket = Attach("2", kind="s5")
class Mid(Device):
    led = Load("1", Return("2"))
    extra = Pin("2i")
    tie = Joins("2", "2i")
    plug = Attach("2", kind="s3", plug=True)
    socket = Attach("2i", kind="s5")
class Tip(Device):
    led = Load("1", Return("2"))
    extra = Pin("2x")
    tie = Joins("2", "2x")
    plug = Attach("2", kind="s5", plug=True)
class Tap(Device):
    pole = Through("2", "T")
    plug = Attach("2", kind="s1", plug=True)
    socket = Attach("T", kind="s7")
class Cap(Device):
    end = Pin("x")
    plug = Attach("x", kind="s7", plug=True)
class JoinHost(Device):
    coil = Load("A1", Return("A2"), default=True)
    mid = Pin("M")
    tie = Joins("A2", "M")
    face = Attach("A1", "A2", kind="s9")
    back = Attach("A2", kind="s10")
class SideTap(Device):
    pole = Through("2", "T")
    plug = Attach("2", kind="s10", plug=True)
class JoinedTap(Device):
    pole = Through("2i", "T")
    two = Pin("2")
    tie = Joins("2", "2i")
    plug = Attach("2", kind="s10", plug=True)
class Across(Device):
    led = Load("1", Return("2"))
    plug = Attach("1", "2", kind="s9", plug=True)
"""


def typed(devices: str, sheet: str, after: str = "") -> str:
    """Return a drawing file like `panel()`, with the device types in TYPES."""
    first, second, rest = panel(devices, sheet, after).split("\n", 2)
    return f"{first}\n{second}\n{TYPES}{rest}"


def pin_points(built: BuiltProject, tag: str) -> dict[str, str | None]:
    """Return the name of the point that each pin of the device *tag* is on."""
    device = next(d for d in built.devices if d.tag == tag)
    return {pin: point_of(built, f"{tag}:{pin}") for pin in device.points}


LS = 'LS1 = LimitSwitch("LS1")\nLS2 = LimitSwitch("LS2")'
RELAYS = (
    'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    'R2 = ControlRelay("R2").pin(Return, N1).spare("contact")'
)
TWO_FEEDS = (
    "with power(P):\n    with wire(LS1): feed(D1.a)\n    with wire(LS2): feed(D1.b)\n"
    "with power(D1.a): load(R1)\nwith power(D1.b): load(R2)"
)
AS_RET = "with power(N1):\n    with wire(~TS1) as RET: ...\n"

# ── two Joins that share a pin ──────────────────────────────────────────

# Rows on K's two loads. Only the first block has ret=.
RET_ON_A = "with power(P, ret=N1): load(K)\nwith power(P): load(K.b)"
NO_RET = "with power(P): load(K)\nwith power(P): load(K.b)"
# A .pin() on B2 and ret= on A2 name one rail.
PIN_B2 = typed('K = Chained("K").pin("B2", N1)', RET_ON_A)
# A .pin() on B2 and ret= on A2 name two rails.
PIN_B2_ELSEWHERE = typed('K = Chained("K").pin("B2", N2)', RET_ON_A)
# A .pin() puts B2 on an `as` point, as with a return that a row switches.
PIN_B2_SWITCHED = typed(f'{TS1}\nK = Chained("K")', AS_RET + RET_ON_A, 'K.pin("B2", RET)\n')
# A .pin() on A2, and no ret=.
PIN_A2 = typed('K = Chained("K").pin("A2", N1)', NO_RET)
# Three Joins close a loop over A2, M and B2. Two .pin()s put A2 and B2 on two rails.
LOOP_APART = typed('K = Looped("K").pin("A2", N1).pin("B2", N2)', NO_RET)
LOOP_ONE = typed('K = Looped("K").pin("A2", N1)', NO_RET)
# Rows from two switches land on the line sides 1 and 5, which the Joins connect through 3.
LINE_SIDES = typed(f'{LS}\n{RELAYS}\nD1 = Bridge("D1")', TWO_FEEDS)
MIDDLE_SPARE = typed(f'{LS}\n{RELAYS}\nD1 = Bridge("D1").spare("3")', TWO_FEEDS)
# A row through D1.a brings LS1's circuit to the load side 2, and the Joins connect 2 to 5.
LOAD_SIDE = typed(
    f'{LS}\n{RELAYS}\nD1 = Tapped("D1")',
    "with power(P):\n    with wire(LS1, D1.a): load(R1)\n    with wire(LS2): feed(D1.b)\n"
    "with power(D1.b): load(R2)",
)
# A row from LS1 lands on the line side 1, and the Joins connect 1 to the device's own source.
SOURCE_END = typed(
    'LS1 = LimitSwitch("LS1")\nR1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    'D1 = Fed("D1")',
    "with power(P):\n    with wire(LS1): feed(D1.a)\nwith power(D1.a): load(R1)",
)

# Each drawing, the device whose Joins make a chain, and the findings that the build reports.
CHAINS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "pin on B2, ret= on A2": (PIN_B2, "K", []),
    "pin on B2 elsewhere, ret= on A2": (
        PIN_B2_ELSEWHERE,
        "K",
        [
            (
                "pin-two-points",
                "The .pin() puts K:B2 on N2, and ret= puts K:A2 on N1. K:B2 and K:A2 are "
                "tied together.",
            )
        ],
    ),
    "switched pin on B2, ret= on A2": (PIN_B2_SWITCHED, "K", []),
    "pin on A2": (PIN_A2, "K", []),
    "line sides": (
        LINE_SIDES,
        "D1",
        [("linked-apart", "D1 joins 1 and 5 inside, and they are on 1 and 2.")],
    ),
    "line sides, middle pin spare": (
        MIDDLE_SPARE,
        "D1",
        [("linked-apart", "D1 joins 1 and 5 inside, and they are on 1 and 2.")],
    ),
    "load side": (
        LOAD_SIDE,
        "D1",
        [("linked-apart", "D1 joins 2 and 5 inside, and they are on 2 and 3.")],
    ),
    "source end": (
        SOURCE_END,
        "D1",
        [
            (
                "rows-joined",
                "This row comes from another point than D1:S, and D1:1 would connect them.",
            )
        ],
    ),
}
# Each chained type, and the type that lists all of its pins in one Joins.
ONE_JOINS = {"Chained(": "ChainedOne(", "Bridge(": "BridgeOne(", "Tapped(": "TappedOne("}
ONE_JOINS["Fed("] = "FedOne("


def one_joins(text: str) -> str:
    """Return *text* with each device that has chained Joins declared as one Joins instead."""
    for chained, one in ONE_JOINS.items():
        text = text.replace(f" = {chained}", f" = {one}")
    return text


@pytest.mark.parametrize("name", list(CHAINS))
def test_two_joins_that_share_a_pin_are_one_joins(tmp_path: Path, name: str) -> None:
    text, tag, expected = CHAINS[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == expected
    _, one = build_text(tmp_path, one_joins(text), "panel.py")
    assert messages(one) == expected
    assert pin_points(built, tag) == pin_points(one, tag)


def test_a_pin_on_one_end_of_a_chain_places_the_whole_chain(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PIN_A2, "panel.py")
    assert {point_of(built, f"K:{pin}") for pin in ("A2", "M", "B2")} == {"N1"}
    _, built = build_text(tmp_path, PIN_B2, "panel.py")
    assert {point_of(built, f"K:{pin}") for pin in ("A2", "M", "B2")} == {"N1"}
    # ret= adds no wire, because the .pin() places the chain already.
    assert printed(
        [(w.start, w.end) for w in built.wires if "N1" in (str(w.start), str(w.end))]
    ) == [("N1", "K:B2")]


def test_a_pin_that_ret_disagrees_with_keeps_the_whole_chain(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PIN_B2_ELSEWHERE, "panel.py")
    assert {point_of(built, f"K:{pin}") for pin in ("A2", "M", "B2")} == {"N2"}
    assert lands(built, "K:A2") == []


def test_a_switched_return_places_the_whole_chain(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PIN_B2_SWITCHED, "panel.py")
    switched = point_of(built, "TS1:12")
    assert switched not in (None, "N1")
    assert {point_of(built, f"K:{pin}") for pin in ("A2", "M", "B2")} == {switched}


def test_a_loop_of_joins_is_one_group(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, LOOP_APART, "panel.py")
    # One finding, and the .pin()s join no two rails.
    assert messages(built) == [
        ("linked-apart", "K joins A2 and B2 inside, and they are on N1 and N2.")
    ]
    assert pin_points(built, "K") == {"A1": "P", "A2": "N1", "B1": "P", "B2": "N2", "M": None}
    _, built = build_text(tmp_path, LOOP_ONE, "panel.py")
    assert messages(built) == []
    assert {point_of(built, f"K:{pin}") for pin in ("A2", "M", "B2")} == {"N1"}


def test_rows_on_two_ends_of_a_chain_join_no_circuits(tmp_path: Path) -> None:
    for text in (LINE_SIDES, MIDDLE_SPARE):
        _, built = build_text(tmp_path, text, "panel.py")
        assert point_of(built, "D1:1") != point_of(built, "D1:5")
    _, built = build_text(tmp_path, SOURCE_END, "panel.py")
    assert point_of(built, "D1:1") is None


# ── a mounted pin and a Joins ───────────────────────────────────────────

# K joins A2 and B2 inside, and an accessory is mounted on each. A .pin() puts A2 on N1.
MOUNTED_PIN = typed(
    'LEDA = Led("LEDA").spare("1")\nLEDB = LedB("LEDB").spare("1")\n'
    'K = TwoHosts("K").mount(LEDA, LEDB).pin("A2", N1)',
    NO_RET,
)


def test_a_pin_places_the_accessories_that_a_joins_reaches(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, MOUNTED_PIN, "panel.py")
    assert messages(built) == []
    pins = ("K:A2", "K:B2", "LEDA:2", "LEDB:2")
    assert {point_of(built, pin) for pin in pins} == {"N1"}
    assert [end for pin in pins for end in lands(built, pin)] == ["N1"]


# K's Joins ties A2 to B2, and the accessory on B2 joins its pin 2 to 2i. Mounting ties the two
# Joins into one group. K's .pin()s put A2 and B2 on N1, and a .pin() puts 2i on N2.
ACROSS = typed(
    'LEDA = Led("LEDA").spare("1")\nLEDB = LedJ("LEDB").spare("1")\n'
    'K = TwoHosts("K").mount(LEDA, LEDB).pin("A2", N1).pin("B2", N1)',
    NO_RET,
    'LEDB.pin("2i", N2)\n',
)


def test_a_group_across_devices_is_apart_once(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, ACROSS, "panel.py")
    assert messages(built) == [
        ("linked-apart", "K:A2, K:B2 and LEDB:2i are tied together, and they are on N1 and N2.")
    ]
    (finding,) = built.findings
    assert finding.hint == "connect K:A2, K:B2 and LEDB:2i to one point"
    assert point_of(built, "K:A2") == point_of(built, "K:B2") == "N1"
    assert point_of(built, "LEDB:2i") == "N2"


LEDS = 'LEDA = LedJA("LEDA").spare("1")\nLEDB = LedJ("LEDB").spare("1")\n'
# Two accessories on K, each with a Joins. .pin()s put their spare pins on two rails.
TWO_ACCESSORIES = typed(
    LEDS + 'K = TwoHosts("K").mount(LEDA, LEDB)',
    NO_RET,
    'LEDA.pin("2i", N1)\nLEDB.pin("2i", N2)\n',
)
# The same, with LEDB declared and fitted before LEDA.
TWO_ACCESSORIES_REVERSED = typed(
    'LEDB = LedJ("LEDB").spare("1")\nLEDA = LedJA("LEDA").spare("1")\n'
    'K = TwoHosts("K").mount(LEDB, LEDA)',
    NO_RET,
    'LEDB.pin("2i", N2)\nLEDA.pin("2i", N1)\n',
)
# Only K's jumper ties the two accessories together. K has no Joins.
JUMPER_HOST = typed(
    LEDS + 'K = JumperHost("K").mount(LEDA, LEDB)',
    NO_RET,
    'LEDA.pin("2i", N1)\nLEDB.pin("2i", N2)\n',
)
# T is fitted to M, and M to K. A .pin() puts K:A2 on N1, and another puts T:2x on N2.
STACKED = typed(
    'T = Tip("T").spare("1")\nM = Mid("M").mount(T).spare("1")\n'
    'K = TwoHosts("K").mount(M).pin("A2", N1)',
    NO_RET,
    'T.pin("2x", N2)\n',
)
# The same stack, with a middle device that has no Joins.
STACKED_BARE = typed(
    'T = Tip("T").spare("1")\nM = Bare("M").mount(T).spare("1")\n'
    'K = TwoHosts("K").mount(M).pin("A2", N1)',
    NO_RET,
    'T.pin("2x", N2)\n',
)
# Each drawing whose group spans devices, and the pins that its one finding names.
ACROSS_SHAPES = {
    "two accessories": (TWO_ACCESSORIES, "LEDA:2i and LEDB:2i"),
    "two accessories declared in reverse": (TWO_ACCESSORIES_REVERSED, "LEDA:2i and LEDB:2i"),
    "two accessories on a host's jumper": (JUMPER_HOST, "LEDA:2i and LEDB:2i"),
    "a stack": (STACKED, "K:A2 and T:2x"),
    "a stack with a bare middle device": (STACKED_BARE, "K:A2 and T:2x"),
}


@pytest.mark.parametrize("name", list(ACROSS_SHAPES))
def test_a_group_across_devices_names_only_its_pins(tmp_path: Path, name: str) -> None:
    text, pins = ACROSS_SHAPES[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert messages(built) == [
        ("linked-apart", f"{pins} are tied together, and they are on N1 and N2.")
    ]
    assert built.findings[0].hint == f"connect {pins} to one point"


# A jumper ties M to N inside K, between two Joins. .pin()s put A2 and B2 on two rails.
JUMPERED = typed('K = Jumpered("K").pin("A2", N1).pin("B2", N2)', NO_RET)


def test_an_apart_group_names_the_pins_that_rows_and_pins_place(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, JUMPERED, "panel.py")
    assert messages(built) == [
        ("linked-apart", "K joins A2 and B2 inside, and they are on N1 and N2.")
    ]


# ── not-started ─────────────────────────────────────────────────────────

# A row feeds D1, and no power() starts from it. A Joins or a jumper ties its load pin to 9.
TAIL = typed('D1 = Tail("D1")', "with power(P): feed(D1.a)")
TAIL_PINNED = typed('D1 = Tail("D1").pin("9", N2)', "with power(P): feed(D1.a)")


def test_not_started_covers_a_pin_that_a_joins_ties_to_the_load_side(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TAIL, "panel.py")
    assert messages(built) == [("not-started", "No power() starts from D1.")]
    # The hint names 9 too, so that following it leaves no finding.
    assert built.findings[0].hint.endswith(
        'declare D1.spare("2", "9") if its load side is left open'
    )
    _, followed = build_text(
        tmp_path, TAIL.replace('Tail("D1")', 'Tail("D1").spare("2", "9")'), "panel.py"
    )
    assert messages(followed) == []
    _, jumper = build_text(tmp_path, TAIL.replace("Tail(", "TailJumper("), "panel.py")
    assert messages(jumper) == messages(built)


def test_a_pin_through_a_joins_starts_the_load_side(tmp_path: Path) -> None:
    # D1 joins P to N2, a line of another supply.
    meet = ("supplies-meet", "These lines come from N2 and P, and D1:9 can connect them.")
    _, built = build_text(tmp_path, TAIL_PINNED, "panel.py")
    assert messages(built) == [meet]
    assert point_of(built, "D1:2") == point_of(built, "D1:9") == "N2"
    _, jumper = build_text(tmp_path, TAIL_PINNED.replace("Tail(", "TailJumper("), "panel.py")
    assert messages(jumper) == [meet]


# ── a Return pin that is also a Source pin ──────────────────────────────

# K's 0V is the coil's Return and the device's own source. A Joins ties it to B2, and ret= is on B2.
RET_ON_B2 = "with power(P): load(K)\nwith power(P, ret=N1): load(K.other)"
BOTH_SWITCHED = typed(f'{TS1}\nK = Both("K")', AS_RET + RET_ON_B2, 'K.pin("0V", RET)\n')
BOTH_PINNED = typed('K = Both("K").pin("0V", N2)', RET_ON_B2)
BOTH_ALONE = typed('K = Both("K")', RET_ON_B2)


def test_a_switched_return_that_is_a_source_keeps_its_row(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH_SWITCHED, "panel.py")
    # K:0V is a source too. A wire from it to N1 would be `two-sources`.
    assert messages(built) == [
        ("supplies-meet", "These lines come from K:0V and N1, and TS1:12 can connect them.")
    ]
    assert lands(built, "K:0V") == ["TS1:12"]
    assert point_of(built, "K:B2") == point_of(built, "TS1:12")
    assert "N1" not in lands(built, "K:B2")


def test_a_pin_on_a_return_that_is_a_source_and_ret_on_a_tied_pin(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH_PINNED, "panel.py")
    assert messages(built) == [
        (
            "pin-two-points",
            "The .pin() puts K:0V on N2, and ret= puts K:B2 on N1. K:0V and K:B2 are tied "
            "together.",
        ),
        ("two-sources", "shorts K:0V and N2"),
    ]
    assert point_of(built, "K:B2") == "N2"


def test_ret_on_a_pin_tied_to_a_source_that_nothing_places(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BOTH_ALONE, "panel.py")
    assert messages(built) == [
        ("ret-two-points", "ret= puts K:B2 on N1, and K:B2 is tied to K:0V.")
    ]
    assert lands(built, "K:B2") == []


# ── a coil and its mounted accessory under two ret= ─────────────────────

# C1's coil is in one block and the accessory mounted on it in another. Their ret= name two
# screws of B, which a Joins ties together.
TWO_SCREWS = 'with power(P, ret=B["c1"]): load(C1)\nwith power(P, ret=B["c2"]): load(LED)'
# A .pin() puts c1 on N2. B's jumper ties c2 to c3, so without the Joins, c2 and c3 are on a
# point of their own.
SCREWS_PINNED = typed(
    'LED = Led("LED")\nC1 = Carrier("C1").mount(LED)\nB = Busway("B").pin("c1", N2)',
    TWO_SCREWS,
)
# B has no jumper, and nothing else connects it.
SCREWS_ALONE = typed('LED = Led("LED")\nC1 = Carrier("C1").mount(LED)\nB = Pair("B")', TWO_SCREWS)


def test_two_rets_on_two_joined_screws_name_one_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SCREWS_PINNED, "panel.py")
    assert messages(built) == []
    assert point_of(built, "C1:A2") == point_of(built, "LED:2") == "N2"
    # One wire lands on the coil and its accessory.
    assert lands(built, "C1:A2") + lands(built, "LED:2") == ["B:c1"]


def test_two_rets_on_two_joined_screws_that_nothing_feeds(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SCREWS_ALONE, "panel.py")
    # The screws need a feed. The two ret= agree.
    assert messages(built) == [("not-fed", 'nothing else connects B["c1"]')]
    assert point_of(built, "C1:A2") == point_of(built, "B:c1") == point_of(built, "B:c2")


# Two relays in two blocks, whose ret= name the two screws of B. Nothing else connects B.
TWO_RELAYS = typed(
    'R1 = ControlRelay("R1").spare("contact")\nR2 = ControlRelay("R2").spare("contact")\n'
    'B = Pair("B")',
    'with power(P, ret=B["c1"]): load(R1)\nwith power(P, ret=B["c2"]): load(R2)',
)


def test_two_rets_on_two_joined_screws_of_two_relays_name_one_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, TWO_RELAYS, "panel.py")
    assert [code for code, _ in messages(built)] == ["not-fed"]
    pins = ("R1:A2", "R2:A2", "B:c1", "B:c2")
    assert len({point_of(built, pin) for pin in pins}) == 1


# ── an accessory that reaches nothing past its host ─────────────────────

LEDA = 'LEDA = Led("LEDA").spare("1")\n'
LEDB = 'LEDB = LedB("LEDB").spare("1")\n'
ONE_HOST = "with power(P): load(K)"
# Each LED's pin 1 is unused, so the LED leads nowhere past the host's pin that it is mounted
# on. No row, .pin() or ret= reaches that pin. Each shape gives the drawing with the LEDs, the
# drawing without them, and the findings of both.
REACH_NOTHING = {
    "one host, one LED": (
        typed(LEDA + 'K = Carrier("K").mount(LEDA)', ONE_HOST),
        typed('K = Carrier("K")', ONE_HOST),
        [("unconnected-pin", "K:A2 (Return) is unconnected")],
    ),
    "two hosts, one LED": (
        typed(LEDA + 'K = TwoHosts("K").mount(LEDA)', NO_RET),
        typed('K = TwoHosts("K")', NO_RET),
        [
            ("unconnected-pin", "K:A2 (Return) is unconnected"),
            ("unconnected-pin", "K:B2 (Return) is unconnected"),
        ],
    ),
    "two hosts, two LEDs": (
        typed(LEDA + LEDB + 'K = TwoHosts("K").mount(LEDA, LEDB)', NO_RET),
        typed('K = TwoHosts("K")', NO_RET),
        [
            ("unconnected-pin", "K:A2 (Return) is unconnected"),
            ("unconnected-pin", "K:B2 (Return) is unconnected"),
        ],
    ),
    # K's Joins ties A2 to M, and .spare() names A2 only. The LED sits across A1 and A2.
    "an LED across a coil whose Return is joined": (
        typed('L = Across("L")\nK = JoinHost("K").mount(L).spare("A2")', ONE_HOST),
        typed('K = JoinHost("K").spare("A2")', ONE_HOST),
        [("unconnected-pin", "K:M is unconnected")],
    ),
}


@pytest.mark.parametrize("name", list(REACH_NOTHING))
def test_an_accessory_that_reaches_nothing_past_its_host_changes_no_finding(
    tmp_path: Path, name: str
) -> None:
    fitted, bare, expected = REACH_NOTHING[name]
    _, with_leds = build_text(tmp_path, fitted, "panel.py")
    _, without = build_text(tmp_path, bare, "panel.py")
    assert messages(with_leds) == messages(without) == expected


# The LED's pin 1 is on N1, and its pin 2 is mounted on K's A2.
LED_TO_RAIL = typed('LEDA = Led("LEDA").pin("1", N1)\nK = Carrier("K").mount(LEDA)', ONE_HOST)


def test_a_fitted_load_never_connects_its_hosts_pin(tmp_path: Path) -> None:
    # The LED is a load beside K's coil, even when its other pin is on a rail.
    _, built = build_text(tmp_path, LED_TO_RAIL, "panel.py")
    assert messages(built) == [("unconnected-pin", "K:A2 (Return) is unconnected")]


# T is mounted on K's A2, and its pole leads on to its pin T. C is mounted on T and has no part.
STACK_PAST = typed('C = Cap("C")\nT = Tap("T").mount(C)\nK = Carrier("K").mount(T)', ONE_HOST)


def test_a_missing_wire_past_a_stack_of_poles_is_reported_once(tmp_path: Path) -> None:
    # The finding is on T:T, past the pole, and K:A2 gets none.
    _, built = build_text(tmp_path, STACK_PAST, "panel.py")
    assert messages(built) == [("unconnected-pin", "T:T is unconnected")]
    bare = typed('T = Tap("T")\nK = Carrier("K").mount(T)', ONE_HOST)
    _, without = build_text(tmp_path, bare, "bare.py")
    assert messages(without) == messages(built)


# A tap on K's A2, whose pole runs on to its pin T. K's Joins ties A2 to M.
TAPS = {
    "a plain tap": typed('T = SideTap("T")\nK = JoinHost("K").mount(T)', ONE_HOST),
    "a tap with its own Joins": typed('T = JoinedTap("T")\nK = JoinHost("K").mount(T)', ONE_HOST),
}


@pytest.mark.parametrize("name", list(TAPS))
def test_following_the_hint_past_a_tap_leaves_only_the_hosts_joined_pin(
    tmp_path: Path, name: str
) -> None:
    # The finding is on T:T. Its hint makes T:T unused, and the pole makes K:A2 spare. Only
    # K's Joins ties M to A2, so M still needs a wire. The tap's own Joins changes nothing.
    _, built = build_text(tmp_path, TAPS[name], "panel.py")
    assert messages(built) == [("unconnected-pin", "T:T is unconnected")]
    assert built.findings[0].hint.endswith('or T.spare("T") if it stays unwired')
    followed = TAPS[name].replace('Tap("T")', 'Tap("T").spare("T")')
    _, after = build_text(tmp_path, followed, "followed.py")
    assert messages(after) == [("unconnected-pin", "K:M is unconnected")]


# ── a name that no pin of the type has ──────────────────────────────────

# `{decl}` is a declaration with a wrong name, and `{devices}` the devices of the class.
CARD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Input, Joins, Jumper, Load, Pin
P, N = Rail.supply("P", neutral="N", volts="24vdc")
class Card(Device):
    logic = Load("A1", Return("A2"), default=True)
    c1, c2, c3 = Pin("C1"), Pin("C2"), Pin("C3")
    x = Input("X1")
    {decl}
class Mine(Card): pass
with Location("Main"):
{devices}
with Sheet("S"):
    with power(P, ret=N): {rows}
"""
SMALL_OVERLOAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Through
class Small(Overload):
    terminals = ("1", "2", "3", "4", "95", "96")
    poles = Through(("1", "2"), ("3", "4"), symbol="overload", default=True)
    trip = Contact(nc=("95", "96"), symbol="overload_contact", guards="top:coil")
    top = Attach("1", "3", kind="small", plug=True)
"""
WIRED = 'D1 = Card("D1").pin({"C1": N, "C2": N, "C3": N, "X1": P})'
WIRES = {
    'Joins("C1", "C9")': ("Joins", "unknown-pin", "C9"),
    'Joins("C9", "C1", "C2")': ("Joins", "unknown-pin", "C9"),
    'Joins("C1", "C8", "C9")': ("Joins", "unknown-pin", "C8 and C9"),
    'Jumper("C1", "C9")': ("Jumper", "unknown-pin", "C9"),
    'Jumper("C9", "C1", when="fast")': ("Jumper", "unknown-pin", "C9"),
    'Group("x", common="C9")': ("Group", "unknown-pin", "C9"),
    'Group("y", common="C1")': ("Group", "unknown-part", "y"),
}


def card(decl: str, *devices: str, rows: str = "load(D1)") -> str:
    lines = "\n".join(f"    {line}" for line in devices)
    text = CARD.replace("{decl}", f"tie = {decl}").replace("{devices}", lines)
    return text.replace("{rows}", rows)


@pytest.mark.parametrize("kind", ["Card", "Mine"], ids=["its own class", "the user's base class"])
@pytest.mark.parametrize("decl", list(WIRES))
def test_a_declaration_with_an_unknown_name_is_one_finding(
    tmp_path: Path, decl: str, kind: str
) -> None:
    what, code, unknown = WIRES[decl]
    # A second device of the class adds no finding.
    devices = [WIRED, WIRED.replace("D1", "D2")]
    text = card(
        decl, *(line.replace("Card(", f"{kind}(") for line in devices), rows="load(D1); load(D2)"
    )
    path, built = build_all(tmp_path, text)
    (finding,) = without_ratings(built.findings)
    assert finding is found(built.findings, code, path, line_of(text, f"tie = {decl}"))
    # Mine inherits the declaration, so the finding names Card.
    assert finding.message == f"the {what} tie of Card names {unknown}, which Card doesn't have"
    assert caret_text(finding) == f'"{unknown.split()[0]}"'
    listed = (
        "part of Card: logic, x"
        if code == "unknown-part"
        else "pin of Card: A1, A2, C1, C2, C3, X1"
    )
    assert finding.hint == f"use a {listed}"


@pytest.mark.parametrize("decl", ['Joins("C1", object())', 'Jumper("C1", object())'])
def test_a_declaration_with_an_object_shows_no_memory_address(tmp_path: Path, decl: str) -> None:
    _, built = build_all(tmp_path, card(decl, WIRED))
    (finding,) = without_ratings(built.findings)
    what = decl.partition("(")[0]
    said = f"the {what} tie of Card names <object object>, which Card doesn't have"
    assert finding.message == said


def test_a_jumper_of_a_class_of_ferrule_with_an_unknown_end_is_a_finding_at_the_users_class(
    tmp_path: Path,
) -> None:
    # Overload declares single_phase = Jumper("4T2", "top:5L3"), and Small has no pin 4T2.
    text = f"""\
{SMALL_OVERLOAD}
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    OL1 = Small("OL1").spare("poles", "trip")
"""
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "unknown-pin", path, line_of(text, "class Small"))
    assert messages(built) == [
        ("unknown-pin", "the Jumper single_phase of Small names 4T2, which Small doesn't have")
    ]
    assert finding.hint == (
        "declare single_phase again in Small, and use a pin of Small: 1, 2, 3, 4, 95, 96"
    )


def test_a_wrong_name_is_one_finding_for_a_class_and_the_class_that_inherits_it(
    tmp_path: Path,
) -> None:
    devices = [WIRED, WIRED.replace("D1", "D2").replace("Card(", "Mine(")]
    text = card('Joins("C1", "C9")', *devices, rows="load(D1); load(D2)")
    said = [("unknown-pin", "the Joins tie of Card names C9, which Card doesn't have")]
    assert messages(build_all(tmp_path, text)[1]) == said
    # Card has the pin C9 here. Mine takes it away, so the mistake is Mine's.
    text = text.replace('Pin("C3")', 'Pin("C9")').replace('"C3": N', '"C9": N', 1)
    text = text.replace("class Mine(Card): pass", 'class Mine(Card): c3 = Pin("C3")')
    said = [("unknown-pin", "the Joins tie of Mine names C9, which Mine doesn't have")]
    assert messages(build_all(tmp_path, text)[1]) == said


def test_a_wrong_name_in_what_define_returns_is_one_finding_for_a_class_and_its_subclass(
    tmp_path: Path,
) -> None:
    # No class body has the name `tie`, so the class that writes define() declares it.
    devices = [WIRED, WIRED.replace("D1", "D2").replace("Card(", "Mine(")]
    text = card("XX", *devices, rows="load(D1); load(D2)").replace(
        "tie = XX",
        'def define(self): return {**super().define(), "tie": Joins("C1", "C9")}',
    )
    path, built = build_all(tmp_path, text)
    (finding,) = without_ratings(built.findings)
    assert finding is found(built.findings, "unknown-pin", path, line_of(text, "def define"))
    assert finding.message == "the Joins tie of Card names C9, which Card doesn't have"


def test_an_apart_group_names_its_points_in_one_order(tmp_path: Path) -> None:
    # The rows number the points, so a file with its rows in another order swaps the numbers.
    rows = ["    with wire(LS1): feed(D1.a)", "    with wire(LS2): feed(D1.b)"]
    said = []
    for order in (rows, rows[::-1]):
        sheet = "\n".join(["with power(P):", *order])
        text = typed(f'{LS}\nD1 = Bridge("D1").spare("2", "6")', sheet)
        said.append(messages(build_all(tmp_path, text)[1]))
    assert said[0] == said[1]
    assert ("linked-apart", "D1 joins 1 and 5 inside, and they are on 1 and 2.") in said[0]


# Each case: the declaration, the wires of D1 and of the lamps H1 and H2, and every other finding
# than the one about the wrong name.
STILL_OPEN = {
    "an open pin": ('Joins("C1", "C9")', ['D1.pin({"C1": N, "C2": N, "X1": P})'], ["D1:C3"]),
    "joined pins": ('Joins("C1", "C2", "C9")', ['D1.pin({"C3": N, "X1": P})'], ["D1:C1", "D1:C2"]),
    "a jumper": ('Jumper("C1", "C9")', ['D1.pin({"C1": N, "C2": N, "X1": P})'], ["D1:C3"]),
    "a group": ('Group("x", common="C9")', ['D1.pin({"C1": N, "C2": N, "X1": P})'], ["D1:C3"]),
    "an unfed screw and an open pin": (
        'Joins("C1", "C9")',
        ['D1.pin({"C1": N, "X1": P})', 'H1.pin("X1", D1["C2"])'],
        ["D1:C3", 'D1["C2"]'],
    ),
    "two wrong names": (
        'Joins("C1", "C9"); tie2 = Joins("C2", "C8")',
        ['D1.pin({"C3": N})'],
        ["D1:C1", "D1:C2", "D1:X1"],
    ),
}


@pytest.mark.parametrize("backward", [False, True], ids=["in order", "in reverse"])
@pytest.mark.parametrize(("decl", "wires", "still"), STILL_OPEN.values(), ids=list(STILL_OPEN))
def test_a_wrong_name_hides_no_open_pin(
    tmp_path: Path, decl: str, wires: list[str], still: list[str], backward: bool
) -> None:
    lamp = "" if any("H1" in wire for wire in wires) else '.spare("X1")'
    devices = ['D1 = Card("D1")', f'H1 = PilotLight("H1").pin("X2", N){lamp}']
    lines = [*devices, *wires[:: -1 if backward else 1]]
    _, built = build_all(tmp_path, card(decl, *lines))
    said = [message for code, message in messages(built) if code != "unknown-pin"]
    assert sorted(said) == sorted(
        f"nothing else connects {pin}" if "[" in pin else f"{pin} is unconnected" for pin in still
    )


def test_the_order_of_the_file_decides_no_finding_beside_a_wrong_name(tmp_path: Path) -> None:
    lamps = [
        'H1 = PilotLight("H1").pin("X2", N).pin("X1", D1["C2"])',
        'H2 = PilotLight("H2").pin("X2", N).pin("X1", D1["A2"])',
    ]
    card_wires = 'D1 = Card("D1").pin({"A1": P, "C1": N, "C3": N, "X1": P})'
    decl = 'Joins("A1", "C9"); ok = Joins("A2", "C2")'
    counts = []
    for order in (lamps, lamps[::-1]):
        text = card(decl, card_wires, *order, 'H3 = PilotLight("H3")', rows="load(H3)")
        _, built = build_all(tmp_path, text)
        counts.append(sorted(f.code for f in without_ratings(built.findings)))
    assert counts[0] == counts[1]
    assert counts[0].count("not-fed") == 1


def test_a_wrong_name_hides_no_turned_switch(tmp_path: Path) -> None:
    text = card(
        'Joins("C1", "C9"); p = Through("1", "2", symbol="breaker")',
        'D1 = Card("D1").pin({"2": P, "C1": N, "C2": N, "C3": N, "X1": P})',
        'H1 = PilotLight("H1").pin("X1", D1["1"]).pin("X2", N)',
    ).replace("Load, Pin", "Load, Pin, Through")
    _, built = build_all(tmp_path, text)
    assert messages(built) == [
        ("not-fed", "the supply of D1 is on pin 2, its load side"),
        ("unknown-pin", "the Joins tie of Card names C9, which Card doesn't have"),
    ]


# Each case: the declaration, and the code, the message, the caret text and the hint of its finding.
CONTRADICTIONS = {
    "a guard of nothing": (
        'Contact(no=("13", "14"), guards="zz")',
        "unknown-pin",
        "the Contact tie of Card guards zz, which Card doesn't have",
        '"zz"',
        "use a pin or a part of Card: A1, A2, C1, C2, C3, X1, logic, x",
    ),
    "a face that the type lacks": (
        'Jumper("A1", "tpo:5L3")',
        "unknown-face",
        "the Jumper tie of Card names the face tpo, which Card doesn't have",
        '"tpo:5L3"',
        "declare the face in Card: tpo = Attach(...)",
    ),
    "a jumper to a pin of its own part": (
        'Jumper("logic", "A1")',
        "part-class",
        "the Jumper tie of Card names logic, which is 2 pins, A1 and A2. A jumper end is one pin",
        '"logic"',
        'write "A2" in place of "logic"',
    ),
    "a Joins of one pin": (
        'Joins("C1")',
        "part-class",
        "the Joins tie of Card names one pin, C1, and joins it to nothing",
        'Joins("C1")',
        'name "C1" with another pin of Card: A1, A2, C2, C3, X1',
    ),
    "a common pin that no pole has": (
        'Group("a", common="C1"); a = Through("1", "2")',
        "part-class",
        "the pole 1-2 of a has no pin in common= of the Group tie of Card",
        'common="C1"',
        "name one pin of each pole in common=",
    ),
}


@pytest.mark.parametrize("kind", ["Card", "Mine"], ids=["its own class", "the user's base class"])
@pytest.mark.parametrize("name", list(CONTRADICTIONS))
def test_a_declaration_that_contradicts_its_type_is_one_finding(
    tmp_path: Path, name: str, kind: str
) -> None:
    decl, code, message, caret, hint = CONTRADICTIONS[name]
    own = {"Contact": '"13", "14"', "Group": '"1", "2"'}.get(decl.split("(")[0])
    wired = WIRED + (f".spare({own})" if own else "")
    devices = [line.replace("Card(", f"{kind}(") for line in (wired, wired.replace("D1", "D2"))]
    text = card(decl, *devices, rows="load(D1); load(D2)")
    text = text.replace("import Group", "import Contact, Through, Group")
    path, built = build_all(tmp_path, text)
    (finding,) = without_ratings(built.findings)
    assert finding is found(built.findings, code, path, line_of(text, f"tie = {decl}"))
    assert (finding.message, finding.hint) == (message, hint)
    assert caret_text(finding) == caret
    # The devices are built without the wrong declaration, and so is the rest of the drawing.
    assert [device.tag for device in built.devices] == ["D1", "D2"]


@pytest.mark.parametrize("name", list(CONTRADICTIONS))
def test_a_declaration_that_contradicts_its_type_hides_no_open_pin(
    tmp_path: Path, name: str
) -> None:
    decl = CONTRADICTIONS[name][0]
    text = card(decl, 'D1 = Card("D1").pin({"C1": N, "C2": N, "X1": P})')
    _, built = build_all(tmp_path, text.replace("import Group", "import Contact, Through, Group"))
    assert ("unconnected-pin", "D1:C3 is unconnected") in messages(built)


def test_a_part_in_two_groups_is_one_finding_whatever_their_order(tmp_path: Path) -> None:
    said = []
    for first, second in (('"1"', '"2"'), ('"2"', '"1"')):
        decl = (
            f'Group("a", common={first}); two = Group("a", common={second}); a = Through("1", "2")'
        )
        text = card(decl, WIRED + '.spare("1", "2")').replace(
            "import Group", "import Through, Group"
        )
        said.append(messages(build_all(tmp_path, text)[1]))
    assert said[0] == said[1] == [("part-class", "a is in two Groups of Card, tie and two")]


def test_the_groups_that_share_parts_have_the_same_findings_in_any_order(tmp_path: Path) -> None:
    groups = [
        'one = Group("a", common="1")',
        'two = Group("a", "b", common=("1", "3"))',
        'tri = Group("b", common="3")',
    ]
    said = []
    for order in permutations(groups):
        decl = "; ".join(['Joins("C1", "C2")', *order])
        decl += '; a = Through("1", "2"); b = Through("3", "4")'
        text = card(decl, WIRED + '.spare("1", "2", "3", "4")')
        text = text.replace("import Group", "import Joins, Through, Group")
        said.append(sorted(messages(build_all(tmp_path, text)[1])))
    assert said[0] == [
        ("part-class", "a is in two Groups of Card, one and two"),
        ("part-class", "b is in two Groups of Card, tri and two"),
    ]
    assert all(each == said[0] for each in said)


def test_a_group_with_an_unknown_name_adds_no_finding_where_show_names_it(tmp_path: Path) -> None:
    text = card('Group("x", common="C9")', WIRED).replace('Sheet("S")', 'Sheet("S", show=[D1.tie])')
    _, built = build_all(tmp_path, text)
    assert [code for code, _ in messages(built)] == ["unknown-pin"]


ORDER_CASES = {
    **{f"joins, {name}": text for name, (text, _, _) in CHAINS.items()},
    **{f"joins, {name}, one Joins": one_joins(text) for name, (text, _, _) in CHAINS.items()},
    "joins, a loop apart": LOOP_APART,
    "joins, a loop on one point": LOOP_ONE,
    "joins, mounted pins": MOUNTED_PIN,
    "joins, a group across devices": ACROSS,
    **{f"joins, a group across {name}": text for name, (text, _) in ACROSS_SHAPES.items()},
    "joins, a jumper between two Joins": JUMPERED,
    "joins, two joined screws of two relays": TWO_RELAYS,
    "joins, not started": TAIL,
    "joins, not started, pinned": TAIL_PINNED,
    "joins, a switched Return and Source": BOTH_SWITCHED,
    "joins, a pinned Return and Source": BOTH_PINNED,
    "joins, a Return and Source alone": BOTH_ALONE,
    "joins, two joined screws": SCREWS_PINNED,
    "joins, two joined screws alone": SCREWS_ALONE,
    **{f"joins, {name}": text for name, (text, _, _) in REACH_NOTHING.items()},
    "joins, an accessory to a rail": LED_TO_RAIL,
    "joins, a stack of poles with nothing past it": STACK_PAST,
    **{f"joins, {name} on a joined Return": text for name, text in TAPS.items()},
}
