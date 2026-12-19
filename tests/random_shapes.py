"""A Hypothesis strategy that composes drawings from the grammar.

`tests/test_shapes.py` lists a fixed product of shapes. `drawings()` nests
what the product never does: an `Or` in an `Or`, a name inside a header, a
row in a row, a power block in a row, a part of another line count. A
block or a header can start at the name of a row that it stands in, or at
its rail, under other rows and blocks. It also
varies the texts that stand right of an end column: a long `as` name, a
motor's description, and the name of a second earth rail at an earth mark.
A few rows are too long for the sheet. A header can name the contact of a
relay that an earlier row loads, so the sheet prints a reference under the
coil and under the contact.
Many of its drawings have error findings. The grid must still draw them,
and their pages must check clean.

Hypothesis makes each choice of the grammar, so it can shrink a drawing
that fails. Each choice lists the plainest option first: a part before an
`Or`, a load before a row, one item before three.
"""

from __future__ import annotations

import collections
import re
from collections.abc import Sequence
from typing import TypeVar

from hypothesis import strategies as st

T = TypeVar("T")

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail("P"), Rail("Q"), Rail("N1"), Rail("N2"), Rail("N3")
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
"""
# The second earth rail of a drawing that has two. Each earth mark then names its rail.
SECOND_EARTH = 'EARTH2 = Rail("EARTH2", earth=True)\n'

DECLARATIONS = {
    "LS": 'LimitSwitch("{tag}")',
    "CB": 'Breaker("{tag}", poles=3)',
    "R": 'ControlRelay("{tag}").spare("contact")',
    "MTR": 'Motor("{tag}"{description}).pin(Earth, {earth})',
}
# What a motor's declaration states as its description. The sheet prints it right of the motor.
DESCRIPTIONS = ("", "", ', "Rotate"', ', "BlowerMotorDrive"')
# What a row adds to the name that its `as` gives. The sheet prints the name right of an arrow.
LONGER = ("", "", "", "_LATCHED", "_CALL_FOR_HEAT")


class _Drawn:
    """Makes the choices of a drawing by asking Hypothesis for each."""

    def __init__(self, draw: st.DrawFn) -> None:
        self.draw = draw

    def random(self) -> float:
        """Return a number from 0 up to 1, in steps of 0.01."""
        return self.draw(st.integers(0, 99)) / 100

    def choice(self, options: Sequence[T]) -> T:
        """Return one of *options*."""
        return self.draw(st.sampled_from(options))


@st.composite
def drawings(draw: st.DrawFn) -> str:
    """Return the text of a drawing file that the grammar makes."""
    return _Drawing(_Drawn(draw)).text()


# An `Or` with the name of a point in it, such as "Or(LS1, X2)".
_NAME_IN_AN_OR = re.compile(r"Or\(.*\b[XTZ]\d")


class _Drawing:
    """One drawing in the making: its declarations, and the blocks before and after the main one."""

    def __init__(self, rng: _Drawn) -> None:
        self.rng = rng
        self.count: dict[str, int] = collections.Counter()
        self.declared: list[str] = []
        # The names that a block before the main one makes: of one line, and of three.
        self.names: dict[int, list[str]] = {1: [], 3: []}
        self.before: list[str] = []
        self.after: list[str] = []
        self.as_names = 0
        # The rows around the line being made, outermost first: the lines of each, its name or
        # None, and its header.
        self.around: list[tuple[int, str | None, str]] = []
        self.terminals = 0
        # The relays whose contact no row uses yet, and the index of each declaration by tag.
        self.free: list[str] = []
        self.at: dict[str, int] = {}
        self.second_earth = rng.choice((False, False, False, False, True))

    def new(self, kind: str) -> str:
        """Declare a new device of *kind* and return its tag."""
        self.count[kind] += 1
        tag = f"{kind}{self.count[kind]}"
        description, earth = "", "PE"
        if kind == "MTR":
            description = self.rng.choice(DESCRIPTIONS)
            if self.second_earth:
                earth = self.rng.choice(("PE", "EARTH2"))
        made = DECLARATIONS[kind].format(tag=tag, description=description, earth=earth)
        self.at[tag] = len(self.declared)
        self.declared.append(f"    {tag} = {made}")
        if kind == "R":
            self.free.append(tag)
        return tag

    def contact(self) -> str:
        """Return the contact of a relay that an earlier row loads, and declare it as used."""
        tag = self.rng.choice(self.free)
        self.free.remove(tag)
        self.declared[self.at[tag]] = f'    {tag} = ControlRelay("{tag}")'
        return f"{tag}.contact"

    def name(self, n: int) -> str:
        """Return a name of *n* lines that a row around the header or a block before the main one makes."""
        # The page of a long name in an `Or` in an `Or` is known to be wrong
        # (`LONG_NAME_IN_NESTED_ORS` in `test_shapes.py`).
        around = [each for each in self.outer(n, header=True) if "_" not in each]
        if around and self.rng.random() < 0.4:
            return self.rng.choice(around)
        pool = self.names[n]
        if pool and self.rng.random() < 0.4:
            return self.rng.choice(pool)
        if n == 1:
            tag = f"X{len(pool) + 1}"
            row = f"with wire({self.new('LS')}) as {tag}: load({self.new('R')})"
            self.before.append(f"    with power(P, ret=N1):\n        {row}\n")
        else:
            tag = f"T{len(pool) + 1}"
            row = f"with wire({self.new('CB')}) as {tag}: ..."
            self.before.append(f"    with power(L1, L2, L3):\n        {row}\n")
        pool.append(tag)
        return tag

    def outer(self, n: int, header: bool = False) -> list[str]:
        """Return the names of *n* lines of the rows around the line being made.

        Two kinds of page are known to be wrong (`THROUGH_A_PART` in
        `test_grid.py`), and both need a row with a terminal in its header.
        So leave out the name of such a row for a *header*, and for a block
        when an `Or` between the two has a name in it.
        """
        found: list[str] = []
        for i, (lines, name, items) in enumerate(self.around):
            between = [each for _, _, each in self.around[i + 1 :]]
            wrong = header or any(_NAME_IN_AN_OR.search(each) for each in between)
            if name and lines == n and not ("TB[" in items and wrong):
                found.append(name)
        return found

    def strip(self, n: int) -> str:
        """Return the next *n* terminals of the strip, as a row writes them."""
        first = self.terminals + 1
        self.terminals += n
        return "TB[" + ", ".join(str(first + k) for k in range(n)) + "]"

    def item(self, n: int, depth: int) -> str:
        """Return an item of a header: a part, terminals, a name or an `Or`."""
        roll = self.rng.random()
        if n == 1 and self.free and roll < 0.1:
            return self.contact()
        if roll < 0.45 or depth <= 0:
            return self.new("LS" if n == 1 else "CB")
        if roll < 0.55:
            return self.strip(n)
        if roll < 0.62:
            return self.name(n)
        if roll < 0.65:
            # A part of another line count, which the build reports as `line-count`.
            return self.new("CB" if n == 1 else "LS")
        count = self.rng.choice((2, 2, 3))
        return "Or(" + ", ".join(self.branch(n, depth - 1) for _ in range(count)) + ")"

    def branch(self, n: int, depth: int) -> str:
        """Return a branch of an `Or`: a name, an `And`, or an item."""
        roll = self.rng.random()
        if roll < 0.2:
            return self.name(n)
        if roll < 0.35:
            return f"And({self.name(n)}, {self.item(n, depth)})"
        if roll < 0.55:
            return f"And({self.item(n, depth)}, {self.item(n, depth)})"
        return self.item(n, depth)

    def load(self, n: int) -> str:
        return f"load({self.new('R' if n == 1 else 'MTR')})"

    def body(self, n: int, depth: int, indent: str, name: str | None) -> list[str]:
        """Return the lines of a body: loads, rows, and power blocks from *name* or from rails."""
        out: list[str] = []
        for _ in range(self.rng.choice((1, 1, 2, 2, 3))):
            roll = self.rng.random()
            outer = [each for each in self.outer(n) if each != name]
            if outer and roll >= 0.9:
                # A block from the name of a row further out, whose line the rows between leave.
                out.append(f"{indent}with power({self.rng.choice(outer)}): {self.load(n)}")
            elif 0.87 <= roll < 0.9:
                # A block from a rail, which can be the rail of a block around it.
                out.append(f"{indent}with power({'P' if n == 1 else 'L1, L2, L3'}): {self.load(n)}")
            elif roll < 0.45 or depth <= 0:
                out.append(f"{indent}{self.load(n)}")
            elif n == 1 and 0.8 <= roll < 0.85:
                # A block of three lines inside a row of one, from rails or from a name. Its
                # motor ends beside the right rail of the block around it.
                start = self.rng.choice(("L1, L2, L3", "L1, L2, L3", "")) or self.name(3)
                out.append(f"{indent}with power({start}): {self.load(3)}")
            elif roll < 0.85 or name is None:
                out += self.row(n, depth - 1, indent)
            else:
                ret = self.rng.choice(("", "", ", ret=N2", ", ret=N1")) if n == 1 else ""
                out.append(f"{indent}with power({name}{ret}):")
                out += self.body(n, depth - 1, indent + "    ", None)
        return out

    def row(self, n: int, depth: int, indent: str) -> list[str]:
        """Return the lines of a row. A row with a name is used by a power block."""
        ret = ", ret=N1" if n == 1 else ""
        roll = self.rng.random()
        if n == 1 and roll >= 0.97:
            # A row too long for the sheet. Its right rail stands past the frame.
            header = ", ".join(self.new("LS") for _ in range(20))
        else:
            header = ", ".join(self.item(n, 2) for _ in range(self.rng.choice((1, 1, 2, 3))))
        name = None
        if roll < 0.4:
            self.as_names += 1
            name = f"Z{self.as_names}{self.rng.choice(LONGER)}"
        if name and roll < 0.12:
            self.after.append(f"    with power({name}{ret}): {self.load(n)}\n")
            return [f"{indent}with wire({header}) as {name}: ..."]
        out = [f"{indent}with wire({header})" + (f" as {name}:" if name else ":")]
        outer = len(self.around)
        self.around.append((n, name, header))
        body = self.body(n, depth, indent + "    ", name)
        del self.around[outer:]
        if name and not any(re.search(rf"\b{name}\b", line) for line in body):
            self.after.append(f"    with power({name}{ret}): {self.load(n)}\n")
        return out + body

    def text(self) -> str:
        n = self.rng.choice((1, 1, 3))
        if self.rng.random() < 0.7:
            start = "P" if n == 1 else "L1, L2, L3"
        else:
            start = self.name(n)
        ret = self.rng.choice((", ret=N1", ", ret=N1", "")) if n == 1 else ""
        lines = [f"    with power({start}{ret}):", *self.body(n, 3, "        ", None)]
        if self.rng.random() < 0.3:
            lines += [f"    with power({start}{ret}):", *self.body(n, 2, "        ", None)]
        text = HEAD + (SECOND_EARTH if self.second_earth else "")
        text += 'with Location("Main"):\n' + "\n".join(self.declared) + "\n"
        if self.terminals:
            text += f'    TB = Strip("TB", T=Terminals({self.terminals}, wires=4))\n'
        text += 'with Sheet("S"):\n' + "".join(self.before) + "\n".join(lines) + "\n"
        return text + "".join(self.after)
