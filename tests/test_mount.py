"""`.mount()`: which faces pair, in either direction and across calls.

The device types here exist only for the tests. Their labels come from no
datasheet, so none of them belongs in the type catalog.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from test_build import build_all, build_text, caret_text, found
from test_fitting import line_of, names_on
from texts import without_ratings

import ferrule
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.grid.page import package
from ferrule.parts import Attach, Contact, Load, split_face

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Load, Pin


@dataclass(kw_only=True)
class Operator(Device):
    seat = Attach(kind="pb")


@dataclass(kw_only=True)
class OwnOperator(Operator):
    block = Contact(no=("1", "2"))


@dataclass(kw_only=True)
class TwinOperator(Device):
    left = Attach(kind="pb")
    right = Attach(kind="pb")


@dataclass(kw_only=True)
class NOBlock(Device):
    parts_on_host = True
    block = Contact(no=("13", "14"))
    plug = Attach(kind="pb", plug=True)
    seat = Attach(kind="pb")


@dataclass(kw_only=True)
class NCBlock(NOBlock):
    block = Contact(nc=("21", "22"))


@dataclass(kw_only=True)
class EndBlock(Device):
    parts_on_host = True
    block = Contact(no=("33", "34"))
    plug = Attach(kind="pb", plug=True)


@dataclass(kw_only=True)
class Starter(Contactor):
    def __post_init__(self):
        super().__post_init__()
        self.mount(Overload(self.tag + "OL").spare("95", "96", "97", "98"))


@dataclass(kw_only=True)
class Rack(Device):
    a1, a2, b1, b2, c1, c2 = Pin("1"), Pin("2"), Pin("3"), Pin("4"), Pin("5"), Pin("6")
    d1, d2, e1, e2 = Pin("7"), Pin("8"), Pin("9"), Pin("10")
    s1 = Attach("1", "2", kind="relay")
    s2 = Attach("3", "4", kind="relay")
    s3 = Attach("5", "6", kind="relay")
    s4 = Attach("7", "8", kind="relay")
    s5 = Attach("9", "10", kind="relay")


@dataclass(kw_only=True)
class PlugRelay(Device):
    coil = Load("A1", Return("A2"), default=True)
    base = Attach("A1", "A2", kind="relay", plug=True)


@dataclass(kw_only=True)
class WideRelay(Device):
    coil = Load("A1", Return("A2"), default=True)
    common = Pin("11")
    base = Attach("A1", "A2", "11", kind="relay", plug=True)


MAIN = Location("Main")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
"""

# A contactor, its overload and a motor. {devices} declares OL1 and C1.
STARTER = (
    HEAD
    + "with MAIN:\n"
    + '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
    + "{devices}"
    + '    C1.spare("A1", "A2")\n'
    + 'with Sheet("S"):\n'
    + "    with power(L1, L2, L3):\n"
    + "        with wire(C1, OL1): load(MTR1)\n"
)
OL1 = '    OL1 = Overload("OL1").spare("95", "96", "97", "98")\n'
# C1 takes the overload's plug, so STARTER declares its unused pins after {devices}.
C1 = '    C1 = Contactor("C1")\n'


def mounting(calls: str) -> str:
    """Return C1's declaration with *calls* after it, such as `.mount(OL1)`."""
    return C1.replace(")\n", f"){calls}\n")


def starter(devices: str) -> str:
    return STARTER.replace("{devices}", devices)


def outcome(built: BuiltProject) -> dict[str, object]:
    """Return the findings, the hosts of each device, the points and the wire list."""
    return {
        "findings": [str(f) for f in without_ratings(built.findings)],
        "hosts": sorted((d.tag, d.host, d.hosts) for d in built.devices),
        "points": sorted(sorted(map(str, p.pins)) for p in built.points),
        "wires": sorted((str(w.start), str(w.end), w.number) for w in built.wires),
    }


# ── either direction, and calls that add up ─────────────────────────────

DIRECTIONS = {
    "the contactor mounts the overload": OL1 + mounting(".mount(OL1)"),
    "the overload mounts the contactor": OL1 + C1 + "    OL1.mount(C1)\n",
    "a keyword names the contactor's face": OL1 + mounting(".mount(load=OL1)"),
    "a keyword names the overload's face": OL1 + C1 + "    OL1.mount(top=C1)\n",
}


@pytest.mark.parametrize("devices", list(DIRECTIONS.values()), ids=list(DIRECTIONS))
def test_a_mount_pairs_the_same_faces_in_either_direction(tmp_path: Path, devices: str) -> None:
    _, built = build_text(tmp_path, starter(devices), "panel.py")
    _, first = build_text(tmp_path, starter(DIRECTIONS["the contactor mounts the overload"]))
    assert without_ratings(built.findings) == []
    assert outcome(built) == outcome(first)
    ol1 = next(d for d in built.devices if d.tag == "OL1")
    assert (ol1.host, ol1.hosts) == ("C1", ("C1",))


AUX = '    AUX1 = AuxBlock("AUX1", aux="NO NC").spare()\n'
CALLS = {
    "one call": OL1 + AUX + mounting(".mount(OL1, AUX1)"),
    "two calls in a chain": OL1 + AUX + mounting(".mount(OL1).mount(AUX1)"),
    "two statements": OL1 + AUX + C1 + "    C1.mount(AUX1)\n    OL1.mount(C1)\n",
}


@pytest.mark.parametrize("devices", list(CALLS.values()), ids=list(CALLS))
def test_calls_add_up(tmp_path: Path, devices: str) -> None:
    text = starter(devices)
    _, built = build_text(tmp_path, text, "panel.py")
    _, first = build_text(tmp_path, starter(CALLS["one call"]))
    assert without_ratings(built.findings) == []
    assert outcome(built) == outcome(first)
    assert names_on(tmp_path, text, "C1")["aux[5]"] == ("AUX1", "aux[5]")


# The interlock's two plugs have no pins, so either one can take either contactor.
INTERLOCKED = (
    HEAD
    + "with MAIN:\n"
    + '    MI1 = MechInterlock("MI1")\n'
    + '    C1 = Contactor("C1")\n'
    + '    C2 = Contactor("C2")\n'
    + "{calls}"
    + '    C1.spare("A1", "A2", "poles")\n'
    + '    C2.spare("A1", "A2", "poles")\n'
)
SWAPPED = {
    "the contactors mount the interlock": ("    C1.mount(MI1)\n", "    C2.mount(MI1)\n"),
    "the interlock mounts the contactors": ("    MI1.mount(C1)\n", "    MI1.mount(C2)\n"),
}


@pytest.mark.parametrize("calls", list(SWAPPED.values()), ids=list(SWAPPED))
def test_the_order_of_the_calls_changes_no_pair(tmp_path: Path, calls: tuple[str, str]) -> None:
    hosts = []
    for order in (calls, calls[::-1]):
        _, built = build_text(tmp_path, INTERLOCKED.replace("{calls}", "".join(order)))
        assert built.findings == []
        hosts.append(next(d.hosts for d in built.devices if d.tag == "MI1"))
    assert hosts == [("C1", "C2"), ("C1", "C2")]


# ── stacks ──────────────────────────────────────────────────────────────

BLOCKS = '    B1, B2, B3 = NOBlock("B1"), NCBlock("B2"), EndBlock("B3")\n'
STACKS = {
    "a list under a keyword": '    PB1 = Operator("PB1").mount(seat=[B1, B2, B3])\n',
    "a positional list": '    PB1 = Operator("PB1").mount([B1, B2, B3])\n',
    "positional devices": '    PB1 = Operator("PB1").mount(B1, B2, B3)\n',
    "one call for each block": (
        '    PB1 = Operator("PB1").mount(B1)\n    B1.mount(seat=B2)\n    B2.mount(B3)\n'
    ),
}
STACK_ROWS = (
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1.block[1], PB1.block[2].nc, PB1.block[3]): load(R1)\n"
)


def stack(devices: str) -> str:
    return (
        HEAD
        + "with MAIN:\n"
        + '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")\n'
        + BLOCKS
        + devices
        + STACK_ROWS
    )


@pytest.mark.parametrize("devices", list(STACKS.values()), ids=list(STACKS))
def test_a_list_is_a_stack_from_front_to_back(tmp_path: Path, devices: str) -> None:
    text = stack(devices)
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    # Each block's host is the device in front of it. Rows name every block on PB1.
    hosts = {d.tag: d.host for d in built.devices if d.host}
    assert hosts == {"B1": "PB1", "B2": "B1", "B3": "B2"}
    assert names_on(tmp_path, text, "PB1") == {
        "block[1]": ("B1", "block"),
        "block[2]": ("B2", "block"),
        "block[3]": ("B3", "block"),
    }
    _, first = build_text(tmp_path, stack(STACKS["a list under a keyword"]))
    assert outcome(built) == outcome(first)


# ── identical faces with pins ───────────────────────────────────────────

# A rack of five relay sockets with pins, and six relays that plug into it.
RELAYS = '    X1 = Rack("X1")\n' + "".join(
    f'    K{n} = PlugRelay("K{n}").spare()\n' for n in range(1, 7)
)
EVERY_FACE = "X1.mount(s1=K1), X1.mount(s2=K1), X1.mount(s3=K1), X1.mount(s4=K1) or X1.mount(s5=K1)"


def racked(calls: str) -> str:
    return HEAD + "with MAIN:\n" + RELAYS + calls + "    X1.spare()\n"


def sockets(tmp_path: Path, text: str) -> dict[str, str]:
    """Return the tag of the relay on each socket of X1 that the recorder paired."""
    _, project = recorded(tmp_path, text)
    x1 = project.device("X1")
    return {face: partner.tag for face in x1.attach if (partner := x1.partner(face))}


FILLED = {
    "K1 then K2": ("    X1.mount(K1, K2)\n", {"s1": "K1", "s2": "K2"}),
    "K2 then K1": ("    X1.mount(K2, K1)\n", {"s1": "K2", "s2": "K1"}),
    "three relays": ("    X1.mount(K3, K1, K2)\n", {"s1": "K3", "s2": "K1", "s3": "K2"}),
}


@pytest.mark.parametrize(("calls", "held"), list(FILLED.values()), ids=list(FILLED))
def test_one_call_fills_identical_faces_in_the_order_of_the_type(
    tmp_path: Path, calls: str, held: dict[str, str]
) -> None:
    text = racked(calls)
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert sockets(tmp_path, text) == held


def test_one_device_on_a_choice_of_identical_faces_is_a_misfit(tmp_path: Path) -> None:
    text = racked("    X1.mount(K1)\n")
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-misfit", path, line_of(text, "X1.mount("))
    assert finding.message == "fits X1 in 5 ways"
    assert caret_text(finding) == "K1"
    assert finding.hint == "name the face: " + EVERY_FACE


def test_a_device_mounted_from_the_single_side_names_the_faces(tmp_path: Path) -> None:
    text = racked("    K1.mount(X1)\n")
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-misfit", path, line_of(text, "K1.mount("))
    assert finding.message == "fits K1 in 5 ways"
    assert finding.hint == (
        "name the face: K1.mount(s1=X1), K1.mount(s2=X1), K1.mount(s3=X1), K1.mount(s4=X1) or "
        "K1.mount(s5=X1)"
    )


def test_a_keyword_picks_one_of_identical_faces(tmp_path: Path) -> None:
    text = racked("    X1.mount(s2=K1)\n    K2.mount(s3=X1)\n")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert sockets(tmp_path, text) == {"s2": "K1", "s3": "K2"}


BY_PLACE = "because 2 calls fill the relay sockets of X1 by place, and each call starts at the first free one."
REFILLED = {
    "two calls": (
        "    X1.mount(K1, K2)\n    X1.mount(K3, K4)\n",
        f"K1, K2, K3 and K4 are mounted on the s1 and s2 faces of X1, {BY_PLACE}",
        "list every device in one call, X1.mount(K1, K2, K3, K4), or name the face of each, "
        "such as X1.mount(s1=K1)",
    ),
    # The keyword holds s1 in any call, so both calls start at s2.
    "two calls and a keyword": (
        "    X1.mount(K1, K2)\n    X1.mount(K3, K4)\n    X1.mount(s1=K5)\n",
        f"K1, K2, K3 and K4 are mounted on the s2 and s3 faces of X1, {BY_PLACE}",
        "list every device in one call, X1.mount(K1, K2, K3, K4, s1=K5), or name the face of "
        "each, such as X1.mount(s2=K1)",
    ),
    # One call with all six would not fit the five sockets either.
    "more devices than faces": (
        "    X1.mount(K1, K2, K3)\n    X1.mount(K4, K5, K6)\n",
        f"K1, K2, K3, K4, K5 and K6 are mounted on the s1, s2 and s3 faces of X1, {BY_PLACE}",
        "mount 1 of these 6 devices on another device, because X1 has 5 relay sockets",
    ),
}


@pytest.mark.parametrize(("calls", "message", "hint"), list(REFILLED.values()), ids=list(REFILLED))
def test_identical_faces_with_pins_never_pool_across_calls(
    tmp_path: Path, calls: str, message: str, hint: str
) -> None:
    # Each call fills the free faces from the first, so the two calls collide there.
    text = racked(calls)
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["mount-misfit"]
    second = calls.splitlines()[1].strip()
    finding = found(built.findings, "mount-misfit", path, line_of(text, second))
    assert finding.message == message
    assert finding.hint == hint


KEYWORDED = {
    "one call": "    X1.mount(K1, K2, s1=K3)\n",
    "two calls": "    X1.mount(K1, K2)\n    X1.mount(s1=K3)\n",
    "two calls, the keyword first": "    X1.mount(s1=K3)\n    X1.mount(K1, K2)\n",
    "from the relay": "    X1.mount(K1, K2)\n    K3.mount(s1=X1)\n",
}


@pytest.mark.parametrize("calls", list(KEYWORDED.values()), ids=list(KEYWORDED))
def test_a_keyword_holds_its_face_before_devices_fill_by_place(tmp_path: Path, calls: str) -> None:
    text = racked(calls)
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert sockets(tmp_path, text) == {"s1": "K3", "s2": "K1", "s3": "K2"}


def test_a_device_with_another_number_of_pins_does_not_fill_by_place(tmp_path: Path) -> None:
    # W1's plug has three pins, so it pairs with no socket of X1. K1 is then alone.
    text = racked('    W1 = WideRelay("W1").spare()\n    X1.mount(K1, W1)\n')
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-misfit", path, line_of(text, "X1.mount("))
    assert [caret_text(finding)] == ["K1"]
    assert finding.message == "fits X1 in 5 ways"


INTERLOCK_KEYWORDS = {
    "one call": "    MI1.mount(C1, left=C2)\n",
    "two calls": "    MI1.mount(C1)\n    MI1.mount(left=C2)\n",
    "two calls, the keyword first": "    MI1.mount(left=C2)\n    MI1.mount(C1)\n",
}


@pytest.mark.parametrize("calls", list(INTERLOCK_KEYWORDS.values()), ids=list(INTERLOCK_KEYWORDS))
def test_a_keyword_holds_an_interchangeable_face(tmp_path: Path, calls: str) -> None:
    text = INTERLOCKED.replace("{calls}", calls)
    _, built = build_text(tmp_path, text)
    assert built.findings == []
    _, project = recorded(tmp_path, text)
    mi1 = project.device("MI1")
    assert {face: partner.tag for face in mi1.attach if (partner := mi1.partner(face))} == {
        "left": "C2",
        "right": "C1",
    }


# The interlock has two plugs, and three contactors take it.
CROWDED = INTERLOCKED.replace(
    "{calls}", '    C3 = Contactor("C3")\n{calls}    C3.spare("A1", "A2", "poles")\n'
)


def test_a_block_on_more_devices_than_its_plugs_counts_every_plug(tmp_path: Path) -> None:
    # A keyword puts MI1's left plug on C1. Its right plug is free, and two calls want it.
    text = CROWDED.replace(
        "{calls}", "    MI1.mount(left=C1)\n    C2.mount(MI1)\n    C3.mount(MI1)\n"
    )
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-twice", path, line_of(text, "C3.mount("))
    assert finding.message == "MI1 is mounted on C1, C2 and C3, and it has 2 mech-interlock plugs."
    assert finding.hint == "mount MI1 on 2 devices only"


# ── names follow the settled faces ──────────────────────────────────────


def test_blocks_are_named_by_the_faces_that_hold_them(tmp_path: Path) -> None:
    # A keyword puts B2 on the first seat of PB1, so B1 settles on the second.
    text = (
        HEAD
        + "with MAIN:\n"
        + '    B1, B2 = EndBlock("B1").spare(), EndBlock("B2").spare()\n'
        + '    PB1 = TwinOperator("PB1").mount(B1)\n'
        + "    PB1.mount(left=B2)\n"
    )
    assert names_on(tmp_path, text, "PB1") == {
        "block[1]": ("B2", "block"),
        "block[2]": ("B1", "block"),
    }


# ── a cycle ─────────────────────────────────────────────────────────────


def test_devices_mounted_on_each_other_are_a_cycle(tmp_path: Path) -> None:
    text = (
        HEAD
        + "with MAIN:\n"
        + '    B1, B2 = NOBlock("B1"), NCBlock("B2")\n'
        + "    B1.mount(plug=B2)\n"
        + "    B2.mount(plug=B1)\n"
        + "    B1.spare()\n"
        + "    B2.spare()\n"
    )
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["mount-cycle"]
    finding = found(built.findings, "mount-cycle", path, line_of(text, "B2.mount("))
    assert finding.message == "B1 and B2 are mounted on each other."
    assert finding.hint == "remove one of these .mount() calls"


# ── mistakes ────────────────────────────────────────────────────────────


def test_two_blocks_that_fit_each_other_both_ways_are_a_misfit(tmp_path: Path) -> None:
    # Each block has a plug and a seat, so either one could hold the other.
    text = HEAD + 'with MAIN:\n    B1 = NOBlock("B1").mount(NCBlock("B2").spare()).spare()\n'
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-misfit", path, line_of(text, "B1 = "))
    assert finding.message == "fits B1 in 2 ways"
    assert caret_text(finding) == 'NCBlock("B2").spare()'
    assert finding.hint == "name the face: B1.mount(plug=B2) or B1.mount(seat=B2)"


def test_a_keyword_that_names_no_face(tmp_path: Path) -> None:
    text = starter(OL1 + mounting(".mount(back=OL1)"))
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "mount-face", path, line_of(text, "C1 = "))
    assert finding.message == "C1 and OL1 have no face back"
    assert caret_text(finding) == "back=OL1"
    assert finding.hint == (
        "write a face of C1 or OL1: line=, load=, coil_socket=, side=, front= or top="
    )


def test_a_face_prefix_must_name_a_face_of_the_type() -> None:
    with pytest.raises(TypeError) as raised:

        @dataclass(kw_only=True)
        class Trip(Device):
            trip = Contact(nc=("95", "96"), guards="back:coil")
            top = Attach(kind="k", plug=True)

    assert str(raised.value) == (
        "Trip.trip: the Contact trip of Trip names the face back, which Trip doesn't have. "
        "Hint: use a face of Trip: top."
    )


def test_a_face_prefix_in_a_type_with_no_face() -> None:
    with pytest.raises(TypeError, match=r"declare the face in Bare: top = Attach\(\.\.\.\)"):

        @dataclass(kw_only=True)
        class Bare(Device):
            coil = Load("A1", "A2")
            trip = Contact(nc=("95", "96"), guards="top:coil")


def test_a_name_with_a_colon_that_names_no_face_is_read_on_the_type() -> None:
    # back is no face of the type, so "back:coil" is the name of the type's own coil.
    @dataclass(kw_only=True)
    class Colon(Device):
        coil = Load("back:coil", "A2")
        trip = Contact(nc=("95", "96"), guards="back:coil")
        top = Attach(kind="k", plug=True)

    assert Colon.trip.guards == "back:coil"
    assert split_face("back:coil", ["top"]) == (None, "back:coil")
    assert split_face("top:coil", ["top"]) == ("top", "coil")


def test_a_name_that_reads_both_ways_is_refused() -> None:
    with pytest.raises(TypeError) as raised:

        @dataclass(kw_only=True)
        class Both(Device):
            coil = Load("top:coil", "A2")
            trip = Contact(nc=("95", "96"), guards="top:coil")
            top = Attach(kind="k", plug=True)

    assert str(raised.value) == (
        "Both.trip: the Contact trip of Both names top:coil, a part or pin of the device on the "
        "face top, and Both has a part or pin of that name too. Hint: rename the face top."
    )


# ── add to a device before you use it ───────────────────────────────────

ROW = 'with Sheet("S"):\n    with power(DC_24V): load(M1)\n'
M1 = '    M1 = Contactor("M1")\n'
# Each case uses M1, and then a call puts AUX1's plug into M1's socket. The case names M1's
# first use.
LATE = {
    "a row": (M1 + ROW + "with MAIN:\n    M1.mount(AUX1)\n", "load(M1)"),
    ".pin()": ('    M1 = Contactor("M1").pin("A2", DC_0V)\n    M1.mount(AUX1)\n', "M1 = "),
    ".spare()": ('    M1 = Contactor("M1").spare("A1")\n    M1.mount(AUX1)\n', "M1 = "),
    "the other direction": ('    M1 = Contactor("M1").spare("A1")\n    AUX1.mount(M1)\n', "M1 = "),
}


def recorded(tmp_path: Path, text: str) -> tuple[Path, ferrule.RecordedProject]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.record(path)


def late(project: ferrule.RecordedProject) -> list[str]:
    return [f.message for f in project.findings if f.code == "mount-late"]


@pytest.mark.parametrize(("devices", "use"), list(LATE.values()), ids=list(LATE))
def test_a_mount_on_a_device_in_use_is_late(tmp_path: Path, devices: str, use: str) -> None:
    text = HEAD + "with MAIN:\n" + AUX + devices
    path, project = recorded(tmp_path, text)
    first = line_of(text, use)
    call = devices.splitlines()[-1].strip()
    finding = found(project.findings, "mount-late", path, line_of(text, call))
    assert late(project) == [f"M1 is already in use (line {first}); its assembly is settled"]
    assert caret_text(finding) == call
    assert finding.frames[1].where.line == first
    assert finding.frames[1].label == "M1 is first used here"
    assert finding.hint == (
        "add to M1 before you use it, such as on the line that declares it: "
        "Contactor(...).mount(...)"
    )


def test_a_mount_after_a_use_in_its_chain_says_to_mount_first(tmp_path: Path) -> None:
    text = HEAD + "with MAIN:\n" + AUX + '    M1 = Contactor("M1").spare("A1").mount(AUX1)\n'
    path, project = recorded(tmp_path, text)
    finding = found(project.findings, "mount-late", path, line_of(text, "M1 = "))
    assert finding.hint == (
        "add to M1 before you use it, with .mount() first in the chain: "
        "Contactor(...).mount(...).spare(...)"
    )


# The overload plugs into the contactor. Each case uses one of them, then mounts them in the
# direction that the case names. Only a use of the contactor, which takes the plug, is late.
USED_FIRST = {
    "OL1": '    OL1 = Overload("OL1").spare("95", "96")\n    C1 = Contactor("C1")\n',
    "C1": '    OL1 = Overload("OL1")\n    C1 = Contactor("C1").spare("A1")\n',
}
PREPARED = {
    f"{used} used first, {call}": (
        f"{devices}    {call}\n",
        ["C1"] if used == "C1" else [],
    )
    for used, devices in USED_FIRST.items()
    for call in ("C1.mount(OL1)", "OL1.mount(C1)")
}


@pytest.mark.parametrize(("devices", "tags"), list(PREPARED.values()), ids=list(PREPARED))
def test_a_device_that_plugs_in_may_be_used_first(
    tmp_path: Path, devices: str, tags: list[str]
) -> None:
    _, project = recorded(tmp_path, HEAD + "with MAIN:\n" + devices)
    assert [message.split()[0] for message in late(project)] == tags


def test_an_interlock_mounted_on_a_contactor_after_its_rows_is_late(tmp_path: Path) -> None:
    # The interlock gives C1 no part to name, but C1's socket takes its plug, so C1 gains it.
    text = (
        HEAD
        + "with MAIN:\n"
        + '    MI1 = MechInterlock("MI1")\n'
        + '    C1 = Contactor("C1")\n'
        + 'with Sheet("S"):\n'
        + "    with power(DC_24V): load(C1)\n"
        + "with MAIN:\n"
        + "    MI1.mount(left=C1)\n"
    )
    path, project = recorded(tmp_path, text)
    found(project.findings, "mount-late", path, line_of(text, "MI1.mount("))
    first = line_of(text, "load(C1)")
    assert late(project) == [f"C1 is already in use (line {first}); its assembly is settled"]


NOT_LATE = {
    "a chain that mounts first": '    M1 = Contactor("M1").mount(AUX1).spare("A1")\n',
    "a row after the mount": '    M1 = Contactor("M1").mount(AUX1)\n' + ROW,
    # AUX1 is declared unused before the mount, and it plugs into M1, which nothing has used.
    "a block used first": M1 + "    M1.mount(AUX1)\n",
}


@pytest.mark.parametrize("devices", list(NOT_LATE.values()), ids=list(NOT_LATE))
def test_a_mount_before_the_device_is_used_is_not_late(tmp_path: Path, devices: str) -> None:
    _, project = recorded(tmp_path, HEAD + "with MAIN:\n" + AUX + devices)
    assert late(project) == []


# ── two devices that fit no face of each other ─────────────────────────

SMALL = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Load, Pin, Return
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""
LOAD_R1 = 'with Sheet("S"):\n    with power(P, ret=N): load(R1)\n'
RELAY_R1 = 'ControlRelay("R1").spare("contact")'
# Each case: R1, which a row loads, and a device that has no use except the mount.
MISFITS = {
    "a suppressor on a relay": (RELAY_R1, "Suppressor()"),
    "a relay on a relay": (RELAY_R1, "ControlRelay()"),
    "a socket on a contactor": ('Contactor("R1").spare("poles")', "RelaySocket()"),
    "an interlock on a relay": (RELAY_R1, 'MechInterlock("B9")'),
    "an overload on a relay": (RELAY_R1, 'Overload("OL1")'),
    "a relay in the socket of another": (
        'ADC_782_2C_24D("R1").spare("contact[1..2]")',
        "RelaySocket()",
    ),
}


def codes_of(tmp_path: Path, decls: str, rows: str) -> list[str]:
    """Return the code of each finding of SMALL with *decls* in its location and *rows* after it."""
    text = SMALL + "".join(f"    {line}\n" for line in decls.splitlines()) + rows
    _, built = build_all(tmp_path, text)
    package(built)
    return [f.code for f in without_ratings(built.findings)]


@pytest.mark.parametrize("call", ["other.mount(R1)", "R1.mount(other)"])
@pytest.mark.parametrize("other_first", [False, True], ids=["R1 first", "R1 last"])
@pytest.mark.parametrize(("relay", "other"), MISFITS.values(), ids=list(MISFITS))
def test_a_misfit_is_one_finding_whichever_device_calls(
    tmp_path: Path, relay: str, other: str, other_first: bool, call: str
) -> None:
    decls = [f"R1 = {relay}", f"other = {other}"]
    assert codes_of(tmp_path, "\n".join([*decls[:: -1 if other_first else 1], call]), LOAD_R1) == [
        "mount-misfit"
    ]


def test_a_second_socket_of_one_relay_is_one_finding(tmp_path: Path) -> None:
    sockets = 'RelaySocket("S1"), RelaySocket("S2")'
    assert codes_of(tmp_path, f"R1 = {RELAY_R1}\nR1.mount({sockets})", LOAD_R1) == ["mount-misfit"]


@pytest.mark.parametrize("r1_first", [False, True], ids=["R1 last", "R1 first"])
@pytest.mark.parametrize(
    ("other", "wired", "rows", "lost"),
    [
        (
            'ControlRelay("other")',
            'H1.pin("X1", P).pin("X2", And(other.contact, N))',
            "",
            ["other:A1 is unconnected", "other:A2 (Return) is unconnected"],
        ),
        (
            'Overload("other").spare("1L1", "2T1", "3L2", "4T2", "5L3", "6T3", "97..98")',
            'H1.pin("X1", other["96"]).pin("X2", N)',
            "",
            [
                'nothing else connects other["96"], and other:95 on the other side of its pole is '
                "unconnected too"
            ],
        ),
        (
            'Contactor("other")',
            'other.pin({"2T1": N, "4T2": N, "6T3": N})\nH1.pin("X1", P).pin("X2", N)',
            "    with power(P, ret=N): load(other)\n",
            [f"other:{pin} is unconnected" for pin in ("1L1", "3L2", "5L3")],
        ),
        ('Contactor("other")', 'H1.pin("X1", P).pin("X2", N)\nother.pin("A1", P)', "", None),
    ],
    ids=["a relay with no coil", "an overload with no feed", "open poles", "a coil half wired"],
)
def test_a_misfit_hides_no_finding_about_a_device_that_the_file_uses(
    tmp_path: Path, other: str, wired: str, rows: str, lost: list[str] | None, r1_first: bool
) -> None:
    lines = [f"R1 = {RELAY_R1}", f"other = {other}"][:: 1 if r1_first else -1]
    lines += ['H1 = PilotLight("H1")', *wired.splitlines()]
    text = SMALL + "".join(f"    {line}\n" for line in lines)
    said = []
    for call in ("", "    other.mount(R1)\n"):
        _, built = build_all(tmp_path, text + call + LOAD_R1 + rows)
        said.append(sorted(f.message for f in without_ratings(built.findings)))
    # The mount adds its own finding, and it takes none away.
    assert said[1] == sorted([*said[0], "fits no face of other"])
    assert lost is None or said[0] == sorted(lost)


@pytest.mark.parametrize("order", ["C1, k", "k, C1"])
def test_a_misfit_in_a_call_does_not_depend_on_its_place_there(tmp_path: Path, order: str) -> None:
    decls = 's = RelaySocket()\nk = ControlRelay("R1").spare("contact")\nR1 = k\n'
    decls += f'C1 = Contactor("C1")\ns.mount({order})\nC1.spare("poles")'
    assert codes_of(tmp_path, decls, LOAD_R1) == ["mount-misfit"]


ICE_CUBE = 'ADC_782_2C_24D("R1").spare("contact[1..2]")'
# Each case: the relay R1, and the statement that puts a suppressor and a socket with it.
WITH_A_SUPPRESSOR = {
    "the socket calls": (ICE_CUBE, "s = RelaySocket()\ns.mount(R1, Suppressor())"),
    "the suppressor first": (ICE_CUBE, "s = RelaySocket()\ns.mount(Suppressor(), R1)"),
    "two calls": (ICE_CUBE, "s = RelaySocket()\ns.mount(R1)\ns.mount(Suppressor())"),
    "two calls, the suppressor first": (
        ICE_CUBE,
        "s = RelaySocket()\ns.mount(Suppressor())\ns.mount(R1)",
    ),
    "a socket with a tag": (ICE_CUBE, 's = RelaySocket("S1")\ns.mount(R1, Suppressor())'),
    "a suppressor with a tag": (ICE_CUBE, 's = RelaySocket()\ns.mount(R1, Suppressor("V1"))'),
    "the relay calls": (ICE_CUBE, "R1.mount(RelaySocket(), Suppressor())"),
    "the suppressor is the misfit": (
        RELAY_R1,
        "class Plain(RelaySocket):\n"
        '    module = Attach("A1", "A2", kind="other")\ns = Plain()\ns.mount(R1, Suppressor())',
    ),
}


@pytest.mark.parametrize("r1_first", [False, True], ids=["R1 last", "R1 first"])
@pytest.mark.parametrize(
    ("relay", "mounts"), WITH_A_SUPPRESSOR.values(), ids=list(WITH_A_SUPPRESSOR)
)
def test_a_suppressor_beside_a_misfit_adds_no_finding(
    tmp_path: Path, relay: str, mounts: str, r1_first: bool
) -> None:
    first, *rest = mounts.splitlines()
    lines = [f"R1 = {relay}", *mounts.splitlines()]
    if not r1_first and first.startswith("s = "):
        lines = [first, f"R1 = {relay}", *rest]
    assert codes_of(tmp_path, "\n".join(lines), LOAD_R1) == ["mount-misfit"]


@pytest.mark.parametrize("r1_first", [False, True], ids=["R1 last", "R1 first"])
@pytest.mark.parametrize(
    ("socket", "more", "said"),
    [
        # The file uses the socket, so its other pins keep their findings.
        ('RelaySocket("S1")', 's.pin("A1", P)', ["unconnected-pin"] * 3),
        # A relay names its contacts, so it needs a tag whatever else is on the socket.
        ("RelaySocket()", "s.mount(ControlRelay())", ["unconnected-pin"] * 4 + ["untagged"]),
        ("RelaySocket()", 'H1 = PilotLight("H1").pin("X1", P)', ["unconnected-pin"]),
        ("RelaySocket()", 'CR2 = ControlRelay("CR2")', ["device-unused"]),
    ],
    ids=["a wire on the socket", "a relay with no tag", "an open lamp", "an unused relay"],
)
def test_a_misfit_beside_a_suppressor_hides_no_other_mistake(
    tmp_path: Path, socket: str, more: str, said: list[str], r1_first: bool
) -> None:
    lines = [f"R1 = {ICE_CUBE}", f"s = {socket}"][:: 1 if r1_first else -1]
    lines += ["s.mount(R1, Suppressor())", more]
    assert sorted(codes_of(tmp_path, "\n".join(lines), LOAD_R1)) == sorted(["mount-misfit", *said])


@pytest.mark.parametrize("k1_first", [False, True], ids=["K1 last", "K1 first"])
@pytest.mark.parametrize(
    "call",
    [
        "K1.mount(OL1)\nOL1.mount(other)",
        "OL1.mount(K1, other)",
        "K1.mount(OL1, other)",
    ],
    ids=["two calls", "the overload calls", "the contactor calls"],
)
def test_a_misfit_on_a_mounted_overload_hides_none_of_its_pins(
    tmp_path: Path, call: str, k1_first: bool
) -> None:
    decls = ['K1 = Contactor("K1").spare("poles")', 'OL1 = Overload("OL1")']
    lines = [*decls[:: 1 if k1_first else -1], 'other = RelaySocket("B9")', *call.splitlines()]
    rows = LOAD_R1.replace("R1", "K1")
    said = codes_of(tmp_path, "\n".join(lines), rows)
    without = codes_of(tmp_path, "\n".join([*lines[:2], "K1.mount(OL1)"]), rows)
    assert "unconnected-pin" in without
    assert sorted(said) == sorted(["mount-misfit", *without])


@pytest.mark.parametrize(
    "parts",
    ['a, z = Pin("a"), Pin("z")', 'lamp = Load("a", Return("z"))'],
    ids=["a lone pin", "a load"],
)
def test_a_misfit_hides_no_free_pin_of_a_plug(tmp_path: Path, parts: str) -> None:
    kinds = 'class TapSocket(RelaySocket):\n    tap = Attach("A1", kind="tap")\n'
    kinds += f'class Plug(Device):\n    {parts}\n    plug = Attach("a", kind="tap", plug=True)\n'
    text = SMALL.replace("P, N =", kinds + "P, N =")
    text += f'    R1 = {ICE_CUBE}\n    s = TapSocket("S1")\n    s.mount(R1, Plug("Q1"))\n'
    _, built = build_all(tmp_path, text + LOAD_R1)
    said = [f.message for f in without_ratings(built.findings)]
    assert [message for message in said if message.startswith("Q1:z")]


def test_a_second_suppressor_for_a_device_that_fits_nowhere_is_a_misfit_too(tmp_path: Path) -> None:
    # K1 has one face for a suppressor, so the second one fits nowhere once K1 is mounted.
    decls = f'R1 = {RELAY_R1}\nK1 = Contactor("K1").spare("poles")\nR1.mount(K1, Suppressor()'
    assert codes_of(tmp_path, f"{decls})", LOAD_R1) == ["mount-misfit"]
    assert codes_of(tmp_path, f"{decls}, Suppressor())", LOAD_R1) == ["mount-misfit"] * 2


def test_an_interlock_beside_a_misfit_covers_one_more_contactor(tmp_path: Path) -> None:
    """K1 doesn't fit R1. The interlock then joins K1 and K2, and has no plug left for K3."""
    spare = '.spare("coil", "poles")'
    others = "".join(f', Contactor("K{n}"){spare}' for n in (2, 3))
    call = f'R1.mount(Contactor("K1"){spare}, MechInterlock("I1"){others})'
    _, built = build_all(tmp_path, f"{SMALL}    R1 = {RELAY_R1}\n    {call}\n{LOAD_R1}")
    misfits = [f.message for f in built.findings if f.code == "mount-misfit"]
    assert misfits == ["fits no face of R1"] * 2


@pytest.mark.parametrize("block", ['AuxBlock(aux="NO")', 'TimerBlock(on_delay="3 s")'])
def test_a_block_on_two_contactors_stops_no_page(tmp_path: Path, block: str) -> None:
    decls = f"b = {block}\n" + "".join(
        f'{tag} = Contactor("{tag}").mount(b).spare("poles")\n' for tag in ("C1", "C2")
    )
    rows = 'with Sheet("S"):\n    with power(P, ret=N): load(C1); load(C2)\n'
    assert codes_of(tmp_path, decls, rows) == ["mount-twice"]


# ── a face that names a pin that the type doesn't have ─────────────────

SOCKET = """\
class Socket(Device):
    coil = Load("A1", Return("A2"), symbol="coil")
    c, d = Pin("13"), Pin("14")
    relay = Attach("A1", "A2", "13", "99", kind="relay")
"""


@pytest.mark.parametrize(
    "decls",
    [
        'R1 = ControlRelay("R1").mount(Socket()).spare("contact")',
        's = Socket()\nR1 = ControlRelay("R1").spare("contact")\ns.mount(R1)',
        'R1 = ControlRelay("R1").mount(Socket()).spare("contact")\n'
        'R2 = ControlRelay("R2").mount(relay=Socket()).spare("contact", "coil")',
        's = Socket("S1")\nR1 = ControlRelay("R1").mount(s).spare("contact")',
        's = Socket("S1")\nR1 = ControlRelay("R1").spare("contact")\ns.mount(R1)',
        's = Socket("S1")\nR1 = ControlRelay("R1").spare("contact")\ns.mount(relay=R1)',
    ],
    ids=[
        *("the relay calls", "the socket calls", "two sockets"),
        *("a socket with a tag", "a socket with a tag calls", "a socket names the face"),
    ],
)
def test_a_face_with_an_unknown_pin_is_one_finding(tmp_path: Path, decls: str) -> None:
    text = SMALL.replace("P, N =", SOCKET + "P, N =")
    text += "".join(f"    {line}\n" for line in decls.splitlines()) + LOAD_R1
    path, built = build_all(tmp_path, text)
    package(built)
    assert [f.code for f in without_ratings(built.findings)] == ["unknown-pin"]
    finding = found(built.findings, "unknown-pin", path, line_of(text, "relay = Attach("))
    assert finding.message == "the relay face of Socket names 99, which Socket doesn't have"
    assert caret_text(finding) == '"99"'
    assert finding.hint == "use a pin of Socket: A1, A2, 13, 14"


def test_a_face_of_a_base_class_with_an_unknown_pin_is_a_finding_at_the_class(
    tmp_path: Path,
) -> None:
    kind = "class IceCube(RelaySocket):\n    relay = Attach("
    kind += '"K1", "K2", "COM", "NO", kind="relay", numbers=("A1", "A2", "13", "14"))\n'
    text = SMALL.replace("P, N =", kind + "P, N =")
    text += f"    R1 = {RELAY_R1.replace('.spare', '.mount(IceCube()).spare')}\n"
    text += (
        f"    R2 = {RELAY_R1.replace('.spare', '.mount(IceCube()).spare').replace('R1', 'R2')}\n"
    )
    path, built = build_all(tmp_path, text + LOAD_R1 + "    with power(P, ret=N): load(R2)\n")
    assert [f.code for f in without_ratings(built.findings)] == ["unknown-pin"]
    finding = found(built.findings, "unknown-pin", path, line_of(text, "class IceCube"))
    assert finding.message == (
        "the module face of IceCube names A1 and A2, which IceCube doesn't have"
    )
    assert (
        finding.hint == "declare module again in IceCube, and use a pin of IceCube: K1, K2, COM, NO"
    )


def test_a_face_of_the_users_base_class_is_a_finding_at_the_face(tmp_path: Path) -> None:
    text = SMALL.replace("P, N =", SOCKET + "class Mine(Socket): pass\n" + "P, N =")
    text += f"    R1 = {RELAY_R1.replace('.spare', '.mount(Mine()).spare')}\n" + LOAD_R1
    path, built = build_all(tmp_path, text)
    assert [f.code for f in without_ratings(built.findings)] == ["unknown-pin"]
    finding = found(built.findings, "unknown-pin", path, line_of(text, "relay = Attach("))
    assert finding.message == "the relay face of Socket names 99, which Socket doesn't have"
    assert finding.hint == "use a pin of Socket: A1, A2, 13, 14"


# ── a part class that mounts its own accessories ───────────────────────


def test_a_part_class_mounts_on_init(tmp_path: Path) -> None:
    # Starter, a type of this test only, mounts an overload on itself in __post_init__.
    path = tmp_path / "panel.py"
    path.write_text(HEAD + 'with MAIN:\n    C1 = Starter("C1").spare()\n', encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == []
    c1, overload = project.device("C1"), project.device("C1OL")
    assert overload.host is c1
    assert c1.mounted == [overload]
    assert c1.partner("load") is overload


# ── a plug pin carries no wire ──────────────────────────────────────────

LANDING = (
    HEAD
    + "with MAIN:\n"
    + OL1
    + '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
    + '    C1 = Contactor("C1").mount(OL1).spare("coil", "1L1", "3L2", "5L3")\n'
    + '    C2 = Contactor("C2").spare("coil")\n'
    + 'with Sheet("S"):\n'
    + "    with power(L1, L2, L3):\n"
    + "        with wire(C2): feed(OL1.poles)\n"
    + "    with power(OL1.poles): load(MTR1)\n"
)


def test_a_wire_to_a_mounted_plug_pin_lands_on_the_socket_pin(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, LANDING)
    landed = {(str(w.start), str(w.end)) for w in built.wires}
    assert {("C2:2T1", "C1:2T1"), ("C2:4T2", "C1:4T2"), ("C2:6T3", "C1:6T3")} <= landed
    assert not [end for ends in landed for end in ends if end in ("OL1:1L1", "OL1:3L2", "OL1:5L3")]
    # The drawing still draws each wire to the overload, as the row does.
    drawn = {tuple(map(str, w.drawn)) for w in built.wires if w.drawn}
    assert {("C2:2T1", "OL1:1L1"), ("C2:4T2", "OL1:3L2"), ("C2:6T3", "OL1:5L3")} <= drawn
    assert {str(w.id) for w in built.wires} >= {"C2:2T1>OL1:1L1"}
