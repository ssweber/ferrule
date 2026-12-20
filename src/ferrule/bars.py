"""The jumper bars that a bank needs, in the sizes that the part of its terminals lists.

This module sizes the bars that the BOM orders. They cover every terminal
of the declared bank, spares too. The bars of the build,
which the pages draw, stop at the last used terminal.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Bar:
    """One jumper bar of a bank: its part number, its number of poles, and the poles that it joins.

    `joins` is less than `poles` when the bar is cut to fit, as a 10-pole
    bar cut to join 7 terminals.
    """

    part: str
    poles: int
    joins: int

    @property
    def cut(self) -> bool:
        """Say whether the bar is cut to join fewer terminals than it has poles."""
        return self.joins < self.poles


def bars(terminals: int, jumpers: Sequence[tuple[int, str]]) -> list[Bar]:
    """Return the bars that join *terminals* terminals, from the *jumpers* that the part lists.

    *jumpers* lists each bar as its number of poles and its part number. A
    bank that one bar fits takes the bar of its size. When no bar has that
    size, it takes the next larger bar, cut to fit. A bank longer than
    the longest bar takes longest bars first. Each bar after the first
    starts on the last terminal of the bar before it, so that the two bars
    join. That is wrong: two bars never join in the shop, and a comb in the
    screw clamps spans the seam (issue #212).
    A bank of one terminal, or a part that lists no bars, takes none.
    """
    if terminals < 2 or not jumpers:
        return []
    by_poles = dict(jumpers)
    longest = max(by_poles)
    found: list[Bar] = []
    left = terminals
    while left > longest:
        found.append(Bar(by_poles[longest], longest, longest))
        left -= longest - 1
    poles = min(p for p in by_poles if p >= left)
    found.append(Bar(by_poles[poles], poles, left))
    return found
