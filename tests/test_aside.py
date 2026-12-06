"""A block that a bug in the layout stops is set aside, and the rest of the package is drawn.

No known drawing makes the layout raise `Short`, `Cycle` or `NoPlace`, so
each test injects the error. `stop()` makes the layout raise it for every
sheet that draws a part of one device.
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import oracle
import pytest
import test_ladder as ladder
import test_pages as paging
import test_shapes as shapes
from test_build import build_text

import ferrule.layout as layout_module
from ferrule.board import Board, Line, Short
from ferrule.built import BuiltProject
from ferrule.carets import place, reader
from ferrule.graph import Cycle, NoPlace
from ferrule.ladder import draw_sheet
from ferrule.layout import Placements, layout
from ferrule.rungs import Rungs
from ferrule.scene import Group, Rect, Text
from ferrule.style import STYLE, Style
from ferrule.svg import svg

# Sheet "One" has three blocks that start from the same rail. Sheet "Two" has one block.
PANEL = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Aside")
P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
    R3 = ControlRelay("R3").unused("contact")
    R4 = ControlRelay("R4").unused("contact")
    R5 = ControlRelay("R5").unused("contact")

with Sheet("One"):
    with power(P, ret=N1):
        with wire(LS1): load(R1)
    with power(P, ret=N1):
        with wire(LS2):
            load(R2)
            with wire(LS5): load(R5)
    with power(P, ret=N1):
        with wire(LS3): load(R3)

with Sheet("Two"):
    with power(P, ret=N1):
        with wire(LS4): load(R4)
"""

BUGS = [Short, Cycle, NoPlace]


def stop(monkeypatch: pytest.MonkeyPatch, error: type[BaseException], *tags: str) -> None:
    """Make the layout raise *error* for a sheet that draws a part of a device in *tags*."""
    real = layout_module._Xs

    def xs(
        built: BuiltProject,
        found: Rungs,
        ys: list[float],
        style: Style,
        wide: float = 0.0,
        last: float | None = None,
    ) -> object:
        if any(g.ref is not None and g.ref.device in tags for g in found.glyphs):
            raise error(f"injected at {tags[0]}")
        return real(built, found, ys, style, wide, last)

    monkeypatch.setattr(layout_module, "_Xs", xs)


@pytest.fixture
def panel(tmp_path: Path) -> BuiltProject:
    return build_text(tmp_path, PANEL, "panel.py")[1]


def devices(placements: Placements, sheet: int) -> set[str]:
    return {part.ref.device for part in placements.sheet(sheet).parts}


@pytest.mark.parametrize("error", BUGS)
def test_a_block_that_the_layout_cannot_draw_is_set_aside(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject, error: type[BaseException]
) -> None:
    stop(monkeypatch, error, "R2")
    placements = layout(panel)
    plan = placements.sheet(2)
    (aside,) = plan.asides
    assert Path(aside.file).name == "panel.py"
    # The block runs from its `power(...)` to its last `load(...)`.
    assert (aside.line, aside.last) == (21, 24)
    assert aside.why == f"{error.__name__}: injected at R2"
    assert devices(placements, 2) == {"LS1", "R1", "LS3", "R3"}
    assert [label.text for label in aside.labels] == [
        "ferrule could not draw the block at panel.py:21-24.",
        "This is a bug in ferrule. Report it with this file.",
    ]


def test_the_rest_of_a_sheet_with_a_block_set_aside_is_drawn_right(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    stop(monkeypatch, Short, "R2")
    placements = layout(panel)
    probe = (panel, placements)
    for plan in placements.sheets:
        assert oracle.problems(panel, plan) == []
        assert shapes.false_lines(plan) == []
    ladder.test_the_sheet_never_draws_a_short(probe)
    ladder.test_no_line_ends_in_the_air(probe)
    ladder.test_no_line_crosses_a_text(probe)
    ladder.test_no_text_covers_another_text_or_another_part(probe)
    ladder.test_every_pin_of_every_part_is_on_the_grid_on_the_sheet(probe)


def test_a_sheet_with_no_block_set_aside_is_the_same_byte_for_byte(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    before = svg(draw_sheet(panel, layout(panel).sheet(3)))
    stop(monkeypatch, Short, "R2")
    placements = layout(panel)
    assert placements.sheet(3).asides == ()
    assert svg(draw_sheet(panel, placements.sheet(3))) == before


def test_the_outline_takes_the_room_of_its_block(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    whole = layout(panel).sheet(2)
    stop(monkeypatch, Short, "R2")
    plan = layout(panel).sheet(2)
    (aside,) = plan.asides
    box = aside.box
    # The block above the outline stands where the whole sheet puts it. The block below
    # starts a rail of its own, so its row stands a little lower, clear of the rail's name.
    before = {part.name: part.ys[0] for part in whole.parts}
    after = {part.name: part.ys[0] for part in plan.parts}
    assert sorted(after) == ["LS1.contact", "LS3.contact", "R1.coil", "R3.coil"]
    for name in ("LS1.contact", "R1.coil"):
        assert after[name] == before[name]
    for name in ("LS3.contact", "R3.coil"):
        assert 0 <= after[name] - before[name] <= STYLE.first_row
    # The outline covers the ys of the block's parts on the whole sheet, and nothing else is
    # drawn inside it.
    inside = [part for part in whole.parts if part.ref.device in ("LS2", "R2", "LS5", "R5")]
    assert len(inside) == 4
    for part in inside:
        assert box.y <= part.box.y and part.box.y + part.box.h <= box.y + box.h
    for part in plan.parts:
        assert part.box.y + part.box.h < box.y or box.y + box.h < part.box.y
    for piece in plan.wires:
        # A stretch from above the outline to below it has no corner inside, so compare
        # the whole stretch.
        for (_, y1), (_, y2) in pairwise(piece.points):
            assert max(y1, y2) < box.y or box.y + box.h < min(y1, y2), piece
    for label in plan.labels:
        assert not box.y <= label.y <= box.y + box.h, label
    # The note fits inside the outline.
    for label in aside.labels:
        text = ladder.text_box(label.x, label.y, label.text, label.role, label.anchor)
        assert box.x < text.x and text.x + text.w < box.x + box.w
        assert box.y < text.y and text.y + text.h < box.y + box.h


def test_no_rail_runs_through_the_outline(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    # On the whole sheet the three blocks share the rail of P. With the second block set
    # aside, the third block starts a rail of its own, with its own name.
    assert [lb.text for lb in layout(panel).sheet(2).labels if lb.role == "rail"].count("P") == 1
    stop(monkeypatch, Short, "R2")
    plan = layout(panel).sheet(2)
    assert [label.text for label in plan.labels if label.role == "rail"].count("P") == 2


def test_the_scene_shows_a_dashed_outline_with_the_note(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    stop(monkeypatch, Short, "R2")
    plan = layout(panel).sheet(2)
    scene = draw_sheet(panel, plan)
    (group,) = [g for g in scene.items if isinstance(g, Group) and g.classes == ("aside",)]
    rect, first, second = group.items
    assert isinstance(rect, Rect) and rect.role == "link"
    assert STYLE.pens["link"].dash is not None
    assert isinstance(first, Text) and isinstance(second, Text)
    assert first.text == "ferrule could not draw the block at panel.py:21-24."
    assert "R2" not in svg(scene)
    assert 'class="aside"' in svg(scene)


def test_the_layout_reports_a_finding_for_each_block_set_aside(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    assert layout(panel).findings == ()
    stop(monkeypatch, Cycle, "R2")
    (found,) = layout(panel).findings
    assert (found.code, found.level) == ("block-not-drawn", "error")
    assert (Path(found.where.file).name, found.where.line) == ("panel.py", 21)
    assert found.problem == (
        "ferrule could not draw this block, so sheet 2 shows a dashed outline in its place"
        " (Cycle: injected at R2)"
    )
    assert found.hint == (
        "nothing in your file is wrong. This is a bug in ferrule."
        " Report it at https://github.com/ssweber/ferrule/issues and attach this file"
    )
    # `carets.place()` fills in the source line, as the build does for its own findings.
    (placed,) = place([found], reader({}))
    assert placed.frames[0].lines == ("with power(P, ret=N1):",)
    assert placed.concise().startswith("panel.py:21: error[block-not-drawn]: ferrule could not")
    # The built project is the same with a block set aside.
    assert all(f.code != "block-not-drawn" for f in panel.findings)


@pytest.mark.parametrize(
    ("tags", "lines"),
    [
        (("R1",), [(19, 20)]),
        (("R3",), [(25, 26)]),
        (("R1", "R3"), [(19, 20), (25, 26)]),
        (("R1", "R2", "R3"), [(19, 20), (21, 24), (25, 26)]),
    ],
    ids=["the first", "the last", "two", "every block"],
)
def test_each_block_that_stops_the_sheet_is_set_aside_and_no_other(
    monkeypatch: pytest.MonkeyPatch,
    panel: BuiltProject,
    tags: tuple[str, ...],
    lines: list[tuple[int, int]],
) -> None:
    stop(monkeypatch, NoPlace, *tags)
    placements = layout(panel)
    plan = placements.sheet(2)
    assert [(aside.line, aside.last) for aside in plan.asides] == lines
    assert len(placements.findings) == len(lines)
    kept = {"R1", "R2", "R3"} - set(tags)
    assert devices(placements, 2) & {"R1", "R2", "R3"} == kept
    # The outlines stand one under the other, in source order.
    boxes = [aside.box for aside in plan.asides]
    for upper, lower in zip(boxes, boxes[1:], strict=False):
        assert upper.y + upper.h < lower.y
    assert oracle.problems(panel, plan) == []


def test_a_short_that_the_board_raises_sets_the_block_aside(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    class Faulty(Board):
        def add(self, line: Line) -> None:
            if line.wire is not None and "R2" in line.wire:
                raise Short(f"{line.point} runs along nothing")
            super().add(line)

    monkeypatch.setattr(layout_module, "Board", Faulty)
    placements = layout(panel)
    (aside,) = placements.sheet(2).asides
    assert (aside.line, aside.last) == (21, 24)
    assert aside.why.startswith("Short: ")
    assert devices(placements, 2) == {"LS1", "R1", "LS3", "R3"}


def test_the_layout_with_a_block_set_aside_is_the_same_on_every_run(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject
) -> None:
    stop(monkeypatch, Short, "R2")
    first, second = layout(panel), layout(panel)
    assert first == second
    for a, b in zip(first.sheets, second.sheets, strict=True):
        assert svg(draw_sheet(panel, a)) == svg(draw_sheet(panel, b))


@pytest.mark.parametrize("error", [AssertionError, RecursionError, KeyError])
def test_any_other_error_still_stops_the_layout(
    monkeypatch: pytest.MonkeyPatch, panel: BuiltProject, error: type[BaseException]
) -> None:
    stop(monkeypatch, error, "R2")
    with pytest.raises(error):
        layout(panel)


def test_the_checks_of_the_shapes_fail_on_a_block_set_aside(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A set-aside block must never hide a bug in the layout from `test_shapes.py`.
    path = tmp_path / "panel.py"
    path.write_text(PANEL, encoding="utf-8")
    shapes.check(path)
    stop(monkeypatch, Short, "R2")
    with pytest.raises(shapes.SetAside, match="block-not-drawn"):
        shapes.check(path)


def test_a_block_on_an_extra_page_is_set_aside_on_that_page(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Sheet 2 goes on over the extra page 2.1, which holds the block of R7 to R14 (#156). No other page draws R13.
    text = paging.panel(paging.block(1, 6) + paging.block(7, 8), paging.HORN)
    panel = build_text(tmp_path, text, "panel.py")[1]
    stop(monkeypatch, Short, "R13")
    placements = layout(panel)
    assert [plan.label for plan in placements.sheets] == ["2", "2.1", "3"]
    (aside,) = placements.sheet(2, 1).asides
    assert aside.code == "block-not-drawn"
    (found,) = placements.findings
    assert found.problem == (
        "ferrule could not draw this block, so sheet 2.1 shows a dashed outline in its place"
        " (Short: injected at R13)"
    )
