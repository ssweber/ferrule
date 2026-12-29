"""Fitting: plugs into sockets, stacks of blocks, and the parts that a block adds to its host.

The device types here exist only for the tests. Their labels come from no
datasheet, so none of them belongs in the type catalog.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from test_build import build_all, build_text, caret_text, found
from texts import printed

import ferrule

TYPES = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.findings import finding, site
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Joins, Jumper, Load, Pin, Source, Through


@dataclass(kw_only=True)
class Operator(Device):
    socket = Attach(kind="pb-block")


@dataclass(kw_only=True)
class NOBlock(Device):
    parts_on_host = True
    block = Contact(no=("13", "14"))
    plug = Attach(kind="pb-block", plug=True)
    socket = Attach(kind="pb-block")


@dataclass(kw_only=True)
class NCBlock(Device):
    parts_on_host = True
    block = Contact(nc=("21", "22"))
    plug = Attach(kind="pb-block", plug=True)
    socket = Attach(kind="pb-block")


@dataclass(kw_only=True)
class OtherNOBlock(NOBlock):
    block = Contact(no=("43", "44"))


@dataclass(kw_only=True)
class EndBlock(Device):
    parts_on_host = True
    block = Contact(no=("33", "34"))
    plug = Attach(kind="pb-block", plug=True)


@dataclass(kw_only=True)
class AuxContactor(Device):
    coil = Load("A1", Return("A2"), default=True)
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True)
    aux = Contact(no=("13", "14"))
    front = Attach(kind="aux-block")
    side = Attach(kind="aux-block")


@dataclass(kw_only=True)
class AuxBlock(Device):
    parts_on_host = True
    aux = Contact(no=("53", "54"))
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class AuxBlock2(Device):
    parts_on_host = True
    aux = Contact(nc=("61", "62"))
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class AuxBlock3(AuxBlock2):
    aux = Contact(nc=("71", "72"))


@dataclass(kw_only=True)
class SameAsBuiltIn(Device):
    parts_on_host = True
    aux = Contact(no=("13", "14"))
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class RelabeledAux(Device):
    parts_on_host = True
    aux = Contact(no=(Pin("a", label="13"), Pin("b", label="14")))
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class BridgeBlock(Device):
    parts_on_host = True
    block = Contact(no=("23", "24"))
    plug = Attach(kind="pb-block", plug=True)
    link = Jumper("23", "plug:13")


@dataclass(kw_only=True)
class GuardBlock(Device):
    parts_on_host = True
    aux = Contact(nc=("81", "82"), guards="plug:coil")
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class GuardAuxBlock(Device):
    parts_on_host = True
    aux = Contact(nc=("81", "82"), guards="plug:aux")
    plug = Attach(kind="aux-block", plug=True)


@dataclass(kw_only=True)
class CheckedBlock(NOBlock):
    @staticmethod
    def check(view):
        on = sum(1 for point in view.points.values() if point is not None)
        label = f"{view.tag} has {len(view.pins)} pins, {on} on points"
        return [finding("block-rule", site(view.where, label), hint="none", level="hint")]


@dataclass(kw_only=True)
class CoilOnly(Device):
    coil = Load("A1", Return("A2"), default=True)
    front = Attach(kind="aux-block")


@dataclass(kw_only=True)
class Latching(Device):
    set = Load("A1", Return("A2"))
    reset = Load("B1", Return("B2"))
    set_face = Attach("set", kind="coil")
    reset_face = Attach("B1", "B2", kind="coil")


@dataclass(kw_only=True)
class Suppressor(Device):
    one = Pin("1")
    two = Pin("2")
    across = Attach("1", "2", kind="coil", plug=True)


MAIN = Location("Main")
with MAIN: L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with MAIN: DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
"""

RELAY = '    R{n} = ControlRelay("R{n}").pin(Return, DC_0V).spare("13", "14")\n'

MOTOR = '    M1 = AuxContactor("M1").mount({fitted}).pin(Return, DC_0V).spare("{unused}")\n'


def line_of(text: str, needle: str) -> int:
    return next(i for i, line in enumerate(text.splitlines(), 1) if needle in line)


def names_on(tmp_path: Path, text: str, tag: str) -> dict[str, tuple[str, str]]:
    """Return the names that rows use on device *tag*, each with the device and part it names."""
    path = tmp_path / "names.py"
    path.write_text(text, encoding="utf-8")
    rec = ferrule.record(path).device(tag)
    return {name: (owner.tag, part) for name, (owner, part) in rec.names.items()}


# ── stacks ──────────────────────────────────────────────────────────────

STACK = TYPES + (
    "with MAIN:\n"
    + "".join(RELAY.format(n=n) for n in (1, 2, 3))
    + '    B1, B2, B3 = NOBlock("B1"), NCBlock("B2"), EndBlock("B3")\n'
    '    PB1 = Operator("PB1").mount(B1, B2, B3)\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1.block[1]): load(R1)\n"
    "        with wire(PB1.block[2].nc): load(R2)\n"
    "        with wire(PB1.block[3]): load(R3)\n"
)


BARE_TYPES = TYPES + (
    "\n\n@dataclass(kw_only=True)\n"
    "class MarkedNOBlock(NOBlock):\n"
    '    block = Contact(no=("53", "54"), default=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Selector(Device):\n"
    '    sw = Contact(no=("1", "2"))\n'
    '    socket = Attach(kind="pb-block")\n'
)

BARE = BARE_TYPES + (
    "with MAIN:\n" + RELAY.format(n=1) + "    {devices}\n"
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire({row}): load(R1)\n"
)


def bare(devices: str, row: str) -> str:
    return BARE.replace("{devices}", devices).replace("{row}", row)


ONE_BLOCK = bare('PB1 = Operator("PB1").mount(NOBlock("B1"))', "PB1")


@pytest.mark.parametrize(
    ("devices", "row", "start"),
    [
        ('PB1 = Operator("PB1").mount(NOBlock("B1"))', "PB1", "PB1:13"),
        ('PB1 = Operator("PB1").mount(NOBlock("B1"))', "PB1.block", "PB1:13"),
        ('PB1 = Operator("PB1").mount(NCBlock("B1"))', "PB1.nc", "PB1:21"),
        ('H1 = Selector("H1").mount(NOBlock("B1")).spare("13", "14")', "H1", "H1:1"),
    ],
    ids=["one block, bare", "one block, named", "one NC block, bare", "own part beside a block"],
)
def test_a_bare_name_means_the_one_part_it_can(
    tmp_path: Path, devices: str, row: str, start: str
) -> None:
    # An operator with no part of its own and one block is that block's contact in a row.
    # A host's own part stays the bare name when a block is fitted beside it.
    _, built = build_text(tmp_path, bare(devices, row), "panel.py")
    assert built.findings == []
    assert ("DC_24V", start) in printed([(w.start, w.end) for w in built.wires])


@pytest.mark.parametrize(
    ("devices", "hint"),
    [
        (
            'PB1 = Operator("PB1").mount(NOBlock("B1"), NCBlock("B2"))',
            "name the part, such as PB1.block[1]; its parts are block[1], block[2]",
        ),
        (
            'PB1 = Operator("PB1").mount(MarkedNOBlock("B1"), NCBlock("B2"))',
            "name the part, such as PB1.block[1]; its parts are block[1], block[2]",
        ),
    ],
    ids=["two blocks", "a block's default mark"],
)
def test_a_bare_name_with_two_blocks_names_none(tmp_path: Path, devices: str, hint: str) -> None:
    # With two blocks a bare PB1 could mean either contact, and a block's own default
    # mark doesn't choose one for the host.
    text = bare(devices, "PB1")
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    assert [f.code for f in project.findings] == ["no-default"]
    finding = found(project.findings, "no-default", path, line_of(text, "wire(PB1)"))
    assert finding.hint == hint


def test_a_stack_of_three_blocks_adds_their_parts_to_the_operator(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, STACK, "panel.py")
    assert built.findings == []
    ends = printed([(w.start, w.end) for w in built.wires])
    assert {("DC_24V", "PB1:13"), ("DC_24V", "PB1:21"), ("DC_24V", "PB1:33")} <= set(ends)
    assert ("PB1:14", "R1:A1") in ends
    # Each block keeps its part, and PB1 gains a name for it. Each block's host is the block
    # below it.
    assert names_on(tmp_path, STACK, "PB1") == {
        "block[1]": ("B1", "block"),
        "block[2]": ("B2", "block"),
        "block[3]": ("B3", "block"),
    }
    blocks = [
        (d.tag, d.type, d.host, d.location, [(p.name, p.pins) for p in d.parts])
        for d in built.devices
        if d.host
    ]
    assert blocks == [
        ("B1", "NOBlock", "PB1", "Main", [("block", ("13", "14"))]),
        ("B2", "NCBlock", "B1", "Main", [("block", ("21", "22"))]),
        ("B3", "EndBlock", "B2", "Main", [("block", ("33", "34"))]),
    ]


NO_ROOM = TYPES + (
    "with MAIN:\n"
    '    B1, B2, B3, B4 = NOBlock("B1"), NCBlock("B2"), EndBlock("B3"), OtherNOBlock("B4")\n'
    '    PB1 = Operator("PB1").mount({fitted}).spare()\n'
)


@pytest.mark.parametrize(
    ("fitted", "message"),
    [
        ("B3, B1", "B3 already takes the pb-block socket on PB1"),
        ("B1, B2, B3, B4", "B1, B2 and B3 already take the pb-block sockets on PB1, B1 and B2"),
    ],
    ids=["after a block with no socket", "after a full stack"],
)
def test_a_block_with_no_free_socket(tmp_path: Path, fitted: str, message: str) -> None:
    text = NO_ROOM.replace("{fitted}", fitted)
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(text, "PB1 = "))
    assert finding.message == message
    assert caret_text(finding) == fitted.split(", ")[-1]
    assert finding.hint == (
        f"remove {fitted.split(', ')[-1]} from PB1.mount(), or mount it on a device with a free "
        "pb-block socket"
    )


def test_a_block_that_fits_no_socket_of_its_host(tmp_path: Path) -> None:
    text = TYPES + (
        'with MAIN:\n    AUX1 = AuxBlock("AUX1")\n    PB1 = Operator("PB1").mount(AUX1).spare()\n'
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(text, "PB1 = "))
    assert finding.message == "fits no face of PB1"
    assert caret_text(finding) == "AUX1"
    assert finding.hint == (
        "remove AUX1 from PB1.mount(), or mount it on a device with a face of kind aux-block"
    )


def test_a_fitted_device_with_no_plug(tmp_path: Path) -> None:
    text = TYPES + (
        'with MAIN:\n    PB2 = Operator("PB2")\n    PB1 = Operator("PB1").mount(PB2).spare()\n'
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(text, "PB1 = "))
    assert finding.message == "fits no face of PB1"
    assert finding.hint == (
        "remove PB2 from PB1.mount(), or declare the face of Operator that goes onto "
        "PB1 with plug=True"
    )


# ── parts that a block adds to its host ─────────────────────────────────

AUX = TYPES + (
    "with MAIN:\n"
    + RELAY.format(n=1)
    + '    AUX1, AUX2 = AuxBlock("AUX1"), AuxBlock2("AUX2")\n'
    + MOTOR.format(
        fitted="AUX1, AUX2", unused='aux[1]", "aux[3]", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3'
    )
    + 'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    '        with wire(M1.aux[2]("7")): load(R1)\n'
    "        load(M1)\n"
)


def test_a_block_adds_its_contact_to_the_hosts_family(tmp_path: Path) -> None:
    # Two sockets with no pins are interchangeable, so each block takes the first free one.
    _, built = build_text(tmp_path, AUX, "panel.py")
    assert built.findings == []
    names = names_on(tmp_path, AUX, "M1")
    assert {name: names[name] for name in names if name.startswith("aux")} == {
        "aux[1]": ("M1", "aux"),
        "aux[2]": ("AUX1", "aux"),
        "aux[3]": ("AUX2", "aux"),
    }
    # The blocks keep their parts. M1's own aux keeps its name, and rows call it aux[1].
    parts = {d.tag: [(p.name, p.pins) for p in d.parts] for d in built.devices}
    assert ("aux", ("13", "14")) in parts["M1"]
    assert parts["AUX1"] == [("aux", ("53", "54"))]
    assert parts["AUX2"] == [("aux", ("61", "62"))]
    # The wire list writes the block's pins under the host's tag, with the block's labels.
    wires = printed([(w.number, w.start, w.end) for w in built.wires])
    assert ("DC_24V", "DC_24V", "M1:53") in wires
    assert ("7", "M1:54", "R1:A1") in wires


def test_a_block_whose_contact_no_row_uses(tmp_path: Path) -> None:
    text = AUX.replace('with wire(M1.aux[2]("7")): load(R1)', "load(R1)")
    # The drawing says nothing of the contact, and its pins are spare.
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert {"M1:53", "M1:54"} <= set(printed(built.spares))
    # A contact with one pin wired is not spare. The finding shows the other pin under M1 and
    # points at the block, where a declaration fixes it.
    path, built = build_text(tmp_path, text + 'AUX1.pin("53", DC_24V)\n', "panel.py")
    line = line_of(text, 'AuxBlock("AUX1")')
    assert [(f.code, f.where.line, f.message) for f in built.findings] == [
        ("unconnected-pin", line, "M1:54 is unconnected"),
    ]
    assert built.findings[0].hint == (
        'connect it in a row, or declare AUX1.pin("54", point), or AUX1.spare("54") if it '
        "stays unwired"
    )
    unused = text.replace('AuxBlock("AUX1"),', 'AuxBlock("AUX1").spare(),')
    _, built = build_text(tmp_path, unused, "panel.py")
    assert built.findings == []
    assert {"M1:53", "M1:54"} <= set(printed(built.spares))
    # A declaration on the block after its host, or on the host by the name rows use, does too.
    for later in ("AUX1.spare()\n", 'AUX1.spare("53", "54")\n', 'M1.spare("aux[2]")\n'):
        _, built = build_text(tmp_path, text + later, "panel.py")
        assert built.findings == []
        assert {"M1:53", "M1:54"} <= set(printed(built.spares))


@pytest.mark.parametrize(
    ("row", "hint", "codes"),
    [
        ("AUX1", "write M1.aux[2]", ["unknown-part"]),
        # AUX1's contact has no NC side, and the recorder says so too.
        ('AUX1.nc("7")', "write M1.aux[2].nc", ["no-nc", "unknown-part"]),
    ],
)
def test_a_block_named_bare_in_a_row(tmp_path: Path, row: str, hint: str, codes: list[str]) -> None:
    text = AUX.replace('M1.aux[2]("7")', row)
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "unknown-part", path, line_of(text, f"wire({row})"))
    assert finding.message == "AUX1 adds its parts to M1"
    assert caret_text(finding) == row
    assert finding.hint == hint
    # The build reports it once.
    assert [f.code for f in built.findings] == codes


def test_a_part_of_a_fitted_block_is_named_on_its_host(tmp_path: Path) -> None:
    text = AUX.replace("wire(M1.aux[2]", "wire(AUX1.aux")
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "unknown-part", path, line_of(text, "wire(AUX1.aux"))
    assert finding.message == "AUX1 adds its parts to M1"
    assert finding.hint == "write M1.aux[2]"
    assert [f.code for f in built.findings] == ["unknown-part"]


def test_a_row_before_the_host_names_a_part_of_a_block(tmp_path: Path) -> None:
    # The row records before M1 takes the block's parts. The build reports it all the same.
    motor = MOTOR.format(
        fitted="AUX1, AUX2", unused='aux[1]", "aux[3]", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3'
    )
    text = (
        AUX.replace(motor, "")
        .replace("wire(M1.aux[2]", "wire(AUX1.aux")
        .replace("        load(M1)\n", "")
    )
    text += "with MAIN:\n" + motor
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "unknown-part", path, line_of(text, "wire(AUX1.aux"))
    assert finding.message == "AUX1 adds its parts to M1"
    assert finding.hint == "write M1.aux[2]"
    # The row still connects the block's contact, so its pins make no finding. M1's coil
    # is in no row, because the rows come before M1.
    assert [f.message for f in built.findings if f.code != "unknown-part"] == [
        "M1:A1 is unconnected"
    ]


def test_a_third_block_on_a_contactor_with_two_sockets(tmp_path: Path) -> None:
    text = AUX.replace(
        '    AUX1, AUX2 = AuxBlock("AUX1"), AuxBlock2("AUX2")\n',
        '    AUX1, AUX2 = AuxBlock("AUX1"), AuxBlock2("AUX2")\n    AUX3 = AuxBlock3("AUX3")\n',
    ).replace(".mount(AUX1, AUX2)", ".mount(AUX1, AUX2, AUX3)")
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(text, "M1 = "))
    assert finding.message == "AUX1 and AUX2 already take the aux-block sockets on M1"
    assert caret_text(finding) == "AUX3"
    # AUX3 adds nothing to M1, and its own contact makes no finding.
    assert [f.code for f in built.findings] == ["mount-misfit"]
    assert [name for name in names_on(tmp_path, text, "M1") if name.startswith("aux")] == [
        "aux[1]",
        "aux[2]",
        "aux[3]",
    ]
    assert names_on(tmp_path, text, "AUX3") == {}


@pytest.mark.parametrize("wrong_first", [False, True], ids=["mounted first", "misfit first"])
def test_a_misfit_hides_no_open_pin_of_a_device_that_another_call_mounts(
    tmp_path: Path, wrong_first: bool
) -> None:
    # OL1 fits no face of the socket, and it stays on K1. The two spellings of the wrong call
    # leave the same findings for its pins.
    said = []
    for wrong in ("x.mount(OL1)", "OL1.mount(x)"):
        calls = ["K1.mount(OL1)", wrong][:: -1 if wrong_first else 1]
        lines = ['K1 = Contactor("K1")', 'OL1 = Overload("OL1")', 'x = RelaySocket("B9")', *calls]
        text = "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        text += 'with Location("Main"):\n' + "".join(f"    {line}\n" for line in lines)
        path, built = build_text(tmp_path, text, "panel.py")
        found(built.findings, "mount-misfit", path, line_of(text, wrong))
        said.append({f.message for f in built.findings if f.code != "mount-misfit"})
    assert said[0] == said[1]
    pins = ("2T1", "4T2", "6T3", "95", "96", "97", "98")
    assert {f"OL1:{pin} is unconnected" for pin in pins} <= said[0]
    # A device that no other call mounts has the misfit as its only finding.
    text = text.replace("    K1.mount(OL1)\n", "").replace("OL1.mount(x)", "x.mount(OL1)")
    _, built = build_text(tmp_path, text, "alone.py")
    assert not [f.message for f in built.findings if f.message.startswith("OL1")]


def test_a_block_with_no_free_socket_adds_nothing_to_its_host(tmp_path: Path) -> None:
    text = NO_ROOM.replace("{fitted}", "B1, B2, B3, B4")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["mount-misfit"]
    assert list(names_on(tmp_path, text, "PB1")) == ["block[1]", "block[2]", "block[3]"]


def test_a_bare_name_of_two_no_contacts_lists_them(tmp_path: Path) -> None:
    text = AUX.replace("wire(M1.aux[2]", "wire(M1.aux")
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    assert [f.code for f in project.findings] == ["bare-family"]
    finding = found(project.findings, "bare-family", path, line_of(text, "wire(M1.aux"))
    assert finding.message == "M1.aux names 2 NO contacts"
    assert caret_text(finding) == 'M1.aux("7")'
    assert finding.hint == (
        "name one by its position or its numbers: M1.aux[1] is 13..14 and M1.aux[2] is 53..54"
    )
    # The family's pins are left to the finding.
    assert [f.code for f in ferrule.build(project).findings] == ["bare-family"]


def test_a_bare_name_through_a_stack_lists_the_contacts_on_its_host(tmp_path: Path) -> None:
    text = STACK.replace(".mount(B1, B2, B3)", ".mount([B1, B2, B3])").replace(
        "wire(PB1.block[1])", "wire(B1.block)"
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    (finding,) = [f for f in project.findings if f.code == "bare-family"]
    assert finding.message == "B1.block names 2 NO contacts"
    # The contacts are named on PB1, at the bottom of the stack.
    assert finding.hint == (
        "name one by its position or its numbers: PB1.block[1] is 13..14 and PB1.block[3] is 33..34"
    )


@pytest.mark.parametrize(
    ("fitted", "block", "message", "hint"),
    [
        (
            "AUX1, AUX2",
            "AUX2",
            "AUX1 and AUX2 both print 53 and 54",
            "choose a part for AUX2 whose labels differ from AUX1's, or mount it on another host",
        ),
        (
            "AUX3",
            "AUX3",
            "M1 and AUX3 both print 13 and 14",
            "choose a part for AUX3 whose labels differ from M1's, or mount it on another host",
        ),
        (
            "AUX4",
            "AUX4",
            "M1 and AUX4 both print 13 and 14",
            "choose a part for AUX4 whose labels differ from M1's, or mount it on another host",
        ),
    ],
    ids=["two blocks", "a block and its host", "pins named apart and printed alike"],
)
def test_two_fitted_parts_that_print_the_same_label(
    tmp_path: Path, fitted: str, block: str, message: str, hint: str
) -> None:
    text = TYPES + (
        "with MAIN:\n"
        '    AUX1, AUX2, AUX3 = AuxBlock("AUX1"), AuxBlock("AUX2"), SameAsBuiltIn("AUX3")\n'
        '    AUX4 = RelabeledAux("AUX4")\n'
        + MOTOR.format(fitted=fitted, unused='1L1", "3L2", "5L3", "2T1", "4T2", "6T3')
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    finding = found(project.findings, "label-clash", path, line_of(text, "M1 = "))
    assert finding.message == message
    assert caret_text(finding) == block
    assert finding.hint == hint


# An untagged block whose pins are named 13 and 14, like M1's own, and print 63 and 64. Its
# pins stand apart, under the prefix "M1:", and the build reports `pin-clash`.
APART = TYPES + (
    "\n\n@dataclass(kw_only=True)\n"
    "class SameNames(Device):\n"
    "    parts_on_host = True\n"
    '    aux = Contact(no=(Pin("13", label="63"), Pin("14", label="64")))\n'
    '    plug = Attach(kind="aux-block", plug=True)\n'
    "\n\nwith MAIN:\n"
    + MOTOR.format(fitted="SameNames()", unused='1L1", "3L2", "5L3", "2T1", "4T2", "6T3MORE')
)


def apart(more: str) -> str:
    return APART.replace("MORE", more)


def test_the_hints_for_the_pins_of_a_block_that_stands_apart_name_them_with_the_prefix(
    tmp_path: Path,
) -> None:
    # One pin of each contact is wired, so the other needs a connection or a `.spare()`.
    wired = 'M1.pin("13", DC_24V)\nM1.pin("M1:13", DC_24V)\n'
    _, built = build_all(tmp_path, apart('", "A1') + wired)
    hints = sorted(f.hint for f in built.findings if f.code == "unconnected-pin")
    assert hints == [
        f'connect it in a row, or declare M1.pin("{pin}", point), '
        f'or M1.spare("{pin}") if it stays unwired'
        for pin in ("14", "M1:14")
    ]
    # Following the hint for the block's pin clears its finding.
    _, built = build_all(tmp_path, apart('", "A1", "M1:14') + wired)
    assert not [f for f in built.findings if "M1:14" in f.hint]


def test_an_untagged_block_whose_pins_print_like_its_hosts_pins_is_a_pin_clash(
    tmp_path: Path,
) -> None:
    # The block's pins 13 and 14 print the labels 63 and 64, so no label clashes. The wire
    # list and the lock still name them M1:13 and M1:14, the ids of M1's own pins.
    text = apart('", "A1", "13", "14", "M1:13", "M1:14')
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["pin-clash"]
    finding = found(built.findings, "pin-clash", path, line_of(text, "M1 = "))
    assert finding.message == "M1 and M1's SameNames both print the ids M1:13 and M1:14"
    assert caret_text(finding) == "SameNames()"
    assert finding.hint == 'give the SameNames a tag of its own, such as SameNames("K1")'


def test_two_untagged_blocks_whose_pins_print_one_id_are_a_pin_clash(tmp_path: Path) -> None:
    # The second block's pins print 63 and 64, and the first block's print 13 and 14. Both
    # blocks borrow PB1's tag, so the wire list would name a pin of each PB1:13.
    text = TYPES + (
        "\n\n@dataclass(kw_only=True)\n"
        "class Relabeled(Device):\n"
        "    parts_on_host = True\n"
        '    block = Contact(no=(Pin("13", label="63"), Pin("14", label="64")))\n'
        '    plug = Attach(kind="pb-block", plug=True)\n'
        "\n\nwith MAIN:\n"
        '    PB1 = Operator("PB1").mount([NOBlock(), Relabeled()])'
        '.spare("13", "14", "PB1:13", "PB1:14")\n'
    )
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["pin-clash"]
    finding = found(built.findings, "pin-clash", path, line_of(text, "PB1 = "))
    assert (
        finding.message == "PB1's NOBlock and PB1's Relabeled both print the ids PB1:13 and PB1:14"
    )
    assert caret_text(finding) == "Relabeled()"


MIXED = TYPES + (
    "\n\n@dataclass(kw_only=True)\n"
    "class X13(Device):\n"
    "    parts_on_host = True\n"
    '    aux = Contact(no=(Pin("a", label="13"), Pin("b", label="14")))\n'
    '    plug = Attach(kind="aux-block", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Y83(X13):\n"
    '    aux = Contact(no=(Pin("a", label="83"), Pin("b", label="84")))\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class TaggedA(Device):\n"
    "    parts_on_host = True\n"
    '    aux = Contact(no=("x1", "x2"))\n'
    '    plug = Attach(kind="aux-block", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class TaggedB(TaggedA):\n"
    '    aux = Contact(no=(Pin("x1", label="y1"), Pin("x2", label="y2")))\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class LabelsX(TaggedA):\n"
    '    aux = Contact(no=(Pin("r1", label="x1"), Pin("r2", label="x2")))\n'
    "\n\nwith MAIN:\n"
    '    M1 = AuxContactor("M1").mount(BLOCKS)\n'
)


def clashes(tmp_path: Path, blocks: str) -> list[tuple[str, str]]:
    """Return the code and the message of each clash that *blocks* on M1 build."""
    _, built = build_all(tmp_path, MIXED.replace("BLOCKS", blocks))
    return [(f.code, f.message) for f in built.findings if f.code.endswith("-clash")]


def test_a_block_whose_ids_clash_with_a_label_clashed_block_is_still_a_pin_clash(
    tmp_path: Path,
) -> None:
    # X13 prints the labels 13 and 14 of M1's own pins, so `label-clash` reports it and it
    # stands apart as M1:a and M1:b. Y83 prints other labels, and its pins print the same ids.
    assert clashes(tmp_path, "X13(), Y83()") == [
        ("label-clash", "M1 and M1's X13 both print 13 and 14"),
        ("pin-clash", "M1's X13 and M1's Y83 both print the ids M1:a and M1:b"),
    ]


MIXED_LINE = '    M1 = AuxContactor("M1").mount(BLOCKS)\n'

# The line that mounts a tagged block and the untagged block UNTAGGED on M1.
TAGGED_ORDERS = pytest.mark.parametrize(
    "line",
    [
        'M1 = AuxContactor("M1").mount(TaggedA("AUXA"), UNTAGGED)',
        'M1 = AuxContactor("M1").mount(UNTAGGED, TaggedA("AUXA"))',
        'M1 = AuxContactor("M1").mount(TaggedA("AUXA")).mount(UNTAGGED)',
        'M1 = AuxContactor("M1").mount(UNTAGGED).mount(TaggedA("AUXA"))',
    ],
    ids=["tagged first", "untagged first", "tagged mounted first", "untagged mounted first"],
)


@TAGGED_ORDERS
def test_a_tagged_block_prints_under_its_tag_when_an_untagged_block_has_its_pin_names(
    tmp_path: Path, line: str
) -> None:
    # Only the tagged block can print its pins under a tag that no other pin prints. So it
    # does that in every face order and with separate calls.
    line = line.replace("UNTAGGED", "TaggedB()")
    _, built = build_all(tmp_path, MIXED.replace(MIXED_LINE, f"    {line}\n"))
    assert [f for f in built.findings if f.code.endswith("-clash")] == []
    recorded = ferrule.record(tmp_path / "panel.py")
    auxa = recorded.device("AUXA")
    (untagged,) = [rec for rec in recorded.devices if rec.type == "TaggedB"]
    assert [auxa.pin_text(name) for name in ("x1", "x2")] == ["AUXA:x1", "AUXA:x2"]
    assert [untagged.pin_text(name) for name in ("x1", "x2")] == ["M1:x1", "M1:x2"]


@TAGGED_ORDERS
def test_a_tagged_block_is_the_label_clash_when_an_untagged_block_prints_its_labels(
    tmp_path: Path, line: str
) -> None:
    # LabelsX borrows M1's tag and prints the labels x1 and x2 of AUXA's pins. The finding
    # names the tagged block and points at its mount, in every order.
    line = line.replace("UNTAGGED", "LabelsX()")
    text = MIXED.replace(MIXED_LINE, f"    {line}\n")
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings if f.code.endswith("-clash")] == ["label-clash"]
    finding = found(built.findings, "label-clash", path, line_of(text, "M1 = "))
    assert finding.message == "M1's LabelsX and AUXA both print x1 and x2"
    assert caret_text(finding) == 'TaggedA("AUXA")'


NESTED = TYPES + (
    "\n\n@dataclass(kw_only=True)\n"
    "class RelabNO(NOBlock):\n"
    '    block = Contact(no=(Pin("13", label="63"), Pin("14", label="64")))\n'
    "\n\nwith MAIN:\n"
)


@pytest.mark.parametrize(
    "blocks",
    [
        'NOBlock("B2"), RelabNO()',
        'RelabNO("B2"), NOBlock()',
        'NOBlock("B2"), RelabNO(), EndBlock()',
    ],
)
def test_a_block_that_borrows_the_tag_of_a_tagged_block_does_not_set_it_apart(
    tmp_path: Path, blocks: str
) -> None:
    # The untagged block sits on B2 and borrows B2's tag, not PB1's. A tagged block is not
    # compared with the blocks that borrow its own tag. So B2 prints its pins on PB1,
    # and the untagged block prints its pins under B2.
    text = NESTED + f'    PB1 = Operator("PB1").mount([{blocks}])\n'
    _, built = build_all(tmp_path, text)
    assert [f for f in built.findings if f.code.endswith("-clash")] == []
    recorded = ferrule.record(tmp_path / "panel.py")
    blocks_13 = [r for r in recorded.devices if "13" in r.pins]
    (tagged,) = [r for r in blocks_13 if r.lender is None]
    (borrows,) = [r for r in blocks_13 if r.lender is not None]
    assert [tagged.pin_text(pin) for pin in ("13", "14")] == ["PB1:13", "PB1:14"]
    assert [borrows.pin_text(pin) for pin in ("13", "14")] == ["B2:13", "B2:14"]


def test_a_label_clash_with_the_block_that_lends_the_tag_is_one_finding(tmp_path: Path) -> None:
    # B2's own stack reports the clash. PB1's stack does not report it again.
    text = NESTED + '    PB1 = Operator("PB1").mount([NOBlock("B2"), NOBlock()])\n'
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings if f.code.endswith("-clash")] == [
        ("label-clash", "B2 and B2's NOBlock both print 13 and 14"),
    ]


@pytest.mark.parametrize(
    "blocks",
    ["TaggedA(), TaggedB()", "TaggedB(), TaggedA()"],
    ids=["TaggedA first", "TaggedB first"],
)
def test_two_untagged_blocks_with_one_set_of_pin_names_still_clash(
    tmp_path: Path, blocks: str
) -> None:
    found = clashes(tmp_path, blocks)
    assert [code for code, _ in found] == ["pin-clash"]
    assert found[0][1].endswith("both print the ids M1:x1 and M1:x2")


def test_an_untagged_overload_is_a_label_clash_and_no_pin_clash(tmp_path: Path) -> None:
    text = TYPES + '\n\nwith MAIN:\n    C1 = Contactor("C1").mount(Overload())\n'
    _, built = build_all(tmp_path, text)
    codes = [f.code for f in built.findings]
    assert "label-clash" in codes
    assert "pin-clash" not in codes


def test_a_tagged_block_whose_pin_names_match_its_hosts_prints_under_its_own_tag(
    tmp_path: Path,
) -> None:
    text = apart('", "A1", "13", "14", "K1:13", "K1:14').replace("SameNames()", 'SameNames("K1")')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    path = tmp_path / "panel.py"
    rec = ferrule.record(path).device("K1")
    assert [rec.pin_text(name) for name in ("13", "14")] == ["K1:13", "K1:14"]


# ── a block's own declarations ──────────────────────────────────────────

CHAIN = TYPES + (
    "with MAIN:\n" + "".join(RELAY.format(n=n) for n in (1, 2)) + '    B3 = EndBlock("B3")\n'
    '    B2 = NCBlock("B2").mount(B3)\n'
    '    PB1 = Operator("PB1").mount(B2)\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1.block[1].nc): load(R1)\n"
    "        with wire(PB1.block[2]): load(R2)\n"
)


def test_a_block_fitted_inside_a_block(tmp_path: Path) -> None:
    # B3 fits B2, and B2 fits PB1. Rows name both on PB1, the bottom of the stack.
    _, built = build_text(tmp_path, CHAIN, "panel.py")
    assert built.findings == []
    assert names_on(tmp_path, CHAIN, "PB1") == {
        "block[1]": ("B2", "block"),
        "block[2]": ("B3", "block"),
    }
    # B2 keeps the names of its own stack, and the build reports a row that uses them.
    assert names_on(tmp_path, CHAIN, "B2") == {
        "block[1]": ("B2", "block"),
        "block[2]": ("B3", "block"),
    }
    ends = printed({(w.start, w.end) for w in built.wires})
    assert {("DC_24V", "PB1:21"), ("DC_24V", "PB1:33"), ("PB1:34", "R2:A1")} <= ends


def test_a_declaration_on_a_block_inside_a_block_stays_on_it(tmp_path: Path) -> None:
    text = CHAIN.replace("        with wire(PB1.block[2]): load(R2)\n", "        load(R2)\n")
    _, built = build_text(tmp_path, text + "B3.spare()\n", "panel.py")
    assert built.findings == []
    assert {"PB1:33", "PB1:34"} <= set(printed(built.spares))


UNROWED = CHAIN.replace(
    "        with wire(PB1.block[1].nc): load(R1)\n        with wire(PB1.block[2]): load(R2)\n",
    "        load(R1)\n        load(R2)\n",
)


@pytest.mark.parametrize(
    "declared",
    [
        ('    B2 = NCBlock("B2").mount(B3)\n', '.pin("21", DC_24V).spare("22")'),
        ('    PB1 = Operator("PB1").mount(B2)\n', '.pin("21", DC_24V).spare("22")'),
    ],
    ids=["on the middle block", "on the host"],
)
def test_a_declaration_on_one_device_of_a_stack_uses_the_whole_stack(
    tmp_path: Path, declared: tuple[str, str]
) -> None:
    # No row names PB1, so only the declarations use the stack. B3 is in use too, so the
    # build checks its pins rather than report it as unused. The first text wires no pin of
    # B3, so its contact is spare. The second wires one of its two pins.
    line, tail = declared
    text = UNROWED.replace(line, line.removesuffix("\n") + tail + "\n")
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert {"PB1:33", "PB1:34"} <= set(printed(built.spares))
    _, built = build_text(tmp_path, text + 'B3.pin("33", DC_24V)\n', "panel.py")
    assert [(f.code, f.message) for f in built.findings] == [
        ("unconnected-pin", "PB1:34 is unconnected")
    ]


def test_a_row_names_a_block_inside_a_block_on_the_bottom_of_the_stack(tmp_path: Path) -> None:
    text = CHAIN.replace("wire(PB1.block[2])", "wire(B3.block)")
    path, built = build_all(tmp_path, text)
    finding = found(built.findings, "unknown-part", path, line_of(text, "wire(B3.block)"))
    assert finding.message == "B3 adds its parts to PB1"
    assert finding.hint == "write PB1.block[2]"


# Rows name B2's parts, and B3's through B2, before PB1 takes B2 and its stack.
CHAIN_EARLY = (
    CHAIN.replace("PB1.block[1].nc", "B2.block[1].nc")
    .replace("wire(PB1.block[2])", "wire(B2.block[2])")
    .replace('    PB1 = Operator("PB1").mount(B2)\n', "")
    + 'with MAIN:\n    PB1 = Operator("PB1").mount(B2)\n'
)


@pytest.mark.parametrize(
    "text",
    [CHAIN_EARLY, CHAIN.replace("wire(PB1.block[2])", "wire(B2.block[2])")],
    ids=["before", "after"],
)
def test_a_row_names_a_part_on_a_block_before_or_after_the_block_is_fitted(
    tmp_path: Path, text: str
) -> None:
    # B2 names B3's part as block[2] in either order, and the build reports the row at its line.
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "unknown-part", path, line_of(text, "wire(B2.block[2])"))
    assert finding.message == "B2 adds its parts to PB1"
    assert finding.hint == "write PB1.block[2]"


def host_after_rows(text: str, hosts: tuple[str, ...]) -> str:
    """Return *text* with the declaration lines *hosts* moved after the rows, in their order."""
    for host in hosts:
        text = text.replace(host, "")
    return text + "with MAIN:\n" + "".join(hosts)


PB1 = '    PB1 = Operator("PB1").mount(B2)\n'
THROUGH_B2 = CHAIN.replace("PB1.block[1].nc", "B2.block[1].nc").replace(
    "wire(PB1.block[2])", "wire(B2.block[2])"
)
AUX_HOST = MOTOR.format(
    fitted="AUX1, AUX2", unused='aux[1]", "aux[3]", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3'
)
TWO_HOSTS = (
    '    PB1 = Operator("PB1").mount(B1).spare()\n',
    '    PB2 = Operator("PB2").mount(B1).spare()\n',
)
M1_A1 = 'connect it in a row, or declare M1.pin("A1", point), or M1.spare("A1") if it stays unwired'
R1_A1 = 'connect it in a row, or declare R1.pin("A1", point), or R1.spare("A1") if it stays unwired'
# M1's own row is left out, because M1 may come after the rows.
AUX_ROWS = AUX.replace("        load(M1)\n", "")
TWIN_HOST = MOTOR.format(fitted="TW1", unused='aux", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3')
TWIN = (
    TYPES + "@dataclass(kw_only=True)\n"
    "class TwinBlock(Device):\n"
    "    parts_on_host = True\n"
    '    first = Contact(no=("53", "54"))\n'
    '    second = Contact(no=("63", "64"))\n'
    '    plug = Attach(kind="aux-block", plug=True)\n'
    "\n\n"
    "with MAIN:\n"
    + RELAY.format(n=1)
    + '    TW1 = TwinBlock("TW1")\n'
    + TWIN_HOST
    + 'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        feed(TW1)\n"
)

# Rows that name a block's part through a device other than the bottom of its stack. Each
# drawing comes with the lines of its hosts and the findings, sorted, that it has whether the
# hosts come before the rows or after them.
NAMED_THROUGH = {
    "a part through a block": (
        THROUGH_B2,
        (PB1,),
        [
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[1].nc"),
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[2]"),
        ],
    ),
    # B2.block means its only NO contact, the second one.
    "a family through a block": (
        THROUGH_B2.replace("wire(B2.block[2])", "wire(B2.block)"),
        (PB1,),
        [
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[1].nc"),
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[2]"),
        ],
    ),
    "a part of a lone block": (
        AUX_ROWS.replace("wire(M1.aux[2]", "wire(AUX1.aux"),
        (AUX_HOST,),
        [
            ("unconnected-pin", "M1:A1 is unconnected", M1_A1),
            ("unknown-part", "AUX1 adds its parts to M1", "write M1.aux[2]"),
        ],
    ),
    # The hints of the recorder name the part on the host too.
    "a screw of a lone block": (
        AUX_ROWS.replace('wire(M1.aux[2]("7"))', 'wire(AUX1["53"])'),
        (AUX_HOST,),
        [
            (
                "bad-item",
                "a screw, and only power(), ret= and .pin() accept a screw",
                'write wire(M1.aux[2]), or start a row from the screw with power(AUX1["53"])',
            ),
            (
                "unconnected-pin",
                "M1:54 is unconnected",
                'connect it in a row, or declare AUX1.pin("54", point), or AUX1.spare("54") '
                "if it stays unwired",
            ),
            ("unconnected-pin", "M1:A1 is unconnected", M1_A1),
        ],
    ),
    ".nc on a lone block": (
        AUX_ROWS.replace('M1.aux[2]("7")', 'AUX1.nc("7")'),
        (AUX_HOST,),
        [
            (
                "no-nc",
                "no normally closed side",
                'write M1.aux[2]("7") for its normally open side, or use a contact with an NC side',
            ),
            ("unconnected-pin", "M1:A1 is unconnected", M1_A1),
            ("unknown-part", "AUX1 adds its parts to M1", "write M1.aux[2].nc"),
        ],
    ),
    "a part of a block in the wrong verb": (
        THROUGH_B2.replace("with wire(B2.block[2]): load(R2)", "load(B2.block[2])"),
        (PB1,),
        [
            ("unconnected-pin", "R2:A1 is unconnected", R1_A1.replace("R1", "R2")),
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[1].nc"),
            ("unknown-part", "B2 adds its parts to PB1", "write PB1.block[2]"),
            (
                "wrong-verb",
                "a Through part, and load() takes only a Load or a Transform",
                "put it in a wire() header, with wire(PB1.block[2]): ..., or end the row on it "
                "with feed(PB1.block[2])",
            ),
        ],
    ),
    "a block with no default part": (
        TWIN,
        (TWIN_HOST,),
        [
            (
                "no-default",
                "TwinBlock has no default part for feed()",
                "name the part, such as M1.first; its parts are M1.first, M1.second",
            ),
            ("unconnected-pin", "M1:A1 is unconnected", M1_A1),
            ("unconnected-pin", "R1:A1 is unconnected", R1_A1),
        ],
    ),
    "a block in two hosts": (
        TYPES
        + "with MAIN:\n"
        + RELAY.format(n=1)
        + '    B1 = NOBlock("B1")\n'
        + "".join(TWO_HOSTS)
        + 'with Sheet("S"):\n'
        "    with power(DC_24V):\n"
        "        with wire(B1.block): load(R1)\n",
        TWO_HOSTS,
        [
            (
                "mount-twice",
                "B1 is mounted on PB1 and PB2, and a block can have one host only.",
                "mount B1 on one device only",
            )
        ],
    ),
}


@pytest.mark.parametrize(("text", "hosts", "expected"), NAMED_THROUGH.values(), ids=NAMED_THROUGH)
def test_a_row_through_a_fitted_block_has_the_same_findings_wherever_its_host_is(
    tmp_path: Path, text: str, hosts: tuple[str, ...], expected: list[tuple[str, str, str]]
) -> None:
    # The last host, the last two, and so on, move after the rows. Each order builds.
    for count in range(len(hosts) + 1):
        moved = hosts[len(hosts) - count :]
        path = tmp_path / "panel.py"
        path.write_text(host_after_rows(text, moved) if moved else text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        assert sorted((f.code, f.message, f.hint) for f in built.findings) == expected, moved


BRIDGED = TYPES + (
    "with MAIN:\n" + RELAY.format(n=1) + '    B2 = BridgeBlock("B2").spare("24")\n'
    '    B1 = NOBlock("B1").mount(B2)\n'
    '    PB1 = Operator("PB1").mount(B1)\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1.block[1]): load(R1)\n"
)


def test_a_jumper_on_a_block_reaches_the_device_it_is_fitted_to(tmp_path: Path) -> None:
    # plug: in BridgeBlock's jumper means B1, the device that B2 is mounted on.
    _, built = build_text(tmp_path, BRIDGED, "panel.py")
    assert built.findings == []
    assert {"PB1:13", "PB1:23"} <= points_of(built)["PB1:23"][1]


GUARDED = TYPES + (
    "with MAIN:\n"
    '    GB1 = GuardBlock("GB1")\n'
    + MOTOR.format(fitted="GB1", unused='aux[1]", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3')
    + 'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
)


def test_a_guard_on_a_blocks_contact_in_series_with_the_coil(tmp_path: Path) -> None:
    text = GUARDED + "        with wire(M1.aux[2].nc): load(M1)\n"
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []


def test_a_guard_on_a_blocks_contact_beside_the_coil(tmp_path: Path) -> None:
    text = GUARDED.replace("with MAIN:\n", "with MAIN:\n" + RELAY.format(n=1)) + (
        "        with wire(M1.aux[2].nc): load(R1)\n        load(M1)\n"
    )
    path, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["guard-not-in-series"]
    finding = found(built.findings, "guard-not-in-series", path, line_of(text, "wire(M1.aux[2].nc"))
    assert finding.message == "M1.aux[2].nc is not in series with M1.coil"


def test_a_guard_names_the_hosts_part_as_rows_do(tmp_path: Path) -> None:
    # GB1 grows M1's aux family, so M1's own aux is M1.aux[1].
    text = (
        TYPES
        + "with MAIN:\n"
        + "".join(RELAY.format(n=n) for n in (1, 2))
        + '    GB1 = GuardAuxBlock("GB1")\n'
        + MOTOR.format(fitted="GB1", unused='1L1", "3L2", "5L3", "2T1", "4T2", "6T3')
        + 'with Sheet("S"):\n'
        "    with power(DC_24V):\n"
        "        with wire(M1.aux[1]): load(R1)\n"
        "        with wire(M1.aux[2].nc): load(R2)\n"
        "        load(M1)\n"
    )
    _, built = build_text(tmp_path, text, "panel.py")
    messages = [f.message for f in built.findings if f.code == "guard-not-in-series"]
    assert messages == ["M1.aux[2].nc is not in series with M1.aux[1]"]


# ── contacts that a coil switches, on blocks ───────────────────────────

# K1's coil is in a row. Its only contact is on AUX1. Each case adds rows.
COIL_ONLY = TYPES + (
    "with MAIN:\n" + RELAY.format(n=1) + '    AUX1 = AuxBlock("AUX1")\n'
    '    K1 = CoilOnly("K1").mount(AUX1).pin(Return, DC_0V)\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        load(K1)\n"
)
BLOCK_READ = COIL_ONLY + "        with wire(K1.aux): load(R1)\n"
BLOCK_UNREAD = COIL_ONLY + "        load(R1)\n"
# M1 has a built-in aux and AUX1. No row uses either, or the poles.
ALL_UNREAD = TYPES + (
    "with MAIN:\n"
    '    AUX1 = AuxBlock("AUX1")\n'
    '    M1 = AuxContactor("M1").mount(AUX1).pin(Return, DC_0V)\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V): load(M1)\n"
)


# M1's own contacts are in no row, and a row uses AUX1's contact as M1.aux[2].
HOST_READ = ALL_UNREAD.replace("with MAIN:\n", "with MAIN:\n" + RELAY.format(n=1)) + (
    "    with power(DC_24V):\n        with wire(M1.aux[2]): load(R1)\n"
)


@pytest.mark.parametrize(
    "text", [BLOCK_READ, HOST_READ], ids=["coil-only host", "host with contacts of its own"]
)
def test_a_coil_whose_only_used_contact_is_on_a_block(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert "contacts-unused" not in [f.code for f in built.findings]


def test_a_coil_only_host_whose_block_is_in_no_row(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, BLOCK_UNREAD, "panel.py")
    finding = found(built.findings, "contacts-unused", path, line_of(BLOCK_UNREAD, "K1 = "))
    assert finding.message == "K1.coil is in a row, and K1.aux is in none"
    assert finding.hint == 'use K1.aux in a row, or declare K1.spare("aux") if it stays unwired'
    # The contact's pins have no finding of their own.
    assert "unconnected-pin" not in [f.code for f in built.findings]


def test_a_host_and_its_block_with_no_contact_in_a_row(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, ALL_UNREAD, "panel.py")
    finding = found(built.findings, "contacts-unused", path, line_of(ALL_UNREAD, "M1 = "))
    assert finding.message == (
        "M1.coil is in a row, and M1.poles, M1.aux[1] and M1.aux[2] are in none"
    )
    assert finding.hint == (
        "use one of them in a row, or declare "
        'M1.spare("poles", "aux[1]", "aux[2]") if they stay unwired'
    )
    # The names in the hint are the ones that .spare() reads on M1.
    text = ALL_UNREAD.replace(".pin(Return, DC_0V)", '.pin(Return, DC_0V).spare("aux[2]")')
    _, built = build_text(tmp_path, text, "panel.py")
    assert "contacts-unused" not in [f.code for f in built.findings]


def test_a_blocks_check_reads_the_block(tmp_path: Path) -> None:
    text = STACK.replace('NOBlock("B1")', 'CheckedBlock("B1")')
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.message for f in built.findings] == ["B1 has 2 pins, 2 on points"]


# ── sockets with pins ───────────────────────────────────────────────────


SUPPRESSED = TYPES + (
    "with MAIN:\n"
    '    SUP1 = Suppressor("SUP1")\n'
    '    C1 = Contactor("C1").mount(SUP1).pin(Return, DC_0V).spare("poles")\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V): load(C1)\n"
)


def points_of(built: ferrule.BuiltProject) -> dict[str, tuple[str | None, set[str]]]:
    return printed({pin: (p.name, set(p.pins)) for p in built.points for pin in p.pins})


def test_a_suppressor_across_a_coil_whose_return_is_pinned(tmp_path: Path) -> None:
    # Mounting puts C1:A2 and SUP1:2 on one point, and the .pin() puts that point on DC_0V.
    _, built = build_text(tmp_path, SUPPRESSED, "panel.py")
    assert built.findings == []
    on = points_of(built)
    assert on["SUP1:1"] == ("DC_24V", {"C1:A1", "SUP1:1"})
    assert on["SUP1:2"] == ("DC_0V", {"C1:A2", "SUP1:2"})


NO_COIL_WIRE = (
    TYPES.replace(
        "MAIN = Location",
        "@dataclass(kw_only=True)\n"
        "class SocketRelay(Device):\n"
        '    coil = Load("A1", Return("A2"))\n'
        '    contact = Contact(no=("13", "14"))\n'
        '    face = Attach("A1", "A2", kind="coil")\n'
        "\n\nMAIN = Location",
    )
    + "with MAIN:\n"
    '    SUP1 = Suppressor("SUP1")\n'
    '    K1 = SocketRelay("K1").mount(SUP1)\n' + RELAY.format(n=1) + 'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(K1.contact): load(R1)\n"
)


def test_a_fitted_suppressor_does_not_hide_a_coil_with_no_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, NO_COIL_WIRE, "panel.py")
    line = line_of(NO_COIL_WIRE, "K1 = ")
    assert [(f.code, f.where.line, f.message) for f in built.findings] == [
        ("unconnected-pin", line, "K1:A1 is unconnected"),
        ("unconnected-pin", line, "K1:A2 (Return) is unconnected"),
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (".mount(SUP1)", '.mount(SUP1).spare("A1", "A2")'),
        ('Suppressor("SUP1")', 'Suppressor("SUP1").spare("1", "2")'),
    ],
    ids=["host", "suppressor"],
)
def test_spare_on_either_device_settles_a_coil_with_no_wire(
    tmp_path: Path, old: str, new: str
) -> None:
    assert NO_COIL_WIRE.count(old) == 1
    _, built = build_text(tmp_path, NO_COIL_WIRE.replace(old, new), "panel.py")
    assert built.findings == []


FIT_TYPES = TYPES.replace(
    "MAIN = Location",
    "@dataclass(kw_only=True)\n"
    "class Valve(Device):\n"
    '    coil = Load("1", Return("2"), default=True)\n'
    '    face = Attach("1", "2", kind="din")\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Cordset(Device):\n"
    '    core = Through("BN", "1")\n'
    '    back = Through("2", "BU")\n'
    '    plug = Attach("1", "2", kind="din", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class JoinedCordset(Device):\n"
    '    core = Through("BN", "1")\n'
    '    inner = Through("2i", "BU")\n'
    '    two = Pin("2")\n'
    '    tie = Joins("2", "2i")\n'
    '    plug = Attach("1", "2", kind="din", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Driver(Device):\n"
    '    plus = Source("P")\n'
    '    minus = Source("N")\n'
    '    plug = Attach("P", "N", kind="coil", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class SocketRelay(Device):\n"
    '    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("11", "14"), nc=("11", "12"))\n'
    '    base = Attach("A1", "A2", "11", "12", "14", kind="socket")\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Socket(Device):\n"
    + "".join(f'    p{n} = Pin("{n}")\n' for n in ("A1", "A2", "11", "12", "14"))
    + '    face = Attach("A1", "A2", "11", "12", "14", kind="socket", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class LedModule(Device):\n"
    '    led = Load("1", Return("2"))\n'
    '    across = Attach("1", "2", kind="coil", plug=True)\n'
    "\n\n@dataclass(kw_only=True)\n"
    "class Pump(Device):\n"
    '    windings = Load("U", "V", "W", default=True)\n'
    "\n\nMAIN = Location",
)

# An overload on a contactor, and a motor. The overload's trip contact guards the coil.
OVERLOADED = (
    '    OL1 = Overload("OL1")\n    C1 = Contactor("C1").mount(OL1)\n    MTR1 = Pump("MTR1")\n'
)
TRIP = "    with power(DC_24V, ret=DC_0V):\n        with wire(OL1.trip.nc): load(C1)\n"

# Drawings with no mistake: a fitted part carries the current, or a pin is spare.
GOOD_FITS = {
    "cordset": (
        '    CS1 = Cordset("CS1").pin("BU", DC_0V)\n    Y1 = Valve("Y1").mount(CS1)\n',
        "    with power(DC_24V):\n        with wire(CS1.core): load(Y1)\n",
    ),
    "cordset with a joined pin": (
        '    CS1 = JoinedCordset("CS1").pin("BU", DC_0V)\n    Y1 = Valve("Y1").mount(CS1)\n',
        "    with power(DC_24V):\n        with wire(CS1.core): load(Y1)\n",
    ),
    "coil driver": (
        '    D1 = Driver("D1")\n'
        '    C1 = Contactor("C1").mount(D1).spare("poles")\n' + RELAY.format(n=1),
        "    with power(DC_24V): load(R1)\n",
    ),
    "socket, NO side": (
        '    X1 = Socket("X1")\n    K1 = SocketRelay("K1").mount(X1)\n' + RELAY.format(n=1),
        "    with power(DC_24V, ret=DC_0V): load(K1)\n"
        "    with power(DC_24V):\n        with wire(K1.contact.no): load(R1)\n",
    ),
    "socket, NC side": (
        '    X1 = Socket("X1")\n    K1 = SocketRelay("K1").mount(X1)\n' + RELAY.format(n=1),
        "    with power(DC_24V, ret=DC_0V): load(K1)\n"
        "    with power(DC_24V):\n        with wire(K1.contact.nc): load(R1)\n",
    ),
    "LED module on a coil whose return is wired": (
        '    LED1 = LedModule("LED1")\n    C1 = Contactor("C1").mount(LED1).spare("poles")\n',
        "    with power(DC_24V, ret=DC_0V): load(C1)\n",
    ),
    "overload, motor wired": (
        OVERLOADED,
        TRIP + "    with power(L1, L2, L3):\n        with wire(C1, OL1): load(MTR1)\n",
    ),
}


@pytest.mark.parametrize("name", GOOD_FITS)
def test_a_fitted_part_that_carries_current_or_is_spare(tmp_path: Path, name: str) -> None:
    devices, rows = GOOD_FITS[name]
    text = f'{FIT_TYPES}with MAIN:\n{devices}with Sheet("S"):\n{rows}'
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []


def test_a_socket_does_not_hide_a_coil_with_no_wire(tmp_path: Path) -> None:
    devices, rows = GOOD_FITS["socket, NO side"]
    rows = rows.replace("    with power(DC_24V, ret=DC_0V): load(K1)\n", "")
    text = f'{FIT_TYPES}with MAIN:\n{devices}with Sheet("S"):\n{rows}'
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.message for f in built.findings if f.code == "unconnected-pin"] == [
        "K1:A1 is unconnected",
        "K1:A2 (Return) is unconnected",
    ]


def fit_text(devices: str, rows: str) -> str:
    """Return a drawing file with the types of FIT_TYPES, *devices* in Main and *rows* in S."""
    return f'{FIT_TYPES}with MAIN:\n{devices}with Sheet("S"):\n{rows}'


# An LED module across C1's coil. A row reaches A1, and nothing else reaches A2.
LED_ON_COIL = (
    '    LED1 = LedModule("LED1")\n    C1 = Contactor("C1").mount(LED1).spare("poles")\n',
    "    with power(DC_24V): load(C1)\n",
)


def test_an_accessory_across_a_coil_does_not_connect_its_return(tmp_path: Path) -> None:
    # Both ends of the LED are on C1's own pins, so it reaches no circuit past C1.
    text = fit_text(*LED_ON_COIL)
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(f.code, f.where.line, f.message) for f in built.findings] == [
        ("unconnected-pin", line_of(text, "C1 = "), "C1:A2 (Return) is unconnected")
    ]
    devices, rows = LED_ON_COIL
    bare = devices.replace('    LED1 = LedModule("LED1")\n', "").replace(".mount(LED1)", "")
    _, without = build_text(tmp_path, fit_text(bare, rows), "panel.py")
    assert [(f.code, f.message) for f in without.findings] == [
        (f.code, f.message) for f in built.findings
    ]


# The row ends at C1's load side, which the overload is mounted on. Nothing is wired past it.
NOTHING_PAST = TRIP + "    with power(L1, L2, L3):\n        with wire(C1) as (A, B, C): ...\n"
NO_MOTOR = OVERLOADED.replace('    MTR1 = Pump("MTR1")\n', "")


@pytest.mark.parametrize(
    ("overload", "pins"),
    [
        ('Overload("OL1")', ["OL1:2T1", "OL1:4T2", "OL1:6T3"]),
        ('Overload("OL1").spare("2T1", "4T2", "6T3")', []),
    ],
    ids=["outputs open", "outputs spare"],
)
def test_an_overload_with_nothing_wired_past_it(
    tmp_path: Path, overload: str, pins: list[str]
) -> None:
    # With its outputs open, the overload leads to pins that need a wire, and the finding is
    # on them, not on C1. With its outputs spare, each pole leads to a spare pin, so C1's load
    # side is open on purpose.
    devices = NO_MOTOR.replace('Overload("OL1")', overload)
    _, built = build_all(tmp_path, fit_text(devices, NOTHING_PAST))
    assert sorted((f.code, f.message) for f in built.findings) == [
        *(("unconnected-pin", f"{pin} is unconnected") for pin in pins),
        ("unused-point", "nothing uses A, B, C"),
    ]


# A cordset on Y1 whose BU lead has no wire. A row reaches Y1's coil through the core.
OPEN_LEAD = {
    kind: (
        f'    CS1 = {kind}("CS1")\n    Y1 = Valve("Y1").mount(CS1)\n',
        "    with power(DC_24V):\n        with wire(CS1.core): load(Y1)\n",
    )
    for kind in ("Cordset", "JoinedCordset")
}


@pytest.mark.parametrize("kind", list(OPEN_LEAD))
def test_following_the_hint_on_a_cordsets_open_lead_adds_no_finding(
    tmp_path: Path, kind: str
) -> None:
    # The finding is on BU. Its hint makes BU unused, and the pole from Y1's Return to BU then
    # leaves the Return spare. A Joins inside the cordset changes nothing.
    devices, rows = OPEN_LEAD[kind]
    _, built = build_text(tmp_path, fit_text(devices, rows), "panel.py")
    assert [(f.code, f.message) for f in built.findings] == [
        ("unconnected-pin", "CS1:BU is unconnected")
    ]
    assert 'CS1.spare("BU")' in built.findings[0].hint
    followed = devices.replace(f'{kind}("CS1")', f'{kind}("CS1").spare("BU")')
    _, after = build_text(tmp_path, fit_text(followed, rows), "panel.py")
    assert after.findings == []


# Drawings for the tests of order in test_resolve. The rows that name a fitted block are also
# built with every host after the rows.
ORDER_CASES = {
    **{f"fitting, {name}": text for name, (text, _, _) in NAMED_THROUGH.items()},
    **{
        f"fitting, {name}, hosts after the rows": host_after_rows(text, hosts)
        for name, (text, hosts, _) in NAMED_THROUGH.items()
    },
    **{f"fitting, {name}": fit_text(*case) for name, case in GOOD_FITS.items()},
    "fitting, LED module on a coil with no return": fit_text(*LED_ON_COIL),
    "fitting, overload with nothing past it": fit_text(NO_MOTOR, NOTHING_PAST),
    **{f"fitting, {kind} with an open lead": fit_text(*case) for kind, case in OPEN_LEAD.items()},
}


@pytest.mark.parametrize(
    ("header", "code"),
    [
        ('Or(LS1.no, K1.contact)("3")', "label-point"),
        ('And(LS1.no, K1.contact)("3")', "label-point"),
        ("~Or(LS1.no, K1.contact)", "nc-point"),
        ("~And(LS1.no, K1.contact)", "nc-point"),
    ],
)
def test_a_label_or_a_not_on_a_group_of_contacts(tmp_path: Path, header: str, code: str) -> None:
    # The mistake is a finding, and the group keeps its wires.
    rows = "    with power(DC_24V, ret=DC_0V):\n        load(K1.coil)\n"
    plain = header.lstrip("~").replace('("3")', "")
    text = NO_COIL_WIRE.replace(
        "with MAIN:\n", 'with MAIN:\n    LS1 = LimitSwitch("LS1")\n'
    ).replace("with wire(K1.contact)", f"with wire({plain})")
    text += rows
    _, good = build_text(tmp_path, text, "panel.py")
    assert good.findings == []
    path = tmp_path / "bad.py"
    path.write_text(text.replace(f"wire({plain})", f"wire({header})"), encoding="utf-8")
    bad = ferrule.build(ferrule.record(path))
    assert [f.code for f in bad.findings] == [code]
    assert points_of(bad) == points_of(good)


def test_a_pin_on_the_suppressor_side_places_the_point(tmp_path: Path) -> None:
    text = SUPPRESSED.replace('Suppressor("SUP1")', 'Suppressor("SUP1").pin("2", DC_0V)').replace(
        ".pin(Return, DC_0V)", ""
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert points_of(built)["C1:A2"] == ("DC_0V", {"C1:A2", "SUP1:2"})


def test_two_pins_that_put_a_mounted_point_on_two_rails(tmp_path: Path) -> None:
    text = SUPPRESSED.replace('Suppressor("SUP1")', 'Suppressor("SUP1").pin("2", DC_24V)')
    _, built = build_text(tmp_path, text, "panel.py")
    assert {f.code for f in built.findings} == {"pin-two-points"}
    # Neither .pin() stands, so the point is on neither rail.
    point = next(p for p in built.points if "SUP1:2" in printed(p.pins))
    assert (point.rails, set(printed(point.pins))) == ((), {"C1:A2", "SUP1:2"})


OVERLOAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with MAIN:
    OL1 = Overload("OL1").spare("95", "96", "97", "98", "2T1", "4T2", "6T3")
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1) as (A, B, C): ...
"""


def test_a_pin_on_an_overloads_line_side_that_agrees_with_mounting(tmp_path: Path) -> None:
    text = OVERLOAD + 'OL1.pin("1L1", A).pin("3L2", B).pin("5L3", C)\n'
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert points_of(built)["OL1:1L1"][1] == {"C1:2T1", "OL1:1L1"}


@pytest.mark.parametrize(
    ("first", "token"),
    [('"1L1", B', "B"), ('"1L1", L1', "L1")],
    ids=["another as point", "a rail"],
)
def test_a_pin_on_an_overloads_line_side_that_disagrees_with_the_row(
    tmp_path: Path, first: str, token: str
) -> None:
    text = OVERLOAD + f'OL1.pin({first}).pin("3L2", B).pin("5L3", C)\n'
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, line_of(text, "OL1.pin("))
    assert finding.message == "OL1:1L1 is already on A"
    assert caret_text(finding) == token


def test_a_pin_on_an_overloads_line_side_in_a_row(tmp_path: Path) -> None:
    text = (
        OVERLOAD.replace(
            "        with wire(C1) as (A, B, C): ...\n", "        with wire(C1, OL1): load(MTR1)\n"
        )
        .replace(', "2T1", "4T2", "6T3")', ")")
        .replace("    C1 = ", '    MTR1 = Motor("MTR1").pin(Earth, PE)\n    C1 = ')
    ) + 'OL1.pin("1L1", L2)\n'
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, line_of(text, 'OL1.pin("1L1"'))
    assert finding.message == "OL1:1L1 is already on C1:2T1"
    assert caret_text(finding) == "L2"


TWO_WAYS = TYPES + (
    'with MAIN:\n    SUP1 = Suppressor("SUP1")\n    K1 = Latching("K1").mount(SUP1).spare()\n'
)


def test_a_hint_writes_a_call_of_the_type_for_a_device_with_no_tag(tmp_path: Path) -> None:
    # The build knows no name that the suppressor is bound to, so the hint writes Suppressor().
    text = TYPES + 'with MAIN:\n    K1 = Latching("K1").mount(Suppressor()).spare()\n'
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(text, "K1 = "))
    assert finding.hint == (
        "name the face: K1.mount(set_face=Suppressor()) or K1.mount(reset_face=Suppressor())"
    )
    for call in finding.hint.removeprefix("name the face: ").split(" or "):
        ast.parse(call, mode="eval")


def test_a_plug_that_fits_two_sockets_with_pins(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_WAYS, "panel.py")
    finding = found(built.findings, "mount-misfit", path, line_of(TWO_WAYS, "K1 = "))
    assert finding.message == "fits K1 in 2 ways"
    assert caret_text(finding) == "SUP1"
    assert finding.hint == "name the face: K1.mount(set_face=SUP1) or K1.mount(reset_face=SUP1)"
    # SUP1 joins none of its pins, and they make no finding of their own.
    assert [f.code for f in built.findings] == ["mount-misfit"]
