"""Find the x of each thing on a sheet from the constraints between them (`Graph`).

The layout makes a variable for each x that it must find: a column of
symbols, a channel of upright lines, the place where a name starts a line.
It then states each rule as a constraint: a variable is at least what a
function of other variables returns, or at most that. Every constraint has
a reason, a short text that says which rule it states.

`Graph.solve()` orders the variables so that each comes after the variables
that its constraints read. A variable with no "at most" constraint gets the
largest value that any of its constraints asks for, so it stands as far left
as its constraints allow. A variable with an "at most" constraint hangs from
it: it stands as far right as those constraints allow. When the constraints
form a loop, no such order exists, and `solve()` raises `Cycle`.

A variable can snap to a grid. The snap moves a value only the way that its
constraints allow: right onto the next line of the grid for a variable that
stands as far left as it can, and left for a variable that hangs. So every
constraint holds for the values that `solve()` returns. When no line of the
grid is between what a variable's two kinds of constraint ask for,
`solve()` raises `NoPlace`. `align()` makes two variables one, so that they
get one value from the constraints of both.

This module knows nothing about a sheet. It has no sizes and reads no part
of the built project.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass


class Cycle(AssertionError):
    """Raised by `Graph.solve` when the constraints form a loop.

    The message names each constraint of the loop with its reason. A loop is
    a bug in the code that made the constraints, not a mistake in a drawing
    file.
    """


class NoPlace(AssertionError):
    """Raised by `Graph.solve` when a variable has no value that all its constraints allow.

    The message names the variable and the two constraints that leave no
    value, or no line of the variable's grid, between them. Like a loop, it
    is a bug in the code that made the constraints.
    """


@dataclass(frozen=True)
class Constraint:
    """Variable `var` is at least `rule(*values)`, where *values* are the values of `preds`.

    With `most`, the variable is at most that.
    """

    var: int
    preds: tuple[int, ...]
    rule: Callable[..., float]
    reason: str
    most: bool = False


class Graph:
    """Variables and the constraints between them. A variable is the int that `var()` returns."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.snaps: list[float | None] = []
        self.constraints: list[Constraint] = []
        # The variable that each variable is aligned with, or itself.
        self.same: list[int] = []

    def var(self, name: str, snap: float | None = None) -> int:
        """Make a variable and return it.

        *name* says what the variable places, for the message of `Cycle`.
        *snap* is the pitch of the grid that the value moves onto, or None
        for a value that stays where its constraints put it.
        """
        self.names.append(name)
        self.snaps.append(snap)
        self.same.append(len(self.same))
        return len(self.names) - 1

    def at_least(self, var: int, x: float, reason: str) -> None:
        """Constrain *var* to be at least *x*."""
        self.constraints.append(Constraint(var, (), lambda: x, reason))

    def after(self, var: int, pred: int, gap: float, reason: str) -> None:
        """Constrain *var* to be at least *gap* right of *pred*."""
        self.constraints.append(Constraint(var, (pred,), lambda x: x + gap, reason))

    def rule(self, var: int, preds: Sequence[int], rule: Callable[..., float], reason: str) -> None:
        """Constrain *var* to be at least `rule(*values)`, the values of *preds* in order."""
        self.constraints.append(Constraint(var, tuple(preds), rule, reason))

    def at_most(
        self, var: int, preds: Sequence[int], rule: Callable[..., float], reason: str
    ) -> None:
        """Constrain *var* to be at most `rule(*values)`, the values of *preds* in order.

        The variable then hangs from the constraint: it stands as far right
        as its "at most" constraints allow, and its snap moves it left.
        """
        self.constraints.append(Constraint(var, tuple(preds), rule, reason, True))

    def align(self, a: int, b: int) -> None:
        """Make *a* and *b* one variable, which every constraint on either constrains.

        The variable snaps to the grid of *a* or *b* that has the larger pitch.
        """
        a, b = self._root(a), self._root(b)
        if a == b:
            return
        low, high = min(a, b), max(a, b)
        self.same[high] = low
        snaps = [s for s in (self.snaps[a], self.snaps[b]) if s is not None]
        self.snaps[low] = max(snaps) if snaps else None

    def _root(self, var: int) -> int:
        while self.same[var] != var:
            var = self.same[var]
        return var

    def solve(self) -> list[float]:
        """Return the value of each variable, by the variable.

        A variable with no "at most" constraint gets the largest value that
        its constraints ask for, moved right onto its grid. A variable with
        one gets the smallest value that those constraints allow, moved left
        onto its grid. A variable with no constraint is 0. Raise `Cycle`
        when the constraints form a loop, and `NoPlace` when a variable that
        hangs would stand left of what an "at least" constraint asks for.
        """
        n = len(self.names)
        roots = [self._root(v) for v in range(n)]
        into: dict[int, list[Constraint]] = {r: [] for r in set(roots)}
        readers: dict[int, list[int]] = {r: [] for r in into}
        waiting = dict.fromkeys(into, 0)
        for c in self.constraints:
            target = roots[c.var]
            into[target].append(c)
            for pred in {roots[p] for p in c.preds}:
                readers[pred].append(target)
                waiting[target] += 1
        values = [0.0] * n
        ready = sorted(r for r, count in waiting.items() if count == 0)
        done = 0
        while done < len(ready):
            var = ready[done]
            done += 1
            asked = [(c.rule(*(values[roots[p]] for p in c.preds)), c) for c in into[var]]
            values[var] = self._value(var, asked)
            for reader in readers[var]:
                waiting[reader] -= 1
                if waiting[reader] == 0:
                    ready.append(reader)
        if done < len(into):
            raise Cycle(self._loop({r for r, count in waiting.items() if count > 0}, roots, into))
        found = [values[r] for r in roots]
        unmet = self.unmet(found)
        if unmet:
            raise NoPlace("; ".join(unmet))
        return found

    def _value(self, var: int, asked: list[tuple[float, Constraint]]) -> float:
        """Return the value of *var* from what each of its constraints asks for."""
        pitch = self.snaps[var]
        least = max(((x, c) for x, c in asked if not c.most), key=lambda a: a[0], default=None)
        most = min(((x, c) for x, c in asked if c.most), key=lambda a: a[0], default=None)
        if most is None:
            return _snap(least[0] if least is not None else 0.0, pitch)
        value = _snap(most[0], pitch, down=True)
        if least is not None and value < least[0] - _CLOSE:
            grid = "" if pitch is None else f" on a grid of {pitch:g}"
            raise NoPlace(
                f"{self.names[var]} has no place{grid}: at least {least[0]:g}"
                f" ({least[1].reason}), and at most {most[0]:g} ({most[1].reason})"
            )
        return value

    def unmet(self, values: Sequence[float]) -> list[str]:
        """Return a line for each constraint that *values* do not meet, such as the values of `solve()`."""
        found: list[str] = []
        for c in self.constraints:
            x = c.rule(*(values[p] for p in c.preds))
            value = values[c.var]
            if (value > x + _CLOSE) if c.most else (value < x - _CLOSE):
                word = "most" if c.most else "least"
                found.append(f"{self.names[c.var]} is {value:g}, not at {word} {x:g} ({c.reason})")
        return found

    def _loop(self, left: set[int], roots: list[int], into: dict[int, list[Constraint]]) -> str:
        """Return the message that names each constraint of one loop among the variables *left*."""
        var = min(left)
        path: list[tuple[int, Constraint]] = []
        seen: dict[int, int] = {}
        while var not in seen:
            seen[var] = len(path)
            # Every variable that is left reads at least one variable that is left.
            found = next(c for c in into[var] if any(roots[p] in left for p in c.preds))
            path.append((var, found))
            var = next(roots[p] for p in found.preds if roots[p] in left)
        lines = [
            f"{self.names[v]} is placed after {', '.join(self.names[p] for p in c.preds)}"
            f" ({c.reason})"
            for v, c in path[seen[var] :]
        ]
        return "the constraints form a loop: " + "; ".join(lines)


# Two values this close are one value. Sums of sizes differ by rounding errors.
_CLOSE = 1e-6


def _snap(x: float, pitch: float | None, down: bool = False) -> float:
    """Return *x* moved onto the next line of a grid of *pitch*, or *x* when it is on one.

    The value moves right, or left with *down*.
    """
    if pitch is None:
        return x
    steps = round(x / pitch, 9)
    return (math.floor(steps) if down else math.ceil(steps)) * pitch
