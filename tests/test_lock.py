"""The lock read back: a build that reads the lock it wrote makes the same choices.

The lock lists each end of a wire as the wire list prints it. A
block that shows its pins under its host's tag, such as `PB1:14` for a pin of
B1 on PB1, is listed under that tag too.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from any_lock import write_any_lock
from grid_shapes import ORDERS
from test_build import TUMBLER, caret_text, found
from test_fitting import (
    AUX,
    BRIDGED,
    CHAIN,
    FIT_TYPES,
    GOOD_FITS,
    MOTOR,
    NAMED_THROUGH,
    ONE_BLOCK,
    RELAY,
    STACK,
    SUPPRESSED,
    TYPES,
)
from texts import printed

import ferrule
from ferrule import BuiltProject, cli

PUMP = TUMBLER.parent.parent / "pump" / "pump.py"

# The block's pins have the names of M1's own aux pins, so the block shows them under AUX1.
OWN_TAG = (
    TYPES.replace(
        "MAIN = Location",
        "@dataclass(kw_only=True)\n"
        "class SameNameAux(Device):\n"
        "    parts_on_host = True\n"
        '    aux = Contact(no=(Pin("13", label="53"), Pin("14", label="54")))\n'
        '    plug = Attach(kind="aux-block", plug=True)\n'
        "\n\nMAIN = Location",
    )
    + "with MAIN:\n"
    + RELAY.format(n=1)
    + '    AUX1 = SameNameAux("AUX1")\n'
    + MOTOR.format(fitted="AUX1", unused='aux[1]", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3')
    + 'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(M1.aux[2]): load(R1)\n"
    "        load(M1)\n"
)

OPERATORS = (
    TYPES
    + "with MAIN:\n"
    + RELAY.format(n=1)
    + RELAY.format(n=2)
    + '    PB1 = Operator("PB1").mount(NOBlock("B1"))\n'
    '    PB2 = Operator("PB2").mount(NOBlock("B2"))\n'
)
# The wires from the blocks PB1 and PB2 go through the terminals 1 and 2 of a strip.
THROUGH_A_STRIP = (
    OPERATORS + '    TB = Strip("TB", T=Terminals(4))\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1, TB[1]): load(R1)\n"
    "        with wire(PB2, TB[2]): load(R2)\n"
)
# The terminal keys "TB:P PB1:13" and "TB:P PB2:13" end at a block's pin.
FROM_A_BANK = (
    OPERATORS + '    TB = Strip("TB", P=Bank(3))\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V): feed(TB.P)\n"
    "    with power(TB.P):\n"
    "        with wire(PB1): load(R1)\n"
    "        with wire(PB2): load(R2)\n"
)

DRAWINGS = {
    "tumbler": TUMBLER.read_text(encoding="utf-8"),
    "pump": PUMP.read_text(encoding="utf-8"),
    "a block shown under its host's tag": ONE_BLOCK,
    "a block shown under its own tag": OWN_TAG,
    "a block in two hosts": NAMED_THROUGH["a block in two hosts"][0],
    "blocks through a strip": THROUGH_A_STRIP,
    "blocks fed from a bank": FROM_A_BANK,
    "a stack of three blocks": STACK,
    "a block fitted inside a block": CHAIN,
    "blocks that add to the host's family": AUX,
    "a jumper on a block": BRIDGED,
    "a suppressor across a coil": SUPPRESSED,
    **{
        f"fitted, {name}": f'{FIT_TYPES}with MAIN:\n{devices}with Sheet("S"):\n{rows}'
        for name, (devices, rows) in GOOD_FITS.items()
    },
    **{f"{name}, {i}": text for name, texts in ORDERS.items() for i, text in enumerate(texts)},
}


def build(path: Path, text: str) -> BuiltProject:
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def choices(built: BuiltProject) -> dict[str, object]:
    """Return the numbers, chains, picks and findings of *built*, which the lock must keep."""
    return {
        "wires": sorted((w.start, w.end, w.number or "", w.chain or "") for w in built.wires),
        "points": sorted((p.id, p.name or "") for p in built.points),
        "terminals": sorted((t.key, str(t.number)) for t in built.terminals),
        "chains": sorted((c.screw, c.path) for c in built.chains),
        "findings": sorted((f.code, f.level, f.message) for f in built.findings),
    }


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_build_that_reads_its_lock_makes_the_same_choices(tmp_path: Path, name: str) -> None:
    path = tmp_path / "panel.py"
    first = build(path, DRAWINGS[name])
    write_any_lock(first)
    second = build(path, DRAWINGS[name])
    assert choices(second) == choices(first)
    # The lock holds every choice, so the second build derives none and adds nothing.
    assert [p.locked for p in second.points if p.origin == "derived"] == []
    assert [t.key for t in second.terminals if t.origin == "derived"] == []
    assert [c.screw for c in second.chains if c.origin == "derived"] == []
    assert second.lock_after == second.lock_text


TWO_ROWS = """from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    R1, R2 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 2)]
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no): load(R1)
        with wire(LS2.no): load(R2)
"""


@pytest.mark.parametrize("before", [None, "", '[numbers]\n"1" = ["LS1:14"]\n'])
def test_a_lock_that_changed_after_the_build_read_it_is_left_alone(
    tmp_path: Path, before: str | None
) -> None:
    lock = tmp_path / "ferrule.lock"
    if before is not None:
        lock.write_text(before, encoding="utf-8")
    built = build(tmp_path / "panel.py", TWO_ROWS)
    # A person gives LS2 the number that the build gave LS1.
    by_hand = '[numbers]\n"1" = ["LS2:14"]\n'
    lock.write_text(by_hand, encoding="utf-8")
    with pytest.raises(ferrule.LockChanged):
        ferrule.write_lock(built)
    assert lock.read_text(encoding="utf-8") == by_hand
    again = build(tmp_path / "panel.py", TWO_ROWS)
    assert ferrule.write_lock(again)
    numbers = {p.name: printed(p.locked) for p in again.points if p.locked}
    assert numbers == {"1": ("LS2:14", "R2:A1"), "2": ("LS1:14", "R1:A1")}


@pytest.mark.parametrize("before", [None, "", '[numbers]\n"1" = ["LS1:14"]\n'])
def test_a_second_write_of_one_build_changes_nothing(tmp_path: Path, before: str | None) -> None:
    lock = tmp_path / "ferrule.lock"
    if before is not None:
        lock.write_text(before, encoding="utf-8")
    built = build(tmp_path / "panel.py", TWO_ROWS)
    assert ferrule.write_lock(built)
    written = lock.read_text(encoding="utf-8")
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == written


# The second drawing has an error: LS1 is no load. The second lock is not UTF-8.
@pytest.mark.parametrize("comment", [b"", b"# caf\xe9\n"])
@pytest.mark.parametrize("text", [TWO_ROWS, TWO_ROWS.replace("load(R2)", "load(LS1)")])
def test_ferrule_build_writes_no_file_when_the_lock_changed_while_it_ran(
    text: str,
    comment: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    path.write_text(text, encoding="utf-8")

    def package(*args: object) -> object:
        lock.write_bytes(b'[numbers]\n"1" = ["LS2:14"]\n' + comment)
        return cli_package(*args)  # ty: ignore[invalid-argument-type]

    cli_package = cli.package
    monkeypatch.setattr(cli, "package", package)
    assert cli.main(["build", str(path)]) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ferrule.lock", "panel.py"]
    assert "changed while the build ran, so the build wrote no file. Build again." in (
        capsys.readouterr().out
    )
    monkeypatch.undo()
    cli.main(["build", str(path)])
    assert (tmp_path / "panel.wires.csv").exists()


@pytest.mark.parametrize(
    ("text", "pin"),
    [(ONE_BLOCK, "PB1:14"), (OWN_TAG, "AUX1:14")],
    ids=["under its host's tag", "under its own tag"],
)
def test_the_lock_lists_a_blocks_pin_as_the_wire_list_prints_it(
    tmp_path: Path, text: str, pin: str
) -> None:
    path = tmp_path / "panel.py"
    first = build(path, text)
    assert first.findings == []
    assert (pin, "R1:A1", "1") in printed([(w.start, w.end, w.number) for w in first.wires])
    assert ferrule.write_lock(first)
    lock = tmp_path / "ferrule.lock"
    assert f'"1" = ["{pin}", "R1:A1"]\n' in lock.read_text(encoding="utf-8")
    # A number set by hand on the block's pin reaches its point.
    lock.write_text(f'[numbers]\n"7" = ["{pin}"]\n', encoding="utf-8")
    edited = build(path, text)
    assert edited.findings == []
    assert edited.point("7").origin == "lock"


def test_a_terminal_key_names_a_blocks_pin_as_the_wire_list_prints_it(tmp_path: Path) -> None:
    first = build(tmp_path / "panel.py", FROM_A_BANK)
    assert first.findings == []
    keys = {"TB:P DC_24V": "1", "TB:P PB1:13": "1", "TB:P PB2:13": "2"}
    assert {t.key: str(t.number) for t in first.terminals} == keys


def test_a_pin_under_a_blocks_own_tag_is_stale_when_its_host_shows_it(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    (tmp_path / "ferrule.lock").write_text('[numbers]\n"7" = ["B1:14"]\n', encoding="utf-8")
    built = build(path, ONE_BLOCK)
    [stale] = [f for f in built.findings if f.code == "lock-stale"]
    assert stale.message.startswith("the wire list writes B1's pin 14 as PB1:14, so ")
    command = f'ferrule unlock "{path}" --table numbers'
    assert stale.hint == (
        f'write "PB1:14" in place of B1:14, or delete the entry with {command} "7"'
    )


# The pin names of Card have colons. The lock reads R1:A:1 as the pin 1 of R1:A.
COLON_PINS = (
    "from ferrule import *\n"
    "from ferrule.device import Device\n"
    "from ferrule.hardware.generic import *\n"
    "from ferrule.parts import Contact, Load\n"
    "\n"
    "\n"
    "class Card(Device):\n"
    '    coil = Load("A:1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("1:3", "1:4"))\n'
    "\n"
    "\n"
    'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
    'with Location("Main"):\n'
    '    R1 = Card("R1").pin(Return, N)\n'
    '    R2 = Card("R2").pin(Return, N).spare("contact")\n'
    '    R3 = ControlRelay("R3").pin(Return, N).spare("contact")\n'
    '    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
    'with Sheet("S"):\n'
    "    with power(P):\n"
    "        with wire(LS1.no): load(R1)\n"
    "        with wire(R1.contact): load(R2)\n"
    "        with wire(LS2.no): load(R3)\n"
)

COLON_HINT = (
    'name the pin without a colon, such as "A1". The lock reads <tag>:A:1 as the pin 1 of '
    "<tag>:A. So the lock can't hold a chain through this pin, and each build chooses that "
    "chain again"
)


def warnings(built: BuiltProject) -> list[tuple[int, str, str]]:
    """Return the line, the caret's text and the label of each finding of *built*."""
    assert all(f.code == "name-colon" and f.level == "warning" for f in built.findings)
    return [(f.where.line, caret_text(f), f.frames[0].label) for f in built.findings]


def test_a_pin_name_with_a_colon_is_a_warning_where_the_type_declares_it(tmp_path: Path) -> None:
    # Two devices of the type share one warning for each pin name. It names no tag, so the
    # order of the declarations changes nothing.
    each = "on each device of the type"
    expected = [
        (8, '"A:1"', f"the lock and the wire list print this pin as <tag>:A:1 {each}"),
        (9, '"1:3"', f"the lock and the wire list print this pin as <tag>:1:3 {each}"),
        (9, '"1:4"', f"the lock and the wire list print this pin as <tag>:1:4 {each}"),
    ]
    built = build(tmp_path / "panel.py", COLON_PINS)
    assert warnings(built) == expected
    assert built.findings[0].hint == COLON_HINT
    r1 = '    R1 = Card("R1").pin(Return, N)\n'
    r2 = '    R2 = Card("R2").pin(Return, N).spare("contact")\n'
    swapped = COLON_PINS.replace(r1, "").replace(r2, r2 + r1)
    assert swapped.index(r2) < swapped.index(r1)
    assert warnings(build(tmp_path / "panel.py", swapped)) == expected


# Card's define() puts a part with the pin 1:3 in place of the class's contact.
REPLACED = (
    "from ferrule import *\n"
    "from ferrule.device import Device\n"
    "from ferrule.hardware.generic import *\n"
    "from ferrule.parts import Contact, Load\n"
    "\n"
    "\n"
    "class Card(Device):\n"
    '    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("13", "14"))\n'
    "\n"
    "    def define(self):\n"
    "        parts = super().define()\n"
    '        parts["contact"] = Contact(no=("1:3", "14"))\n'
    "        return parts\n"
    "\n"
    "\n"
    'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
    'with Location("Main"):\n'
    '    K1 = Card("K1").pin(Return, N).spare("contact")\n'
    '    K2 = Card("K2").pin(Return, N).spare("contact")\n'
    'with Sheet("S"):\n'
    "    with power(P):\n"
    "        load(K1)\n"
    "        load(K2)\n"
)


def test_a_pin_that_define_makes_has_its_warning_at_each_device(tmp_path: Path) -> None:
    # No class body declares the pin 1:3. The line of the class's contact has no colon.
    built = build(tmp_path / "panel.py", REPLACED)
    assert [(f.where.line, f.frames[0].label) for f in built.findings] == [
        (19, "the lock and the wire list print this pin as K1:1:3"),
        (20, "the lock and the wire list print this pin as K2:1:3"),
    ]
    assert built.findings[0].hint == COLON_HINT.replace("A1", "13").replace(
        "<tag>:A:1 as the pin 1 of <tag>:A", "K1:1:3 as the pin 3 of K1:1"
    )


def test_the_lock_lists_a_pin_name_with_a_colon(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    first = build(path, COLON_PINS)
    assert [(p.name, p.origin) for p in first.points if p.origin == "derived"] == [
        ("1", "derived"),
        ("2", "derived"),
        ("3", "derived"),
    ]
    assert ferrule.write_lock(first)
    lock = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    assert lock.endswith(
        '[numbers]\n"1" = ["LS1:14", "R1:A:1"]\n"2" = ["R1:1:4", "R2:A:1"]\n'
        '"3" = ["LS2:14", "R3:A1"]\n'
    )
    again = build(path, COLON_PINS)
    assert sorted((p.name, p.origin) for p in again.points if p.origin != "rail") == [
        ("1", "lock"),
        ("2", "lock"),
        ("3", "lock"),
    ]
    assert not ferrule.write_lock(again)
    # LS1 moves to the wire from LS2 to R3, which stays 3.
    moved = COLON_PINS.replace("with wire(LS1.no): load(R1)", "load(R1)")
    third = build(path, moved.replace("wire(LS2.no)", "wire(Or(LS2.no, LS1.no))"))
    assert {w.number for w in third.wires if "R3:A1" in (str(w.start), str(w.end))} == {"3"}


def test_a_person_sets_a_number_with_a_pin_name_with_a_colon(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"7" = ["R2:A:1"]\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_PINS)
    assert printed(built.point("7").locked) == ("R2:A:1", "R1:1:4")
    assert {f.code for f in built.findings} == {"name-colon"}


def test_a_chain_from_a_pin_name_with_a_colon_is_stale(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[chains]\n"R2:A:1" = ["R1:A2", "R2:A2"]\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_PINS)
    stale = found(built.findings, "lock-stale", lock, 2)
    assert stale.frames[0].label == (
        "the lock reads R2:A:1 as the pin 1 of R2:A, because R2's pin A:1 has a colon, so the "
        "build does not follow the entry"
    )
    command = f'ferrule unlock "{tmp_path / "panel.py"}" --table chains "R2:A:1"'
    assert stale.hint == (
        'name the pin A:1 of Card without a colon, such as "A1", and write "R2:A1" in the entry, '
        f"or delete the entry with {command}"
    )
    assert "lock-chain" not in {f.code for f in built.findings}


# B1 is a block on PB1, and its pin names have colons. The wire list prints its pin 1:4 as
# PB1:1:4.
COLON_BLOCK = ONE_BLOCK.replace(
    "with MAIN:\n",
    "\n\n@dataclass(kw_only=True)\n"
    "class ColonBlock(NOBlock):\n"
    '    block = Contact(no=("1:3", "1:4"), default=True)\n'
    "\n\nwith MAIN:\n",
).replace('NOBlock("B1")', 'ColonBlock("B1")')


@pytest.mark.parametrize("pin", ["PB1:1:4", "B1:1:4"], ids=["host's tag", "block's own tag"])
def test_a_blocks_pin_with_a_colon_is_fixed_under_its_hosts_tag(tmp_path: Path, pin: str) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f'[chains]\n"{pin}" = ["R1:A1", "R1:A2"]\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_BLOCK)
    stale = found(built.findings, "lock-stale", lock, 2)
    first, _, last = pin.rpartition(":")
    assert stale.frames[0].label == (
        f"the lock reads {pin} as the pin {last} of {first}, because B1's pin 1:4 has a "
        "colon, so the build does not follow the entry"
    )
    assert stale.hint == (
        'name the pin 1:4 of ColonBlock without a colon, such as "14", and write "PB1:14" in the '
        "entry, or delete the entry with "
        f'ferrule unlock "{tmp_path / "panel.py"}" --table chains "{pin}"'
    )


def test_a_number_on_a_blocks_pin_with_a_colon(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"7" = ["B1:1:4"]\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_BLOCK)
    stale = found(built.findings, "lock-stale", lock, 2)
    assert stale.frames[0].label == (
        "the wire list writes B1's pin 1:4 as PB1:1:4, so 7 stays unused"
    )
    assert str(stale.hint).startswith('write "PB1:1:4" in place of B1:1:4, or delete the entry ')
    lock.write_text('[numbers]\n"7" = ["PB1:1:4"]\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_BLOCK)
    assert printed(built.point("7").locked) == ("PB1:1:4", "R1:A1")


# R2's coil pin is A:1, so the lock can't hold the chain from SS1:14, which passes R2:A:1.
COLON_CHAIN = (
    "from ferrule import *\n"
    "from ferrule.device import Device\n"
    "from ferrule.hardware.generic import *\n"
    "from ferrule.parts import Load\n"
    "\n"
    "\n"
    "class Card(Device):\n"
    '    coil = Load("A:1", Return("A2"), default=True)\n'
    "\n"
    "\n"
    'P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")\n'
    'with Location("Main"):\n'
    '    SS1 = LimitSwitch("SS1")\n'
    '    R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    '    R2 = Card("R2").pin(Return, N1)\n'
    '    R3 = ControlRelay("R3").pin(Return, N1).spare("contact")\n'
    'with Sheet("S"):\n'
    "    with power(P):\n"
    "        with wire(SS1.no):\n"
    "            load(R1)\n"
    "            load(R2)\n"
    "            load(R3)\n"
)


def test_the_lock_offers_no_chain_through_a_pin_with_a_colon(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    first = build(path, COLON_CHAIN)
    assert printed([(c.screw, c.path) for c in first.chains]) == [
        ("SS1:14", ("R1:A1", "R2:A:1", "R3:A1"))
    ]
    assert ferrule.new_chains(first) == {}
    assert [f.code for f in first.findings] == ["name-colon", "chained"]
    # An entry that the build can't follow gets a hint that offers no entry in its place.
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[chains]\n"SS1:14" = ["R3:A1", "R1:A1"]\n', encoding="utf-8")
    built = build(path, COLON_CHAIN)
    chain = found(built.findings, "lock-chain", lock, 2)
    assert chain.frames[0].label == "the entry does not list the devices of the chain"
    assert chain.hint == (
        "the build chained the wires by the rows instead. That chain passes a pin whose name "
        "has a colon, so the lock can't hold it; name the pins without a colon, or change the "
        "rows so that the entry fits"
    )
    assert ferrule.new_chains(built) == {}
