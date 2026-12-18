"""A flow turns places along and across the lines of a page into x and y, and back."""

from __future__ import annotations

import pytest

from ferrule import fonts
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.cells import SIDES
from ferrule.labels import LABELS
from ferrule.scene import Box, Text
from ferrule.style import STYLE

FLOWS = pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])


def test_a_level_line_runs_to_the_right_and_an_upright_line_runs_down() -> None:
    assert LEVEL.xy(30, 4) == (30, 4)
    assert UPRIGHT.xy(30, 4) == (4, 30)


@FLOWS
def test_along_and_across_give_back_the_place_that_xy_was_made_from(flow: Flow) -> None:
    x, y = flow.xy(30, 4)
    assert (flow.along(x, y), flow.across(x, y)) == (30, 4)


@FLOWS
def test_spans_returns_the_ends_of_a_box_along_the_lines_and_then_across_them(flow: Flow) -> None:
    (x, y), (w, h) = flow.xy(30, 4), flow.xy(10, 2)
    assert flow.spans(Box(x, y, w, h)) == (30, 40, 4, 6)


def test_each_side_of_a_cell_faces_a_side_of_the_page() -> None:
    assert [LEVEL.face(side) for side in SIDES] == ["top", "right", "bottom", "left"]
    assert [UPRIGHT.face(side) for side in SIDES] == ["left", "bottom", "right", "top"]


@FLOWS
def test_the_angle_of_a_line_is_the_way_that_it_runs(flow: Flow) -> None:
    assert flow.xy(1, 0) == {0: (1, 0), 90: (0, 1)}[flow.angle]


@FLOWS
def test_the_bands_that_stand_side_by_side_follow_each_other_in_x(flow: Flow) -> None:
    # The columns follow each other along the lines, and the tracks across them.
    follows = {"columns": flow.xy(1, 0), "tracks": flow.xy(0, 1)}
    assert follows[flow.side_by_side] == (1, 0)
    assert follows[flow.stacked] == (0, 1)


def test_each_flow_has_rules_for_its_labels() -> None:
    assert set(LABELS) == {LEVEL, UPRIGHT}


def test_a_wire_number_stands_over_a_level_line_and_right_of_an_upright_one() -> None:
    over = LABELS[LEVEL].number(30, 4, "12", STYLE)
    assert (over.x, over.anchor, over.angle) == (30, "middle", 0)
    assert over.y < 4
    beside = LABELS[UPRIGHT].number(30, 4, "12", STYLE)
    assert (beside.y, beside.anchor, beside.angle) == (30, "middle", -90)
    assert beside.x > 4


def test_only_an_upright_page_needs_room_for_the_labels_before_a_symbol() -> None:
    assert LABELS[LEVEL].room(STYLE) == 0
    assert LABELS[UPRIGHT].room(STYLE) == STYLE.label_room


def test_a_text_past_the_end_of_a_line_stands_clear_of_the_line() -> None:
    """The text is level with a level line, and under the end of an upright one."""
    for flow in (LEVEL, UPRIGHT):
        x, y = LABELS[flow].end(30, 40, STYLE)
        box = fonts.box(Text(x, y, "2.4", "note"), STYLE)
        assert box.x > 30
        if flow == LEVEL:
            assert box.y < 40 < box.y + box.h
        else:
            assert box.y >= 40
