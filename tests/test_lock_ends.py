"""A wire that is still in the drawing keeps its number after an edit somewhere else on it.

The lock lists every end of each numbered wire (`ferrule.numbering`). The first
tests check each rule on a small drawing. The last one edits each drawing of
`WHOLE` several times, with a build after each edit, and undoes the edits.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Callable, Iterator
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from any_lock import write_any_lock
from crossed import HYPOTHESIS
from grid_shapes import FOUND, OVERLAPS, RINGS, SHORTS
from test_lock import DRAWINGS

import ferrule
from ferrule import BuiltProject, cli
from ferrule.ids import PinId
from ferrule.lock import updated

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    LS1, LS2, LS3, LS4 = [LimitSwitch(f"LS{n}") for n in (1, 2, 3, 4)]
    R1, R2, R3, R4 = [ControlRelay(f"R{n}") for n in (1, 2, 3, 4)]
    TB = Strip("TB", T=Terminals(4))
with Sheet("S"):
    with power(P, ret=N):
"""


def drawing(*rows: str) -> str:
    """Return a drawing with *rows*, whose other devices are spare."""
    used = "\n".join(rows)
    spare = ""
    for n in range(1, 5):
        if f"LS{n}" not in used:
            spare += f"    LS{n}.spare()\n"
        spare += f"    R{n}.spare({repr('contact') if f'R{n}' in used else ''})\n"
    head = HEAD.replace("with Sheet", f"{spare}with Sheet")
    return head + "".join(f"        {row}\n" for row in rows)


def save(folder: Path, *rows: str) -> BuiltProject:
    """Build the drawing with *rows* in *folder*, and write its lock."""
    path = folder / "panel.py"
    path.write_text(drawing(*rows), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    ferrule.write_lock(built)
    return built


def table(folder: Path, name: str = "numbers") -> dict[str, list[str]]:
    """Return the table *name* of the lock in *folder*."""
    text = (folder / "ferrule.lock").read_text(encoding="utf-8")
    return tomllib.loads(text).get(name, {})


def edit(folder: Path, old: str, new: str) -> None:
    lock = folder / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    assert text.count(old) == 1, text
    lock.write_text(text.replace(old, new), encoding="utf-8")


def about_lock(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the message of each finding about a number in the lock."""
    return [
        (f.code, f.message)
        for f in built.findings
        if f.code.startswith("lock-") and f.code != "lock-chain"
    ]


# ── which wire has the number ─────────────────────────────────────


def test_a_wire_keeps_its_number_whichever_end_is_left(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, TB[1]): load(R1)")
    assert table(tmp_path) == {"1": ["LS1:14", "TB:1", "R1:A1"]}
    # Each step replaces one end, so after three steps the wire has no end of the first drawing.
    for row, ends in (
        ("with wire(LS2.no, TB[1]): load(R1)", ["TB:1", "R1:A1", "LS2:14"]),
        ("with wire(LS2.no, TB[1]): load(R2)", ["TB:1", "LS2:14", "R2:A1"]),
        ("with wire(LS2.no, TB[2]): load(R2)", ["LS2:14", "R2:A1", "TB:2"]),
    ):
        built = save(tmp_path, row)
        assert (table(tmp_path), about_lock(built)) == ({"1": ends}, [])
    assert table(tmp_path, "removed") == {}


def test_an_end_that_moves_to_another_wire_changes_its_number_alone(tmp_path: Path) -> None:
    save(
        tmp_path,
        "with wire(LS1.no):",
        "    load(R1)",
        "    load(R2)",
        "    load(R3)",
        "with wire(LS2.no): load(R4)",
    )
    assert table(tmp_path) == {
        "1": ["LS1:14", "R1:A1", "R2:A1", "R3:A1"],
        "2": ["LS2:14", "R4:A1"],
    }
    built = save(
        tmp_path,
        "with wire(LS1.no):",
        "    load(R1)",
        "    load(R2)",
        "with wire(LS2.no):",
        "    load(R4)",
        "    load(R3)",
    )
    # R3 has a new wire, whose marker the electrician makes with it. So no finding.
    assert about_lock(built) == []
    assert table(tmp_path) == {
        "1": ["LS1:14", "R1:A1", "R2:A1"],
        "2": ["LS2:14", "R4:A1", "R3:A1"],
    }


def test_the_first_end_can_move_away_from_the_wire(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no):", "    load(R1)", "    load(R2)")
    built = save(
        tmp_path,
        "with wire(LS1.no): load(R3)",
        "with wire(LS2.no):",
        "    load(R1)",
        "    load(R2)",
    )
    # The wire between R1 and R2 is still in the panel, and it has the marker 1.
    assert table(tmp_path) == {"1": ["R1:A1", "R2:A1", "LS2:14"], "2": ["LS1:14", "R3:A1"]}
    assert about_lock(built) == []


SPLIT = (
    ["with wire(LS1.no):", "    with wire(TB[1]): load(R1)", "    with wire(TB[2]): load(R2)"],
    ["with wire(LS1.no, TB[1]): load(R1)", "with wire(LS2.no, TB[2]): load(R2)"],
)


def test_a_wire_that_is_split(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *whole)
    assert table(tmp_path) == {"1": ["LS1:14", "TB:1", "R1:A1", "TB:2", "R2:A1"]}
    built = save(tmp_path, *parts)
    assert table(tmp_path) == {"1": ["LS1:14", "TB:1", "R1:A1"], "2": ["LS2:14", "TB:2", "R2:A1"]}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.level, lost.message) == (
        "warning",
        "The drawing splits the wire 1. The part at LS1:14 keeps 1, and the part at TB:2 and R2:A1 "
        "is 2.",
    )
    assert lost.hint == (
        "change the markers at TB:2 and R2:A1 from 1 to 2 once `ferrule lock` has run. Or, to have 1 "
        'at these ends, write "1" = ["TB:2"] under [numbers], in place of any other entry of 1 there. The part at LS1:14 '
        "then gets another number, and its markers change too"
    )
    # `write_lock()` made the lock fit the drawing, so the next build has nothing to report.
    assert about_lock(save(tmp_path, *parts)) == []
    # The hint works.
    edit(tmp_path, '"1" = ["LS1:14", "TB:1", "R1:A1"]', '"1" = ["TB:2"]')
    save(tmp_path, *parts)
    assert table(tmp_path) == {"1": ["TB:2", "LS2:14", "R2:A1"], "3": ["LS1:14", "TB:1", "R1:A1"]}


def test_two_wires_that_are_joined(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *parts)
    built = save(tmp_path, *whole)
    # The number that comes first in the file stays.
    assert table(tmp_path) == {"1": ["LS1:14", "TB:1", "R1:A1", "TB:2", "R2:A1"]}
    assert table(tmp_path, "removed") == {"2": ["LS2:14", "TB:2", "R2:A1"]}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.level, lost.message) == (
        "warning",
        "The lock has the wires 2 and 1, and the drawing joins them. The number of the wire is 1.",
    )
    assert "change the markers at TB:2 and R2:A1 from 2 to 1 once `ferrule lock` has run." in str(
        lost.hint
    )
    assert about_lock(save(tmp_path, *whole)) == []
    # The two wires come back with their numbers.
    back = save(tmp_path, *parts)
    assert table(tmp_path) == {"1": ["LS1:14", "TB:1", "R1:A1"], "2": ["LS2:14", "TB:2", "R2:A1"]}
    assert [f.level for f in back.findings if f.code.startswith("lock-")] == ["warning"]


def test_a_contact_that_leaves_a_row_joins_two_wires_in_silence(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, LS2.no): load(R1)")
    assert table(tmp_path) == {"1": ["LS1:14", "LS2:13"], "2": ["LS2:14", "R1:A1"]}
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    # Both wires went to LS2, so neither is still there.
    assert (table(tmp_path), about_lock(built)) == ({"1": ["LS1:14", "R1:A1"]}, [])
    save(tmp_path, "with wire(LS1.no, LS2.no): load(R1)")
    assert table(tmp_path) == {"1": ["LS1:14", "LS2:13"], "2": ["LS2:14", "R1:A1"]}


def test_a_wire_that_goes_on_a_rail_leaves_its_number(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, TB[1]): load(R1)")
    built = save(tmp_path, "with wire(TB[1]): load(R1)")
    assert (table(tmp_path), table(tmp_path, "removed")) == ({}, {"1": ["LS1:14", "TB:1", "R1:A1"]})
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.level, lost.message, lost.hint) == (
        "warning",
        "The lock has 1 on the wire at TB:1 and R1:A1, and that wire is on P.",
        "change the markers at TB:1 and R1:A1 from 1 to P once `ferrule lock` has run",
    )


# ── a wire that leaves the drawing ────────────────────────────────


def test_a_device_that_is_put_back_finds_its_number(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    before = table(tmp_path)
    save(tmp_path, rows[1], "with wire(LS3.no): load(R3)")
    assert table(tmp_path) == {"2": ["LS2:14", "R2:A1"], "3": ["LS3:14", "R3:A1"]}
    assert table(tmp_path, "removed") == {"1": ["LS1:14", "R1:A1"]}
    built = save(tmp_path, *rows, "with wire(LS3.no): load(R3)")
    assert table(tmp_path) == before | {"3": ["LS3:14", "R3:A1"]}
    assert (table(tmp_path, "removed"), about_lock(built)) == ({}, [])


@pytest.mark.parametrize(
    ("row", "number"),
    [("with wire(LS1.no): load(R3)", "3"), ("with wire(LS2.no): load(LS1)", "2")],
    ids=["a new wire", "a wire with a number"],
)
def test_an_end_that_comes_back_on_another_wire_brings_no_number(
    tmp_path: Path, row: str, number: str
) -> None:
    save(tmp_path, "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)")
    save(tmp_path, "with wire(LS2.no): load(R2)")
    row = row.replace("load(LS1)", "load(R2); load(R1)")
    built = save(tmp_path, *{"with wire(LS2.no): load(R2)" if number == "3" else row, row})
    (point,) = [p for p in built.points if {"LS1:14", "R1:A1"} & {*map(str, p.pins)}]
    assert (point.name, about_lock(built)) == (number, [])
    assert table(tmp_path, "removed") == {"1": ["LS1:14", "R1:A1"]}


def test_a_removed_number_that_a_row_writes_stays_removed(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no): load(R1)")
    save(tmp_path, 'with wire(LS2.no("1")): load(R2)')
    built = save(tmp_path, 'with wire(LS2.no("1")): load(R2)', "with wire(LS1.no): load(R1)")
    assert {str(w.start): w.number for w in built.wires if str(w.start)[:2] == "LS"} == {
        "LS2:14": "1",
        "LS1:14": "2",
    }


def test_a_number_that_a_row_writes_and_drops(tmp_path: Path) -> None:
    plain, written = "with wire(LS1.no): load(R1)", 'with wire(LS1.no("50")): load(R1)'
    save(tmp_path, plain)
    built = save(tmp_path, written)
    ((code, message),) = about_lock(built)
    assert code == "lock-renumbered"
    assert message == "The row numbers the point 50, and the lock numbers it 1. 1 stays unused."
    assert about_lock(save(tmp_path, written)) == []
    # The hint says that the wire has 1 again when the row drops 50.
    save(tmp_path, plain)
    assert table(tmp_path) == {"1": ["LS1:14", "R1:A1"]}
    # An entry of a person that has the same number, and no wire, hides nothing.
    edit(tmp_path, "[numbers]\n", '[numbers]\n"50" = ["LS4:14"]\n')
    codes = {code for code, _ in about_lock(save(tmp_path, written))}
    assert codes == {"lock-renumbered", "lock-stale"}
    edit(tmp_path, '"50" = ["LS4:14"]\n', "")
    save(tmp_path, plain)
    # The row and the lock can agree. Then the entry stays.
    built = save(tmp_path, plain.replace("LS1.no", 'LS1.no("1")'))
    assert (table(tmp_path), about_lock(built)) == ({"1": ["LS1:14", "R1:A1"]}, [])


def test_a_wire_that_is_back_has_the_number_that_it_had_last(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    # A person sets another number, so the marker says 50.
    edit(tmp_path, '"1" = ["LS1:14", "R1:A1"]', '"1" = ["LS1:14", "R1:A1"]\n"50" = ["LS1:14"]')
    save(tmp_path, *rows)
    save(tmp_path, rows[1])
    assert table(tmp_path, "removed") == {"50": ["LS1:14", "R1:A1"]}
    built = save(tmp_path, *rows)
    assert (table(tmp_path)["50"], about_lock(built)) == (["LS1:14", "R1:A1"], [])


def test_a_number_that_a_person_replaced_never_comes_back(tmp_path: Path) -> None:
    row, other = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, row, other)
    edit(tmp_path, "[numbers]\n", '[numbers]\n"50" = ["LS1:14"]\n')
    save(tmp_path, row, other)
    # The person gave the 1 up. No wire can want it back.
    assert table(tmp_path, "removed") == {}
    # A contact comes into the row for a day, or another switch does.
    for edited in (row.replace("LS1.no", "LS1.no, LS3.no"), row.replace("LS1.no", "LS3.no")):
        save(tmp_path, edited, other)
        built = save(tmp_path, row, other)
        assert table(tmp_path)["50"] in (["LS1:14", "R1:A1"], ["R1:A1", "LS1:14"])
        assert about_lock(built) == []
    # The line of 50 goes too. Then the wire has a fresh number, and not the 1 again.
    text = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    (line,) = [each for each in text.splitlines(keepends=True) if each.startswith('"50"')]
    edit(tmp_path, line, "")
    save(tmp_path, row, other)
    (fresh,) = [n for n, ends in table(tmp_path).items() if "LS1:14" in ends]
    assert int(fresh) > 50


@pytest.mark.parametrize(("pin", "removed"), [("LS1:14", ["2"]), ("TB:2", [])])
def test_a_person_gives_up_the_numbers_of_the_pin_that_they_write(
    tmp_path: Path, pin: str, removed: list[str]
) -> None:
    whole, parts = SPLIT
    save(tmp_path, *parts)
    save(tmp_path, *whole)
    assert [*table(tmp_path, "removed")] == ["2"]
    edit(tmp_path, "[numbers]\n", f'[numbers]\n"50" = ["{pin}"]\n')
    save(tmp_path, *whole)
    # The entry of 1 lists both pins, and the entry of 2 lists TB:2 alone.
    assert [*table(tmp_path)] == ["50"]
    assert [*table(tmp_path, "removed")] == removed


def test_a_number_by_hand_and_a_join_in_one_build(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *parts)
    edit(tmp_path, "[numbers]\n", '[numbers]\n"50" = ["LS1:14"]\n')
    built = save(tmp_path, *whole)
    assert [*table(tmp_path)] == ["50"]
    # The person knows about the wire of LS1. The other wire has the marker 2.
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert lost.message == (
        "The lock has the wires 2 and 50, and the drawing joins them. The number of the wire is 50."
    )
    assert "change the markers at TB:2 and R2:A1 from 2 to 50 once `ferrule lock` has run." in str(
        lost.hint
    )
    assert [*table(tmp_path, "removed")] == ["2"]


def test_the_hint_of_a_join_before_the_lock_is_written(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *parts)
    # `ferrule check` prints this hint, and writes no lock.
    edit(tmp_path, '"2" = ["LS2:14", "TB:2", "R2:A1"]', '"2" = ["TB:2"]')
    built = save(tmp_path, *whole)
    assert [*table(tmp_path)] == ["2"]
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (
        "change the markers at LS1:14, TB:1 and R1:A1 from 1 to 2 once `ferrule lock` has run."
        in str(lost.hint)
    )
    assert [*table(tmp_path, "removed")] == ["1"]


def test_a_number_by_hand_that_waits_for_its_pin(tmp_path: Path) -> None:
    row, other = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, row, other)
    edit(tmp_path, "[numbers]\n", '[numbers]\n"50" = ["LS3:14"]\n')
    assert [code for code, _ in about_lock(save(tmp_path, row, other))] == ["lock-stale"]
    built = save(tmp_path, "with wire(Or(LS1.no, LS3.no)): load(R1)", other)
    assert table(tmp_path)["50"][0] == "LS3:14"
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (
        "change the markers at LS1:14 and R1:A1 from 1 to 50 once `ferrule lock` has run."
        in str(lost.hint)
    )


MODULE = """\
from ferrule.device import Device
from ferrule.parts import Joins, Load, Pin
class Module(Device):
    coil = Load("A1", Return("A2"), default=True)
    other = Pin("B1")
    inside = Joins("A1", "B1")
"""


def test_the_pins_that_a_device_joins_inside_are_no_wire(tmp_path: Path) -> None:
    def build(*rows: str) -> BuiltProject:
        text = drawing(*rows).replace("P, N =", f"{MODULE}P, N =")
        used = "" if "load(M1)" in text else ".spare()"
        text = text.replace("    TB =", f'    M1 = Module("M1"){used}\n    TB =')
        path = tmp_path / "panel.py"
        path.write_text(text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        assert ferrule.write_lock(built), built.errors
        return built

    build("with wire(LS1.no): load(M1)", "with wire(LS2.no): load(R2)")
    assert table(tmp_path) == {"1": ["LS1:14", "M1:A1", "M1:B1"], "2": ["LS2:14", "R2:A1"]}
    # M1 moves to the wire of LS2. That wire is still there, and has its number.
    built = build(
        "with wire(LS1.no): load(R1)", "with wire(LS2.no):", "    load(M1)", "    load(R2)"
    )
    assert about_lock(built) == []
    assert table(tmp_path) == {
        "1": ["LS1:14", "R1:A1"],
        "2": ["LS2:14", "R2:A1", "M1:A1", "M1:B1"],
    }
    # It leaves the drawing with its wire, and comes back on a new one.
    build("with wire(LS3.no): load(M1)")
    build("with wire(LS1.no): load(R1)")
    build("with wire(LS1.no): load(R1)", "with wire(LS4.no): load(M1)")
    assert table(tmp_path)["3"] == ["LS4:14", "M1:A1", "M1:B1"]


def test_the_pins_of_a_mounted_part_are_no_wire(tmp_path: Path) -> None:
    def build(*rows: str) -> BuiltProject:
        contactor = 'Contactor("M1").mount(Suppressor("SUP1", volts="24vdc")).spare("poles")'
        path = tmp_path / "panel.py"
        text = drawing(*rows).replace("    TB =", f"    M1 = {contactor}\n    TB =")
        path.write_text(text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        assert ferrule.write_lock(built), built.errors
        return built

    build("with wire(LS1.no): load(M1)", "with wire(LS2.no): load(R2)")
    assert table(tmp_path) == {"1": ["LS1:14", "M1:A1", "SUP1:A1"], "2": ["LS2:14", "R2:A1"]}
    # M1 moves to the wire of LS2 and takes its suppressor along. That wire keeps its number.
    built = build(
        "with wire(LS1.no): load(R1)", "with wire(LS2.no):", "    load(M1)", "    load(R2)"
    )
    assert about_lock(built) == []
    assert table(tmp_path)["2"] == ["LS2:14", "R2:A1", "M1:A1", "SUP1:A1"]


def test_a_rail_never_gets_an_entry(tmp_path: Path) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"1" = ["LS1:14", "R1:A1"]\n', encoding="utf-8")
    text = drawing("load(R1)", "with wire(LS2.no): load(R2)").replace('supply("P"', 'supply("1"')
    path.write_text(text, encoding="utf-8")
    write_any_lock(ferrule.build(ferrule.record(path)))
    assert table(tmp_path) == {"2": ["LS2:14", "R2:A1"]}
    # The entry of a person stays, and its finding says why.
    lock.write_text('[numbers]\n"1" = ["R1:A1"]\n', encoding="utf-8")
    (wrong,) = about_lock(ferrule.build(ferrule.record(path)))
    assert wrong == ("lock-contradicts", "R1:A1 is on the rail 1")


def test_a_joined_wire_that_is_back_has_the_number_of_the_whole_wire(tmp_path: Path) -> None:
    whole, parts = SPLIT
    other = "with wire(LS3.no): load(R3)"
    save(tmp_path, other, *parts)
    save(tmp_path, other, *whole)
    save(tmp_path, other)
    assert [*table(tmp_path, "removed")] == ["3", "2"]
    built = save(tmp_path, other, *whole)
    assert (table(tmp_path)["2"], about_lock(built)) == (
        ["LS1:14", "TB:1", "R1:A1", "TB:2", "R2:A1"],
        [],
    )


def test_a_wire_that_is_back_comes_before_one_end_of_another_wire(tmp_path: Path) -> None:
    one, two, three = [f"with wire(LS{n}.no): load(R{n})" for n in (1, 2, 3)]
    save(tmp_path, two, one, three)
    assert table(tmp_path)["2"] == ["LS1:14", "R1:A1"]
    save(tmp_path, "with wire(LS1.no): load(R2)", three)
    assert table(tmp_path)["1"] == ["R2:A1", "LS1:14"]
    built = save(tmp_path, one, three)
    # LS1:14 is also an end of 1, but the wire from LS1 to R1 has the marker 2.
    assert table(tmp_path) == {"2": ["LS1:14", "R1:A1"], "3": ["LS3:14", "R3:A1"]}
    assert (table(tmp_path, "removed"), about_lock(built)) == ({"1": ["R2:A1", "LS1:14"]}, [])


# ── what a person edits ───────────────────────────────────────────


def test_a_person_sets_a_number_with_one_end(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    # The entry comes before the one that the build wrote, wherever it stands in the file.
    with (tmp_path / "ferrule.lock").open("a", encoding="utf-8") as lock:
        lock.write('"50A" = ["R1:A1"]\n')
    built = save(tmp_path, *rows)
    assert table(tmp_path) == {"2": ["LS2:14", "R2:A1"], "50A": ["R1:A1", "LS1:14"]}
    assert (table(tmp_path, "removed"), about_lock(built)) == ({}, [])
    # A person can also change the number and leave the ends.
    edit(tmp_path, '"2" = [', '"7" = [')
    assert about_lock(save(tmp_path, *rows)) == []
    assert table(tmp_path) == {"7": ["LS2:14", "R2:A1"], "50A": ["R1:A1", "LS1:14"]}


def test_a_person_deletes_an_entry(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    edit(tmp_path, '"1" = ["LS1:14", "R1:A1"]\n', "")
    save(tmp_path, *rows)
    assert table(tmp_path) == {"2": ["LS2:14", "R2:A1"], "3": ["LS1:14", "R1:A1"]}


def test_a_person_adds_a_second_number_with_every_end(tmp_path: Path) -> None:
    row = "with wire(LS1.no): load(R1)"
    save(tmp_path, row)
    entry = '"1" = ["LS1:14", "R1:A1"]\n'
    edit(tmp_path, entry, entry + entry.replace("1", "70", 1))
    built = save(tmp_path, row)
    (two,) = [f for f in built.findings if f.code == "lock-renumbered"]
    # The build can't tell which of the two is on the markers.
    assert two.message == (
        "The lock has two numbers for the wire at LS1:14 and R1:A1, 70 and 1. The wire is 1."
    )
    assert two.hint == (
        "if the markers there say 70, change them to 1 once `ferrule lock` has run. Or, to have 70 "
        'on the wire, write "70" = ["LS1:14"] under [numbers], in place of any other entry of 70 there'
    )
    # The 70 was never on a marker, so it can't come back.
    assert table(tmp_path, "removed") == {}


def test_a_build_with_an_error_writes_no_lock(tmp_path: Path) -> None:
    row = "with wire(LS1.no): load(R1)"
    save(tmp_path, row)
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    # LS1 is no load, so its row has no wires. The number 1 must not go to [removed].
    path = tmp_path / "panel.py"
    path.write_text(drawing(row.replace("R1", "LS1")), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.errors
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    ("end", "why"),
    [
        ("LS1:41", "LS1 has no pin 41"),
        ("LS2:14", "LS2:14 has no wire"),
        ("TB:9", "TB has no 9"),
        ("LS9:14", "no device LS9 is declared"),
    ],
)
def test_a_wrong_end_that_a_person_wrote_stays_with_its_finding(
    tmp_path: Path, end: str, why: str
) -> None:
    (tmp_path / "ferrule.lock").write_text(f'[numbers]\n"50" = ["{end}"]\n', encoding="utf-8")
    for _ in range(2):
        built = save(tmp_path, "with wire(LS1.no): load(R1)")
        assert about_lock(built) == [("lock-stale", f"{why}, so 50 stays unused")]
        assert table(tmp_path) == {"50": [end], "51": ["LS1:14", "R1:A1"]}


def test_a_lock_with_the_pin_before_the_number(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = tmp_path / "ferrule.lock"
    text = 'highest_used = "9"\n\n[numbers]\n"LS1:14" = "7"\n"LS2:14" = 9\n"R3:A1" = "8"\n'
    lock.write_text(text, encoding="utf-8")
    rows = [f"with wire(LS{n}.no): load(R{n})" for n in (1, 2, 3)]
    path = tmp_path / "panel.py"
    path.write_text(drawing(*rows), encoding="utf-8")
    # Each entry is an error, so `ferrule lock` changes no number in the file.
    assert cli.main(["lock", str(path)]) == 1
    assert lock.read_text(encoding="utf-8") == text
    errors = ferrule.build(ferrule.record(path)).errors
    assert [(f.code, f.where.line) for f in errors] == [("lock-value", n) for n in (4, 5, 6)]
    assert errors[0].message == "'7' is not a list of pins"
    assert errors[0].hint == (
        'write the number of the wire and then a list of its ends, such as "27" = ["LS1:14"]'
    )
    # An entry the right way round keeps its number.
    lock.write_text(re.sub(r'(".*:.*") = "?(\d)"?', r'"\2" = [\1]', text), encoding="utf-8")
    assert cli.main(["lock", str(path)]) == 0
    assert table(tmp_path) == {
        "7": ["LS1:14", "R1:A1"],
        "9": ["LS2:14", "R2:A1"],
        "8": ["R3:A1", "LS3:14"],
    }


@pytest.mark.parametrize(
    ("entry", "label", "hint"),
    [
        ('"7" = "LS1:14"', "'LS1:14' is not a list of pins", '"7" = ["LS1:14"]'),
        ('"7" = []', "[] is not a list of pins", '"7" = ["LS1:14"]'),
        ('"7" = ["LS1"]', "['LS1'] is not a list of pins", '"7" = ["LS1:14"]'),
        ('"7" = ["LS1:14", "LS1:14"]', "lists LS1:14 twice", "name each end once"),
        ('"" = ["LS1:14"]', "no wire number", '"27" = ["LS1:14"]'),
        ('"LS1:14" = true', "True is not a list of pins", '"27" = ["LS1:14"]'),
    ],
)
@pytest.mark.parametrize("name", ["numbers", "removed"])
def test_an_entry_that_the_build_cannot_read(
    tmp_path: Path, name: str, entry: str, label: str, hint: str
) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f"[{name}]\n{entry}\n", encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    (wrong,) = [f for f in built.findings if f.code == "lock-value"]
    assert (wrong.where.line, wrong.message) == (2, label)
    assert hint in str(wrong.hint)
    assert lock.read_text(encoding="utf-8") == f"[{name}]\n{entry}\n"


# ── the text of the file ──────────────────────────────────────────


def test_an_edit_of_one_wire_changes_one_line(tmp_path: Path) -> None:
    rows = [f"with wire(LS{n}.no): load(R{n})" for n in (1, 2, 3)]
    save(tmp_path, *rows)
    edit(tmp_path, '"2" = ["LS2:14", "R2:A1"]', '\'2\'  =  ["LS2:14", "R2:A1"]   # the pump')
    before = (tmp_path / "ferrule.lock").read_text(encoding="utf-8").splitlines()
    # The rows are in another order, and one of them has a new load.
    save(tmp_path, rows[2], "with wire(LS2.no):", "    load(R4)", "    load(R2)", rows[0])
    after = (tmp_path / "ferrule.lock").read_text(encoding="utf-8").splitlines()
    assert [(a, b) for a, b in zip(before, after, strict=True) if a != b] == [
        (
            '\'2\'  =  ["LS2:14", "R2:A1"]   # the pump',
            '\'2\'  = ["LS2:14", "R2:A1", "R4:A1"]  # the pump',
        )
    ]
    # The comment goes with the number of a wire that is gone.
    save(tmp_path, rows[2], rows[0])
    text = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    assert text.endswith('\n[removed]\n"2" = ["LS2:14", "R2:A1", "R4:A1"]  # the pump\n')


def test_the_comments_of_an_entry_move_with_it(tmp_path: Path) -> None:
    rows = [f"with wire(LS{n}.no): load(R{n})" for n in (1, 2)]
    lock = tmp_path / "ferrule.lock"
    head = 'highest_used = "8"\n\n[numbers]\n# all the pumps\n\n'
    seven = '# the pump\n# on the left\n"7" = ["LS1:14", "R1:A1"]  # spare marker\n'
    eight = '# the fan\n"8" = ["LS2:14", "R2:A1"]\n'
    lock.write_text(head + seven + eight, encoding="utf-8")
    save(tmp_path, rows[1])
    assert lock.read_text(encoding="utf-8") == f"{head}{eight}\n[removed]\n{seven}"
    save(tmp_path, *rows)
    assert lock.read_text(encoding="utf-8") == f"{head}{eight}{seven}\n[removed]\n"


def test_the_comments_of_an_entry_that_leaves_the_lock_stay(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    text = '# the pump\n"7" = ["LS1:14", "R1:A1"]  # spare marker\n"8" = ["R1:A1"]\n'
    lock.write_text(f'highest_used = "8"\n\n[numbers]\n{text}', encoding="utf-8")
    save(tmp_path, "with wire(LS1.no): load(R1)")
    assert lock.read_text(encoding="utf-8") == (
        'highest_used = "8"\n\n[numbers]\n# the pump\n# spare marker\n"8" = ["R1:A1", "LS1:14"]\n'
    )


def test_a_number_that_stands_twice(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"1" = ["LS1:14"]\n"1" = ["LS2:14"]\n', encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    (twice,) = [f for f in built.findings if f.code == "lock-syntax"]
    assert (twice.where.line, twice.message) == (3, "the table has this entry twice")


def test_an_entry_over_several_lines_becomes_one_line_when_it_changes() -> None:
    ls1, ls2 = PinId("LS1", "14"), PinId("LS2", "14")
    r1, r9 = PinId("R1", "A1"), PinId("R9", "A1")
    text = (
        '[numbers]\n"1" = [ # first\n  "LS1:14", # [here]\n  "R1:A1",\n]\n"2" = [\n  "LS2:14",\n]\n'
    )
    old = {"1": (ls1, r1), "2": (ls2,)}
    assert updated(text, {"numbers": old}) == text
    assert updated(text, {"numbers": old | {"1": (ls1, r9)}}) == (
        '[numbers]\n"1" = ["LS1:14", "R9:A1"]  # first  # [here]\n"2" = [\n  "LS2:14",\n]\n'
    )
    assert updated(text, {"numbers": {"2": (ls2,)}}) == (
        '[numbers]\n# first  # [here]\n"2" = [\n  "LS2:14",\n]\n'
    )


def test_the_lock_command_counts_the_removed_numbers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    for rows, said in (
        (("with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"), ": 2 new numbers.\n"),
        (("with wire(LS1.no): load(R1)",), ": 1 removed number.\n"),
        # The entry of 1 lists another end, and there is no new number.
        (("with wire(LS1.no):", "    load(R1)", "    load(R3)"), ".\n"),
    ):
        path.write_text(drawing(*rows), encoding="utf-8")
        assert cli.main(["lock", str(path)]) == 0
        assert f"ferrule.lock{said}" in capsys.readouterr().out


# ── every drawing of the tests ────────────────────────────────────

WHOLE = {**DRAWINGS, **SHORTS, **FOUND, **OVERLAPS, **RINGS}
# A row writes these numbers, so the lock has no entry for them. Without them it has every number.
_WRITTEN = re.compile(r'(?<=[\w\]])\("\d+"\)(?=.*:)')


def _is_call(node: ast.AST, *names: str) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names


def _names(node: ast.AST, kind: type[ast.expr_context]) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, kind)}


def _bodies(tree: ast.AST) -> Iterator[list[ast.stmt]]:
    """Yield the body of each block of a sheet, outer blocks first."""
    for node in ast.walk(tree):
        if isinstance(node, ast.With) and _is_call(node.items[0].context_expr, "power", "wire"):
            yield node.body


def _headers(tree: ast.AST) -> list[ast.Call]:
    """Return each `wire(...)` in the headers of *tree*."""
    return [
        item.context_expr
        for node in ast.walk(tree)
        if isinstance(node, ast.With)
        for item in node.items
        if isinstance(item.context_expr, ast.Call) and _is_call(item.context_expr, "wire")
    ]


def _removals(tree: ast.AST) -> list[Callable[[], None]]:
    """Return a function for each row and each header device of *tree*, which removes it.

    A row that names a point with `as` stays, because other rows may start from it.
    """

    def remove(items: list[Any], at: int, rest: list[ast.stmt]) -> None:
        items[at : at + 1] = [] if len(items) > 1 else rest

    # A block needs a body.
    empty: list[ast.stmt] = [ast.Expr(ast.Constant(...))]
    rows = [
        partial(remove, body, i, empty)
        for body in _bodies(tree)
        for i, stmt in enumerate(body)
        if not _names(stmt, ast.Store)
    ]
    headers = [call.args for call in _headers(tree) if len(call.args) > 1]
    return rows + [partial(remove, args, i, []) for args in headers for i in range(len(args))]


def _swaps(tree: ast.AST) -> list[Callable[[], None]]:
    """Return a function for each two headers in a row, which swaps their first devices.

    A name that `as` gave stays, because its row must stay below the one that names it.
    """

    def swap(first: list[ast.expr], second: list[ast.expr]) -> None:
        first[0], second[0] = second[0], first[0]

    points = {
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.With)
        for item in node.items
        if item.optional_vars is not None
        for name in _names(item.optional_vars, ast.Store)
    }
    headers = [call.args for call in _headers(tree) if call.args]
    return [
        partial(swap, first, second)
        for first, second in pairwise(headers)
        if not points & (_names(first[0], ast.Load) | _names(second[0], ast.Load))
    ]


def _changed(text: str, changes: Callable[[ast.AST], list[Callable[[], None]]], which: int) -> str:
    """Return *text* after one of *changes*. *which* counts from 0, and starts again at the end."""
    tree = ast.parse(text)
    if found := changes(tree):
        found[which % len(found)]()
    return ast.unparse(tree)


def _history(text: str, which: int) -> list[str]:
    """Return the drawings that a person builds, one after the other, from *text* on.

    They make the edit *which*, undo it and make it again. Then they remove
    one more row or device, swap two devices, and undo each. The first edit is
    undone last.
    """
    first = _changed(text, _removals, which)
    # Each history takes the later edits at its own place, so they differ from one to the next.
    removed, swapped = (_changed(first, changes, which) for changes in (_removals, _swaps))
    return [text, first, text, first, removed, first, swapped, first, text]


def _histories() -> list[object]:
    """Return a case for each removal in each drawing. The usual run takes one of a drawing."""
    found: list[object] = []
    for name, text in WHOLE.items():
        plain = _WRITTEN.sub("", text)
        count = len(_removals(ast.parse(plain)))
        for i in range(count):
            marks = [] if i == count // 2 else [HYPOTHESIS]
            found.append(pytest.param(plain, i, id=f"{name}, {i}", marks=marks))
    return found


def _wires(built: BuiltProject) -> dict[frozenset[str], str | None]:
    """Return the number of each wire of *built*, by its two ends."""
    return {frozenset((str(w.start), str(w.end))): w.number for w in built.wires}


def _sentence(ends: list[str], old: str, new: str) -> str:
    """Return what the hint of a finding says about the markers at *ends*."""
    *most, last = ends
    return f"change the markers at {', '.join(most)} and {last} from {old} to {new} once `ferrule lock` has run"


def _wrong_markers(
    before: dict[str, list[str]], built: BuiltProject, by_hand: dict[str, str]
) -> set[str]:
    """Return a sentence for each wire of *built* that has another number than its markers.

    *before* is `[numbers]` of the lock that the build read. This is the rule
    itself: two ends of an entry that are on one point are a wire that stayed.
    Pins that only a mount joins count as one end, such as a terminal of a
    ZIPLink module and the pin of the card behind it.
    *by_hand* has the pin of each number that a person wrote with one pin.
    They know that the marker of the wire at that pin changes.
    """
    found = set()
    one: dict[str, set[str]] = {}
    for a, b in built.ties:
        both = one.get(str(a), {str(a)}) | one.get(str(b), {str(b)})
        one |= dict.fromkeys(both, both)
    for number, listed in before.items():
        for point in built.points:
            pins = {*map(str, point.pins)}
            ends = [end for end in listed if end in pins]
            apart = {min(one.get(end, {end})) for end in ends}
            if point.name is None or point.name == number or len(apart) < 2:
                continue
            if by_hand.get(point.name) not in ends:
                found.add(_sentence(ends, number, point.name))
    return found


def _set_by_hand(folder: Path, which: int) -> dict[str, str]:
    """Write the number 900 for a pin of one of the wires in the lock, as a person does.

    Return the pin by its number, or nothing when the lock has no number.
    """
    if not (entries := [*table(folder).values()]):
        return {}
    ends = entries[which % len(entries)]
    pin = ends[which % len(ends)]
    edit(folder, "[numbers]\n", f'[numbers]\n"900" = ["{pin}"]\n')
    return {"900": pin}


@pytest.mark.parametrize(("whole", "which"), _histories())
def test_no_edit_changes_the_number_of_a_wire_that_is_left(
    tmp_path: Path, whole: str, which: int
) -> None:
    path, history = tmp_path / "panel.py", _history(whole, which)

    def build(text: str) -> BuiltProject:
        path.write_text(text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        # An edit can leave a device unused, which is an error.
        write_any_lock(built)
        return built

    def numbered(built: BuiltProject) -> dict[frozenset[str], str | None]:
        """Return the wires of *built* whose number is in the lock."""
        locked = {p.name for p in built.points if p.locked}
        return {ends: n for ends, n in _wires(built).items() if n in locked}

    last = build(history[0])
    # The number of each wire in each drawing of the history, when it was built last.
    then = {history[0]: numbered(last)}
    by_hand: dict[str, str] = {}
    read = 0  # the last build that read the number of the person
    for at, text in enumerate(history[1:], 1):
        # A person writes a number into the lock and edits the drawing, and then builds once.
        if at == 1 + which % 6:
            by_hand = _set_by_hand(tmp_path, which)
        before, removed = table(tmp_path), table(tmp_path, "removed")
        built = build(text)
        after = _wires(built)
        # The findings name each wire whose marker is wrong, and no other wire.
        said = [f for f in built.findings if f.code == "lock-renumbered"]
        waiting = {n: pin for n, pin in by_hand.items() if before.get(n) == [pin]}
        read = at if waiting else read
        wrong = _wrong_markers(before, built, waiting)
        hints = [str(f.hint).split(". Or, ")[0] for f in said]
        assert {hint[hint.index("change the markers") :] for hint in hints} == wrong
        # The lock keeps each number that no wire has, unless the person wrote another for its pin.
        for number, listed in {**removed, **before}.items():
            if number not in table(tmp_path):
                given_up = not {*listed}.isdisjoint(waiting.values())
                assert (number in table(tmp_path, "removed")) != given_up, number
        for number, listed in table(tmp_path).items():
            # The build lists every end, so an entry with one end is one that a person wrote.
            assert len(listed) > 1 or number in by_hand, number
            # No number goes to a wire that has no end of its old wire.
            assert {*listed} & {*{**removed, **before}.get(number, listed)}, number
        # A terminal that the lock holds stays too.
        picked = {t.key: t.number for t in last.terminals}
        assert all(picked.get(t.key, t.number) == t.number for t in built.terminals)
        # The next build finds the same numbers and has nothing to report about them.
        last = build(text)
        assert _wires(last) == after
        assert "lock-renumbered" not in {f.code for f in last.findings}
        # The lock has all that the build picked.
        assert not last.draft
        # When a person undoes an edit, each wire has the number that it had before the edit.
        # After other edits in between, a wire can have another number, and a finding says so.
        # When the build read a number of the person in between, an earlier finding can say it.
        had = then.get(text, {})
        same = all(n == had.get(ends, n) for ends, n in after.items())
        undone = text == history[at - 2] and read <= at - 2
        assert same or not undone and (wrong or by_hand)
        then[text] = numbered(last)
