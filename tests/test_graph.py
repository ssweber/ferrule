"""The constraint graph that the layout finds each x from (`graph.py`)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ferrule.graph import Cycle, Graph, NoPlace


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


def test_a_variable_with_an_at_most_constraint_hangs_from_it_and_snaps_left() -> None:
    g = Graph()
    rail, row, column = g.var("the rail"), g.var("the row", 6), g.var("the column", 6)
    g.at_least(rail, 100, "the zone line")
    g.at_least(row, 20, "a lead past the rail")
    g.after(column, row, 0, "not left of its row")
    g.at_most(column, [rail], lambda x: x - 15, "clear of the rail")
    values = g.solve()
    # 85 is off the grid. 90 would be 10 from the rail, so the column moves left to 84.
    assert values == [100, 24, 84]
    assert g.unmet(values) == []
    assert g.unmet([100, 24, 90]) == ["the column is 90, not at most 85 (clear of the rail)"]


def test_a_variable_that_hangs_takes_the_smallest_of_its_at_most_constraints() -> None:
    g = Graph()
    a, b, c = g.var("a"), g.var("b"), g.var("c")
    g.at_least(a, 50, "starts here")
    g.at_least(b, 40, "starts here")
    g.at_most(c, [a], lambda x: x - 1, "left of a")
    g.at_most(c, [b], lambda x: x - 1, "left of b")
    assert g.solve() == [50, 40, 39]


def test_no_grid_line_between_at_least_and_at_most_raises_no_place() -> None:
    g = Graph()
    rail, column = g.var("the rail"), g.var("the column", 6)
    g.at_least(rail, 100, "the zone line")
    g.at_least(column, 86, "a lead past its row")
    g.at_most(column, [rail], lambda x: x - 11, "clear of the rail")
    with pytest.raises(NoPlace) as raised:
        g.solve()
    assert str(raised.value) == (
        "the column has no place on a grid of 6: at least 86 (a lead past its row),"
        " and at most 89 (clear of the rail)"
    )


def test_a_variable_that_reads_one_that_hangs_reads_its_snapped_value() -> None:
    g = Graph()
    a, b, c = g.var("a"), g.var("b", 4), g.var("c")
    g.at_least(a, 31, "starts here")
    g.at_most(b, [a], lambda x: x, "not right of a")
    g.after(c, b, 1, "right of b")
    assert g.solve() == [31, 28, 29]


# One constraint of a composed graph: whether it is "at most", the variable that it reads
# (an earlier one, or None for a fixed value), and the gap or the value.
_PARTS = st.tuples(st.booleans(), st.integers(0, 30), st.integers(-40, 40).map(lambda n: n / 4))


_GRAPHS = st.lists(
    st.tuples(st.sampled_from((None, 2, 6)), st.lists(_PARTS, max_size=4)),
    min_size=1,
    max_size=12,
)


def test_every_constraint_holds_for_the_values_that_solve_returns() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test. The graphs are the same on every run.
    solved = 0

    @settings(max_examples=300, derandomize=True, database=None, deadline=None)
    @given(_GRAPHS)
    def run(made: list[tuple[int | None, list[tuple[bool, int, float]]]]) -> None:
        nonlocal solved
        solved += _holds(made)

    run()
    # The rest have a variable with no place, which `solve()` reports.
    assert solved > 50


def _holds(made: list[tuple[int | None, list[tuple[bool, int, float]]]]) -> bool:
    """Solve the graph that *made* describes and check each constraint. Say whether it has a solution."""
    g = Graph()
    stated: list[tuple[int, bool, int | None, float]] = []
    for snap, parts in made:
        var = g.var(f"v{len(g.names)}", snap)
        for most, reads, gap in parts:
            pred = reads % var if var else None
            stated.append((var, most, pred, gap))
            preds = [] if pred is None else [pred]
            if most:
                g.at_most(var, preds, lambda *xs, gap=gap: sum(xs) + gap, "at most")
            else:
                g.rule(var, preds, lambda *xs, gap=gap: sum(xs) + gap, "at least")
    try:
        values = g.solve()
    except NoPlace as e:
        assert "has no place" in str(e)
        return False
    for (snap, _), value in zip(made, values, strict=True):
        if snap is not None:
            assert value % snap == 0
    for var, most, pred, gap in stated:
        bound = (0.0 if pred is None else values[pred]) + gap
        assert values[var] <= bound if most else values[var] >= bound, (var, most, pred, gap)
    return True
