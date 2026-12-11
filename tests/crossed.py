"""Sample the cross product of the cases of a test for the usual run.

A test that runs on each combination of several lists of values (each list
is an axis) runs on a sample of the combinations in the usual run, `make
test`. The sample has every pair of values of two short axes. A long axis,
such as a list of drawings, is not paired, and the sample has each of its
values at least once. The sample is the same on every run. `make
test-hypothesis` runs every combination that the sample leaves out.
"""

from __future__ import annotations

import itertools
from collections.abc import Collection, Hashable, Mapping, Sequence
from typing import Any, Protocol, TypeVar

import pytest

HYPOTHESIS = pytest.mark.hypothesis

T = TypeVar("T", bound=Sequence[Hashable])


class Mark(Protocol):
    @property
    def name(self) -> str: ...


class Case(Protocol):
    """A test case that `pytest.param()` returns."""

    @property
    def values(self) -> Sequence[object]: ...
    @property
    def marks(self) -> Collection[Mark]: ...
    @property
    def id(self) -> object: ...


Axis = Mapping[str, Any] | Sequence[Case]
"""The values of an axis: a dict from the id of each value to the value, or a list of cases."""


def usual(case: Case) -> bool:
    """Say whether the usual run takes *case*, which has no `hypothesis` mark."""
    return all(mark.name != "hypothesis" for mark in case.marks)


def covering(combinations: Sequence[T], long: Collection[int] = ()) -> list[T]:
    """Return a sample of *combinations*, in their order, for the usual run.

    Each combination is a tuple with one value of each axis. *long* lists
    the place of each long axis in the tuple. The sample has each value of
    each axis at least once. It also has each pair of values of two axes
    that *long* does not list, when *combinations* has that pair.

    The sample is picked greedily. Each step takes the first combination
    that adds the most values and pairs that the sample still lacks.
    """
    wanted = [_wanted(each, long) for each in combinations]
    lacking = {item for items in wanted for item in items}
    picked: set[int] = set()
    best = max((len(items) for items in wanted), default=0)
    start = 0
    while lacking:
        # No combination adds more than it did at an earlier step. So the first one that
        # adds as much as the best of the last step is the best of this step, and no
        # combination before the last pick adds that much.
        gains = ((i, sum(item in lacking for item in wanted[i])) for i in range(start, len(wanted)))
        found = next(((i, gain) for i, gain in gains if gain == best), None)
        if found is None:
            best -= 1
            start = 0
            continue
        i, _ = found
        picked.add(i)
        lacking.difference_update(wanted[i])
        start = i + 1
    return [each for i, each in enumerate(combinations) if i in picked]


def _wanted(combination: Sequence[Hashable], long: Collection[int]) -> set[tuple[Hashable, ...]]:
    singles = {(k, value) for k, value in enumerate(combination)}
    short = [(k, value) for k, value in enumerate(combination) if k not in long]
    return singles | {(*a, *b) for a, b in itertools.combinations(short, 2)}


def cross(cases: Axis, *axes: Axis) -> list[Any]:
    """Return a case for each combination of a value of *cases* and a value of each of *axes*.

    *cases* is the long axis, and *axes* are short. The usual run takes the
    combinations that `covering()` picks from the values that the usual run
    takes from each axis. So it takes each such value of *cases*, and each
    pair of such values of two of *axes*. Every other combination has the
    `hypothesis` mark. A case keeps the marks of each of its values.
    """
    lists = [_cases(axis) for axis in (cases, *axes)]
    usual_ones = [[i for i, case in enumerate(found) if usual(case)] for found in lists]
    tails = list(itertools.product(*usual_ones[1:]))
    assert tails, "each axis needs a value that the usual run takes"
    # Each value of *cases* tries the values of *axes* from its own place in the list, so
    # that the sample does not take most values of *cases* with the first value of each axis.
    candidates = [
        (i, *tail)
        for f, i in enumerate(usual_ones[0])
        for tail in tails[f % len(tails) :] + tails[: f % len(tails)]
    ]
    sample = set(covering(candidates, long={0}))
    found = []
    for picked in itertools.product(*(range(len(each)) for each in lists)):
        parts = [lists[k][i] for k, i in enumerate(picked)]
        marks: list[Any] = [m for part in parts for m in part.marks if m.name != "hypothesis"]
        if picked not in sample:
            marks.append(HYPOTHESIS)
        found.append(
            pytest.param(
                *(value for part in parts for value in part.values),
                id="-".join(str(part.id) for part in parts),
                marks=marks,
            )
        )
    return found


def _cases(axis: Axis) -> list[Case]:
    if isinstance(axis, Mapping):
        return [pytest.param(value, id=key) for key, value in axis.items()]
    return list(axis)
