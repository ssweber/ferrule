"""A Hypothesis strategy that composes drawings from the grammar.

`tests/test_shapes.py` lists a fixed product of shapes. `drawings()` nests
what the product never does: an `Or` in an `Or`, a name inside a header, a
row in a row, a power block in a row, a part of another line count. A
block or a header can start at the name of a row that it stands in, or at
its rail, under other rows and blocks. A block can start at a pin of a
switch around it, and the main block at the output of a supply. Such
blocks nest in each other. The grammar also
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

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
"""
# The output that the main block of some drawings starts at, and the block that feeds its supply.
SUPPLY = '    PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE)'
OUTPUTS = 'DC, DC0 = PWS1.pos("24vdc"), PWS1.neg("0vdc")\n'
SUPPLY_FED = "    with power(L1, L2, L3): load(PWS1)\n"
# The second earth rail of a drawing that has two. Each earth mark then names its rail.
SECOND_EARTH = 'EARTH2 = Rail.earth("EARTH2")\n'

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


@st.composite
def nestings(draw: st.DrawFn) -> str:
    """Return the text of a small drawing whose rows and blocks nest on few points.

    `drawings()` seldom nests several blocks on one point, with terminals
    and names between them. Each row here starts with a terminal, a switch
    or an `Or`, whose branches can start at a name. Each block starts from
    the rail, from a name of a row around it, or from a pin that a row
    around it draws. A row can take the name of another row, around it or
    before it. As in Python, the name then means the last row that took it.
    """
    return _Nesting(_Drawn(draw)).text()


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
        # What the main block of one line starts from: the rail P, or the output of a supply.
        self.source = "P"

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
        around = [each for each in self.outer(n) if "_" not in each]
        if around and self.rng.random() < 0.4:
            return self.rng.choice(around)
        pool = self.names[n]
        if pool and self.rng.random() < 0.4:
            return self.rng.choice(pool)
        if n == 1:
            tag = f"X{len(pool) + 1}"
            row = f"with wire({self.new('LS')}.no) as {tag}: load({self.new('R')})"
            self.before.append(f"    with power(P, ret=N1):\n        {row}\n")
        else:
            tag = f"T{len(pool) + 1}"
            row = f"with wire({self.new('CB')}) as {tag}: ..."
            self.before.append(f"    with power(L1, L2, L3):\n        {row}\n")
        pool.append(tag)
        return tag

    def outer(self, n: int) -> list[str]:
        """Return the names of *n* lines of the rows around the line being made."""
        return [name for lines, name, _ in self.around if name and lines == n]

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
            return f"{self.new('LS')}.no" if n == 1 else self.new("CB")
        if roll < 0.55:
            return self.strip(n)
        if roll < 0.62:
            return self.name(n)
        if roll < 0.65:
            # A part of another line count, which the build reports as `line-count`.
            return self.new("CB") if n == 1 else f"{self.new('LS')}.no"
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
                out += self.block(self.rng.choice(outer), n, depth, indent)
            elif 0.87 <= roll < 0.9:
                # A block from a rail, which can be the rail of a block around it.
                out += self.block(self.source if n == 1 else "L1, L2, L3", n, depth, indent)
            elif n == 1 and 0.85 <= roll < 0.87 and (pins := self.pins()):
                # A block from a pin that a row around the line draws.
                out += self.block(self.rng.choice(pins), n, depth, indent)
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

    def pins(self) -> list[str]:
        """Return the pins that the line leaves the switches of the rows around it at."""
        return [
            f'{tag}["14"]'
            for lines, _, items in self.around
            for tag in re.findall(r"\bLS\d+", items)
            if lines == 1
        ]

    def block(self, start: str, n: int, depth: int, indent: str) -> list[str]:
        """Return the lines of a block from *start* with a load, or with a body of its own."""
        if depth <= 0 or self.rng.random() < 0.6:
            return [f"{indent}with power({start}): {self.load(n)}"]
        body = self.body(n, depth - 1, indent + "    ", None)
        return [f"{indent}with power({start}):", *body]

    def row(self, n: int, depth: int, indent: str) -> list[str]:
        """Return the lines of a row. A row with a name is used by a power block."""
        ret = ", ret=N1" if n == 1 else ""
        roll = self.rng.random()
        if n == 1 and roll >= 0.97:
            # A row too long for the sheet. Its right rail stands past the frame.
            header = ", ".join(f"{self.new('LS')}.no" for _ in range(20))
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
        roll = self.rng.random()
        if roll < 0.7:
            start = "P" if n == 1 else "L1, L2, L3"
        elif n == 1 and roll < 0.8:
            start = self.source = "DC"
            self.declared.append(SUPPLY)
            self.before.append(SUPPLY_FED)
        else:
            start = self.name(n)
        rail = "DC0" if self.source == "DC" else "N1"
        ret = self.rng.choice((f", ret={rail}", f", ret={rail}", "")) if n == 1 else ""
        lines = [f"    with power({start}{ret}):", *self.body(n, 3, "        ", None)]
        if self.rng.random() < 0.3:
            lines += [f"    with power({start}{ret}):", *self.body(n, 2, "        ", None)]
        text = HEAD + (SECOND_EARTH if self.second_earth else "")
        text += 'with Location("Main"):\n' + "\n".join(self.declared) + "\n"
        if self.terminals:
            text += f'    TB = Strip("TB", T=Terminals({self.terminals}, wires=4))\n'
        if self.source == "DC":
            text += OUTPUTS
        text += 'with Sheet("S"):\n' + "".join(self.before) + "\n".join(lines) + "\n"
        return text + "".join(self.after)


class _Nesting:
    """One drawing of `nestings()` in the making."""

    def __init__(self, rng: _Drawn) -> None:
        self.rng = rng
        self.lines = rng.choice((1, 1, 1, 3))
        self.rail = "P" if self.lines == 1 else "L1, L2, L3"
        self.switches = self.loads = self.terminals = self.names = 0
        # The names and the pins that the rows around the line being made give it.
        self.named: list[str] = []
        self.pinned: list[str] = []

    def part(self, terminals: bool) -> str:
        """Return a switch or, with *terminals*, terminals too. Note the pins that the line leaves."""
        if terminals and self.rng.choice((False, True)):
            first = self.terminals + 1
            self.terminals += self.lines
            return f"TB[{', '.join(str(first + k) for k in range(self.lines))}]"
        self.switches += 1
        tag = f"LS{self.switches}" if self.lines == 1 else f"CB{self.switches}"
        outs = ("14",) if self.lines == 1 else ("2", "4", "6")
        self.pinned.append(", ".join(f'{tag}["{pin}"]' for pin in outs))
        return f"{tag}.no" if self.lines == 1 else tag

    def item(self, depth: int, terminals: bool = True) -> str:
        """Return an item of a header: a part, or an `Or` with up to *depth* more in it."""
        if depth > 0 and self.rng.choice((False, False, False, True)):
            count = self.rng.choice((2, 2, 3))
            return f"Or({', '.join(self.branch(depth - 1) for _ in range(count))})"
        return self.part(terminals)

    def branch(self, depth: int) -> str:
        """Return a branch of an `Or`. A terminal stands only beside a switch, or it would bypass the others."""
        kind = self.rng.choice(("switch", "switch", "and", "name"))
        if kind == "name" and self.named:
            name = self.rng.choice(self.named)
            return (
                f"And({name}, {self.item(depth, False)})"
                if self.rng.choice((False, True))
                else name
            )
        first = self.item(depth, False)
        if kind != "and":
            return first
        pair = (first, self.part(True))
        return f"And({', '.join(self.rng.choice((pair, pair[::-1])))})"

    def load(self) -> str:
        self.loads += 1
        return f"load({'R' if self.lines == 1 else 'MTR'}{self.loads})"

    def body(self, depth: int, indent: str) -> list[str]:
        """Return the lines of a body of loads, rows and blocks."""
        out: list[str] = []
        for _ in range(self.rng.choice((1, 2, 2, 3))):
            kind = self.rng.choice(("load", "row", "row", "block", "block")) if depth else "load"
            named, pinned = list(self.named), list(self.pinned)
            if kind == "load":
                out.append(f"{indent}{self.load()}")
                continue
            if kind == "block":
                starts = [self.rail, *self.named, *self.named, *self.pinned]
                out.append(f"{indent}with power({self.rng.choice(starts)}):")
            else:
                items = [self.item(2)]
                if self.rng.choice((False, False, True)):
                    items.append(self.item(1))
                name = ""
                if self.rng.choice((True, False)):
                    if self.names and self.rng.choice((False, False, True)):
                        text = f"X{self.rng.choice(range(1, self.names + 1))}"
                    else:
                        self.names += 1
                        text = f"X{self.names}"
                    if text not in self.named:
                        self.named.append(text)
                    name = f" as {text}"
                out.append(f"{indent}with wire({', '.join(items)}){name}:")
            out += self.body(depth - 1, indent + "    ")
            self.named, self.pinned = named, pinned
        return out

    def text(self) -> str:
        ret = ", ret=N1" if self.lines == 1 else ""
        body = self.body(4, "        ")
        kinds = {"LS": "LimitSwitch('{}')", "R": "ControlRelay('{}').spare('contact')"}
        if self.lines == 3:
            kinds = {"CB": "Breaker('{}', poles=3)", "MTR": "Motor('{}').pin(Earth, PE)"}
        made = zip(kinds.items(), (self.switches, self.loads), strict=True)
        tags = [(f"{kind}{k + 1}", text) for (kind, text), count in made for k in range(count)]
        declared = "".join(f"    {tag} = {text.format(tag)}\n" for tag, text in tags)
        if self.terminals:
            declared += f"    TB = Strip('TB', T=Terminals({self.terminals}, wires=9))\n"
        rows = "".join(f"{line}\n" for line in body)
        sheet = f'with Sheet("S"):\n    with power({self.rail}{ret}):\n{rows}'
        return f'{HEAD}with Location("Main"):\n{declared}{sheet}'
