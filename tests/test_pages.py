"""A sheet with more rows than fit goes on over extra pages, numbered 2.1, 2.2 and so on (decisions #156).

Each drawing here has a sheet "One" with more rows than fit above the
title band. Sheet "One" is sheet 2, so its extra pages print as 2.1 and
2.2, and sheet "Two" stays sheet 3. Each test that expects a drawing with
no error also runs `check()` of `tests/test_shapes.py` on it. That checks
every page against the build, every reference, and that nothing on a
page reaches above the frame or into the title band.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import oracle
import pytest
import test_shapes as shapes
from test_build import build_text

import ferrule.layout as layout_module
from ferrule.built import BuiltProject
from ferrule.ladder import draw_sheet, ladder_sheet
from ferrule.layout import Placements, SheetPlan, layout
from ferrule.scene import Group, Item, Text
from ferrule.style import STYLE

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Fuse, Horn, LimitSwitch

Project("Pages")
P, N1 = Rail("P"), Rail("N1")
"""


def panel(one: str, two: str = "") -> str:
    """Return a drawing file with *one* on sheet "One" and *two* on sheet "Two".

    It declares each limit switch LSn and relay Rn that the rows use. A
    relay whose contact sheet "Two" uses has it wired. Every other relay's
    contact is unused.
    """
    rows = one + two
    text = HEAD + 'with Location("Main"):\n'
    for n in sorted({int(n) for n in re.findall(r"\bLS(\d+)\b", rows)}):
        text += f'    LS{n} = LimitSwitch("LS{n}")\n'
    for n in sorted({int(n) for n in re.findall(r"\bR(\d+)\b", rows)}):
        spare = "" if f"R{n}.contact" in two else '.unused("contact")'
        text += f'    R{n} = ControlRelay("R{n}"){spare}\n'
    if "FU1" in rows:
        text += '    FU1 = Fuse("FU1")\n'
    if "H1" in rows:
        text += '    H1 = Horn("H1")\n'
    text += 'with Sheet("One"):\n' + one
    if two:
        text += 'with Sheet("Two"):\n' + two
    return text


def rows(first: int, count: int, indent: int = 8) -> str:
    """Return *count* rows from LSn to the coil of Rn, from n = *first*."""
    pad = " " * indent
    return "".join(f"{pad}with wire(LS{n}): load(R{n})\n" for n in range(first, first + count))


def block(first: int, count: int) -> str:
    """Return a block from P with `ret=` N1 that holds *count* rows."""
    return "    with power(P, ret=N1):\n" + rows(first, count)


# Sheet "Two" draws contacts of R1 and R14, so that it shows references to the extra pages.
HORN = "    with power(P, ret=N1):\n        with wire(R1.contact, R14.contact): load(H1)\n"


def lay(tmp_path: Path, text: str) -> tuple[BuiltProject, Placements]:
    built = build_text(tmp_path, text, "panel.py")[1]
    return built, layout(built)


def labels(placements: Placements) -> list[str]:
    return [plan.label for plan in placements.sheets]


def devices(plan: SheetPlan) -> list[str]:
    """Return the tag of each device that *plan* draws a part of, such as LS2 before LS10."""

    def key(tag: str) -> tuple[str, int]:
        found = re.fullmatch(r"([A-Z]+)(\d+)", tag)
        assert found is not None, tag
        return found[1], int(found[2])

    return sorted({part.ref.device for part in plan.parts}, key=key)


def texts(items: tuple[Item, ...]) -> list[str]:
    found: list[str] = []
    for item in items:
        if isinstance(item, Group):
            found += texts(item.items)
        elif isinstance(item, Text):
            found.append(item.text)
    return found


def names(plan: SheetPlan, role: str) -> list[str]:
    return [label.text for label in plan.labels if label.role == role]


def test_a_sheet_whose_rows_fit_is_one_page(tmp_path: Path) -> None:
    _, placements = lay(tmp_path, panel(block(1, 3), HORN.replace("R14", "R2")))
    assert labels(placements) == ["2", "3"]
    assert [plan.extra for plan in placements.sheets] == [0, 0]


def test_a_block_that_does_not_fit_below_the_one_before_starts_the_next_page(
    tmp_path: Path,
) -> None:
    text = panel(block(1, 6) + block(7, 8), HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1", "3"]
    # The second block fits on a page of its own, so it stays whole.
    one, more = placements.sheet(2), placements.sheet(2, 1)
    assert devices(one) == [f"LS{n}" for n in range(1, 7)] + [f"R{n}" for n in range(1, 7)]
    assert devices(more) == [f"LS{n}" for n in range(7, 15)] + [f"R{n}" for n in range(7, 15)]
    assert (more.number, more.extra, more.title) == (2, 1, "One")
    # Sheet "Two" names the zones of the coils on 2 and on 2.1.
    under = {p.ref.device: [r.text for r in p.refs] for p in placements.sheet(3).parts}
    assert under["R1"][0].startswith("(2-")
    assert under["R14"][0].startswith("(2.1-")
    shapes.check_text(text)


def test_a_block_taller_than_a_sheet_breaks_between_its_rows(tmp_path: Path) -> None:
    text = panel(block(1, 2) + block(3, 16), HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1", "3"]
    one, more = placements.sheet(2), placements.sheet(2, 1)
    # The tall block starts below the first block, and its rows go on at the top of 2.1.
    drawn = devices(one) + devices(more)
    assert sorted(drawn) == sorted(f"{t}{n}" for t in ("LS", "R") for n in range(1, 19))
    assert "LS3" in devices(one)
    assert "LS18" in devices(more)
    # The rails start again with their names, and nothing else marks the break.
    assert names(more, "rail")[:2] == ["P", "N1"]
    assert not [m for m in more.marks if m.kind in ("from", "to")]
    shapes.check_text(text)


def test_a_row_taller_than_a_sheet_breaks_between_the_rows_inside_it(tmp_path: Path) -> None:
    text = panel("    with power(P, ret=N1):\n        with wire(FU1):\n" + rows(1, 16, 12), HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1", "3"]
    one, more = placements.sheet(2), placements.sheet(2, 1)
    assert "FU1" in devices(one)
    assert "FU1" not in devices(more)
    # The row ends at an arrow that prints the wire number of the fuse's output, and the
    # next page starts a block from that point under an arrow with the same number.
    point = next(p for p in built.points if "FU1:2T1" in p.pins)
    assert point.name is not None
    to = [label for label in one.labels if label.arrow is not None and label.arrow.side == "to"]
    start = [lab for lab in more.labels if lab.arrow is not None and lab.arrow.side == "from"]
    assert [label.text for label in to] == [point.name]
    assert [label.text for label in start] == [point.name]
    after = [label.text for label in one.labels if label.role == "xref" and label.y == to[0].y]
    assert after and after[0].startswith("(2.1-A-")
    before = [lab.text for lab in more.labels if lab.role == "xref" and lab.y == start[0].y]
    assert before and before[0].startswith("(2-")
    shapes.check_text(text)


def test_a_block_that_starts_from_a_part_goes_on_from_the_part_s_point(tmp_path: Path) -> None:
    one = '    with power(P): feed(FU1)\n    with power(FU1["2T1"], ret=N1):\n' + rows(1, 16)
    text = panel(one, HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1", "3"]
    more = placements.sheet(2, 1)
    # The fuse is drawn on sheet 2 only. Its point starts the rest of the block on 2.1.
    assert "FU1" not in devices(more)
    point = next(p for p in built.points if "FU1:2T1" in p.pins)
    start = [lab for lab in more.labels if lab.arrow is not None and lab.arrow.side == "from"]
    assert [lab.text for lab in start] == [point.name]
    shapes.check_text(text)


def test_a_block_from_a_name_goes_on_from_the_same_name(tmp_path: Path) -> None:
    one = "    with power(P):\n        with wire(LS40) as X: ...\n"
    two = "    with power(X, ret=N1):\n" + rows(1, 16)
    text = panel(one, two)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "3", "3.1"]
    point = next(p for p in built.points if "LS40:2" in p.pins)
    rail = f"X {point.name}"
    assert names(placements.sheet(3), "rail")[0] == rail
    assert names(placements.sheet(3, 1), "rail")[0] == rail
    # The arrow on sheet 2 names both places where the point goes on.
    plan = placements.sheet(2)
    (to,) = [label for label in plan.labels if label.arrow is not None]
    (after,) = [label.text for label in plan.labels if label.role == "xref" and label.y == to.y]
    assert re.fullmatch(r"\(3-A-\d+\) \(3\.1-A-\d+\)", after), after
    shapes.check_text(text)


def test_an_extra_page_prints_its_number_and_continued_in_its_title_band(tmp_path: Path) -> None:
    built, placements = lay(tmp_path, panel(block(1, 6) + block(7, 8), HORN))
    first = texts(draw_sheet(built, placements.sheet(2)).items)
    more = texts(ladder_sheet(built, 2, extra=1).items)
    assert "One" in first
    assert "Sheet 2" in first
    assert "One (continued)" in more
    assert "Sheet 2.1" in more
    assert "Sheet 3" in texts(ladder_sheet(built, 3).items)
    with pytest.raises(KeyError):
        placements.sheet(2, 2)


def test_a_row_whose_header_is_taller_than_a_sheet_is_set_aside(tmp_path: Path) -> None:
    branches = ", ".join(f"LS{n}" for n in range(1, 31))
    one = f"    with power(P, ret=N1):\n        with wire(Or({branches})): load(R1)\n" + block(
        31, 2
    )
    text = panel(one)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1"]
    (found,) = placements.findings
    assert (found.code, found.level) == ("row-not-drawn", "error")
    assert (
        found.where.line
        == text.splitlines().index(f"        with wire(Or({branches})): load(R1)") + 1
    )
    assert "sheet 2 shows a dashed outline" in found.message
    (aside,) = placements.sheet(2).asides
    assert aside.code == "row-not-drawn"
    assert aside.labels[0].text.endswith("because it is taller than a sheet.")
    # The outline stops above the title band, and the block after it is drawn on 2.1.
    assert oracle.outside_frame(draw_sheet(built, placements.sheet(2))) == []
    assert devices(placements.sheet(2, 1)) == ["LS31", "LS32", "R31", "R32"]
    # The oracle measures the header on its own and agrees, so `check()` accepts the error.
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(text)


def test_check_fails_on_a_row_set_aside_that_fits_a_page(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # On a page of the real height, the layout here believes that the page ends 200 pt from its
    # top, so it sets aside a row of nine branches that fits. The oracle lays the row out on a
    # page 100 times as tall, where the layout keeps its own limit, and disagrees.
    branches = ", ".join(f"LS{n}" for n in range(1, 10))
    text = panel(f"    with power(P, ret=N1):\n        with wire(Or({branches})): load(R1)\n")
    built = build_text(tmp_path, text, "panel.py")[1]
    real = layout_module._limit
    monkeypatch.setattr(
        layout_module,
        "_limit",
        lambda style: 200.0 if style.page_height == STYLE.page_height else real(style),
    )
    (found,) = layout(built).findings
    assert found.code == "row-not-drawn"
    assert not oracle.taller_than_a_page(built, found.where.file, found.where.line)
    with pytest.raises(shapes.SetAside, match="row-not-drawn"):
        shapes.check_text(text)


def test_the_oracle_finds_no_short_row_taller_than_a_page(tmp_path: Path) -> None:
    text = panel(block(1, 3))
    built = build_text(tmp_path, text, "panel.py")[1]
    line = text.splitlines().index("        with wire(LS1): load(R1)") + 1
    assert not oracle.taller_than_a_page(built, str(tmp_path / "panel.py"), line)
    # The oracle measures nothing at a line that starts no block, row or load, so it raises.
    with pytest.raises(AssertionError, match="no block, row or load"):
        oracle.taller_than_a_page(built, str(tmp_path / "panel.py"), 1)


def test_the_oracle_raises_when_its_tall_layout_sets_a_block_aside(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = panel(block(1, 3))
    built = build_text(tmp_path, text, "panel.py")[1]
    line = text.splitlines().index("        with wire(LS1): load(R1)") + 1
    monkeypatch.setattr(layout_module, "_limit", lambda style: 100.0)
    with pytest.raises(AssertionError, match="row-not-drawn|block-too-tall"):
        oracle.taller_than_a_page(built, str(tmp_path / "panel.py"), line)


def test_a_header_of_names_taller_than_a_sheet_is_set_aside(tmp_path: Path) -> None:
    # The header names no part: each branch is a name from sheet "One".
    named = "".join(
        f"    with power(P):\n        with wire(LS{n}) as T{n}: ...\n" for n in range(1, 31)
    )
    ors = ", ".join(f"T{n}" for n in range(1, 31))
    text = panel(named, f"    with power(P, ret=N1):\n        with wire(Or({ors})): load(R1)\n")
    built, placements = lay(tmp_path, text)
    (found,) = placements.findings
    assert found.code == "row-not-drawn"
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(text)


def strips(body: str, count: int = 80) -> str:
    """Return a drawing with strips TB and TC of *count* terminals and *body* on sheet "One"."""
    return (
        HEAD
        + 'with Location("Main"):\n'
        + f'    TB = Strip("TB", [Terminals({count})])\n'
        + f'    TC = Strip("TC", [Terminals({count})])\n'
        + '    LS1 = LimitSwitch("LS1")\n'
        + 'with Sheet("One"):\n'
        + body
    )


def test_a_block_whose_sources_are_taller_than_a_sheet_is_set_aside(tmp_path: Path) -> None:
    every = ", ".join(str(n) for n in range(1, 81))
    text = strips(f"    with power(TB[{every}]): feed(TC[{every}])\n")
    built, placements = lay(tmp_path, text)
    (found,) = placements.findings
    assert (found.code, found.level) == ("block-too-tall", "error")
    assert (
        found.where.line
        == text.splitlines().index(f"    with power(TB[{every}]): feed(TC[{every}])") + 1
    )
    assert "the sources of this block" in found.message
    assert "power() blocks" in found.hint
    (aside,) = [a for plan in placements.sheets for a in plan.asides]
    assert aside.code == "block-too-tall"
    assert aside.labels[-1].text == "Split them into several power() blocks."
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(text)


def test_a_block_that_a_break_makes_for_a_load_taller_than_a_sheet_is_set_aside(
    tmp_path: Path,
) -> None:
    every = ", ".join(str(n) for n in range(1, 81))
    text = strips(f"    with power(P):\n        with wire(LS1):\n            feed(TC[{every}])\n")
    built, placements = lay(tmp_path, text)
    (found,) = placements.findings
    # The row ends at arrows below its header, and the block that goes on from its lines starts
    # with the load, so the finding points at the load.
    assert found.code == "block-too-tall"
    assert found.where.line == text.splitlines().index(f"            feed(TC[{every}])") + 1
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(text)


def test_a_wire_that_a_break_splits_reaches_the_arrow_of_the_break_on_each_page(
    tmp_path: Path,
) -> None:
    text = panel("    with power(P, ret=N1):\n        with wire(FU1):\n" + rows(1, 16, 12), HORN)
    built, placements = lay(tmp_path, text)
    assert oracle.split_wire_problems(built, placements) == []
    # The build runs the wires of the fuse's point as a chain from LS1 to LS16 (decisions
    # #112). The break splits the one wire of that chain that runs from a switch on sheet 2 to
    # a switch on sheet 2.1.
    point = next(p.id for p in built.points if "FU1:2T1" in p.pins)
    one, more = (set(devices(placements.sheet(2, k))) for k in (0, 1))
    (wire,) = [
        w.id
        for w in built.wires
        if w.point == point and w.start.split(":")[0] in one and w.end.split(":")[0] in more
    ]
    # Without the arrows of its point, the wire ends in the air on both pages.
    bare = replace(
        placements,
        sheets=tuple(
            replace(plan, marks=tuple(m for m in plan.marks if m.point != point))
            for plan in placements.sheets
        ),
    )
    problems = oracle.split_wire_problems(built, bare)
    for label in ("2", "2.1"):
        assert (
            f"{wire} goes on over another page, and on sheet {label} it reaches no arrow of its point"
        ) in problems
    # A wire whose pins are both on sheet 2 needs no arrow.
    assert not [p for p in problems if p.startswith("FU1:2T1>LS1:1 ")]


def test_a_block_from_a_part_ends_its_lines_at_arrows_before_the_break(tmp_path: Path) -> None:
    one = '    with power(P): feed(FU1)\n    with power(FU1["2T1"], ret=N1):\n' + rows(1, 16)
    built, placements = lay(tmp_path, panel(one, HORN))
    point = next(p for p in built.points if "FU1:2T1" in p.pins)
    first = placements.sheet(2)
    assert [m.point for m in first.marks if m.kind == "to"] == [point.id]
    (to,) = [lab for lab in first.labels if lab.arrow is not None and lab.arrow.side == "to"]
    assert to.text == point.name
    (after,) = [lab.text for lab in first.labels if lab.role == "xref" and lab.y == to.y]
    assert after.startswith("(2.1-A-")


# `make test-hypothesis` composed this drawing. The header of the row that `as` names Z3 has
# three `Or`s, and the lines and names of their lower branches reach below a sheet.
TALL_OR = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Main"):
    CB = [Breaker(f"CB{n}", poles=3) for n in range(1, 12)]
    MTR1, MTR4, MTR5, MTR6 = [Motor(f"MTR{n}").pin(Earth, PE) for n in (1, 4, 5, 6)]
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8, CB9, CB10, CB11 = CB
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB3) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB6) as T3: ...
    with power(L1, L2, L3):
        with wire(CB7) as T4: ...
    with power(L1, L2, L3):
        with wire(CB1, CB2):
            load(MTR1)
            load(MTR4)
        load(MTR5)
    with power(L1, L2, L3):
        with wire(Or(T1, Or(T1, And(T2, CB5), T1), And(T3, Or(T1, T4, CB8))), Or(CB9, CB10), Or(T1, And(CB11, Or(T1, T1)))) as Z3: ...
    with power(Z3): load(MTR6)
"""

# `make test-hypothesis` composed this drawing too. The header of the last row of the second
# block has nine branches of three lines. Drawn alone below arrows, it ends exactly at the
# lowest y that a page may print at.
AT_THE_LIMIT = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Main"):
    CB = [Breaker(f"CB{n}", poles=3) for n in range(1, 13)]
    MTR1, MTR3, MTR4 = [Motor(f"MTR{n}").pin(Earth, PE) for n in (1, 3, 4)]
    MTR2 = Motor("MTR2").pin(Earth, PE)
    TB = Strip("TB", [Terminals(3, wires=4)])
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8, CB9, CB10, CB11, CB12 = CB
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB2) as T2: ...
    with power(T1):
        with wire(Or(Or(T1, T1), And(T2, Or(T1, T1))), CB3):
            load(MTR1)
    with power(T1):
        with wire(CB4):
            with wire(TB[1, 2, 3]) as Z1: ...
            load(MTR3)
            with wire(Or(And(T1, Or(CB5, T1)), Or(CB6, T1), T1), Or(And(Or(CB7, T1, CB8), CB9), And(Or(CB10, CB11), CB12))):
                load(MTR4)
    with power(Z1): load(MTR2)
"""


def test_a_row_of_a_composed_drawing_whose_header_is_taller_than_a_sheet_is_set_aside(
    tmp_path: Path,
) -> None:
    built, placements = lay(tmp_path, TALL_OR)
    (found,) = placements.findings
    assert found.code == "row-not-drawn"
    lines = TALL_OR.splitlines()
    assert lines[found.where.line - 1].strip().startswith("with wire(Or(T1, Or(T1, And(T2, CB5)")
    for plan in placements.sheets:
        assert oracle.outside_frame(draw_sheet(built, plan)) == [], plan.label
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(TALL_OR)


@pytest.mark.xfail(
    raises=shapes.SetAside,
    strict=True,
    reason=(
        "the layout leaves room below CB11 for a line of references that it does not print,"
        " so it sets aside a row whose shapes end at the page's limit"
    ),
)
def test_a_row_that_ends_at_the_limit_of_a_page_is_drawn(tmp_path: Path) -> None:
    built, placements = lay(tmp_path, AT_THE_LIMIT)
    (found,) = placements.findings
    lines = AT_THE_LIMIT.splitlines()
    assert lines[found.where.line - 1].strip().startswith("with wire(Or(And(T1, Or(CB5, T1))")
    # The oracle finds that the row fits a page, so `check()` fails on the row that is set aside.
    assert not oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(AT_THE_LIMIT)
