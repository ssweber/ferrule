"""The constraint graph that the layout finds each x from (`graph.py`)."""

from __future__ import annotations

import pytest

from ferrule.graph import Cycle, Graph


def test_a_variable_with_no_constraint_is_zero() -> None:
    g = Graph()
    a = g.var("a")
    assert g.solve() == [0.0]
    assert a == 0


def test_a_variable_takes_the_largest_value_that_its_constraints_ask_for() -> None:
    g = Graph()
    a, b, c = g.var("a"), g.var("b"), g.var("c")
    g.at_least(a, 10, "starts here")
    g.at_least(b, 4, "starts here")
    g.after(c, a, 5, "right of a")
    g.after(c, b, 30, "right of b")
    assert g.solve() == [10, 4, 34]


def test_the_order_of_the_constraints_does_not_change_the_values() -> None:
    def solve(order: list[int]) -> list[float]:
        g = Graph()
        a, b, c, d = (g.var(name) for name in "abcd")
        made = [
            lambda: g.at_least(a, 7, "starts here"),
            lambda: g.after(b, a, 3, "right of a"),
            lambda: g.after(c, b, 3, "right of b"),
            lambda: g.rule(d, [a, c], lambda x, y: max(x, y) + 1, "right of both"),
        ]
        for i in order:
            made[i]()
        return g.solve()

    assert solve([0, 1, 2, 3]) == solve([3, 2, 1, 0]) == [7, 10, 13, 14]


def test_a_rule_reads_the_values_of_its_variables_in_order() -> None:
    g = Graph()
    a, b, c = g.var("a"), g.var("b"), g.var("c")
    g.at_least(a, 2, "starts here")
    g.at_least(b, 3, "starts here")
    g.rule(c, [b, a], lambda x, y: 10 * x + y, "ten times b, and a")
    assert g.solve()[c] == 32


def test_a_variable_snaps_right_onto_its_grid() -> None:
    g = Graph()
    a, b, c = g.var("a", 4), g.var("b", 4), g.var("c")
    g.at_least(a, 9, "starts here")
    g.at_least(b, 12, "starts here")
    g.after(c, a, 1, "right of a")
    # 9 moves right to 12, 12 stays, and c reads the value that a snapped to.
    assert g.solve() == [12, 12, 13]


def test_a_value_a_rounding_error_past_a_grid_line_stays_on_it() -> None:
    g = Graph()
    a = g.var("a", 2)
    g.at_least(a, 0.1 + 0.2 + 5.7, "starts here")
    assert g.solve() == [6]


def test_two_aligned_variables_get_one_value_from_the_constraints_of_both() -> None:
    g = Graph()
    a, b, c, d = g.var("a"), g.var("b", 4), g.var("c"), g.var("d")
    g.at_least(a, 5, "starts here")
    g.at_least(b, 9, "starts here")
    g.after(c, a, 1, "right of a")
    g.align(a, b)
    g.align(b, a)
    values = g.solve()
    # The one variable snaps to the grid of b.
    assert values[a] == values[b] == 12
    assert values[c] == 13
    assert values[d] == 0


def test_a_loop_raises_cycle_and_names_each_constraint_with_its_reason() -> None:
    g = Graph()
    a, b, c, d = g.var("the split"), g.var("the name"), g.var("the join"), g.var("the end")
    g.at_least(a, 1, "starts here")
    g.after(b, a, 1, "clear of the split")
    g.after(c, b, 1, "right of every branch")
    g.after(b, c, 1, "past the drops")
    g.after(d, c, 1, "a lead past the join")
    with pytest.raises(Cycle) as raised:
        g.solve()
    assert str(raised.value) == (
        "the constraints form a loop: the name is placed after the join (past the drops);"
        " the join is placed after the name (right of every branch)"
    )


def test_a_variable_that_reads_itself_is_a_loop() -> None:
    g = Graph()
    a = g.var("the rail")
    g.after(a, a, 1, "right of itself")
    with pytest.raises(Cycle, match="the rail is placed after the rail \\(right of itself\\)"):
        g.solve()


def test_aligning_a_variable_with_one_that_it_stands_right_of_is_a_loop() -> None:
    g = Graph()
    a, b = g.var("a"), g.var("b")
    g.after(b, a, 1, "right of a")
    g.align(a, b)
    with pytest.raises(Cycle):
        g.solve()
