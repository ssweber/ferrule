"""A flow turns places along and across the lines of a page into x and y, and back."""

from __future__ import annotations

import math

import pytest

from ferrule.flow import LEVEL, UPRIGHT, WAY, Flow
from ferrule.grid.cells import SIDES
from ferrule.scene import Box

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


@FLOWS
def test_each_side_of_a_level_drawing_turns_to_the_side_that_its_step_points_to(flow: Flow) -> None:
    for side, step in WAY.items():
        assert WAY[flow.side(side)] == flow.xy(*step)


@FLOWS
@pytest.mark.parametrize(("start", "end"), [(180, 360), (0, 180), (270, 450), (235, 305)])
def test_the_ends_of_an_arc_turn_with_the_places_that_it_runs_between(
    flow: Flow, start: float, end: float
) -> None:
    def at(angle: float) -> tuple[float, float]:
        return math.cos(math.radians(angle)), math.sin(math.radians(angle))

    first, last = flow.sweep(start, end)
    assert last - first == end - start
    ends = {tuple(round(v, 9) + 0.0 for v in at(a)) for a in (first, last)}
    assert ends == {tuple(round(v, 9) + 0.0 for v in flow.xy(*at(a))) for a in (start, end)}
    middle = flow.xy(*at((start + end) / 2))
    assert at((first + last) / 2) == pytest.approx(middle)
