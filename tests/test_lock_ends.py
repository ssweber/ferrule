"""After any edit, a wire that is still in the drawing keeps its number and its terminals.

The first tests check each rule on a small drawing. The last two edit drawings several
times, with a build after each edit. After each build they check three things:

1. A build after `ferrule lock` with no edit gives the same wires, and changes nothing in
   the lock.
2. The build has the wires that the rows say, as without a lock. A wire of the lock that is
   still in the drawing keeps its number, or a finding says which markers to change.
3. The findings about the lock are the difference between the lock that the build read and
   the lock that `ferrule lock` writes.
"""

from __future__ import annotations

import ast
import random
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
from test_chain import GOOD as CHAINS
from test_lock import DRAWINGS
from test_meeting import MEET

import ferrule
from ferrule import BuiltProject, cli
from ferrule.lock import read_lock, updated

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


def check(folder: Path, *rows: str) -> BuiltProject:
    """Build the drawing with *rows* in *folder*, and leave its lock alone."""
    path = folder / "panel.py"
    path.write_text(drawing(*rows), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def save(folder: Path, *rows: str) -> BuiltProject:
    """Build the drawing with *rows* in *folder*, and write its lock."""
    built = check(folder, *rows)
    ferrule.write_lock(built)
    return built


def locked(folder: Path) -> dict[str, str]:
    """Return the lines of the lock in *folder*."""
    lock = folder / "panel.ferrule.lock"
    return tomllib.loads(lock.read_text(encoding="utf-8"))["wires"] if lock.exists() else {}


def numbered(folder: Path) -> dict[str, str]:
    """Return the lines of the lock in *folder* without the wires that a rail names."""
    return {wire: n for wire, n in locked(folder).items() if n not in wire.split(" > ")}


def edit(folder: Path, old: str, new: str) -> None:
    lock = folder / "panel.ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    assert text.count(old) == 1, text
    lock.write_text(text.replace(old, new), encoding="utf-8")


def about_lock(built: BuiltProject, code: str = "lock-") -> list[str]:
    """Return the message of each finding about the lock whose code starts with *code*."""
    return [f.message for f in built.findings if f.code.startswith(code)]


# ── which wire has the number ─────────────────────────────────────


def test_a_wire_keeps_its_number_whichever_end_is_left(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, TB[1]): load(R1)")
    assert numbered(tmp_path) == {"LS1:14 > TB:1": "1", "TB:1 > R1:A1": "1"}
    # Each step replaces one end, so after three steps the wire has no end of the first drawing.
    for row, lines in (
        ("with wire(LS2.no, TB[1]): load(R1)", {"LS2:14 > TB:1", "TB:1 > R1:A1"}),
        ("with wire(LS2.no, TB[1]): load(R2)", {"LS2:14 > TB:1", "TB:1 > R2:A1"}),
        ("with wire(LS2.no, TB[2]): load(R2)", {"LS2:14 > TB:2", "TB:2 > R2:A1"}),
    ):
        built = save(tmp_path, row)
        assert numbered(tmp_path) == dict.fromkeys(lines, "1")
        assert about_lock(built, "lock-renumbered") == []


def test_an_end_that_moves_to_another_wire_changes_its_number_alone(tmp_path: Path) -> None:
    save(
        tmp_path,
        "with wire(LS1.no):",
        "    load(R1)",
        "    load(R2)",
        "with wire(LS2.no): load(R4)",
    )
    built = save(
        tmp_path,
        "with wire(LS1.no): load(R1)",
        "with wire(LS2.no):",
        "    load(R4)",
        "    load(R2)",
    )
    # R2 has another wire, whose marker the electrician makes with it.
    assert about_lock(built) == [
        "The drawing changes wire 1. Take out LS1:14 > R2:A1.",
        "The drawing changes wire 2. Put in LS2:14 > R2:A1.",
    ]
    assert numbered(tmp_path) == {
        "LS1:14 > R1:A1": "1",
        "LS2:14 > R4:A1": "2",
        "LS2:14 > R2:A1": "2",
    }


SPLIT = (
    ["with wire(LS1.no):", "    with wire(TB[1]): load(R1)", "    with wire(TB[2]): load(R2)"],
    ["with wire(LS1.no, TB[1]): load(R1)", "with wire(LS2.no, TB[2]): load(R2)"],
)
WHOLE_LINES = {
    "LS1:14 > TB:1": "1",
    "TB:1 > R1:A1": "1",
    "LS1:14 > TB:2": "1",
    "TB:2 > R2:A1": "1",
}
PART_LINES = {
    "LS1:14 > TB:1": "1",
    "TB:1 > R1:A1": "1",
    "LS2:14 > TB:2": "2",
    "TB:2 > R2:A1": "2",
}


def test_a_wire_that_is_split(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *whole)
    assert numbered(tmp_path) == WHOLE_LINES
    built = save(tmp_path, *parts)
    # The part with the first line of the wire keeps the number.
    assert numbered(tmp_path) == PART_LINES
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.level, lost.message, lost.hint) == (
        "warning",
        "The lock has 1 at TB:2 and R2:A1, and the number of that wire is 2. Another wire keeps 1.",
        "change the markers at TB:2 and R2:A1 from 1 to 2 once `ferrule lock` has run",
    )
    # `write_lock()` made the lock fit the drawing, so the next build has nothing to report.
    assert about_lock(save(tmp_path, *parts)) == []


def test_two_wires_that_are_joined(tmp_path: Path) -> None:
    whole, parts = SPLIT
    save(tmp_path, *parts)
    built = check(tmp_path, *whole)
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    # The number that comes first in the file stays.
    assert (lost.level, lost.message, lost.hint) == (
        "warning",
        "The lock has 2 at TB:2 and R2:A1, and the number of that wire is 1.",
        "change the markers at TB:2 and R2:A1 from 2 to 1 once `ferrule lock` has run. Or, to have "
        "2 on the whole wire, write it in the lock on each line that has 1",
    )
    changed = [f for f in built.findings if f.code == "lock-changed"]
    assert [(f.level, f.message) for f in changed] == [
        ("info", "The drawing changes wire P. Take out P > LS2:13."),
        ("info", "The drawing changes wire 1. Put in LS1:14 > TB:2."),
        ("info", "The drawing changes wire 2. Take out LS2:14 > TB:2."),
    ]
    # When a person undoes the edit before `ferrule lock`, nothing changed.
    assert about_lock(check(tmp_path, *parts)) == []
    # The second hint works.
    text = (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")
    (tmp_path / "panel.ferrule.lock").write_text(text.replace('= "1"', '= "2"'), encoding="utf-8")
    assert about_lock(save(tmp_path, *whole), "lock-renumbered") == []
    assert numbered(tmp_path) == dict.fromkeys(WHOLE_LINES, "2")


def test_a_join_that_a_person_undoes_after_the_lock(tmp_path: Path) -> None:
    whole, parts = SPLIT
    for rows in (parts, whole):
        save(tmp_path, *rows)
    built = save(tmp_path, *parts)
    # The markers at TB:2 and R2:A1 say 1, and 2 is out of the panel for good.
    assert numbered(tmp_path) == PART_LINES | {"LS2:14 > TB:2": "3", "TB:2 > R2:A1": "3"}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert "the markers at TB:2 and R2:A1 from 1 to 3" in str(lost.hint)


def test_the_marker_at_a_terminal_decides_after_two_edits(tmp_path: Path) -> None:
    # The steps of issue 645.
    whole, parts = SPLIT
    save(tmp_path, *parts)
    save(tmp_path, *whole)
    for row in ("with wire(LS3.no, TB[2]): load(R3)", "with wire(LS4.no, TB[2]): load(R2)"):
        built = save(tmp_path, row)
        # TB:2 has the marker 1 since the join, so no wire there gets 2 again.
        assert {*numbered(tmp_path).values()} == {"1"}
        assert about_lock(built, "lock-renumbered") == []


def test_a_contact_that_leaves_a_row_joins_two_wires(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, LS2.no): load(R1)")
    assert numbered(tmp_path) == {"LS1:14 > LS2:13": "1", "LS2:14 > R1:A1": "2"}
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    # Both wires went to LS2, so neither is still there.
    assert numbered(tmp_path) == {"LS1:14 > R1:A1": "1"}
    assert about_lock(built) == [
        "The drawing changes wire 1. Take out LS1:14 > LS2:13. Put in LS1:14 > R1:A1.",
        "The drawing changes wire 2. Take out LS2:14 > R1:A1.",
    ]


def test_a_wire_that_goes_on_a_rail_leaves_its_number(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no, TB[1]): load(R1)")
    built = save(tmp_path, "with wire(TB[1]): load(R1)")
    assert numbered(tmp_path) == {"TB:1 > R1:A1": "P"}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.level, lost.message, lost.hint) == (
        "warning",
        "The lock has 1 at TB:1 and R1:A1, and the number of that wire is P.",
        "change the markers at TB:1 and R1:A1 from 1 to P once `ferrule lock` has run",
    )
    # And back. The name P goes to no other point.
    built = save(tmp_path, "with wire(LS1.no, TB[1]): load(R1)")
    assert numbered(tmp_path) == {"TB:1 > R1:A1": "2", "LS1:14 > TB:1": "2"}
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert "the markers at TB:1 and R1:A1 from P to 2" in str(lost.hint)


# ── a wire that leaves the drawing ────────────────────────────────


def test_a_wire_that_ferrule_lock_dropped_gets_a_new_number(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    built = check(tmp_path, rows[1])
    assert about_lock(built)[1] == "The drawing changes wire 1. Take out LS1:14 > R1:A1."
    # Before `ferrule lock`, the wire is still in the panel.
    assert about_lock(check(tmp_path, *rows)) == []
    save(tmp_path, rows[1])
    assert numbered(tmp_path) == {"LS2:14 > R2:A1": "2"}
    built = save(tmp_path, *rows)
    assert numbered(tmp_path) == {"LS2:14 > R2:A1": "2", "LS1:14 > R1:A1": "3"}
    assert about_lock(built, "lock-renumbered") == []


def test_a_number_that_a_row_writes_and_drops(tmp_path: Path) -> None:
    plain, written = "with wire(LS1.no): load(R1)", 'with wire(LS1.no("50")): load(R1)'
    save(tmp_path, plain)
    built = save(tmp_path, written)
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert (lost.message, lost.hint) == (
        "The lock has 1 at LS1:14 and R1:A1, and the number of that wire is 50.",
        "change the markers at LS1:14 and R1:A1 from 1 to 50 once `ferrule lock` has run. Or, to "
        "keep 1, remove 50 from the row",
    )
    assert about_lock(save(tmp_path, written)) == []
    # The marker says 50, so the number stays when the row drops it.
    built = save(tmp_path, plain)
    assert (numbered(tmp_path), about_lock(built)) == ({"LS1:14 > R1:A1": "50"}, [])
    assert not built.draft


MODULE = """\
from ferrule.device import Device
from ferrule.parts import Joins, Load, Pin
class Module(Device):
    coil = Load("A1", Return("A2"), default=True)
    other = Pin("B1")
    inside = Joins("A1", "B1")
"""


def test_a_device_that_moves_takes_no_number_along(tmp_path: Path) -> None:
    def build(*rows: str) -> BuiltProject:
        text = drawing(*rows).replace("P, N =", f"{MODULE}P, N =")
        path = tmp_path / "panel.py"
        path.write_text(text.replace("    TB =", '    M1 = Module("M1")\n    TB ='), "utf-8")
        built = ferrule.build(ferrule.record(path))
        assert ferrule.write_lock(built), built.errors
        return built

    build("with wire(LS1.no): load(M1)", "with wire(LS2.no): load(R2)")
    built = build(
        "with wire(LS1.no): load(R1)", "with wire(LS2.no):", "    load(M1)", "    load(R2)"
    )
    # M1 joins two pins inside. They are no wire that LS2 could take the number 1 from.
    assert about_lock(built, "lock-renumbered") == []
    assert numbered(tmp_path) == {
        "LS1:14 > R1:A1": "1",
        "LS2:14 > R2:A1": "2",
        "LS2:14 > M1:A1": "2",
    }


def test_the_name_of_a_rail_is_no_number_of_another_wire(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    (tmp_path / "panel.ferrule.lock").write_text(
        'version = 2\n\n[wires]\n"LS1:14 > R1:A1" = "1"\n"LS2:14 > R2:A1" = "7"\n', "utf-8"
    )
    text = drawing("load(R1)", "with wire(LS2.no): load(R2)").replace('supply("P"', 'supply("7"')
    path.write_text(text, encoding="utf-8")
    write_any_lock(ferrule.build(ferrule.record(path)))
    # The lock has 1 as the highest number, because 7 is a name.
    assert numbered(tmp_path) == {"LS2:14 > R2:A1": "2"}


# ── what a person edits ───────────────────────────────────────────


def test_a_person_writes_another_number_on_each_line_of_a_wire(tmp_path: Path) -> None:
    rows = "with wire(LS1.no, TB[1]): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    edit(tmp_path, '"LS1:14 > TB:1" = "1"', '"LS1:14 > TB:1" = "50"')
    built = check(tmp_path, *rows)
    # The first line of the wire decides, and the warning names the other one.
    (lost,) = [f for f in built.findings if f.code == "lock-renumbered"]
    assert lost.hint == (
        "change the markers at TB:1 and R1:A1 from 1 to 50 once `ferrule lock` has run. Or, to have "
        "1 on the whole wire, write it in the lock on each line that has 50"
    )
    edit(tmp_path, '"TB:1 > R1:A1" = "1"', '"TB:1 > R1:A1" = "50"')
    built = save(tmp_path, *rows, "with wire(LS3.no): load(R3)")
    assert about_lock(built, "lock-renumbered") == []
    # Nobody else gets 1, and the next number is above 50.
    assert {*numbered(tmp_path).values()} == {"50", "2", "51"}


def test_a_person_deletes_the_lines_of_a_wire(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    edit(tmp_path, '"LS1:14 > R1:A1" = "1"\n', "")
    save(tmp_path, *rows)
    assert numbered(tmp_path) == {"LS2:14 > R2:A1": "2", "LS1:14 > R1:A1": "3"}


def test_the_two_ends_of_a_line_can_stand_the_other_way_round(tmp_path: Path) -> None:
    row = "with wire(LS1.no): load(R1)"
    save(tmp_path, row)
    edit(tmp_path, '"LS1:14 > R1:A1"', '"R1:A1 > LS1:14"')
    built = save(tmp_path, row)
    assert (about_lock(built), built.draft) == ([], False)
    assert numbered(tmp_path) == {"R1:A1 > LS1:14": "1"}


def test_a_build_with_an_error_writes_no_lock_and_names_no_wire_as_gone(tmp_path: Path) -> None:
    row = "with wire(LS1.no): load(R1)"
    save(tmp_path, row)
    text = (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")
    # LS1 is no load, so its row has no wires.
    built = save(tmp_path, row.replace("R1", "LS1"))
    assert built.errors and about_lock(built) == []
    assert (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    ("line", "label", "hint"),
    [
        ('"LS1:14" = "7"', "not the two ends of a wire", "name the two ends of the wire"),
        ('"7" = ["LS1:14"]', "not the two ends of a wire", "name the two ends of the wire"),
        ('"A > B > C" = "7"', "not the two ends of a wire", "name the two ends of the wire"),
        ('"A > B" = ["7"]', "['7'] is not a wire number", "write the number as text"),
        ('"A > B" = true', "True is not a wire number", "write the number as text"),
        ('"A > B" = ""', "'' is not a wire number", "write the number as text"),
        ('"A > B" = " 7"', "' 7' is not a wire number", "write the number as text"),
        ('"A > B" = "7 "', "'7 ' is not a wire number", "write the number as text"),
        ('"A > B" = "7\\n8"', "'7\\n8' is not a wire number", "write the number as text"),
        ('"B > A" = "7"\n"A > B" = "7"', 'the same wire as "B > A"', "keep one of the two lines"),
    ],
)
def test_a_line_that_the_build_cannot_read(
    tmp_path: Path, line: str, label: str, hint: str
) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    text = f"version = 2\n[wires]\n{line}\n"
    lock.write_text(text, encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    (wrong,) = [f for f in built.findings if f.code.startswith("lock-")]
    assert (wrong.code, wrong.level) == ("lock-value", "error")
    assert (wrong.where.line, wrong.message) == (2 + len(line.splitlines()), label)
    assert str(wrong.hint).startswith(hint)
    assert lock.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    ("version", "code"),
    [("3", "lock-version"), ("1", "lock-value"), ('"2"', "lock-value"), ("true", "lock-value")],
)
def test_a_version_that_this_ferrule_does_not_know(tmp_path: Path, version: str, code: str) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    text = f'version = {version}\nother = 1\n\n[wires]\n"LS1:14 > R1:A1" = "7"\n'
    lock.write_text(text, encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    # Without the right version, no finding says to change or to remove a line of the file.
    wrong = [f for f in built.findings if f.code.startswith("lock-")]
    assert [(f.code, f.level, f.where.line) for f in wrong] == [(code, "error", 1)]
    if code == "lock-version":
        assert (wrong[0].message, wrong[0].hint) == (
            "a newer ferrule wrote this lock, with version 3",
            "update ferrule",
        )
    assert lock.read_text(encoding="utf-8") == text


# ── the text of the file ──────────────────────────────────────────


def test_an_edit_of_one_wire_changes_one_line(tmp_path: Path) -> None:
    rows = [f"with wire(LS{n}.no): load(R{n})" for n in (1, 2, 3)]
    save(tmp_path, *rows)
    line = "'LS2:14 > R2:A1'  =  \"2\"   # the pump\n"
    edit(tmp_path, '"LS2:14 > R2:A1" = "2"\n', f"# on the left\n{line}")
    before = (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")
    # The rows are in another order, and one of them has another load.
    save(tmp_path, rows[2], "with wire(LS2.no):", "    load(R4)", "    load(R2)", rows[0])
    after = (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")
    # A new line goes after the last one of its number.
    added = f'{line}"LS2:14 > R4:A1" = "2"\n'
    assert after == before.replace(line, added).replace(
        '"N > R3:A2" = "N"\n', '"N > R3:A2" = "N"\n"N > R4:A2" = "N"\n'
    )
    # The comment behind a line goes with it.
    save(tmp_path, rows[2], rows[0])
    assert "the pump" not in (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")


def test_a_renumbered_line_keeps_its_comment() -> None:
    text = 'version = 2\nhighest_used = "2"\n\n[wires]\n"A > B" = "1"  # hot\n"C > D" = "2"\n'
    assert updated(text, {"A > B": "3", "C > D": "2"}, 3) == (
        'version = 2\nhighest_used = "3"\n\n[wires]\n"C > D" = "2"\n"A > B" = "3"  # hot\n'
    )
    assert updated(text, {"A > B": "1", "C > D": "2"}, 2) == text


def test_the_lock_keeps_what_it_does_not_know() -> None:
    text = '# ours\nhighest_used = "2" # so far\n[wires] # all\n\n"A > B" = 1\n\n[later]\nx = 1\n'
    assert updated(text, {"A > B": "1", "C > D": "3"}, 3) == (
        '# ours\nhighest_used = "3" # so far\nversion = 2\n[wires] # all\n\n"A > B" = 1\n'
        '"C > D" = "3"\n\n[later]\nx = 1\n'
    )


@pytest.mark.parametrize(
    "text",
    [
        'version = 2\nwires = { "A > B" = "1" }\n',
        'version = 2\nwires."A > B" = "1"\n',
        'version = 2\nhighest_used = """\n1"""\n[wires]\n"A > B" = "1"\n',
    ],
)
def test_a_layout_that_ferrule_cannot_change_stays(text: str) -> None:
    assert updated(text, {"C > D": "2"}, 2) is None


def test_a_number_that_stands_twice(tmp_path: Path) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    lock.write_text('[wires]\n"A > B" = "1"\n"A > B" = "2"\n', encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    (twice,) = [f for f in built.findings if f.code == "lock-syntax"]
    assert (twice.where.line, twice.message) == (3, "the table has this entry twice")


@pytest.mark.parametrize(
    ("text", "line", "hint"),
    [
        ('highest_used = "1"\nhighest_used = "3"\n', 2, "keep the higher one; "),
        (
            'version = 2\n<<<<<<< HEAD\nhighest_used = "1"\n=======\n',
            2,
            "git left the marks of a conflict here: keep the lines that fit the panel and the "
            "higher highest_used, and delete the marks; ",
        ),
        ('retired = ["1"]\nretired = ["3"]\n', 2, "join the two lists into one; "),
        (
            'version = 2\n<<<<<<< HEAD\nretired = ["1"]\n=======\n',
            2,
            "git left the marks of a conflict here: keep the lines that fit the panel, the higher "
            "highest_used and every number of both retired lists, and delete the marks; ",
        ),
        ('[wires]\n"A > B" = "1"\n>>>>>>> other\n', 3, "git left the marks of a conflict here"),
        ('version = 2\nhighest_used = "1\n', 2, "correct the line; "),
    ],
)
def test_the_hint_for_a_lock_that_a_merge_broke(
    tmp_path: Path, text: str, line: int, hint: str
) -> None:
    lock = tmp_path / "panel.ferrule.lock"
    lock.write_text(text, encoding="utf-8")
    built = save(tmp_path, "with wire(LS1.no): load(R1)")
    (wrong,) = [f for f in built.findings if f.code.startswith("lock-")]
    assert (wrong.code, wrong.where.line) == ("lock-syntax", line)
    assert str(wrong.hint).startswith(hint)
    assert lock.read_text(encoding="utf-8") == text


def test_a_lock_without_highest_used_counts_from_its_own_numbers(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    edit(tmp_path, 'highest_used = "2"\n', "")
    built = check(tmp_path, *rows)
    assert built.draft_note.startswith("DRAFT: the lock does not say yet that number 2 is used. ")
    save(tmp_path, rows[0], "with wire(LS3.no): load(R3)")
    assert numbered(tmp_path) == {"LS1:14 > R1:A1": "1", "LS3:14 > R3:A1": "3"}


def test_a_lock_that_lacks_only_its_version(tmp_path: Path) -> None:
    row = "with wire(LS1.no): load(R1)"
    save(tmp_path, row)
    edit(tmp_path, "version = 2\n", "")
    built = check(tmp_path, row)
    assert built.draft_note.startswith("DRAFT: the lock has no line `version = 2`. ")


@pytest.mark.parametrize("command", ["check", "build", "lock", "unlock"])
@pytest.mark.parametrize(
    ("text", "said"),
    [
        (None, "can't open the lock"),
        (f"highest_used = {'9' * 5000}", "not valid TOML"),
        (f'highest_used = "{"9" * 5000}"', "is not a wire number"),
        (f"wires = {'[' * 5000}", "not valid TOML"),
        (f"highest_used = 0x{'f' * 5000}", "not valid TOML"),
        (f'note = """\nx = {"[" * 3000}\n"""\nversion = 9', "a newer ferrule"),
        ("version = 2\r[wires]\r\n<<<<<<<", "not valid TOML"),
        ("\u2028", "not valid TOML"),
    ],
    ids=[
        "a folder",
        "a huge number",
        "a huge text",
        "deep",
        "a huge hex number",
        "deep in a text",
        "line ends",
        "a stray character",
    ],
)
def test_no_lock_stops_a_command(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    command: str,
    text: str | None,
    said: str,
) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "panel.ferrule.lock"
    path.write_text(drawing("with wire(LS1.no): load(R1)"), encoding="utf-8")
    if text is None:
        lock.mkdir()
    else:
        lock.write_text(text, encoding="utf-8", newline="")
    assert cli.main([command, str(path), *(["1"] if command == "unlock" else [])]) == 1
    # There is nothing to free in a folder.
    said = "There is no " if (text, command) == (None, "unlock") else said
    assert said in capsys.readouterr().out
    assert text is None or lock.read_bytes() == text.encode()


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85"])
def test_only_a_line_feed_ends_a_line_of_the_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mark: str
) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    save(tmp_path, *rows)
    comment = f"# left side{mark}of the door\n"
    edit(tmp_path, "[wires]\n", f"[wires]\n{comment}")
    assert not check(tmp_path, *rows).draft
    save(tmp_path, rows[0])
    assert numbered(tmp_path) == {"LS1:14 > R1:A1": "1"}
    assert cli.main(["unlock", str(tmp_path / "panel.py"), "1"]) == 0
    assert "Freed 1 wire." in capsys.readouterr().out
    assert comment in (tmp_path / "panel.ferrule.lock").read_text(encoding="utf-8")


def test_the_two_findings_name_every_wire_and_every_marker(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    head = HEAD.replace("(1, 2, 3, 4)", "range(1, 9)").replace("Terminals(4)", "Terminals(8)")
    spare = '    [r.spare("contact") for r in (R1, R2, R3, R4, R5, R6, R7, R8)]\n    LS3.spare()\n'
    names = ", ".join(f"LS{n}" for n in range(1, 9)), ", ".join(f"R{n}" for n in range(1, 9))
    head = head.replace("LS1, LS2, LS3, LS4", names[0]).replace("R1, R2, R3, R4 =", f"{names[1]} =")
    spare += "".join(f"    LS{n}.spare()\n" for n in range(4, 9))
    head = head.replace("with Sheet", f"{spare}with Sheet")

    def feeds(switch: str, *relays: int) -> str:
        rows = "".join(f"            with wire(TB[{n}]): load(R{n})\n" for n in relays)
        return f"        with wire({switch}.no):\n{rows}"

    for text in (feeds("LS1", *range(1, 9)), feeds("LS1", 1) + feeds("LS2", *range(2, 9))):
        path.write_text(head + text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        write_any_lock(built)
    (lost,) = about_lock(built, "lock-renumbered")
    (hint,) = [str(f.hint) for f in built.findings if f.code == "lock-renumbered"]
    (gone,) = [m for m in about_lock(built, "lock-changed") if "changes wire 1." in m]
    for n in range(2, 9):
        for end in (f"TB:{n}", f"R{n}:A1"):
            assert re.search(rf"\b{end}\b", lost) and re.search(rf"\b{end}\b", hint)
        assert f"LS1:14 > TB:{n}" in gone


def test_the_lock_command_counts_the_wires(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    one, two = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R2)"
    for rows, said in (
        ((one, two), ": 6 new wires.\n"),
        ((one,), ": 3 removed wires.\n"),
        ((one.replace("LS1.no", 'LS1.no("9")'),), ": 1 renumbered wire.\n"),
        ((one.replace("R1", "R3"),), ": 2 new wires, 2 removed wires.\n"),
    ):
        path.write_text(drawing(*rows), encoding="utf-8")
        assert cli.main(["lock", str(path)]) == 0
        assert f"panel.ferrule.lock{said}" in capsys.readouterr().out


# ── names that the lock can and can't hold ────────────────────────

# One name of each kind of end stands in this drawing.
NAMES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Load
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
P, N = Rail.supply({rail!r}, neutral="N", volts="24vdc")
class Card(Device):
    coil = Load({pin!r}, Return("A2"), default=True)
W1 = Cable({cable!r}, cores=[{core!r}, "BU"], ends=(MAIN, FIELD))
with FIELD:
    F1 = LimitSwitch("F1")
with MAIN:
    LS1 = LimitSwitch("LS1")
    R1, R3 = [ControlRelay(tag).spare("contact") for tag in ({device!r}, "R3")]
    R2 = Card("R2")
    TB = Strip({strip!r}, T=Terminals([{terminal!r}, 2]), A=Bank([{marking!r}, 11, 12, 13]))
with Sheet("S"):
    with power(P, ret=N):
        with wire(TB[{terminal!r}], W1[{core!r}], F1.no, W1.BU, TB[2]): load(R3)
        with wire(LS1.no, TB.A):
            load(R1)
            load(R2)
"""
KINDS = ("rail", "pin", "cable", "core", "device", "strip", "terminal", "marking")
ODD = {
    "between": "1 > 2",
    "before": "1 >",
    "after": "> 1",
    "quote": '1"2',
    "apostrophe": "1'2",
    "tab": "1\t2",
    "backslash": "1\\2",
    "hash": "1 # 2",
    "line break": "1\n2",
    "return": "1\r2",
    "U+2028": "1\u20282",
    "blank": " 1",
}
# The rule for an end is that " > " splits the line. The name of a rail is also a number.
SPLIT_NAMES = {"between", "before"}
NO_NUMBERS = {"line break", "return", "U+2028", "blank"}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("odd", ODD)
def test_ferrule_reads_back_each_line_that_it_writes(tmp_path: Path, kind: str, odd: str) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "panel.ferrule.lock"
    # A name that is no core and no terminal needs no marking that the other names could repeat.
    plain = {name: f"{i}0{i}" for i, name in enumerate(KINDS, 3)}
    path.write_text(NAMES.format(**plain | {kind: ODD[odd]}), encoding="utf-8")
    first = ferrule.build(ferrule.record(path))
    assert first.errors == [] and ferrule.write_lock(first)
    # A tag has a colon and a pin behind it, so " >" at its end splits nothing.
    tag = kind in ("cable", "device", "strip")
    held = odd not in (SPLIT_NAMES - ({"before"} if tag else set()))
    held = held and not (kind == "rail" and odd in NO_NUMBERS)
    assert (about_lock(first, "lock-name") == []) == held
    read = read_lock(lock)
    assert (read.findings, read.wires) == ([], first.lock_wires)
    again = ferrule.build(ferrule.record(path))
    assert again.errors == [] and again.draft == (not held)
    if held:
        assert _wires(again) == _wires(first) == _ends(first.lock_wires)
        assert again.lock_after == again.lock_text
        # Each line can go again, and the others stay.
        for wire in first.lock_wires:
            rest = {w: n for w, n in first.lock_wires.items() if w != wire}
            after = updated(lock.read_text(encoding="utf-8"), rest, 0)
            assert after is not None and tomllib.loads(after)["wires"] == rest


@pytest.mark.parametrize("number", ['"', "\\", "\t", "#", " > "])
def test_a_number_with_an_odd_character(tmp_path: Path, number: str) -> None:
    for text in (f"5{number}1", f"6{number}1"):
        row = f"with wire(LS1.no({text!r})): load(R1)"
        built = save(tmp_path, row)
        assert built.errors == []
        assert numbered(tmp_path) == {"LS1:14 > R1:A1": text}
        built = check(tmp_path, row)
        assert (about_lock(built), built.draft) == ([], False)


def test_a_number_that_a_line_cannot_have(tmp_path: Path) -> None:
    built = save(tmp_path, 'with wire(LS1.no("7\\n8")): load(R1)', "with wire(LS2.no): load(R2)")
    (named,) = [f for f in built.findings if f.code == "lock-name"]
    assert "because it has a line break in it" in named.message
    assert numbered(tmp_path) == {"LS2:14 > R2:A1": "1"}


def test_a_wire_that_is_still_drawn_is_no_wire_to_take_out(tmp_path: Path) -> None:
    rows = "with wire(LS1.no): load(R1)", "with wire(LS2.no): load(R3)"
    save(tmp_path, *rows)
    # The rail prints like the pin R3:A1, so the lock can't hold the wire at that pin.
    text = drawing(*rows).replace('neutral="N"', 'neutral="R3:A1"')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert "LS2:14 > R3:A1" in locked(tmp_path) and "LS2:14 > R3:A1" not in built.lock_wires
    assert about_lock(built, "lock-name")
    assert not [m for m in about_lock(built, "lock-changed") if "LS2:14 > R3:A1" in m]
    # `ferrule lock` would drop the number of that wire, so it waits.
    (named,) = [f for f in built.findings if f.code == "lock-name"]
    assert named.level == "error" and "`ferrule lock` waits" in str(named.hint)
    before = locked(tmp_path)
    assert not ferrule.write_lock(built) and locked(tmp_path) == before


def test_a_lock_that_the_disk_cannot_hold_stays(tmp_path: Path) -> None:
    save(tmp_path, "with wire(LS1.no): load(R1)")
    built, before = check(tmp_path, "with wire(LS2.no): load(R1)"), locked(tmp_path)
    built.lock_after = "\udc80"
    with pytest.raises(UnicodeEncodeError):
        ferrule.write_lock(built)
    assert locked(tmp_path) == before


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


def _wires(built: BuiltProject) -> dict[frozenset[str], str]:
    """Return the number of each wire of *built*, by its two ends. A bar is no wire."""
    return {
        frozenset((str(w.start), str(w.end))): w.number or ""
        for w in built.wires
        if w.kind != "bar"
    }


def _ends(lines: dict[str, str]) -> dict[frozenset[str], str]:
    """Return *lines* of a lock with the two ends of each wire in no order."""
    return {frozenset(wire.split(" > ")): number for wire, number in lines.items()}


def _drawn(built: BuiltProject) -> list[tuple[list[str], str]]:
    """Return the two ends and the kind of each wire of *built*, in no order that the lock decides.

    A terminal that the build picked for a wire is written as its bank. Another wire can name the
    same terminal, and keeps it. Which terminals the bars join follows from the picks, so no bar is
    listed.
    """
    bank_of = {
        f"{s.tag}:{x.marking}": f"{s.tag}:{x.bank}" for s in built.strips for x in s.terminals
    }
    picks = sorted((f"{p.strip}:{p.number}", *p.key.split(" ", 1)) for p in built.terminals)

    def named(end: str, far: str) -> str:
        fars = {far, bank_of.get(far, far)}
        return next((bank for at, bank, other in picks if at == end and other in fars), end)

    found = []
    for w in built.wires:
        if w.kind != "bar":
            a, b = map(str, (w.start, w.end))
            found.append((sorted((named(a, b), named(b, a))), w.kind))
    return sorted(found)


def _check_findings(before: dict[str, str], after: dict[str, str], built: BuiltProject) -> None:
    """Check that the findings of *built* about the lock are the difference of the two locks."""
    old, new = _ends(before), _ends(after)
    wrong = {(old[ends], new[ends]) for ends in old.keys() & new if old[ends] != new[ends]}
    said = {}
    for f in built.findings:
        if f.code == "lock-renumbered":
            found = re.match(r"change the markers at (.*?) from (\S+) to (\S+) once ", str(f.hint))
            assert found is not None, f.hint
            said[found[2], found[3]] = found[1]
    assert said.keys() == wrong
    for (was, now), listed in said.items():
        ends = {
            end for each in old.keys() & new if (old[each], new[each]) == (was, now) for end in each
        }
        shown = {*re.split(r", | and ", listed)}
        # The name of a rail is no place.
        assert shown == (ends - {was, now} or ends), listed
    moved = {old[ends] for ends in old.keys() - new} | {new[ends] for ends in new.keys() - old}
    changed = [f for f in built.findings if f.code == "lock-changed"]
    if changed or not built.errors:
        # A number that the lock lacks has no finding.
        numbers = {
            re.sub(r"^The drawing changes wire (.*?)\. .*", r"\1", f.message) for f in changed
        }
        assert numbers == moved & {*old.values()}


def _build(path: Path, text: str, seen: set[int]) -> BuiltProject:
    """Build *text*, write its lock, and check what the module's docstring says.

    *seen* has each number that a lock of this drawing has had, and gets those of this lock.
    """
    path.write_text(text, encoding="utf-8")
    before = locked(path.parent)
    built = ferrule.build(ferrule.record(path))
    # An edit can leave a device unused, which is an error.
    write_any_lock(built)
    after = locked(path.parent)
    # The rows say which wires there are, and the lock moves none of them.
    assert _drawn(built) == _drawn(ferrule.build(ferrule.record(path), lock=path.parent / "none"))
    if before:
        _check_findings(before, after, built)
    # A number that comes back would stand on an old marker, unless a row writes it.
    seen |= {int(n) for n in before.values() if n.isdigit()}
    fresh = {int(p.name) for p in built.points if p.origin == "derived" and p.name}
    assert min(fresh, default=1) > max(seen, default=0) or not fresh, (fresh, seen)
    seen |= {int(n) for n in after.values() if n.isdigit()}
    again = ferrule.build(ferrule.record(path))
    assert _wires(again) == _wires(built) == _ends(after)
    assert not {f.code for f in again.findings if f.code.startswith("lock-")}
    assert not again.draft and again.lock_after == again.lock_text
    return built


def _set_by_hand(folder: Path, which: int) -> None:
    """Write the number 900 on the lines of one number, as a person does, or on one of them."""
    lines = numbered(folder)
    if not lines:
        return
    numbers = [*dict.fromkeys(lines.values())]
    chosen = [wire for wire, n in lines.items() if n == numbers[which % len(numbers)]]
    for wire in chosen[: None if which % 2 else 1]:
        edit(folder, f'"{wire}" = "{lines[wire]}"', f'"{wire}" = "900"')


@pytest.mark.parametrize(("whole", "which"), _histories())
def test_no_edit_changes_the_number_of_a_wire_that_is_left(
    tmp_path: Path, whole: str, which: int
) -> None:
    path = tmp_path / "panel.py"
    terminals: dict[str, int | str] = {}
    seen: set[int] = set()
    for at, text in enumerate(_history(whole, which)):
        # A person writes a number into the lock and edits the drawing, and then builds once.
        if at == 1 + which % 6:
            _set_by_hand(tmp_path, which)
        built = _build(path, text, seen)
        # A wire on a bank keeps its terminal.
        assert all(terminals.get(t.key, t.number) == t.number for t in built.terminals)
        terminals = {t.key: t.number for t in built.terminals}


# ── the wires of a chain ──────────────────────────────────────────


def _shuffled(tree: ast.AST, rng: random.Random) -> None:
    """Move the rows of each block of *tree* that names no point with `as`.

    The rows of a `chain()` move too, and its wires then follow them.
    """
    for body in _bodies(tree):
        if not any(_names(stmt, ast.Store) for stmt in body):
            rng.shuffle(body)


@pytest.mark.parametrize(
    ("whole", "seed"),
    [
        pytest.param(text, seed, id=f"{name}, {seed}", marks=[HYPOTHESIS] if seed else [])
        for name, text in (CHAINS | {name: text for name, (text, *_) in MEET.items()}).items()
        for seed in range(20)
    ],
)
def test_the_lock_moves_no_wire_of_an_edited_chain(tmp_path: Path, whole: str, seed: int) -> None:
    path, rng = tmp_path / "panel.py", random.Random(seed)
    seen: set[int] = set()
    for step in range(6):
        # Each drawing is the whole one with up to three rows less, so devices come back too.
        tree = ast.parse(whole)
        for _ in range(rng.randrange(4) if step else 0):
            if found := _removals(tree):
                rng.choice(found)()
        if step and rng.random() < 0.5:
            _shuffled(tree, rng)
        _build(path, ast.unparse(tree), seen)
