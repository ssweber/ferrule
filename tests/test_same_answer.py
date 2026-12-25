"""Two rows that meet get one answer, however the file spells the place where they meet.

`PAIRS` and `MOTORS` are tables of two ways that meet. Each entry has the
true electrical state of the pair, and `STATES` has the finding for each
state. A short that goes silent in one spelling is the fault to look for. So
the usual run builds every pair in every spelling, and takes no sample.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text
from test_feed import three_lines
from test_parallel_outputs import (
    CABLE,
    DIODES,
    FUSES,
    LOOPS,
    LS,
    PLC,
    PX,
    SELECTOR,
    SSR,
    STRIP,
    drawing,
)

from ferrule.built import BuiltProject
from ferrule.grid.page import package

# The finding at a load or in an `Or`, and the one at a terminal, a bank or a core. An error has
# an exclamation mark.
STATES = {
    # One line of one supply feeds both ways. A terminal gets a warning, because the drawing can
    # name the wrong one.
    "parallel paths": ("", "paths-meet"),
    "outputs in parallel": ("rows-joined!", "rows-joined!"),
    "outputs in parallel while contacts are closed": ("outputs-both-on", "outputs-both-on"),
    "a wire past a part": ("bypassed!", "bypassed!"),
    "a wire past parts in series": ("rows-joined!", "rows-joined!"),
    # Two sides of one supply, with only wires, fuses and breakers between them.
    "a short": ("rows-joined!", "rows-joined!"),
    "a short while contacts are closed": ("short-when-closed", "short-when-closed"),
    "a short while both contactors are on": ("contactors-both-on", "contactors-both-on"),
    # No position of the switch or the relay closes both contacts.
    "never closed together": ("", ""),
    # `short-when-closed` leaves out a drum switch, whose type doesn't say what moves its contacts,
    # and a relay whose coil has no power.
    "a short that the drawing can't show": ("", ""),
    # Whether two supplies may meet is a question for Sam.
    "two supplies": ("", "rows-joined!"),
    "two supplies on one wire": ("two-sources!", "rows-joined!"),
    "two loops": ("", "rows-joined!"),
}
CODES = {code.rstrip("!") for each in STATES.values() for code in each if code} | {"contact-twice"}

RELAYS = "".join(
    f'K{n} = ControlRelay("K{n}", contacts="NO NC").pin(Return, N1)\n'
    f'B{n} = LimitSwitch("B{n}")\n@with power(P), wire(B{n}): load(K{n})\n'
    for n in (1, 2)
)
SPARE = "".join(f'K{n} = ControlRelay("K{n}", contacts="NO NC").spare("coil")\n' for n in (1, 2))
BREAKERS = 'CB1, CB2 = Breaker("CB1", poles=1), Breaker("CB2", poles=1)\n'
DRUM = 'DR1 = Drum("DR1")\n'
OUTPUTS = 'DO1 = TwoCommons("DO1")\n'
SUPPLY = 'PS1 = PowerSupply("PS1", volts_out="24vdc").pin("L", L1).pin("N", L2).pin(Earth, PE)\n'
TYPES = """\
@dataclass(kw_only=True)
class TwoCommons(PlcModule):
    a = Through("C1", "1", symmetric=True)
    b = Through("C2", "2", symmetric=True)
    one = Group("a", common="C1")
    two = Group("b", common="C2")
@dataclass(kw_only=True)
class Drum(Device):
    a = Contact(no=("1", "2"))
    b = Contact(no=("3", "4"))
"""
# The state, the devices, and the two ways. A way is a source and the parts after it. A line of
# the devices that starts with an `@` is a row.
Pair = tuple[str, str, tuple[str, str], tuple[str, str]]
PAIRS: dict[str, Pair] = {
    "two switches": ("parallel paths", LS, ("P", "LS1"), ("P", "LS2")),
    "two relay contacts": (
        "parallel paths",
        RELAYS,
        ("P", "K1.contact[1]"),
        ("P", "K2.contact[1]"),
    ),
    "a relay contact and a selector": (
        "parallel paths",
        RELAYS + SELECTOR,
        ("P", "K1.contact[1]"),
        ("P", "S1.hand"),
    ),
    "hand, and auto with a relay": (
        "parallel paths",
        RELAYS + SELECTOR,
        ("P", "S1.hand"),
        ("P", "S1.auto, K1.contact[1]"),
    ),
    "hand, and an output of a PLC": (
        "parallel paths",
        PLC + LS,
        ("P", "LS1"),
        ("P", "PLC1.y[1]"),
    ),
    "relay outputs of two commons": ("parallel paths", OUTPUTS, ("P", "DO1.a"), ("P", "DO1.b")),
    "two fuses": ("parallel paths", FUSES, ("P", "D1"), ("P", "D2")),
    "two breakers": ("parallel paths", BREAKERS, ("P", "CB1"), ("P", "CB2")),
    "a fuse and a switch": ("parallel paths", FUSES + LS, ("P", "D1"), ("P", "LS1")),
    "two solid-state relays": ("parallel paths", SSR, ("P", "S1"), ("P", "S2")),
    "a sensor and a switch": ("parallel paths", PX + LS, ("P", "PX1"), ("P", "LS1")),
    "a diode after each sensor": (
        "parallel paths",
        PX + DIODES,
        ("P", "PX1, D1"),
        ("P", "PX2, D2"),
    ),
    "two sensors": ("outputs in parallel", PX, ("P", "PX1"), ("P", "PX2")),
    "two outputs of a PLC": (
        "outputs in parallel",
        PLC,
        ("P", "PLC1.y[1]"),
        ("P", "PLC1.y[2]"),
    ),
    "a sensor with a switch, and an output of a PLC": (
        "outputs in parallel while contacts are closed",
        PX + PLC + LS,
        ("P", "PX1, LS1"),
        ("P", "PLC1.y[1]"),
    ),
    "a wire beside a switch": ("a wire past a part", LS, ("P", ""), ("P", "LS1")),
    "a wire beside two switches": (
        "a wire past parts in series",
        LS,
        ("P", ""),
        ("P", "LS1, LS2"),
    ),
    "two lines": ("a short", "", ("L1", ""), ("L2", "")),
    "two lines through fuses": ("a short", FUSES, ("L1", "D1"), ("L2", "D2")),
    "two lines through one fuse": ("a short", FUSES, ("L1", "D1"), ("L3", "")),
    "two lines through breakers": ("a short", BREAKERS, ("L2", "CB1"), ("L3", "CB2")),
    "a line and its neutral": ("a short", "", ("P", ""), ("N1", "")),
    "a line and its neutral through fuses": ("a short", FUSES, ("P", "D1"), ("N1", "D2")),
    "plus and minus": ("a short", SUPPLY, ("PS1.pos", ""), ("PS1.neg", "")),
    "plus and minus through fuses": (
        "a short",
        SUPPLY + FUSES,
        ("PS1.pos", "D1"),
        ("PS1.neg", "D2"),
    ),
    "two lines, one switch": (
        "a short while contacts are closed",
        LS,
        ("L1", "LS1"),
        ("L2", ""),
    ),
    "two lines, two switches": (
        "a short while contacts are closed",
        LS,
        ("L1", "LS1"),
        ("L2", "LS2"),
    ),
    "two lines, two relays": (
        "a short while contacts are closed",
        RELAYS,
        ("L1", "K1.contact[1]"),
        ("L3", "K2.contact[1]"),
    ),
    "two lines, a switch and fuses": (
        "a short while contacts are closed",
        FUSES + LS,
        ("L1", "D1, LS1"),
        ("L2", "D2"),
    ),
    "two lines, two solid-state relays": (
        "a short while contacts are closed",
        SSR,
        ("L1", "S1"),
        ("L2", "S2"),
    ),
    "a line and its neutral, two switches": (
        "a short while contacts are closed",
        LS,
        ("P", "LS1"),
        ("N1", "LS2"),
    ),
    "plus and minus, two switches": (
        "a short while contacts are closed",
        SUPPLY + LS,
        ("PS1.pos", "LS1"),
        ("PS1.neg", "LS2"),
    ),
    "two lines, a selector": (
        "never closed together",
        SELECTOR,
        ("L1", "S1.hand"),
        ("L2", "S1.auto"),
    ),
    "two lines, both sides of a relay": (
        "never closed together",
        RELAYS,
        ("L1", "K1.contact[1]"),
        ("L2", "~K1.contact[2]"),
    ),
    "two lines, a drum switch": (
        "a short that the drawing can't show",
        DRUM,
        ("L1", "DR1.a"),
        ("L2", "DR1.b"),
    ),
    "two lines, two relays with no coil circuit": (
        "a short that the drawing can't show",
        SPARE,
        ("L1", "K1.contact[1]"),
        ("L2", "K2.contact[1]"),
    ),
    "two supplies": ("two supplies on one wire", "", ("P", ""), ("P2", "")),
    "two supplies, two switches": ("two supplies", LS, ("P", "LS1"), ("P2", "LS2")),
    "two supplies, two fuses": ("two supplies", FUSES, ("P", "D1"), ("P2", "D2")),
    "two supplies, a selector": ("two supplies", SELECTOR, ("P", "S1.hand"), ("P2", "S1.auto")),
    "two loop transmitters": ("two loops", LOOPS, ("P", "LT1"), ("P", "LT2")),
}
# How each of the two rows ends, and where the row to the load starts.
ROWS = {
    "a coil": ("load(R1)", "load(R1)", ""),
    "a terminal": ("feed(TB[9])", "feed(TB[9])", "TB[9]"),
    "terminals that a row joins": ("feed(TB[9])", "feed(TB[10])", "TB[10]"),
    "banks that a comb joins": ("feed(TB.A)", "feed(TB.B)", "TB.A"),
    "a core": ("feed(CBL1[1])", "feed(CBL1[1])", "CBL1[1]"),
    "a terminal and a coil": ("feed(TB[9])", "load(R1)", "TB[9]"),
}
# The ends of the two branches of an `Or`.
BRANCHES = {
    "an Or": ("", ""),
    "an Or with a terminal in one branch": (", TB[9]", ""),
    "an Or with a terminal in each branch": (", TB[9]", ", TB[9]"),
}
AT_TERMINAL = {"a terminal", "terminals that a row joins", "banks that a comb joins", "a core"}


def spellings(pair: Pair) -> dict[str, str]:
    """Return the rows of *pair* at each place of `ROWS` and `BRANCHES` that can hold them.

    A branch of an `Or` has a part in it, so a plain wire has no spelling there.
    """
    _, _, *ways = pair
    found = {}
    for swapped in ("", ", the other way round"):
        for place, (one, two, after) in ROWS.items():
            lands = list(zip(ways, (one, two), strict=True))
            text = "".join(
                f"with power({start}){f', wire({parts})' if parts else ''}: {end}\n"
                for (start, parts), end in (lands[::-1] if swapped else lands)
            )
            if after == "TB[10]":
                text += "with power(TB[9]): feed(TB[10])\n"
            found[place + swapped] = text + (f"with power({after}): load(R1)\n" if after else "")
        for place, ends in BRANCHES.items():
            if all(parts for _, parts in ways):
                points = "".join(
                    f"with power({start}), wire({parts}) as {name}: ...\n"
                    for name, (start, parts) in zip("XY", ways, strict=True)
                )
                one, two = (
                    f"And({n}{end})" if end else n for n, end in zip("XY", ends, strict=True)
                )
                branches = f"{two}, {one}" if swapped else f"{one}, {two}"
                found[place + swapped] = (
                    f"{points}with power({ways[0][0]}), wire(Or({branches})): load(R1)\n"
                )
    return found


def build(tmp_path: Path, devices: str, sheet: str) -> BuiltProject:
    """Build *sheet* with *devices*, whose lines that start with an `@` are rows."""
    lines = devices.splitlines(keepends=True)
    parts = "".join(line for line in lines if not line.startswith("@"))
    first = "".join(line[1:] for line in lines if line.startswith("@"))
    text = drawing(STRIP + parts, first + sheet, CABLE).replace("MAIN = ", f"{TYPES}MAIN = ", 1)
    return build_text(tmp_path, three_lines(text), "panel.py")[1]


def answer(built: BuiltProject) -> str:
    """Return each code of `CODES` that *built* has, with an exclamation mark for an error."""
    found = {(f.code, "!" * (f.level == "error")) for f in built.findings if f.code in CODES}
    return " ".join(sorted(code + mark for code, mark in found))


@pytest.mark.parametrize("name", PAIRS)
def test_a_pair_has_the_answer_of_its_state_in_every_spelling(tmp_path: Path, name: str) -> None:
    pair = PAIRS[name]
    state, devices = pair[:2]
    # R1 returns to a side of the supply that is on neither row.
    back = "PS1.neg" if "PS1" in pair[2][0] else "N2" if "N1" in pair[3] else "N1"
    r1 = f'R1 = ControlRelay("R1").pin(Return, {back}).spare("contact")\n'
    if "PS1" in back:
        # PS1 is declared before the relay that returns to it.
        r1 = devices + r1
        devices = ""
    found, expected = {}, {}
    for place, sheet in spellings(pair).items():
        found[place] = answer(build(tmp_path, r1 + devices, sheet))
        expected[place] = STATES[state][place.partition(", the other")[0] in AT_TERMINAL]
        if state in ("two supplies", "two loops") and "in each branch" in place:
            # Both rows land on the terminal.
            expected[place] = STATES[state][1]
    assert found == expected


PAST = "A wire leads past parts in series, and {} would join its two ends."
# The devices, the rows, and the message of each error.
PAST_PARTS = {
    "a coil": (LS, "with power(P), wire(LS1, LS2): load(R1)\nwith power(P): load(R1)\n", "R1:A1"),
    "a terminal, beside two sensors": (
        PX + LS,
        "with power(P):\n    with wire(PX1, LS1): feed(TB[9])\n    with wire(PX2, LS2): feed(TB[9])\n"
        "    feed(TB[9])\nwith power(TB[9]): load(R1)\n",
        "TB:9",
    ),
    "a name along the row": (
        LS,
        "with power(P):\n    with wire(LS1) as X: ...\nwith power(X):\n"
        "    with wire(LS2, LS3): load(R1)\n    load(R1)\n",
        "R1:A1",
    ),
}


@pytest.mark.parametrize("name", PAST_PARTS)
def test_the_error_says_that_a_wire_leads_past_the_parts(tmp_path: Path, name: str) -> None:
    devices, sheet, place = PAST_PARTS[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, sheet)
    assert [f.message for f in built.errors if f.code in CODES] == [PAST.format(place)]


# Two switches feed a terminal, and the terminal feeds the common V1 of the PLC.
TO_A_COMMON = {
    "a .pin()": ('"V1": TB[9], "V2": P', ""),
    "a row": ('"V2": P', "with power(TB[9]): feed(PLC1.y[1])\n"),
}


@pytest.mark.parametrize("name", TO_A_COMMON)
def test_a_pin_and_a_row_from_the_terminal_have_one_answer(tmp_path: Path, name: str) -> None:
    pins, row = TO_A_COMMON[name]
    plc = f'PLC1 = C0_10DD2E_D("PLC1").pin({{("C1", "C2", "C0", "0V"): N1, "24vdc": P, {pins}}})\n'
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    lands = "".join(f"with power(P), wire(LS{n}): feed(TB[9])\n" for n in (1, 2))
    sheet = f"{lands}{row}with power(PLC1.y[1]): load(R1)\n"
    assert answer(build(tmp_path, r1 + LS + plc, sheet)) == "paths-meet"


# ── three lines ─────────────────────────────────────────────────────────

CONTACTORS = "".join(
    f'C{n} = Contactor("C{n}").pin(Return, N1)\nB{n} = LimitSwitch("B{n}")\n'
    f"@with power(P), wire(B{n}): load(C{n})\n"
    for n in (1, 2)
)
CB = 'CB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)\n'
DS = 'DS1, DS2 = Disconnect("DS1"), Disconnect("DS2")\n'
STRAIGHT, REVERSED, TWO_TURNED = "L1, L2, L3", "L3, L2, L1", "L2, L1, L3"
MOTORS: dict[str, Pair] = {
    "two contactors, reversed": (
        "a short while both contactors are on",
        CONTACTORS,
        (STRAIGHT, "C1"),
        (REVERSED, "C2"),
    ),
    "two contactors, straight": (
        "a short while both contactors are on",
        CONTACTORS,
        (STRAIGHT, "C1"),
        (STRAIGHT, "C2"),
    ),
    "two breakers": ("parallel paths", CB, (STRAIGHT, "CB1"), (STRAIGHT, "CB2")),
    "two breakers, reversed": ("a short", CB, (STRAIGHT, "CB1"), (REVERSED, "CB2")),
    "two breakers, two lines of three turned": (
        "a short",
        CB,
        (STRAIGHT, "CB1"),
        (TWO_TURNED, "CB2"),
    ),
    "wires, two lines of three turned": ("a short", "", (STRAIGHT, ""), (TWO_TURNED, "")),
    "two disconnects": ("parallel paths", DS, (STRAIGHT, "DS1"), (STRAIGHT, "DS2")),
    "two disconnects, reversed": (
        "a short while contacts are closed",
        DS,
        (STRAIGHT, "DS1"),
        (REVERSED, "DS2"),
    ),
    "a disconnect and a contactor": (
        "parallel paths",
        DS + CONTACTORS,
        (STRAIGHT, "DS1"),
        (STRAIGHT, "C1"),
    ),
    "a disconnect and a contactor, reversed": (
        "a short while contacts are closed",
        DS + CONTACTORS,
        (STRAIGHT, "DS1"),
        (REVERSED, "C1"),
    ),
}


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name", MOTORS)
def test_two_ways_to_a_motor_have_one_answer(tmp_path: Path, name: str, step: int) -> None:
    state, devices, *ways = MOTORS[name]
    found = []
    for end, after in (
        ("load(M1)", ""),
        ("feed(TB[9, 10, 11])", "with power(TB[9, 10, 11]): load(M1)\n"),
    ):
        rows = "".join(
            f"with power({start}){f', wire({parts})' if parts else ''}: {end}\n"
            for start, parts in ways[::step]
        )
        motor = 'M1 = Motor("M1").pin(Earth, PE)\n'
        found.append(answer(build(tmp_path, motor + devices, rows + after)))
    if state != "parallel paths":
        # The line that is not turned round has parallel paths to its terminal.
        found[1] = found[1].removeprefix("paths-meet ")
    assert tuple(found) == STATES[state]


# Four solid-state relays turn a motor either way. The lever closes Q1 and Q2, or Q3 and Q4.
HALVES = [
    "with power(L1), wire(Q1): {0}\nwith power(L2), wire(Q2): {1}\n"
    "with power(P), wire(S1.hand):\n    load(Q1)\n    load(Q2)\n",
    "with power(L2), wire(Q3): {0}\nwith power(L1), wire(Q4): {1}\n"
    "with power(P), wire(S1.auto):\n    load(Q3)\n    load(Q4)\n",
]


@pytest.mark.parametrize("step", [1, -1])
def test_solid_state_relays_may_reverse_a_motor_through_terminals(
    tmp_path: Path, step: int
) -> None:
    rows = "".join(HALVES[::step]).format("feed(TB[9])", "feed(TB[10])")
    relays = "".join(f'Q{n} = SolidStateRelay("Q{n}").pin(Return, N1)\n' for n in range(1, 5))
    devices = f'{SELECTOR}{relays}M1 = Motor("M1").pin(Earth, PE)\n'
    built = build(tmp_path, devices, rows + "with power(TB[9, 10], L3): load(M1)\n")
    assert answer(built) == ""
    ends = {(str(w.start), str(w.end)) for w in built.wires}
    assert {("Q1:2", "TB:9"), ("Q2:2", "TB:10"), ("Q3:2", "TB:9"), ("Q4:2", "TB:10")} <= ends


# ── an `Or` that the build refuses ──────────────────────────────────────

REFUSED = {
    "two sensors": (PX, "Or(PX1, PX2)"),
    "two sensors after a switch": (PX + LS, "LS1, Or(PX1, PX2)"),
    "three branches": (PX + LS, "Or(PX1, LS1, PX2)"),
    "an Or in an Or": (PX + LS, "Or(LS1, And(LS2, Or(PX1, PX2)))"),
}


@pytest.mark.parametrize("name", REFUSED)
def test_a_refused_or_still_has_a_page(tmp_path: Path, name: str) -> None:
    devices, parts = REFUSED[name]
    r1 = 'R1 = ControlRelay("R1").pin(Return, N1).spare("contact")\n'
    built = build(tmp_path, r1 + devices, f"with power(P), wire({parts}): load(R1)\n")
    assert answer(built) == "rows-joined!"
    pages = package(built)
    assert pages.pages
    assert "page-mismatch" not in {f.code for f in pages.findings}
