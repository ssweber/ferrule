"""Drawings that mix the rows whose terminals, cores and shared pins more than one row can draw.

`mixed(seed)` returns a drawing with one sheet of rows. The rows are of five kinds, and a
drawing mixes two to four of them:

- rows of three lines that end at one motor, with terminals and cable cores before it
- rows that end at the inputs of a card on a terminal module, with or without the terminal
- rows through the outputs of a card, whose lines share a pin where they come into the card
  (PLC1) or where they leave it (PLC2)
- loads that return through the outputs of a card, or to a bank
- rows through contacts that a `.pin()` feeds from a bank

`NAMED` holds small drawings of the same kinds, one for each fault that a person reported.
`again()` counts what a sheet draws more than once.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING

from ferrule.built import BuiltProject, BuiltSheet, drawn_cords
from ferrule.grid.cells import Grid, Port, Side
from ferrule.ids import PinId

if TYPE_CHECKING:
    from ferrule.ids import NodeId, WireId

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Through


class Sink(C0_10DD2E_D):
    part = "SINK-1"

    def define(self):
        parts = super().define()
        for n in range(1, 7):
            shared = "V1" if n <= 4 else "V2"
            parts[f"y[{n}]"] = Through(f"Y{n}", shared, symbol="plc_output")
        del parts["outputs_v1"], parts["outputs_v2"]
        return parts


L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
PE = Rail.earth("PE")
MAIN, FIELD = Location("Main"), Location("Field")
"""

# The pins of a card, and the class, the module and the rail of `C0` for each card.
_PINS = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0 24vdc 0V ETH".split()
_CARDS = {"PLC1": ("C0_10DD2E_D", "ZL1", "N1"), "PLC2": ("Sink", "ZL2", "P")}
_SHARED = {n: "V1" if n <= 4 else "V2" for n in range(1, 7)}

_ONE_LINE = {
    "LS": 'LimitSwitch("{tag}")',
    "R": 'ControlRelay("{tag}").spare("contact")',
}


def _card(tag: str, rows: str, module: bool) -> str:
    """Return the lines that declare the card *tag*, with each pin that *rows* leave out as a spare."""
    kind, base, low = _CARDS[tag]
    outputs = {int(n) for n in re.findall(rf"{tag}\.y\[(\d)\]", rows)}
    inputs = {int(n) for n in re.findall(rf"{tag}\.x\[(\d)\]", rows)}
    used = {f"Y{n}" for n in outputs} | {_SHARED[n] for n in outputs} | {f"X{n}" for n in inputs}
    ties = {"C0": low} if outputs else {}
    ties |= {f"C{1 if n <= 4 else 2}": "N1" for n in inputs}
    text = f'    {tag} = {kind}("{tag}").pin(Earth, PE)'
    text += "".join(f'.pin("{pin}", {rail})' for pin, rail in sorted(ties.items())) + "\n"
    spares = [pin for pin in _PINS if pin not in used and pin not in ties]
    text += f"    {tag}.spare({', '.join(map(repr, spares))})\n"
    if module:
        text += f'    {base} = ZL_RTB20("{base}").mount([ZL_C0_CBL20(), {tag}])\n'
    return text


def drawing(rows: str, plain: Sequence[str] = ()) -> str:
    """Return a drawing file whose sheet "S" holds *rows*, with the devices that the rows name.

    Each card stands on a terminal module, unless *plain* names it. A sheet
    "Feed" brings each rail to its bank of TB1 when the rows use the strip.
    A contact `K1.contact` in *rows* gets its supply from the bank TB1.P
    by a `.pin()`, and so do the contacts of the relay base R5.
    """
    names = set(re.findall(r"\b[A-Z]+\d+\b", rows))

    def tags(kind: str) -> list[str]:
        return sorted(name for name in names if re.fullmatch(rf"{kind}\d+", name))

    text = HEAD + "with MAIN:\n"
    if "CB1" in names:
        text += '    CB1 = Breaker("CB1", poles=3)\n'
    text += "".join(f'    {t} = Contactor("{t}").spare("coil")\n' for t in tags("M"))
    for tag in tags("TB"):
        if tag != "TB1":
            text += f'    {tag} = Strip("{tag}", M=Terminals([1, 2, 3], wires=9))\n'
    if "TB1" in names or tags("K") or "R5" in names:
        text += '    TB1 = Strip("TB1", P=Bank(12), N=Bank(12))\n'
    for kind, made in _ONE_LINE.items():
        for tag in tags(kind):
            if tag != "R5":
                text += f"    {tag} = {made.format(tag=tag)}\n"
    for tag in tags("K"):
        spare = "" if f"load({tag})" in rows else '.spare("coil")'
        text += f'    {tag} = ControlRelay("{tag}").pin("13", TB1.P){spare}\n'
    if "R5" in names:
        used = {int(n) for n in re.findall(r"R5\.ch\[(\d)\]", rows)}
        spare = ", ".join(f'"{8 + n}"' for n in range(1, 5) if n not in used)
        text += '    R5 = RS4N_DE("R5").pin("13..16", TB1.P, jumpered=True).spare("1..8"'
        text += f", {spare})\n" if spare else ")\n"
    text += "".join(_card(tag, rows, tag not in plain) for tag in _CARDS if tag in names)
    text += "".join(
        f'{tag} = Cable("{tag}", cores=["BN", "BK", "GY"], ends=(MAIN, FIELD))\n'
        for tag in tags("W")
    )
    if tags("MTR"):
        text += "with FIELD:\n"
        text += "".join(f'    {t} = Motor("{t}").pin(Earth, PE)\n' for t in tags("MTR"))
    if "TB1 =" in text:
        text += 'with Sheet("Feed"):\n    with power(P): feed(TB1.P)\n'
        if "TB1.N" in rows:
            text += "    with power(N1): feed(TB1.N)\n"
    return text + 'with Sheet("S"):\n' + rows


def _block(*rows: str, head: str = "power(P, ret=N1)") -> str:
    """Return a block with *rows* in it."""
    return f"    with {head}:\n" + "".join(f"        {row}\n" for row in rows)


_MOTOR = "power(L1, L2, L3), wire(CB1)"
_ENDS = "(TB2[1], TB2[2], TB2[3])"
_CORES = "(W1.BN, W1.BK, W1.GY)"
_LOADS = [f"load(R{n})" for n in (1, 2, 3)]
# A sheet after the one of the rows, with a block that starts at the names of a row.
_GOES_ON = 'with Sheet("S2"):\n    with power(A, B, C), wire(M4): load(MTR2)\n'


def _returns(card: str) -> str:
    """Return three loads, and the lines that return them through the outputs of *card*."""
    pins = "".join(f"    R{n}.pin(Return, And({card}.y[{n}], N1))\n" for n in (1, 2, 3))
    return _block(*_LOADS) + pins


NAMED = {
    name: drawing(rows)
    for name, rows in {
        "a row with no terminals between two that name them": _block(
            f"with wire(M1, {_ENDS}): load(MTR1)",
            "with wire(M2): load(MTR1)",
            f"with wire(M3, {_ENDS}): load(MTR1)",
            head=_MOTOR,
        ),
        "a row with no cores between two that name them": _block(
            f"with wire(M1, {_ENDS}, {_CORES}): load(MTR1)",
            "with wire(M2): load(MTR1)",
            f"with wire(M3, {_ENDS}, {_CORES}): load(MTR1)",
            head=_MOTOR,
        ),
        "a row of another motor before the last row": _block(
            f"with wire(M1, {_ENDS}): load(MTR1)",
            "with wire(M2): load(MTR1)",
            "with wire(M4): load(MTR2)",
            f"with wire(M3, {_ENDS}): load(MTR1)",
            head=_MOTOR,
        ),
        "a row that names its last places": _block(
            f"with wire(M1, {_ENDS}) as (A, B, C): load(MTR1)",
            f"with wire(M2, {_ENDS}): load(MTR1)",
            head=_MOTOR,
        ),
        "a first row whose last names a block uses": _block(
            f"with wire(M1, {_ENDS}) as (A, B, C): load(MTR1)",
            f"with wire(M2, {_ENDS}): load(MTR1)",
            head=_MOTOR,
        )
        + _GOES_ON,
        "a later row whose last names a block uses": _block(
            f"with wire(M1, {_ENDS}): load(MTR1)",
            f"with wire(M2, {_ENDS}) as (A, B, C): load(MTR1)",
            head=_MOTOR,
        )
        + _GOES_ON,
        "two rows through a module's terminal into one input": _block(
            "with wire(LS1.no, ZL1.X1): sense(PLC1.x[1])",
            "with wire(LS2.no, ZL1.X1): sense(PLC1.x[1])",
        ),
        "two rows into one input on a module": _block(
            "with wire(LS1.no): sense(PLC1.x[1])",
            "with wire(LS2.no): sense(PLC1.x[1])",
        ),
        "returns that leave a card at one pin": _returns("PLC2"),
        "rows that leave a card at one pin": _block(
            *(f"with wire(PLC2.y[{n}]): load(R{n})" for n in (1, 2, 3))
        ),
        "rows behind switches that leave a card at one pin": _block(
            *(f"with wire(LS{n}.no, PLC2.y[{n}]): load(R{n})" for n in (1, 2, 3))
        ),
        "rows that leave a card at two pins": _block(
            *(f"with wire(PLC2.y[{n}]): load(R{n - 2})" for n in (3, 5, 4, 6))
        ),
        "rows that leave a card at one pin with another row between": _block(
            "with wire(PLC2.y[1]): load(R1)",
            "with wire(LS1.no): load(R4)",
            "with wire(PLC2.y[2]): load(R2)",
            "with wire(PLC2.y[3]): load(R3)",
        ),
        "rows that come into a card at one pin": _block(
            *(f"with wire(PLC1.y[{n}]): load(R{n})" for n in (1, 2, 3))
        ),
        "a row through one relay of a jumpered base": _block("with wire(R5.ch[2]): load(R1)"),
        "a block that starts at a pin that a bank feeds": _block(
            "load(K1)", head="power(TB1.P, ret=N1)"
        )
        + _block("with wire(K1.contact): load(R1)", head='power(K1["13"], ret=N1)'),
    }.items()
}

NAMED["returns that leave a card with no module at one pin"] = drawing(
    _returns("PLC2"), plain=("PLC2",)
)

# A name ends at a terminal on one sheet, and two blocks of the next sheet start from the name.
NAMED["two blocks from a name that ends at a terminal"] = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    TB = Strip("TB", T=Terminals(4, wires=4))
    LS1 = LimitSwitch("LS1")
    R1, R2 = (ControlRelay(f"R{n}").spare("contact") for n in (1, 2))
with Sheet("Switch"):
    with power(P), wire(LS1.no, TB[1]) as X: ...
with Sheet("Relays"):
    with power(X, ret=N1): load(R1)
    with power(X, ret=N1): load(R2)
"""


class _Mix:
    """One drawing in the making: the numbers that its devices have used, and its `.pin()` lines."""

    def __init__(self, seed: int) -> None:
        self.pick = random.Random(seed)
        self.count: Counter[str] = Counter()
        self.pins: list[str] = []
        self.outputs = {card: self.pick.sample(range(1, 7), 6) for card in _CARDS}
        # Whether the rows or the returns use each shared pin of a card. Both would join two points.
        self.uses: dict[tuple[str, str], str] = {}

    def new(self, kind: str) -> str:
        """Return the tag of the next device of *kind*. R5 is the relay base."""
        self.count[kind] += 1
        if (kind, self.count[kind]) == ("R", 5):
            self.count[kind] += 1
        return f"{kind}{self.count[kind]}"

    def output(self, card: str, use: str) -> str | None:
        """Return an output of *card* that no row uses, for *use*, or None when the card has none left.

        The returns of two loads can't come into PLC1 at one shared pin,
        because they are on two points.
        """
        for n in self.outputs[card]:
            pin = (card, _SHARED[n])
            taken = self.uses.get(pin)
            if taken in (None, use) and not (taken and card == "PLC1" and use == "return"):
                self.outputs[card].remove(n)
                self.uses[pin] = use
                return f"{card}.y[{n}]"
        return None

    def load(self) -> str:
        return f"load({self.new('R')})"

    def motor(self) -> str:
        """Return a block whose rows end at one motor, with the terminals and the cores that each names."""
        n = self.count["MTR"] + 1
        self.count["MTR"] += 1
        strip, cable = f"TB{n + 1}", f"W{n}"
        ways = [
            "",
            f", ({strip}[1], {strip}[2], {strip}[3])",
            f", ({strip}[1], {strip}[2], {strip}[3]), ({cable}.BN, {cable}.BK, {cable}.GY)",
        ]
        # Either each row that names a place goes the same way to the motor, or none has a cable.
        way = self.pick.choice(ways[1:])
        rows = []
        for k in range(self.pick.randint(2, 4)):
            name = f" as (A{n}{k}, B{n}{k}, C{n}{k})" if self.pick.random() < 0.15 else ""
            to = self.pick.choice(["", way, way])
            rows.append(f"with wire({self.new('M')}{to}){name}: load(MTR{n})")
        if self.pick.random() < 0.3:
            self.count["MTR"] += 1
            other = f"with wire({self.new('M')}): load(MTR{n + 1})"
            rows.insert(self.pick.randint(1, len(rows)), other)
        return _block(*rows, head=_MOTOR)

    def inputs(self) -> str:
        """Return a block whose rows end at a few inputs of PLC1, some at the same one."""
        rows = []
        for _ in range(self.pick.randint(2, 4)):
            n = self.pick.randint(1, 3)
            through = self.pick.choice(["", f", ZL1.X{n}", f", ZL1.X{n}"])
            rows.append(f"with wire({self.new('LS')}.no{through}): sense(PLC1.x[{n}])")
        return _block(*rows, head=self.head())

    def rows(self) -> str:
        """Return a block whose rows go through outputs of one card."""
        card = self.pick.choice(list(_CARDS))
        rows = []
        for _ in range(self.pick.randint(2, 4)):
            output = self.output(card, "row")
            # Two switches before one shared pin of PLC1 would join two points.
            switch = card == "PLC2" and self.pick.random() < 0.3
            before = f"{self.new('LS')}.no, " if switch else ""
            header = f"{before}{output}" if output else f"{self.new('LS')}.no"
            rows.append(f"with wire({header}): {self.load()}")
        return _block(*rows, head=self.head())

    def returns(self) -> str:
        """Return a block of loads that return through a card, or to the rail or the bank of the block."""
        card = self.pick.choice(list(_CARDS))
        ret = self.pick.choice(["N1", "TB1.N"])
        rows = []
        for _ in range(self.pick.randint(2, 5)):
            rows.append(self.load())
            output = self.output(card, "return") if self.pick.random() < 0.7 else None
            if output:
                tag = rows[-1][5:-1]
                self.pins.append(f"    {tag}.pin(Return, And({output}, {ret}))\n")
        return _block(*rows, head=f"power(P, ret={ret})")

    def fed(self) -> str:
        """Return blocks whose rows go through contacts that a `.pin()` feeds from the bank TB1.P."""
        kind = self.pick.choice(["base", "pin", "row"])
        if kind == "base":
            free = self.pick.sample(range(1, 5), self.pick.randint(1, 3))
            if self.count["base"]:
                return _block(self.load(), head="power(TB1.P, ret=N1)")
            self.count["base"] += 1
            return _block(*(f"with wire(R5.ch[{n}]): {self.load()}" for n in sorted(free)))
        relay = self.new("K")
        coil = _block(f"load({relay})", head="power(TB1.P, ret=N1)")
        head = f'power({relay}["13"], ret=N1)' if kind == "pin" else "power(P, ret=N1)"
        return coil + _block(f"with wire({relay}.contact): {self.load()}", head=head)

    def head(self) -> str:
        """Return the head of a block of one line, from the rail or from a bank."""
        ret = self.pick.choice(["N1", "N1", "TB1.N"])
        return f"power({self.pick.choice(['P', 'P', 'TB1.P'])}, ret={ret})"


def mixed(seed: int) -> str:
    """Return the drawing of *seed*. One card in five has no terminal module."""
    mix = _Mix(seed)
    kinds = [mix.motor, mix.inputs, mix.rows, mix.returns, mix.fed]
    chosen = mix.pick.sample(kinds, mix.pick.randint(2, 4))
    rows = "".join(make() for make in chosen)
    plain = [card for card in _CARDS if mix.pick.random() < 0.2]
    if plain and "ZL1." in rows:
        plain = [card for card in plain if card != "PLC1"]
    return drawing(rows + "".join(mix.pins), plain)


def again(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[tuple[str, str]]:
    """Return a fault for each time that *pages*, the pages of *sheet*, draw one thing again.

    The things are the cores of a terminal module's cable, the terminals of
    the module, and each pin that several outputs of a card share. A
    terminal of the module may stand again for a wire of its own that comes
    in there. A shared pin of a card with no module may stand again for
    another wire. The check of `ferrule.grid.nets` accepts most of these
    symbols.
    """
    cords = drawn_cords(built)
    cores = {cord.pin for each in cords.values() for cord in each.cords}
    lands = {each.lands for each in cords.values()}
    shared = {PinId(card, pin) for card in _CARDS for pin in _SHARED.values()}
    seen: Counter[str] = Counter()
    brought: dict[NodeId, Counter[WireId | None]] = {}
    for page in pages:
        for at, cell in page.cells.items():
            sides: tuple[tuple[Port | None, Side], ...] = ((cell.w, "W"), (cell.e, "E"))
            for port, side in sides:
                if port is None or port.pin is None:
                    continue
                if port.pin in cores or (port.pin in shared and port.pin in cords):
                    seen[str(port.pin)] += 1
                elif port.pin in shared:
                    link = page.link(at, side)
                    seen[f"{port.pin} for {sorted(link.wires) if link else []}"] += 1
                elif port.pin in lands and port.wire is None:
                    seen[str(port.pin)] += 1
                elif port.pin in lands:
                    brought.setdefault(port.pin, Counter())[port.wire] += 1
    for pin, wires in brought.items():
        # The symbols of the other wires can stand for the terminal, so one with no wire is too many.
        if seen[str(pin)]:
            seen[str(pin)] += 1
        seen.update({f"{pin} for {wire}": n for wire, n in wires.items()})
    return sorted(("again", name) for name, n in seen.items() for _ in range(n - 1))
