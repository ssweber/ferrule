"""The lines of a ladder sheet, and the shorts that a board refuses (`ferrule.board`)."""

from __future__ import annotations

import pytest

from ferrule.board import Board, Kind, Line, Short, crossings


def board(*lines: Line) -> Board:
    found = Board()
    for line in lines:
        found.add(line)
    return found


def line(point: str | None, *points: tuple[float, float]) -> Line:
    return Line(points, None, point, False)


def test_a_line_that_runs_along_a_line_of_another_point_is_refused() -> None:
    with pytest.raises(Short, match="runs along"):
        board(line("P", (0, 0), (0, 20)), line("N", (0, 10), (0, 30)))


def test_a_line_that_ends_on_a_line_of_another_point_is_refused() -> None:
    with pytest.raises(Short, match="ends on"):
        board(line("P", (0, 0), (0, 20)), line("N", (0, 10), (30, 10)))


def test_a_line_that_another_point_ends_on_is_refused() -> None:
    with pytest.raises(Short, match="ends on"):
        board(line("N", (0, 10), (30, 10)), line("P", (0, 0), (0, 20)))


def test_lines_of_one_point_may_meet_and_lines_of_two_may_cross() -> None:
    found = board(
        line("P", (0, 0), (0, 20)),
        line("P", (0, 10), (30, 10)),
        line("N", (15, 0), (15, 20)),
    )
    assert len(found.lines) == 3


def test_a_tee_of_one_point_gets_a_dot_and_a_crossing_gets_a_hop() -> None:
    found = board(
        line("P", (0, 0), (0, 20)),
        line("P", (0, 10), (30, 10)),
        line("N", (15, 0), (15, 20)),
    )
    assert found.dots() == [("P", 0, 10)]
    level = found.hopped(2)[1]
    assert level.points[0] == (0, 10) and level.points[-1] == (30, 10)
    assert len(level.points) > 2
    assert min(y for _, y in level.points) == 8


def test_two_lines_on_no_point_may_meet_but_not_run_along_each_other() -> None:
    board(line(None, (0, 0), (0, 20)), line(None, (0, 10), (30, 10)))
    with pytest.raises(Short, match="runs along"):
        board(line(None, (0, 0), (0, 20)), line(None, (0, 10), (0, 30)))


def test_a_line_on_no_point_may_not_end_on_a_line_of_a_point() -> None:
    with pytest.raises(Short, match="ends on"):
        board(line("P", (0, 0), (0, 20)), line(None, (0, 10), (30, 10)))


def test_a_line_that_runs_across_a_pin_of_another_point_is_refused() -> None:
    found = board()
    found.pin((10, 10), "P")
    with pytest.raises(Short, match="pin of P"):
        found.add(line("N", (0, 10), (30, 10)))


def test_a_pin_that_lands_on_a_line_of_another_point_is_refused() -> None:
    found = board(line("N", (0, 10), (30, 10)))
    with pytest.raises(Short, match="pin of P"):
        found.pin((10, 10), "P")


def test_a_line_may_end_on_a_pin_of_its_own_point_and_the_pin_counts_toward_a_dot() -> None:
    found = board()
    found.pin((0, 10), "P")
    found.add(line("P", (0, 0), (0, 20)))
    found.add(line("P", (0, 10), (30, 10)))
    assert found.dots() == [("P", 0, 10)]


def test_a_short_is_an_assertion_error_that_the_board_raises_itself() -> None:
    assert issubclass(Short, AssertionError)
    with pytest.raises(Short):
        board(line("P", (0, 0), (0, 20)), line("N", (0, 0), (0, 20)))


LEVEL = ((0.0, 10.0), (30.0, 10.0))
UPRIGHT = ((15.0, 0.0), (15.0, 20.0))


@pytest.mark.parametrize(
    ("level", "upright", "hops"),
    [
        ("run", "run", "level"),
        ("run", "branch", "level"),
        ("run", "rail", "level"),
        ("branch", "branch", "level"),
        ("branch", "rail", "level"),
        ("branch", "run", "upright"),
        ("rail", "run", "upright"),
        ("rail", "branch", "upright"),
    ],
)
def test_the_line_of_the_lower_kind_hops_and_of_one_kind_the_level_line(
    level: Kind, upright: Kind, hops: str
) -> None:
    lines = [Line(LEVEL, None, "P", False, level), Line(UPRIGHT, None, "N", False, upright)]
    expected = [[(15.0, 10.0)], []] if hops == "level" else [[], [(15.0, 10.0)]]
    assert crossings(lines) == expected
    assert crossings(lines[::-1]) == expected[::-1]


def test_a_hop_in_an_upright_line_goes_round_the_crossing_on_the_left() -> None:
    found = board(Line(LEVEL, None, "P", False, "rail"), Line(UPRIGHT, None, "N", False, "run"))
    rail, run = found.hopped(2)
    assert rail.points == LEVEL
    assert run.points[0] == UPRIGHT[0] and run.points[-1] == UPRIGHT[1]
    assert min(x for x, _ in run.points) == 13
    assert all(8 <= y <= 12 for _, y in run.points[1:-1])


def test_no_line_hops_where_one_line_ends_on_the_other_or_the_hop_has_no_room() -> None:
    tee = [Line(LEVEL, None, "P", False), Line(((15.0, 10.0), (15.0, 20.0)), None, "P", False)]
    assert crossings(tee) == [[], []]
    near = [Line(LEVEL, None, "P", False), Line(((1.0, 0.0), (1.0, 20.0)), None, "N", False)]
    assert crossings(near) == [[(1.0, 10.0)], []]
    assert crossings(near, 2) == [[], []]
