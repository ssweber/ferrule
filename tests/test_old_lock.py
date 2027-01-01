"""A lock that ferrule 0.1.0 wrote gives each wire the number that 0.1.0 gave it.

A wire keeps its ends too, unless 0.1.0 chained it by itself. The wires of a chain are now those
that the rows say.

`old_locks.json` holds such locks, and the code of 0.1.0 wrote it. For each of its cases:

- `drawing` is a drawing file, or the path of an example.
- `lock` is the lock that 0.1.0 wrote for this drawing with its rows in reverse. So the numbers,
  the terminals and the chains are not those that a build picks without the lock. The locks of
  the two examples are of the drawing itself. That of "a deleted row" is of two locks: one with
  a third row, and one without it.
- `wires` lists the wires that 0.1.0 built from the drawing with that lock.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

import ferrule
from ferrule import BuiltProject

REPO = Path(__file__).parent.parent
OLD = json.loads(Path(__file__).with_name("old_locks.json").read_text(encoding="utf-8"))


def old(folder: Path, name: str) -> Path:
    """Write the drawing and the lock of the case *name* in *folder*, and return the drawing file."""
    case = OLD[name]
    drawing = case["drawing"]
    if drawing.endswith(".py"):
        drawing = (REPO / drawing).read_text(encoding="utf-8")
    path = folder / "panel.py"
    path.write_text(drawing, encoding="utf-8")
    (folder / "panel.ferrule.lock").write_text(case["lock"], encoding="utf-8")
    return path


def wires(built: BuiltProject) -> set[str]:
    return {f"{w.start} > {w.end} = {w.number}" for w in built.wires if w.kind != "bar"}


def either_way(listed: set[str]) -> set[frozenset[str]]:
    """Return *listed* with the two ends of each wire in no order."""
    return {frozenset(wire.replace(" = ", " > =").split(" > ")) for wire in listed}


CHAINED = [name for name, case in OLD.items() if tomllib.loads(case["lock"]).get("chains")]
# 0.1.0 left the chain of this drawing out of the lock, because a pin has a colon in its name.
UNLISTED = "a pin with a colon"


@pytest.mark.parametrize("name", [name for name in OLD if name not in [*CHAINED, UNLISTED]])
def test_each_wire_keeps_its_ends_and_its_number(tmp_path: Path, name: str) -> None:
    path = old(tmp_path, name)
    first = ferrule.build(ferrule.record(path))
    assert either_way(wires(first)) == either_way({*OLD[name]["wires"]})
    assert [f.code for f in first.findings if f.code.startswith("lock-")] == ["lock-old"]
    assert first.draft_note.startswith("DRAFT: the lock has the format of ferrule 0.1. Run `")
    assert ferrule.write_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert wires(again) == wires(first)
    assert not again.draft
    assert [f for f in again.findings if f.code.startswith("lock-")] == []


@pytest.mark.parametrize("name", CHAINED)
def test_the_build_lists_what_is_not_wired_as_in_the_old_chain(tmp_path: Path, name: str) -> None:
    path = old(tmp_path, name)
    first = ferrule.build(ferrule.record(path))
    now, before = either_way(wires(first)), either_way({*OLD[name]["wires"]})
    changed = [f.message for f in first.findings if f.code == "lock-changed"]
    # Each end of a wire that goes or comes is in a finding.
    ends = {end for wire in now ^ before for end in wire if not end.startswith("=")}
    assert all(any(end in message for message in changed) for end in ends)
    assert bool(changed) == bool(ends)
    assert ferrule.write_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert wires(again) == wires(first) and not again.draft


def test_a_chain_in_the_order_of_the_old_lock_moves_no_wire(tmp_path: Path) -> None:
    path = old(tmp_path, "three coils")
    assert '"SS1:14" = ["R3:A1", "R2:A1", "R1:A1"]' in OLD["three coils"]["lock"]
    text = path.read_text(encoding="utf-8")
    rows = [f"            load(R{n})\n" for n in (1, 2, 3)]
    text = text.replace("wire(SS1.no):", "wire(SS1.no), chain():")
    path.write_text(text.replace("".join(rows), "".join(reversed(rows))), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert either_way(wires(built)) == either_way({*OLD["three coils"]["wires"]})
    assert [f.code for f in built.findings] == ["lock-old"]


def test_each_number_and_terminal_of_the_old_file_stays(tmp_path: Path) -> None:
    for name, case in OLD.items():
        lock = tomllib.loads(case["lock"])
        built = ferrule.build(ferrule.record(old(tmp_path, name)))
        named = {str(pin): p.name for p in built.points for pin in p.pins}
        for number, ends in lock.get("numbers", {}).items():
            assert {named[end] for end in ends if end in named} == {number}, name
        picked = {t.key: str(t.number) for t in built.terminals}
        assert lock.get("terminals", {}).items() <= picked.items(), name


# LS3 fed R1, R5 and R4 in this order when 0.1.0 wrote the lock.
MOVED = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    LS1, LS3 = LimitSwitch("LS1"), LimitSwitch("LS3")
    R1, R4, R5 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 4, 5)]
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no): load(R4)
        with wire(LS3.no):
            load(R1)
            load(R5)
"""
MOVED_LOCK = """\
highest_used = "3"

[numbers]
"3" = ["LS3:14", "R1:A1", "R5:A1", "R4:A1"]

[chains]
"LS3:14" = ["R1:A1", "R5:A1", "R4:A1"]
"""


def test_an_old_chain_with_a_screw_that_left_moves_no_wire(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(MOVED, encoding="utf-8")
    plain = {wire.rpartition(" = ")[0] for wire in wires(ferrule.build(ferrule.record(path)))}
    (tmp_path / "panel.ferrule.lock").write_text(MOVED_LOCK, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    # 0.1.0 followed no such entry, and drew the wires as without a lock.
    assert {wire.rpartition(" = ")[0] for wire in wires(built)} == plain
    assert {"LS3:14 > R1:A1 = 3", "LS3:14 > R5:A1 = 3"} <= wires(built)


def test_the_hint_for_an_old_lock_names_no_line_that_it_lacks(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(MOVED, encoding="utf-8")
    (tmp_path / "panel.ferrule.lock").write_text(
        '[numbers]\n"1" = ["R1:A1"]\n"50" = ["LS3:14", "R5:A1"]\n', encoding="utf-8"
    )
    built = ferrule.build(ferrule.record(path))
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.message, lost.hint) == (
        "The lock has 50 at LS3:14 and R5:A1, and the number of that wire is 1.",
        "change the markers at LS3:14 and R5:A1 from 50 to 1 once `ferrule lock` has run",
    )


def test_a_number_that_is_on_no_wire_is_not_carried_over(tmp_path: Path) -> None:
    path = old(tmp_path, "a deleted row")
    assert '[removed]\n"3" = ["LS3:14", "R3:A1"]' in OLD["a deleted row"]["lock"]
    built = ferrule.build(ferrule.record(path))
    (found,) = [f for f in built.findings if f.code == "lock-old"]
    assert (found.level, found.message, found.hint) == (
        "info",
        "ferrule 0.1 wrote this lock",
        "run `ferrule lock` to write it in the new format, where every number stays. 3 is on no "
        "wire and is not carried over. If such a wire comes back, write its number in the row",
    )
    ferrule.write_lock(built)
    text = path.read_text(encoding="utf-8")
    text = text.replace("    LS3.spare()\n    R3.spare()\n", "")
    path.write_text(f"{text}        with wire(LS3.no): load(R3)\n", encoding="utf-8")
    back = ferrule.build(ferrule.record(path))
    # A marker with 3 may still be in the panel, so no wire gets that number.
    assert back.lock_wires["LS3:14 > R3:A1"] == "4"


NAMED = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("T")
P, N = Rail.supply("P", "N", volts="120vac")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1, R2 = [ControlRelay(tag).spare("contact") for tag in ("R1", "R2")]
    DOOR = Strip("{tag}", A=Bank(4))
with Sheet("S"):
    with power(P, ret=N), wire(LS1.no, DOOR.A):
        load(R1)
        load(R2)
"""
NAMED_LOCK = """\
[numbers]
"50" = ["LS1:14", "{tag}:A", "R1:A1", "R2:A1"]

[terminals]
"{tag}:A LS1:14" = "3"
"{tag}:A R1:A1" = "3"
"{tag}:A R2:A1" = "4"
"""


def test_a_strip_with_an_arrow_in_its_name_keeps_its_terminals(tmp_path: Path) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "panel.ferrule.lock"

    def build(tag: str) -> BuiltProject:
        path.write_text(NAMED.format(tag=tag), encoding="utf-8")
        return ferrule.build(ferrule.record(path))

    lock.write_text(NAMED_LOCK.format(tag="DOOR > PANEL"), encoding="utf-8")
    built = build("DOOR > PANEL")
    kept = {"LS1:14 > DOOR > PANEL:3 = 50", "DOOR > PANEL:4 > R2:A1 = 50"}
    assert kept <= wires(built)
    # The new format can't hold these wires, so `ferrule lock` waits for a new name.
    named = [f for f in built.findings if f.code == "lock-name"]
    assert named and named == built.errors
    assert all("in the lock too" in str(f.hint) for f in named)
    assert not ferrule.write_lock(built)
    (note,) = [f for f in built.findings if f.code == "lock-old"]
    assert "50" not in str(note.hint)
    # The hint works: with the new name in both files, each wire stays where it is.
    lock.write_text(NAMED_LOCK.format(tag="DOOR"), encoding="utf-8")
    renamed = build("DOOR")
    assert wires(renamed) == {wire.replace("DOOR > PANEL", "DOOR") for wire in wires(built)}
    assert renamed.errors == [] and ferrule.write_lock(renamed)
