"""A `chain()` whose wires another block or a `.pin()` asks for too.

The first block is a chain of three loads. The second one is a case of `ASKERS`, on the same
sheet or on a sheet of its own. Each test works out the wires from the rows alone.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from crossed import cross
from test_chain import HEAD, TYPES, page_faults
from test_strips import build_any

from ferrule.built import BuiltProject
from ferrule.grid.cells import Grid
from ferrule.grid.nets import check_pages, stretches
from ferrule.grid.page import package

LOADS = (1, 2, 3)
# The loads of each chain that can be the second block.
CHAINS = {"the same": (1, 2, 3), "reversed": (3, 2, 1), "a subset": (1, 3), "the last two": (2, 3)}
# The two loads that each other asker joins.
JOINS = {"a row": (1, 2), "a .pin() along the chain": (1, 2), "a .pin() past a row": (1, 3)}
# A `.pin()` that feeds the first load of the chain.
FIRST = "a .pin() to the first row"
ASKERS = {name: name for name in (*CHAINS, *JOINS, FIRST)}


@dataclass(frozen=True)
class Start:
    """The header of each block, the screws where its lines start, and the pins of a load.

    `head` and `screws` have a {} for the number of the block. `fed` has the places that a
    `.pin()` names for the first load of block 1. At a rail, that place is a bank.
    """

    head: str
    screws: tuple[str, ...]
    fed: tuple[str, ...]
    load: str = "R"
    pins: tuple[str, ...] = ("A1",)


STARTS = {
    "a switch": Start("power(P), wire(LS{}.no)", ("LS{}:14",), ('LS1["14"]',)),
    "a bank": Start("power(TB1.P)", ("TB1",), ("TB1.P",)),
    "a rail": Start("power(P)", ("P",), ("TB1.P",)),
    "a contactor": Start(
        "power(L1, L2, L3), wire(C{})",
        ("C{}:2T1", "C{}:4T2", "C{}:6T3"),
        ('C1["2T1"]', 'C1["4T2"]', 'C1["6T3"]'),
        "M",
        ("T1", "T2", "T3"),
    ),
}
SHEETS = {"one sheet": 1, "two sheets": 2}

Ends = frozenset[str]


@dataclass(frozen=True)
class Case:
    """One drawing of the cross product."""

    start: Start
    asker: str
    sheets: int

    def chain(self, number: int, loads: tuple[int, ...]) -> str:
        rows = "".join(f"        load({self.start.load}{n})\n" for n in loads)
        return f"    with {self.start.head.format(number)}, chain():\n{rows}"

    def blocks(self) -> list[str]:
        """Return the text of each block."""
        found = [self.chain(1, LOADS)]
        if self.asker in CHAINS:
            found.append(self.chain(2, CHAINS[self.asker]))
        elif self.asker == "a row":
            (a, b), load = JOINS[self.asker], self.start.load
            names = ", ".join(f'{load}{a}["{pin}"]' for pin in self.start.pins)
            found.append(f"    with power({names}): load({load}{b})\n")
        return found

    def text(self, *, swapped: bool = False) -> str:
        """Return the drawing file. When it is *swapped*, the second block comes first."""
        blocks = self.blocks()[:: -1 if swapped else 1]
        parts = blocks if self.sheets == 2 else ["".join(blocks)]
        rows = "".join(f'with Sheet("S{n}"):\n{part}' for n, part in enumerate(parts, 1))
        named = sorted({*re.findall(r"\b(LS|C|R|M)(\d)\b", rows)})
        lines = [f"    {kind}{n} = {TYPES[kind].format(kind + n)}\n" for kind, n in named]
        if "TB1" in rows or (self.asker == FIRST and "TB1.P" in self.start.fed):
            lines.append('    TB1 = Strip("TB1", P=Bank(6))\n')
            rows += "    with power(P): feed(TB1.P)\n"
        if self.asker == FIRST:
            given = ", ".join(
                f'"{p}": {at}' for p, at in zip(self.start.pins, self.start.fed, strict=True)
            )
            lines.append(f"    {self.start.load}1.pin({{{given}}})\n")
        elif ".pin()" in self.asker:
            (a, b), load = JOINS[self.asker], self.start.load
            given = ", ".join(f'"{pin}": {load}{a}["{pin}"]' for pin in self.start.pins)
            lines.append(f"    {load}{b}.pin({{{given}}})\n")
        return HEAD + "".join(lines) + rows

    def chains(self) -> list[tuple[int, tuple[int, ...]]]:
        """Return the number of each block that is a chain, and its loads."""
        second = [(2, CHAINS[self.asker])] if self.asker in CHAINS else []
        return [(1, LOADS), *second]

    def wires(self) -> set[Ends]:
        """Return the ends of each wire that leaves the start of a block or joins two loads."""
        found: set[Ends] = set()
        for k, pin in enumerate(self.start.pins):
            at = [f"{self.start.load}{n}:{pin}" for n in range(4)]
            for number, loads in self.chains():
                begin = self.start.screws[k].format(number)
                if self.asker == FIRST:
                    # Only the `.pin()` feeds the first load, so the chain starts where it does.
                    begin = screw(self.start.fed[k])
                run = [begin, *(at[n] for n in loads)]
                found |= {frozenset(pair) for pair in zip(run, run[1:], strict=False)}
            if self.asker in JOINS:
                found.add(frozenset(at[n] for n in JOINS[self.asker]))
        return found


def screw(place: str) -> str:
    """Return how the wire list writes *place*, such as LS1["14"], with TB1 for a terminal of the bank."""
    written = re.sub(r'\["?(.*?)"?\]', r":\1", place).removesuffix(".P")
    return re.sub(r"^TB1:[1-6]$", "TB1", written)


def ends(built: BuiltProject) -> dict[Ends, list[str]]:
    """Return the ids of the wires of *built* between each two ends, if one of them is a load.

    The terminal of the bank is a choice among equal ones, so TB1 stands for it.
    """
    found: dict[Ends, list[str]] = {}
    for wire in built.wires:
        name, *both = (re.sub(r"TB1:\d", "TB1", str(x)) for x in (wire.id, wire.start, wire.end))
        if any(re.fullmatch(r"R\d:A1|M\d:T\d", end) for end in both):
            found.setdefault(frozenset(both), []).append(name)
    return found


def grids(built: BuiltProject) -> list[list[Grid]]:
    """Return the pages of each sheet of *built*."""
    pages = package(built).pages
    return [[p.placed.grid for p in pages if p.number == s.number] for s in built.sheets]


CASES = cross(STARTS, ASKERS, SHEETS)
# What the user is told, and what the check finds.
NO_LINE_FROM_A_MOTOR = re.compile(
    r'sheet 2 "S1" does not match the wiring: (no line leads on from M1:T\d(; |$))+'
    r"|loose: the line at M1:T\d, which ends in the air"
)


@pytest.mark.parametrize(("start", "asker", "sheets"), CASES)
def test_each_wire_is_listed_once_and_drawn_right(
    tmp_path: Path, start: Start, asker: str, sheets: int
) -> None:
    case = Case(start, asker, sheets)
    built = build_any(tmp_path, case.text())[1]
    # A page that draws a wire twice lists it at one of the two lines ("unlisted"), and draws the
    # terminal of the bank for each of the two blocks ("twice").
    faults = page_faults(built, "unlisted", "twice")
    if asker == "a row" and start.load == "M":
        # #721: the page check finds no line from a motor pin to a block that starts there.
        faults = [f for f in faults if not NO_LINE_FROM_A_MOTOR.fullmatch(f)]
    if asker == "a .pin() past a row":
        # `pin-fed-twice` tells the user of this wire.
        faults = [f for f in faults if "does not draw the wire" not in f]
    assert faults == []
    found = ends(built)
    assert found.keys() == case.wires()
    assert [ids for ids in found.values() if len(ids) > 1] == []


@pytest.mark.parametrize(("start", "asker", "sheets"), CASES)
def test_one_line_joins_the_rows_of_each_chain(
    tmp_path: Path, start: Start, asker: str, sheets: int
) -> None:
    case = Case(start, asker, sheets)
    built = build_any(tmp_path, case.text())[1]
    chains = case.chains()
    for index, pages in enumerate(grids(built)):
        here = chains[index : index + 1] if sheets == 2 else chains
        lines = [
            Counter(str(port.pin) for at, port in line.ends.items() if at[2] == "W")
            for line in stretches(pages)
        ]
        for _, loads in here:
            wanted = sum({*loads} <= {*others} for _, others in here)
            for pin in start.pins:
                into = [f"{start.load}{n}:{pin}" for n in loads]
                assert sum(min(line[each] for each in into) for line in lines) >= wanted


@pytest.mark.parametrize(("start", "asker", "sheets"), CASES)
def test_the_page_check_finds_each_wire_of_a_chain_that_is_gone(
    tmp_path: Path, start: Start, asker: str, sheets: int
) -> None:
    """The pages keep the line of the wire, and the build has no such wire."""
    built = build_any(tmp_path, Case(start, asker, sheets).text())[1]
    pages = grids(built)

    def faults(built: BuiltProject) -> list[str]:
        each = zip(pages, built.sheets, strict=True)
        return [str(f) for drawn, sheet in each for f in check_pages(drawn, built, sheet)]

    before = faults(built)
    gone = [w for w in built.wires if w.chain]
    # Only a `.pin()` asks for the wire to the first load when the two start at two places.
    alone = asker == FIRST and screw(start.fed[0]) != start.screws[0].format(1)
    assert len(gone) >= (len(LOADS) - alone) * len(start.pins)
    for wire in gone:
        left = replace(built, wires=tuple(w for w in built.wires if w is not wire))
        assert {*faults(left)} - {*before}, wire.id


@pytest.mark.parametrize(("start", "asker", "sheets"), CASES)
def test_the_order_of_the_blocks_changes_no_wire(
    tmp_path: Path, start: Start, asker: str, sheets: int
) -> None:
    """The first row that asks for a wire says which of its ends is the start."""
    case = Case(start, asker, sheets)
    one, two = (build_any(tmp_path, case.text(swapped=swapped))[1] for swapped in (False, True))
    assert ends(one) == ends(two)
    assert not any(w.drawn for built in (one, two) for w in built.wires)


# ── a `.pin()` from any place to any row ────────────────────────────────


@dataclass(frozen=True)
class Fed:
    """Rows of a chain, and the `.pin()` that feeds one of their screws.

    `device` declares their device, with a {} for the place that the `.pin()` names. `screws` has
    the screw where each row, or each branch of an `Or`, comes in. The `.pin()` feeds
    `screws[at]`. The maker's links join the screws of *linked* rows.
    """

    device: str
    rows: tuple[str, ...]
    screws: tuple[str, ...]
    at: int = 0
    linked: bool = False


def comb(*pins: int, rows: tuple[int, ...]) -> Fed:
    """Return rows through the contacts of a module at the commons *rows*.

    The maker's links join the commons *pins*. The `.pin()` feeds the first of them.
    """
    named = ", ".join(f'"{pin}"' for pin in pins)
    spare = ", ".join(['"1..8"', *(f'"{pin - 4}"' for pin in pins if pin not in rows)])
    return Fed(
        f'KM = RS4N_DE("KM").pin(({named}), {{}}, jumpered=True).spare({spare})',
        tuple(f"with wire(KM.ch[{pin - 12}]): load(R{pin - 8})" for pin in rows),
        tuple(f"KM:{pin}" for pin in rows),
        rows.index(pins[0]),
        linked=True,
    )


K8, K9 = (f'K{n} = ControlRelay("K{n}").spare("coil")' for n in (8, 9))
BOTH = f'{K8}.pin("13", {{}}); {K9}'
OUTPUTS = ("with wire(PLC1.y[1]): load(R8)", "with wire(PLC1.y[2]): load(R9)")
V1 = (
    'PLC1 = C0_10DD2E_D("PLC1").pin({{"V1": {}, ("V2", "24vdc"): P}})'
    '.pin(("C0", "C1", "C2", "0V"), N1).pin(Earth, PE)'
    '.spare("X1..X8", "Y3..Y6", "ETH"'
)
FED = {
    "a contact": Fed(K8 + '.pin("13", {})', ("with wire(K8.contact): load(R8)",), ("K8:13",)),
    "a coil": Fed('R8.pin("A1", {})', ("load(R8)",), ("R8:A1",)),
    "the first branch of an Or": Fed(
        BOTH, ("with wire(Or(K8.contact, K9.contact)): load(R8)",), ("K8:13", "K9:13")
    ),
    "a PLC output": Fed(V1 + ', "Y2")', OUTPUTS[:1], ("PLC1:V1",)),
    "two PLC outputs": Fed(V1 + ")", OUTPUTS, ("PLC1:V1", "PLC1:V1")),
    "one row of a module": comb(13, 14, rows=(13,)),
    "two rows of a module": comb(13, 14, rows=(13, 14)),
    "three rows of a module": comb(13, 14, 15, rows=(13, 14, 15)),
    "a module fed at its last row": comb(15, 14, 13, rows=(13, 14, 15)),
}
# Each place where a chain can start or a `.pin()` can name, and its screw.
PLACES = {
    "a rail": "P",
    "a bank": "TB1.P",
    "a terminal of the bank": "TB1[2]",
    "a terminal": "TB1[7]",
}
AT = {"first": 0, "second": 1, "last": 2}


@dataclass(frozen=True)
class FedChain:
    """A chain from *start* with the rows of *fed* at place *at* among two loads."""

    fed: Fed
    start: str
    feed: str
    at: int

    def text(self, *, swapped: bool = False) -> str:
        """Return the drawing file. When it is *swapped*, the chain is ahead of the other blocks."""
        rows = ["load(R1)", "load(R2)"]
        rows[self.at : self.at] = self.fed.rows
        blocks = [f"    with power(P): feed({place})\n" for place in ("TB1.P", "TB1[7]")]
        blocks.append(
            f"    with power({self.start}), chain():\n" + "".join(f"        {r}\n" for r in rows)
        )
        coils = sorted({*re.findall(r"\bR\d\b", "".join(rows))})
        lines = [f"    {coil} = {TYPES['R'].format(coil)}\n" for coil in coils]
        lines.append('    TB1 = Strip("TB1", P=Bank(6), T=Terminals(1))\n')
        lines.append(f"    {self.fed.device.format(self.feed)}\n")
        sheet = 'with Sheet("S"):\n' + "".join(blocks[:: -1 if swapped else 1])
        return "from ferrule.hardware.automationdirect import *\n" + HEAD + "".join(lines) + sheet

    @property
    def alone(self) -> bool:
        """Whether the `.pin()` is the only wire to the rows that it feeds."""
        return self.at == 0 and (self.start == "P" or screw(self.start) == screw(self.feed))

    def wires(self) -> set[Ends]:
        """Return the ends of each wire that leaves the start of the chain or joins two rows."""
        fed = self.fed
        run = ["R1:A1", "R2:A1"]
        run[self.at : self.at] = fed.screws
        found = {frozenset(pair) for pair in zip([screw(self.start), *run], run, strict=False)}
        if self.alone:
            found.remove(frozenset((screw(self.start), run[0])))
        if fed.linked:
            found -= {frozenset(pair) for pair in zip(fed.screws, fed.screws[1:], strict=False)}
        found.add(frozenset((screw(self.feed), fed.screws[fed.at])))
        return {pair for pair in found if len(pair) == 2}


FED_CASES = cross(FED, PLACES, PLACES, AT)


def incoming(built: BuiltProject, screws: tuple[str, ...]) -> list[Ends]:
    """Return the ends of each wire from a place to a row of the chain, or from row to row."""
    places = {screw(place) for place in PLACES.values()}
    rows = {"R1:A1", "R2:A1", *screws}
    found = [[screw(str(end)) for end in (w.start, w.end)] for w in built.wires]
    return [frozenset(ends) for ends in found if rows & {*ends} and {*ends} <= rows | places]


@pytest.mark.parametrize(("fed", "start", "feed", "at"), FED_CASES)
def test_a_pin_that_feeds_a_row_leaves_the_chain_on_one_line(
    tmp_path: Path, fed: Fed, start: str, feed: str, at: int
) -> None:
    case = FedChain(fed, start, feed, at)
    one, two = (build_any(tmp_path, case.text(swapped=swapped))[1] for swapped in (False, True))
    for built in (one, two):
        faults = page_faults(built)
        twice = any(f.code == "pin-fed-twice" for f in built.findings)
        assert twice != case.alone
        if twice:
            # The rows draw no line for the wire of the `.pin()`, and the user is told of it.
            faults = [f for f in faults if "does not draw the wire" not in f]
        assert faults == []
        found = incoming(built, fed.screws)
        assert {*found} == case.wires()
        assert len(found) == len({*found})
