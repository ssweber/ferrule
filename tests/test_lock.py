"""The lock read back: a build that reads the lock it wrote makes the same choices.

The lock keys each number and gauge by a pin as the wire list prints it. A
block that shows its pins under its host's tag, such as `PB1:14` for a pin of
B1 on PB1, is keyed under that tag too.
"""

from __future__ import annotations

from pathlib import Path

import pytest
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
from ferrule import BuiltProject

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
    + '    PB1 = Operator("PB1", fitted=[NOBlock("B1")])\n'
    '    PB2 = Operator("PB2", fitted=[NOBlock("B2")])\n'
)
# The terminal keys "TB PB1:14 R1:A1" and "TB PB2:14 R2:A1" end at a block's pin.
THROUGH_A_STRIP = (
    OPERATORS + '    TB = Strip("TB", [Terminals(4)])\n'
    'with Sheet("S"):\n'
    "    with power(DC_24V):\n"
    "        with wire(PB1, TB): load(R1)\n"
    "        with wire(PB2, TB): load(R2)\n"
)
# The terminal keys "TB:P PB1:13" and "TB:P PB2:13" end at a block's pin.
FROM_A_BANK = (
    OPERATORS + '    TB = Strip("TB", [Bank("P", 3)])\n'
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
    "blocks through a bare strip": THROUGH_A_STRIP,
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
    ferrule.write_lock(first)
    second = build(path, DRAWINGS[name])
    assert choices(second) == choices(first)
    # The lock holds every choice, so the second build derives none and adds nothing.
    assert [p.anchor for p in second.points if p.origin == "derived"] == []
    assert [t.key for t in second.terminals if t.origin == "derived"] == []
    assert [c.screw for c in second.chains if c.origin == "derived"] == []
    assert not ferrule.write_lock(second)


@pytest.mark.parametrize(
    ("text", "pin"),
    [(ONE_BLOCK, "PB1:14"), (OWN_TAG, "AUX1:14")],
    ids=["under its host's tag", "under its own tag"],
)
def test_the_lock_keys_a_blocks_pin_as_the_wire_list_prints_it(
    tmp_path: Path, text: str, pin: str
) -> None:
    path = tmp_path / "panel.py"
    first = build(path, text)
    assert first.findings == []
    assert (pin, "R1:A1", "1") in printed([(w.start, w.end, w.number) for w in first.wires])
    assert ferrule.write_lock(first)
    lock = tmp_path / "ferrule.lock"
    assert f'"{pin}" = "1"\n' in lock.read_text(encoding="utf-8")
    # A number and a gauge set by hand on the block's pin reach its point.
    lock.write_text(f'[numbers]\n"{pin}" = "7"\n\n[gauges]\n"{pin}" = "16 AWG"\n', encoding="utf-8")
    edited = build(path, text)
    assert edited.findings == []
    assert (edited.point("7").origin, edited.point("7").gauge) == ("lock", "16")


@pytest.mark.parametrize(
    ("text", "keys"),
    [
        (THROUGH_A_STRIP, {"TB PB1:14 R1:A1": "1", "TB PB2:14 R2:A1": "2"}),
        (FROM_A_BANK, {"TB:P DC_24V": "1", "TB:P PB1:13": "1", "TB:P PB2:13": "2"}),
    ],
    ids=["a bare strip", "a bank"],
)
def test_a_terminal_key_names_a_blocks_pin_as_the_wire_list_prints_it(
    tmp_path: Path, text: str, keys: dict[str, str]
) -> None:
    first = build(tmp_path / "panel.py", text)
    assert first.findings == []
    assert {t.key: str(t.number) for t in first.terminals} == keys


@pytest.mark.parametrize(
    ("table", "value", "hint"),
    [
        ("numbers", "7", 'rename the key to "PB1:14", or delete the entry "B1:14" to free 7'),
        ("gauges", "16 AWG", 'rename the key to "PB1:14", or delete the entry "B1:14"'),
    ],
)
def test_a_key_under_a_blocks_own_tag_is_stale_when_its_host_shows_it(
    tmp_path: Path, table: str, value: str, hint: str
) -> None:
    path = tmp_path / "panel.py"
    (tmp_path / "ferrule.lock").write_text(f'[{table}]\n"B1:14" = "{value}"\n', encoding="utf-8")
    built = build(path, ONE_BLOCK)
    [stale] = [f for f in built.findings if f.code == "lock-stale"]
    assert stale.message.startswith("the wire list writes B1's pin 14 as PB1:14, so ")
    assert stale.hint == hint


# The pin names of Card have colons. The lock reads R1:A:1 as the pin 1 of R1:A. The point of
# LS1:2 and R1:A:1 is keyed by LS1:2, and the point of R1:1:4 and R2:A:1 has no pin to key it by.
COLON_PINS = (
    "from ferrule import *\n"
    "from ferrule.hardware.generic import *\n"
    "\n"
    "\n"
    "class Card(Device):\n"
    '    coil = Load("A:1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("1:3", "1:4"))\n'
    "\n"
    "\n"
    'P, N = Rail("P"), Rail("N")\n'
    'with Location("Main"):\n'
    '    R1 = Card("R1").pin(Return, N)\n'
    '    R2 = Card("R2").pin(Return, N).unused("contact")\n'
    '    LS1 = LimitSwitch("LS1")\n'
    'with Sheet("S"):\n'
    "    with power(P):\n"
    "        with wire(LS1): load(R1)\n"
    "        with wire(R1.contact): load(R2)\n"
)


def test_a_pin_name_with_a_colon_is_a_warning_where_the_type_declares_it(tmp_path: Path) -> None:
    # Two devices of the type share one warning for each pin name.
    built = build(tmp_path / "panel.py", COLON_PINS)
    assert all(f.code == "name-colon" and f.level == "warning" for f in built.findings)
    assert [(f.where.line, caret_text(f)) for f in built.findings] == [
        (6, '"A:1"'),
        (7, '"1:3"'),
        (7, '"1:4"'),
    ]
    coil = built.findings[0]
    assert coil.frames[0].label == "the lock and the wire list print this pin as R1:A:1"
    assert coil.hint == (
        'name the pin without a colon, such as "A1". The lock reads R1:A:1 as the pin 1 of '
        "R1:A. So the lock holds no number and no chain for this pin"
    )


def test_the_lock_keys_no_entry_by_a_pin_name_with_a_colon(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    first = build(path, COLON_PINS)
    assert ferrule.write_lock(first)
    lock = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    assert lock.endswith('[numbers]\n"LS1:2" = "1"\n')
    # The build reads the lock back as it wrote it. The point that has no key gets the same
    # number again, and the build adds nothing to the lock.
    second = build(path, COLON_PINS)
    assert choices(second) == choices(first)
    assert [(p.name, p.origin) for p in second.points if p.name in ("1", "2")] == [
        ("1", "lock"),
        ("2", "derived"),
    ]
    assert not ferrule.write_lock(second)


@pytest.mark.parametrize(
    ("table", "value", "label", "hint"),
    [
        ("numbers", "7", "7 stays unused", " to free 7"),
        ("gauges", "16 AWG", "the gauge sets no wire", ""),
    ],
)
def test_a_key_on_a_pin_name_with_a_colon_is_stale(
    tmp_path: Path, table: str, value: str, label: str, hint: str
) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f'[{table}]\n"R2:A:1" = "{value}"\n', encoding="utf-8")
    built = build(tmp_path / "panel.py", COLON_PINS)
    stale = found(built.findings, "lock-stale", lock, 2)
    assert stale.frames[0].label == (
        f"the lock reads this key as the pin 1 of R2:A, because R2's pin A:1 has a colon, so "
        f"{label}"
    )
    assert stale.hint == (
        'name the pin A:1 of Card without a colon, such as "A1", and key the entry by "R2:A1", '
        f'or delete the entry "R2:A:1"{hint}'
    )
    assert "7" not in {p.name for p in built.points}
    assert {p.gauge for p in built.points} == {None}
