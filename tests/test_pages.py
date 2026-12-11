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
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import oracle
import pytest
import test_shapes as shapes
from test_build import build_text

import ferrule.layout as layout_module
import ferrule.rungs as rungs
from ferrule import fonts
from ferrule.built import BuiltPower, BuiltProject
from ferrule.ladder import draw_sheet, ladder_sheet
from ferrule.layout import Placements, SheetPlan, layout
from ferrule.scene import Group, Item, Text
from ferrule.style import IEC, STYLE, Style

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Fuse, Horn, LimitSwitch

Project("Pages")
P, N1 = Rail("P"), Rail("N1")
"""

# These tests read references by zone, so they lay out and draw with the border of the iec preset.
ZONES = Style(border=IEC)
"""The border of the iec preset, with no look: the sizes that the layout was made for."""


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
    return built, layout(built, ZONES)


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
    # A block of 15 rows, 3 to 17, does not fit below the first block.
    text = panel(block(1, 2) + block(3, 15), HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements) == ["2", "2.1", "3"]
    one, more = placements.sheet(2), placements.sheet(2, 1)
    # The tall block starts below the first block with rows 3 to 9, and rows 10 to 17 go on at
    # the top of 2.1.
    drawn = devices(one) + devices(more)
    assert sorted(drawn) == sorted(f"{t}{n}" for t in ("LS", "R") for n in range(1, 18))
    assert [d for d in devices(one) if d.startswith("LS")] == [f"LS{n}" for n in range(1, 10)]
    assert [d for d in devices(more) if d.startswith("LS")] == [f"LS{n}" for n in range(10, 18)]
    # Each rail ends on sheet 2 at an arrow down, and starts again on 2.1 under an arrow with
    # its name. Each arrow names the zone of the other (decisions #157).
    assert names(more, "rail")[:2] == ["P", "N1"]
    down = [m for m in one.marks if m.kind == "down"]
    start = [m for m in more.marks if m.kind == "from"]
    assert [m.point for m in down] == [m.point for m in start]
    assert len(down) == 2
    assert not [m for m in one.marks + more.marks if m.kind == "to"]
    below = [lab.text for lab in one.labels if lab.role == "xref" and lab.arrow is not None]
    after = [lab.text for lab in more.labels if lab.role == "xref" and lab.y < start[0].y]
    assert len(below) == 2 and all(t.startswith("(2.1-A-") for t in below), below
    assert len(after) == 2 and all(t.startswith("(2-") for t in after), after
    shapes.check_text(text)


def test_a_rail_that_two_breaks_split_cites_only_its_own_break(tmp_path: Path) -> None:
    text = panel(block(1, 30), HORN)
    built, placements = lay(tmp_path, text)
    assert labels(placements)[:3] == ["2", "2.1", "2.2"]
    middle = placements.sheet(2, 1)
    (top,) = {m.y for m in middle.marks if m.kind == "from"}
    # The middle page starts under arrows from 2 and ends at arrows to 2.2, never the far page.
    refs = [lab for lab in middle.labels if lab.role == "xref"]
    tops = [lab.text for lab in refs if lab.arrow is None and lab.y < top]
    downs = [lab.text for lab in refs if lab.arrow is not None]
    assert tops and all(re.fullmatch(r"\(2-[A-K]-\d+\)", t) for t in tops), tops
    assert downs and all(re.fullmatch(r"\(2\.2-A-\d+\)", t) for t in downs), downs
    shapes.check_text(text)
    assert oracle.break_problems(built, placements, ZONES) == []


Paired = dict[str, dict[str, str]]


def _no_down(paired: Paired, *_: object) -> Paired:
    return {**paired, "down": {}}


def _no_up(paired: Paired, *_: object) -> Paired:
    return {**paired, "up": {}}


def _one_pair(paired: Paired, *_: object) -> Paired:
    return {side: dict.fromkeys(rails, "X") for side, rails in paired.items()}


def _first_break(paired: Paired, *_: object) -> Paired:
    return {side: dict.fromkeys(rails, "2") for side, rails in paired.items()}


def _drop_one(paired: Paired, *_: object) -> Paired:
    down = dict(paired["down"])
    if down:
        del down[min(down)]
    return {**paired, "down": down}


def _up_everywhere(
    paired: Paired, walk: rungs._Walk, power: BuiltPower, breaks: Sequence[rungs.Break]
) -> Paired:
    # Every rail of the block starts under an arrow after a break, whether or not a page
    # before ends it at an arrow down.
    ups = [b for b in breaks if b.side == "up"]
    if not ups:
        return paired
    return {**paired, "up": dict.fromkeys(walk._top_rails(power), ups[0].pair) | paired["up"]}


def _rows() -> str:
    # A block of 30 rows over three pages.
    return panel(block(1, 30), HORN)


def _late_ret() -> str:
    # A right rail that only rows after the break reach, so it starts with no arrow over it.
    return ret_rows(range(1, 30), range(30, 40))


# Faults in the pairs of the rail arrows, each with the drawing that shows it.
# `break_problems` of `tests/oracle.py` reads only the pages and their order, so it must find
# each one.
FAULTS: dict[str, tuple[Callable[..., Paired], Callable[[], str]]] = {
    "no arrow down": (_no_down, _rows),
    "no arrow where the rail starts again": (_no_up, _rows),
    "every break has one pair": (_one_pair, _rows),
    "every arrow names the first break": (_first_break, _rows),
    "one rail has no arrow down": (_drop_one, _rows),
    "an arrow over a rail that no arrow down ends": (_up_everywhere, _late_ret),
}


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_check_fails_on_a_rail_arrow_that_the_page_order_contradicts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fault: str
) -> None:
    real = rungs._Walk._paired
    patch, drawing = FAULTS[fault]

    def wrong(self: rungs._Walk, power: BuiltPower, breaks: Sequence[rungs.Break]) -> Paired:
        return patch(real(self, power, breaks), self, power, breaks)

    monkeypatch.setattr(rungs._Walk, "_paired", wrong)
    text = drawing()
    built, placements = lay(tmp_path, text)
    assert labels(placements)[:2] == ["2", "2.1"]
    assert oracle.break_problems(built, placements, ZONES) != []
    with pytest.raises(AssertionError):
        shapes.check_text(text)


def test_check_fails_on_a_part_of_a_split_block_drawn_on_the_next_page_too(
    tmp_path: Path,
) -> None:
    # The check sets aside only a terminal or a core that a page draws again where it starts a
    # block from a name on its point. A contact drawn on both pages still splits the block.
    built, placements = lay(tmp_path, panel(block(1, 6) + block(7, 8), HORN))
    assert oracle.break_problems(built, placements, ZONES) == []
    one, more = placements.sheet(2), placements.sheet(2, 1)
    copy = next(p for p in one.parts if p.ref.device == "LS1")
    planted = replace(more, parts=(*more.parts, copy))
    sheets = tuple(planted if plan is more else plan for plan in placements.sheets)
    assert oracle.break_problems(built, replace(placements, sheets=sheets), ZONES) == [
        "the rail LS1:1 goes on from sheet 2 to sheet 2.1, and sheet 2 has no arrow down on it",
        "the rail LS1:1 goes on from sheet 2 to sheet 2.1, and sheet 2.1 has no arrow over it",
    ]


def test_a_block_from_a_supply_output_ends_its_rails_at_arrows_before_the_break(
    tmp_path: Path,
) -> None:
    text = (
        shapes.RAILS
        + 'with Location("Main"):\n'
        + "".join(
            f'    LS{n} = LimitSwitch("LS{n}")\n    R{n} = ControlRelay("R{n}").unused("contact")\n'
            for n in range(1, 31)
        )
        + '    PWS1 = PowerSupply("PWS1").pin(Earth, PE)\n'
        + 'DC, DC0 = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
        + 'with Sheet("One"):\n'
        + "    with power(L1, L2, L3): load(PWS1)\n"
        + "    with power(DC, ret=DC0):\n"
        + rows(1, 30)
    )
    built, placements = lay(tmp_path, text)
    first = placements.sheet(2)
    # Both outputs of the supply go on, and the wires from them reach the arrows down.
    assert len([m for m in first.marks if m.kind == "down"]) == 2
    assert oracle.split_wire_problems(built, placements) == []
    shapes.check_text(text)


def ret_rows(named: range, wired: range) -> str:
    """Return a drawing whose block on "One" has a right rail N1 that only the rows *wired* reach.

    The rows *named* end at an `as` name, and sheet "Two" feeds each coil from its name.
    """
    one = "    with power(P, ret=N1):\n" + "".join(
        f"        with wire(LS{n}) as W{n}: ...\n"
        if n in named
        else f"        with wire(LS{n}): load(R{n})\n"
        for n in sorted([*named, *wired])
    )
    two = "".join(f"    with power(W{n}, ret=N1): load(R{n})\n" for n in named)
    return panel(one, two)


def test_a_right_rail_that_only_rows_before_the_break_reach_has_no_arrow(tmp_path: Path) -> None:
    text = ret_rows(range(6, 40), range(1, 6))
    built, placements = lay(tmp_path, text)
    sheet = [plan for plan in placements.sheets if plan.number == 2]
    assert len(sheet) > 1
    n1 = next(p.id for p in built.points if "R1:A2" in p.pins)
    # The rail P goes on over every page, and the right rail N1 ends on the first page.
    arrows = ("from", "to", "down")
    assert [
        m.kind for plan in sheet for m in plan.marks if m.point == n1 and m.kind in arrows
    ] == []
    assert all(any(m.kind == "from" for m in plan.marks) for plan in sheet[1:])
    shapes.check_text(text)


def test_a_right_rail_that_only_rows_after_the_break_reach_starts_on_a_later_page(
    tmp_path: Path,
) -> None:
    text = ret_rows(range(1, 30), range(30, 40))
    built, placements = lay(tmp_path, text)
    sheet = [plan for plan in placements.sheets if plan.number == 2]
    n1 = next(p.id for p in built.points if "R30:A2" in p.pins)
    # N1 has arrows only between the pages that both draw it.
    marks = [
        (plan.label, m.kind)
        for plan in sheet
        for m in plan.marks
        if m.point == n1 and m.kind in ("from", "to", "down")
    ]
    drawn = [plan.label for plan in sheet if any(w.point == n1 for w in plan.wires)]
    assert len(drawn) == 2
    assert marks == [(drawn[0], "down"), (drawn[1], "from")]
    shapes.check_text(text)


def motors(count: int) -> str:
    """Return a drawing whose block from L1, L2 and L3 feeds *count* motors, each by a breaker."""
    return (
        shapes.RAILS
        + 'with Location("Main"):\n'
        + "".join(
            f'    CB{n} = Breaker("CB{n}", poles=3)\n    MTR{n} = Motor("MTR{n}").pin(Earth, PE)\n'
            for n in range(1, count + 1)
        )
        + 'with Sheet("Motors"):\n    with power(L1, L2, L3):\n'
        + "".join(f"        with wire(CB{n}): load(MTR{n})\n" for n in range(1, count + 1))
    )


def tumbler_guards(count: int) -> str:
    """Return Tumbler with a block of *count* more guard rows on sheet 4, so that it breaks."""
    text = (Path(__file__).parent.parent / "examples/tumbler/tumbler.py").read_text(
        encoding="utf-8"
    )
    tags = range(10, 10 + count)
    declared = "with MACH:\n" + "".join(
        f'    LS{k} = LimitSwitch("LS{k}", "Guard {k}")\n' for k in tags
    )
    declared += "with MAIN:\n" + "".join(
        f'    CR{k} = ControlRelay("CR{k}", "Guard {k} OK")'
        + ("" if k in (10, 11) else '.unused("contact")')
        + "\n"
        for k in tags
    )
    declared += 'with HMIP:\n    AS9 = Horn("AS9")\n\n'
    guards = "    with power(DC_24V, ret=DC_0V):\n" + "".join(
        f"        with wire(LS{k}): load(CR{k}.coil)\n" for k in tags
    )
    horn = "    with power(DC_24V, ret=DC_0V):\n        with wire(CR10.contact, CR11.contact): load(AS9)\n"
    for marker, added in (
        ("# Cables span", declared),
        ('with Sheet("PLC - Therm Card"):', guards + "\n"),
        ('with Sheet("HMI"):', horn + "\n"),
    ):
        assert marker in text, marker
        text = text.replace(marker, added + marker, 1)
    return text


def test_the_rails_of_a_three_phase_block_stand_as_far_apart_on_each_side_of_a_break(
    tmp_path: Path,
) -> None:
    text = motors(12)
    _, placements = lay(tmp_path, text)
    one, more = placements.sheet(2), placements.sheet(2, 1)
    down = [m.x for m in one.marks if m.kind == "down"]
    start = [m.x for m in more.marks if m.kind == "from"]
    # The rails stand as far apart on both pages. Each zone stands centred on its rail, and
    # a zone is wider than the line gap that the rails of a block keep with no arrow. So
    # the rails of a block that a break splits stand 5 grid units apart (decisions #157).
    left, unit = layout_module._left_rail(STYLE), STYLE.grid
    assert down == start == pytest.approx([left, left + 5 * unit, left + 10 * unit])
    (tmp_path / "fits").mkdir()
    _, whole = lay(tmp_path / "fits", motors(3))
    names = [lab for lab in whole.sheet(2).labels if lab.role == "rail"]
    top = min(lab.y for lab in names)
    gap = STYLE.line_gap
    assert sorted(lab.x for lab in names if lab.y == top) == pytest.approx(
        [left, left + gap, left + 2 * gap]
    )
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
    # The references stand under the name, centred on the rail (decisions #157).
    before = [
        lab.text
        for lab in more.labels
        if lab.role == "xref" and lab.x == start[0].x and start[0].y < lab.y < start[0].y + 12
    ]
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
    assert [(lab.text, lab.arrow and lab.arrow.pair) for lab in start] == [
        (point.name, None),
        ("N1", "2"),
    ]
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
    first = texts(draw_sheet(built, placements.sheet(2), ZONES).items)
    more = texts(ladder_sheet(built, 2, ZONES, extra=1).items)
    assert "One" in first
    assert "Sheet 2" in first
    assert "One (continued)" in more
    assert "Sheet 2.1" in more
    assert "Sheet 3" in texts(ladder_sheet(built, 3, ZONES).items)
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
    assert oracle.outside_frame(draw_sheet(built, placements.sheet(2), ZONES)) == []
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
    (found,) = layout(built, ZONES).findings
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
    # The rail N1 goes on too, at an arrow down that prints only its reference (decisions #157).
    (to, down) = [lab for lab in first.labels if lab.arrow is not None and lab.arrow.side == "to"]
    assert to.text == point.name
    assert (to.arrow and to.arrow.pair, down.role) == (None, "xref")
    assert down.text.startswith("(2.1-A-")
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
        assert oracle.outside_frame(draw_sheet(built, plan, ZONES)) == [], plan.label
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(TALL_OR)


def test_the_layout_and_the_oracle_agree_that_the_row_of_ors_is_taller_than_a_page(
    tmp_path: Path,
) -> None:
    # The row is taller than a page, and the oracle agrees. On the grid of 6 pt it ended
    # exactly at the page's limit.
    built, placements = lay(tmp_path, AT_THE_LIMIT)
    (found,) = placements.findings
    lines = AT_THE_LIMIT.splitlines()
    assert lines[found.where.line - 1].strip().startswith("with wire(Or(And(T1, Or(CB5, T1))")
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(AT_THE_LIMIT)


# `make test-hypothesis` composed this drawing too. The last row of the second block is set
# aside on page 2.1.
SET_ASIDE_ON_A_SHORTER_PAGE = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
EARTH2 = Rail("EARTH2", earth=True)
with Location("Main"):
    MTR1 = Motor("MTR1", "Rotate").pin(Earth, PE)
    CB = [Breaker(f"CB{n}", poles=3) for n in range(1, 15)]
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8, CB9, CB10, CB11, CB12, CB13, CB14 = CB
    LS1 = LimitSwitch("LS1")
    MTR2 = Motor("MTR2").pin(Earth, EARTH2)
    TB = Strip("TB", [Terminals(9, wires=4)])
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB2) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB6) as T3: ...
    with power(L1, L2, L3):
        with wire(TB[1, 2, 3]):
            load(MTR1)
        with wire(CB1, Or(T1, Or(CB3, And(T2, CB5))), Or(And(TB[4, 5, 6], Or(And(T3, CB7), CB8, And(CB9, CB10))), And(TB[7, 8, 9], LS1), And(Or(CB11, And(CB12, CB13)), CB14))):
            load(MTR2)
"""


def test_the_layout_and_the_oracle_agree_that_the_last_row_is_taller_than_a_page(
    tmp_path: Path,
) -> None:
    # With the rails where the style puts them, the row is taller than a page, and the oracle
    # agrees.
    built, placements = lay(tmp_path, SET_ASIDE_ON_A_SHORTER_PAGE)
    (found,) = placements.findings
    assert found.code == "row-not-drawn"
    assert oracle.taller_than_a_page(built, found.where.file, found.where.line)
    shapes.check_text(SET_ASIDE_ON_A_SHORTER_PAGE)


def test_a_row_that_fits_a_page_with_the_rails_one_unit_higher_is_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The row is one line taller than a page. With one more line on each page it fits. The
    # breakers at the foot of the row print no rating and no description, and the pages
    # count only what a part prints. `check_text` fails when the layout sets the row aside,
    # and when anything reaches below the page's limit.
    top = layout_module._rail_top(STYLE) - STYLE.grid
    monkeypatch.setattr(layout_module, "_rail_top", lambda style: top)
    _, placements = lay(tmp_path, SET_ASIDE_ON_A_SHORTER_PAGE)
    assert placements.findings == ()
    shapes.check_text(SET_ASIDE_ON_A_SHORTER_PAGE)


def test_a_row_that_fits_a_page_with_the_rails_two_units_higher_is_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two units higher, the name of a rail under an arrow stands above the frame, because
    # `head_margin` is one unit. So `check_text` cannot pass here, and this test checks only
    # that the layout draws the row and that nothing reaches below the page's limit.
    top = layout_module._rail_top(STYLE) - 2 * STYLE.grid
    monkeypatch.setattr(layout_module, "_rail_top", lambda style: top)
    built, placements = lay(tmp_path, SET_ASIDE_ON_A_SHORTER_PAGE)
    assert placements.findings == ()
    bottom = STYLE.page_height - STYLE.margin - STYLE.zone_band - STYLE.title_height
    for plan in placements.sheets:
        shapes_ = oracle._flat(draw_sheet(built, plan, ZONES).items)
        assert max(oracle._ys(shape, STYLE)[1] for shape in shapes_) <= bottom, plan.label


# A row that a break splits goes on at the top of page 2.2, from the points of the block's
# rails. The rest of the block goes on at the top of page 2.3.
CHAINED_RAILS = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Main"):
    CB = [Breaker(f"CB{n}", poles=3) for n in range(1, 9)]
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8 = CB
    MTR1, MTR2, MTR3, MTR4, MTR5 = [Motor(f"MTR{n}").pin(Earth, PE) for n in range(1, 6)]
    TB = Strip("TB", [Terminals(3, wires=4)])
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB2) as T1: ...
    with power(L1, L2, L3):
        with wire(CB5) as T2: ...
    with power(L1, L2, L3):
        with wire(TB[1, 2, 3]):
            load(MTR1)
            with wire(Or(CB1, Or(T1, CB3)), CB4, Or(T2, And(Or(CB6, CB7), Or(CB8, T1)))):
                load(MTR2)
                load(MTR3)
        load(MTR4)
    with power(L1, L2, L3):
        load(MTR5)
"""


def test_rails_chain_page_to_page(tmp_path: Path) -> None:
    # Each arrow down cites the next page that starts its rail (decisions #157). Page 2.2
    # starts the rails under the arrows of the row's names, and those arrows answer both the
    # row's arrows and the arrows down on 2.1. Page 2.2 then ends the rails at arrows down
    # that cite page 2.3.
    built, placements = lay(tmp_path, CHAINED_RAILS)
    assert labels(placements) == ["2", "2.1", "2.2", "2.3"]
    downs = {
        plan.label: [
            lab.text
            for lab in plan.labels
            if lab.arrow is not None and lab.arrow.side == "to" and lab.arrow.pair is not None
        ]
        for plan in placements.sheets
    }
    assert [label for label, texts in downs.items() if texts] == ["2.1", "2.2"]
    assert all(text.startswith("(2.2-") for text in downs["2.1"])
    assert all(text.startswith("(2.3-") for text in downs["2.2"])
    assert oracle.break_problems(built, placements, ZONES) == []
    shapes.check_text(CHAINED_RAILS)


@pytest.mark.parametrize(
    "name",
    ["Tumbler", "Tumbler with 14 more guards", "a three-phase block of 12 motors"],
)
def test_every_page_starts_its_first_row_at_one_y_under_a_clear_margin(
    tmp_path: Path, name: str
) -> None:
    text = {
        "Tumbler": (Path(__file__).parent.parent / "examples/tumbler/tumbler.py").read_text(
            encoding="utf-8"
        ),
        "Tumbler with 14 more guards": tumbler_guards(14),
        "a three-phase block of 12 motors": motors(12),
    }[name]
    built = build_text(tmp_path, text, "tumbler.py")[1]
    placements = layout(built, ZONES)
    pages = [plan for plan in placements.sheets if plan.parts]
    assert any("." in plan.label for plan in pages) == (name != "Tumbler")
    # A page's first row is the highest line that a part stands on. A page of strips or
    # cables draws no part.
    firsts = {plan.label: min(min(part.ys) for part in plan.parts) for plan in pages}
    # The first row stands `_first_row()` grid units below the top of the rails.
    first = layout_module._rail_top(STYLE) + layout_module._first_row(STYLE) * STYLE.grid
    assert all(y == pytest.approx(first) for y in firsts.values()), firsts
    # Nothing over the rails comes nearer the inner frame than `head_margin` (decisions #157).
    inner = STYLE.margin + STYLE.zone_band
    for plan in pages:
        tops = [
            lab.y + fonts.text_box(0, 0, lab.text, lab.role, style=STYLE).y
            for lab in plan.labels
            if lab.role in ("rail", "xref") and lab.y < firsts[plan.label]
        ]
        marks = [m.y - 2 * STYLE.arrow for m in plan.marks if m.kind == "from"]
        assert min(tops + marks, default=inner + STYLE.head_margin) >= (
            inner + STYLE.head_margin - 1e-6
        ), plan.label
