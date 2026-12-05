"""The lines of a ladder sheet, and the shorts that a board refuses (`ferrule.board`)."""

from __future__ import annotations

import pytest

from ferrule.board import Board, Line, Short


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
