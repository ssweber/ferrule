"""Check the sample that the usual run takes of a cross product (`tests/crossed.py`)."""

from __future__ import annotations

import itertools

import pytest
from crossed import HYPOTHESIS, covering, cross, usual


def pairs(sample: list[tuple], k: int, m: int) -> set[tuple]:
    return {(each[k], each[m]) for each in sample}


def test_the_covering_of_two_axes_of_two_and_four_values_has_all_eight_pairs() -> None:
    combinations = list(itertools.product((False, True), (1, 2, 3, 4)))
    assert covering(combinations) == combinations


def test_the_covering_has_each_pair_of_values_of_two_short_axes() -> None:
    axes = ("ab", (1, 2, 3, 4), ("x", "y", "z"), (0.5, 2))
    combinations = list(itertools.product(*axes))
    sample = covering(combinations)
    assert len(sample) < len(combinations)
    for k, m in itertools.combinations(range(len(axes)), 2):
        assert pairs(sample, k, m) == set(itertools.product(axes[k], axes[m]))
    assert covering(combinations) == sample
    assert sample == [each for each in combinations if each in sample]


def test_the_covering_has_each_value_of_a_long_axis_and_pairs_only_the_short_ones() -> None:
    axes = ([f"drawing {n}" for n in range(30)], (False, True), "abcde")
    combinations = list(itertools.product(*axes))
    sample = covering(combinations, long={0})
    assert {each[0] for each in sample} == set(axes[0])
    assert pairs(sample, 1, 2) == set(itertools.product(axes[1], axes[2]))
    assert len(sample) == 30


def test_the_covering_has_each_pair_that_a_product_with_gaps_holds() -> None:
    gaps = {("b", 2), ("c", 3)}
    combinations = [each for each in itertools.product("abc", (1, 2, 3)) if each not in gaps]
    assert covering(combinations) == combinations


def test_cross_marks_each_combination_that_the_sample_leaves_out() -> None:
    cases = cross({"a": 1, "b": 2, "c": 3}, {"level": False, "upright": True})
    assert [case.id for case in cases] == [
        "a-level",
        "a-upright",
        "b-level",
        "b-upright",
        "c-level",
        "c-upright",
    ]
    taken = [case.values for case in cases if usual(case)]
    assert {v[0] for v in taken} == {1, 2, 3}
    assert {v[1] for v in taken} == {False, True}
    assert len(taken) == 3


def test_cross_takes_each_pair_of_values_of_two_short_axes() -> None:
    drawings = {f"d{n}": n for n in range(12)}
    ways = {"level": False, "upright": True}
    texts = {"default": "", "split": "s", "right": "r", "both": "sr"}
    taken = [case.values for case in cross(drawings, ways, texts) if usual(case)]
    assert {v[0] for v in taken} == set(drawings.values())
    assert {(v[1], v[2]) for v in taken} == set(itertools.product(ways.values(), texts.values()))
    assert len(taken) == 12


def test_cross_keeps_the_marks_of_a_value_and_samples_only_the_usual_values() -> None:
    xfail = pytest.mark.xfail(strict=True)
    axis = [
        pytest.param(1, id="one"),
        pytest.param(2, id="two", marks=xfail),
        pytest.param(3, id="three", marks=HYPOTHESIS),
    ]
    cases = cross(axis, {"x": "x", "y": "y"})
    for case in cases:
        if case.values[0] == 2:
            assert xfail.mark in [getattr(mark, "mark", mark) for mark in case.marks]
        if case.values[0] == 3:
            assert not usual(case)
    taken = [case.values for case in cases if usual(case)]
    assert {v[0] for v in taken} == {1, 2}
    assert {v[1] for v in taken} == {"x", "y"}
