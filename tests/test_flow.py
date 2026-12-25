"""A flow turns places along and across the lines of a page into x and y, and back."""

from __future__ import annotations

import math

import pytest

from ferrule.flow import LEVEL, UPRIGHT, Flow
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
def test_an_angle_turns_with_the_way_that_a_line_runs(flow: Flow) -> None:
    for angle in (0, 180):
        x, y = flow.xy(math.cos(math.radians(angle)), 0.0)
        turned = math.radians(flow.turn(angle))
        assert (math.cos(turned), math.sin(turned)) == pytest.approx((x, y))


@FLOWS
def test_xy_returns_the_bands_that_stand_side_by_side_and_then_the_stacked_ones(
    flow: Flow,
) -> None:
    # The columns follow each other along the lines, and the tracks across them.
    beside, stacked = flow.xy("columns", "tracks")
    follows = {"columns": flow.xy(1, 0), "tracks": flow.xy(0, 1)}
    assert follows[beside] == (1, 0)
    assert follows[stacked] == (0, 1)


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


def test_a_page_whose_lines_run_down_can_have_no_line_numbers() -> None:
    LEVEL.check_line_numbers()
    with pytest.raises(ValueError, match="a page with vertical circuits has no line numbers"):
        UPRIGHT.check_line_numbers()
