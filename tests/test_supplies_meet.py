"""Two supplies that parts join at a load, a terminal, a bank or a core, or in an `Or`.

Each place gets one finding, unless every way back to the supplies passes one earlier place.
It is an error when wires alone join the supplies at a terminal, a bank or a core, and else a
warning. The contacts of one device that are never closed together take that finding away.
`paths-meet` is also silent there, because the rows don't lead back to one wire.
The place keeps its other findings.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
from ferrule.parts import *

class Passes(Device):
    d = Through("1", "2")

class Arrester(Device):
    mov = Through("L", "PE")

class Meter(Device):
    d = Through(("1", "2"), ("3", "4"), ("5", "6"))

class Soft(Device):
    soft_starter = True
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True)

P, N = Rail.supply("P", neutral="N", volts="24vdc")
P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")
H, HN = Rail.supply("H", neutral="HN", volts="120vac")
J, JN = Rail.supply("J", neutral="JN", volts="120vac")
U, UN = Rail.supply("U", neutral="UN")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
PE = Rail.earth("PE")
TUBE = Location("Tube")
FIELD = Location("Field")
W1 = Cable("W1", cores=4, ends=(TUBE, FIELD))
with TUBE:
    TB = Strip("TB", T=Terminals(12, wires=8))
    BK = Strip("BK", A=Bank(4), J=Comb(), B=Bank(4))
    LS1, LS2, LS3, LS4 = (LimitSwitch(f"LS{n}") for n in range(1, 5))
    LS5, LS6, LS7, LS8 = (LimitSwitch(f"LS{n}") for n in range(5, 9))
    S1 = Selector("S1", positions="HAND AUTO", contacts="HAND AUTO")
    S2 = Selector("S2", positions="HAND AUTO", contacts="HAND HAND AUTO")
    PX1, PX2 = (Sensor(f"PX{n}").pin("BU", N) for n in (1, 2))
    K1 = ControlRelay("K1", contacts="NO NC NO NO").pin(Return, N)
    R7 = ControlRelay("R7").pin(Return, N)
    PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P})
    K2, K3 = (ControlRelay(f"K{n}", contacts="NO NC NC").pin(Return, N) for n in (2, 3))
    FU1, FU2 = Fuse("FU1"), Fuse("FU2")
    CB1 = Breaker("CB1", poles=1)
    CBU, CBG = Breaker("CBU", poles=3), Breaker("CBG", poles=3)
    D1, D2 = Passes("D1"), Passes("D2")
    PM1 = Meter("PM1")
    C1, C2 = Contactor("C1").spare("coil"), Contactor("C2").spare("coil")
    C3 = Contactor("C3", aux="NO NC").mount(TimerBlock(off_delay="5 s"))
    C4 = Contactor("C4", aux="NO NC")
    MI1 = MechInterlock("MI1").mount(C3, C4)
    C3.spare("coil")
    C4.spare("coil")
    C5, C6 = (Contactor(f"C{n}", aux="NO NC").pin(Return, N) for n in (5, 6))
    OL1 = Overload("OL1").spare("trip")
    SS1 = Soft("SS1")
    DS1, DS2 = Disconnect("DS1"), Disconnect("DS2")
    PB1 = Pushbutton("PB1", contacts="NO NC")
    H1 = PilotLight("H1")
    M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
"""


def onto(place: str, *ways: str) -> str:
    """Return a row to *place* from each of *ways*: a source, and its parts after a colon."""
    rows = []
    for way in ways:
        source, _, parts = way.partition(": ")
        rows.append(f"with power({source}){f', wire({parts})' if parts else ''}: feed({place})\n")
    return "".join(rows)


def meet(place: str, *sources: str) -> str:
    """Return the message of the warning that the supplies of *sources* meet at *place*."""
    names = f"{', '.join(sources[:-1])} and {sources[-1]}"
    return f"These lines come from {names}, and {place} can connect them."


THREE = "TB[1, 2, 3]"
ALL_THREE = [meet(f"TB:{n}", f"G{n}", f"L{n}") for n in (1, 2, 3)]
PP2 = meet("TB:1", "P", "P2")
HJ = meet("TB:1", "H", "J")
CHANGEOVER = onto("TB[1]", "P: K1.contact[1]", "P2: K1.contact[2].nc")
STAGES = ", ".join(f"Or(LS{n}.no, LS{n + 1}.no)" for n in (1, 3, 5, 7))
LAMP = (
    "with power(TB[1], ret={0}), wire(PB1.contact[2].nc): load(H1)\n"
    "with power({1}, ret={0}), wire(PB1.contact[1]): load(H1)\n"
)

# The rows, how many `rows-joined` errors they had while every such place was an error, and the
# messages that they get. When there are fewer messages, the contacts on the rows of the other
# place are never closed together.
PLACES: dict[str, tuple[str, int, list[str]]] = {
    "two switches": (onto("TB[1]", "P: LS1.no", "P2: LS2.no"), 1, [PP2]),
    "a switch and a wire": (onto("TB[1]", "P: LS1.no", "P2"), 1, [PP2]),
    "two AC supplies at a core": (
        onto("W1[1]", "H: LS1.no, FU1", "J: LS2.no"),
        1,
        [meet("W1:1", "H", "J")],
    ),
    "two AC supplies on two banks that a comb joins": (
        onto("BK.A", "H: LS1.no, FU1") + onto("BK.B", "J"),
        1,
        [meet("BK:A and BK:B", "H", "J")],
    ),
    # A chain of switches in parallel, and one wrong wire.
    "a chain of Ors": (onto("TB[1]", f"P: {STAGES}", "P2"), 1, [PP2]),
    "two Ors": (
        onto("TB[1]", "P: Or(LS1.no, LS2.no, LS3.no)", "P2: Or(LS4.no, LS5.no, LS6.no)"),
        1,
        [PP2],
    ),
    "one relay that joins two pairs of supplies": (
        onto("TB[1]", "P: K1.contact[1]", "P2: K1.contact[3]")
        + onto("TB[2]", "H: K1.contact[4]", "J"),
        2,
        [PP2, meet("TB:2", "H", "J")],
    ),
    "a main breaker each": (
        onto(THREE, "L1, L2, L3: CBU", "G1, G2, G3: CBG"),
        3,
        ALL_THREE,
    ),
    # A contactor with a closed part after its poles.
    "a starter with its overload, and a breaker": (
        onto(THREE, "L1, L2, L3: C1, OL1", "G1, G2, G3: CBG"),
        3,
        ALL_THREE,
    ),
    "a starter with its overload, and a wire": (
        onto(THREE, "L1, L2, L3: C1, OL1", "G1, G2, G3"),
        3,
        ALL_THREE,
    ),
    "a switch and a fuse": (onto("TB[1]", "H: LS1.no, FU1", "J"), 1, [HJ]),
    "a relay and a breaker": (onto("TB[1]", "H: K1.contact[1], CB1", "J"), 1, [HJ]),
    "a switch and a part that passes current": (onto("TB[1]", "H: LS1.no, D1", "J"), 1, [HJ]),
    "two contacts of one relay": (
        onto("TB[1]", "H: K1.contact[1], K1.contact[3]", "J"),
        1,
        [HJ],
    ),
    "a contact of one relay and a fuse each": (
        onto("TB[1]", "H: K1.contact[1], FU1", "J: K1.contact[3], FU2"),
        1,
        [HJ],
    ),
    "a relay that shorts the two at another place": (
        onto("TB[1]", "H: K1.contact[1], LS2.no", "J: LS3.no")
        + onto("TB[2]", "H: K1.contact[3]", "J"),
        2,
        [HJ, meet("TB:2", "H", "J")],
    ),
    "a contact each way between two places": (
        onto("TB[1]", "P", "P2: LS6.no") + onto("TB[2]", "P2", "P: LS5.no"),
        2,
        [PP2, meet("TB:2", "P", "P2")],
    ),
    "a contact each way, and fuses": (
        onto("TB[1]", "P: FU1", "P2: LS6.no") + onto("TB[2]", "P2: FU2", "P: LS5.no"),
        2,
        [PP2, meet("TB:2", "P", "P2")],
    ),
    "two terminals on one supply": (
        onto("TB[1]", "P", "P2: LS1.no") + onto("TB[2]", "P", "P2: LS2.no"),
        2,
        [PP2, meet("TB:2", "P", "P2")],
    ),
    "two terminals on one supply, and two others": (
        onto("TB[1]", "P", "P2: LS1.no") + onto("TB[2]", "P", "H: LS2.no"),
        2,
        [PP2, meet("TB:2", "H", "P")],
    ),
    "both throws of a changeover contact": (CHANGEOVER, 1, []),
    "a mistake behind a changeover contact": (
        CHANGEOVER + onto("TB[9]", "TB[1]: LS5.no", "P2: LS6.no"),
        2,
        [meet("TB:9", "P", "P2")],
    ),
    "a mistake behind a changeover contact, and four Ors": (
        CHANGEOVER + onto("TB[9]", f"TB[1]: {STAGES}", "P2: CB1"),
        2,
        [meet("TB:9", "P", "P2")],
    ),
    "two breakers onto one terminal, and a mistake behind it": (
        onto("TB[1]", "P: CB1", "P2: FU1") + onto("TB[9]", "TB[1]: LS5.no", "P2: LS6.no"),
        2,
        [PP2, meet("TB:9", "P", "P2")],
    ),
    "a power meter on AC, and a wire from DC": (
        onto(THREE, "L1, L2, L3: PM1") + onto("TB[1]", "P"),
        1,
        [meet("TB:1", "L1", "P")],
    ),
    "a power meter and a breaker on AC, and a wire from DC": (
        onto(THREE, "L1, L2, L3: PM1, CBU") + onto("TB[1]", "P"),
        1,
        [meet("TB:1", "L1", "P")],
    ),
    "a power meter on AC, and a switch from DC": (
        onto(THREE, "L1, L2, L3: PM1") + onto("TB[1]", "P: LS1.no"),
        1,
        [meet("TB:1", "L1", "P")],
    ),
    "a power meter on AC, and another neutral": (
        onto(THREE, "L1, L2, L3: PM1") + onto("TB[1]", "HN"),
        1,
        [meet("TB:1", "HN", "L1")],
    ),
    "a line on a bus behind two diodes": (
        onto("TB[1]", "P: D1", "P2: D2", "H: LS1.no"),
        1,
        [meet("TB:1", "H", "P", "P2")],
    ),
    "a supply that states no voltage, and a power meter": (
        onto(THREE, "L1, L2, L3: PM1") + onto("TB[1]", "U"),
        1,
        [meet("TB:1", "L1", "U")],
    ),
    # The build can't tell a diode from another part that only passes current.
    "two diodes": (onto("TB[1]", "P: D1", "P2: D2"), 1, [PP2]),
    "a breaker, and wires past two of its poles": (
        onto(THREE, "L1, L2, L3: CBU") + onto("TB[1]", "P2") + onto("TB[2]", "P2"),
        2,
        [meet("TB:1", "L1", "P2"), meet("TB:2", "L2", "P2")],
    ),
    "HAND and AUTO": (onto("TB[1]", "P: S1.hand, LS1.no", "P2: LS2.no, S1.auto"), 1, []),
    "HAND and AUTO, and a third supply": (
        onto("TB[1]", "P: S1.hand", "P2: S1.auto", "H: LS1.no"),
        1,
        [meet("TB:1", "H", "P", "P2")],
    ),
    "HAND and AUTO, and a third supply by .pin()": (
        onto("TB[1]", "P: S1.hand", "P2: S1.auto") + 'LS1.pin("13", H).pin("14", TB[1])\n',
        1,
        [meet("TB:1", "H", "P", "P2")],
    ),
    # P also comes through LS3, so S1.hand is not on every way.
    "HAND behind a point that two rows feed": (
        "with power(P), wire(S1.hand) as A: ...\n"
        "with power(P), wire(LS3.no) as B: ...\n"
        "with power(P), wire(Or(A, B), LS1.no): feed(TB[1])\n" + onto("TB[1]", "P2: S1.auto"),
        1,
        [PP2],
    ),
}


# The drawings with one place whose contacts are never closed together.
APART = {
    "both throws of a changeover contact",
    "a mistake behind a changeover contact",
    "a mistake behind a changeover contact, and four Ors",
    "HAND and AUTO",
}


def build(tmp_path: Path, rows: str) -> list[BuiltProject]:
    """Build the drawing of *rows* as written, and in two other orders."""
    path = tmp_path / "panel.py"
    body = "".join(f"    {line}\n" for line in rows.splitlines())
    path.write_text(HEAD + body, encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == [], [str(f) for f in project.findings]
    return [ferrule.build(each) for each in (project, reverse(project), shuffle(project, 1))]


def said(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the level and the message of each finding about supplies that meet."""
    codes = ("rows-joined", "supplies-meet", "contact-twice")
    return sorted((f.level, f.message) for f in built.findings if f.code in codes)


@pytest.mark.parametrize("name", PLACES)
def test_each_place_where_parts_join_two_supplies_gets_a_warning(tmp_path: Path, name: str) -> None:
    rows, before, expected = PLACES[name]
    assert len(expected) == before - (name in APART)
    for built in build(tmp_path, rows):
        assert said(built) == sorted(("warning", message) for message in expected)


def test_the_warning_shows_the_rows_and_says_what_to_do(tmp_path: Path) -> None:
    (found,) = [
        f
        for f in build(tmp_path, PLACES["two switches"][0])[0].findings
        if f.code == "supplies-meet"
    ]
    assert len(found.frames) == 2
    assert found.hint == (
        "give each supply a terminal of its own, or use contacts of one device that are never"
        " closed together"
    )


@pytest.mark.parametrize(
    ("rows", "sources", "place"),
    [
        (onto("TB[1]", "P", "P2"), "P and P2", "TB:1"),
        # LS1 is on the way of a third supply, and the two wires still join the others.
        (onto("TB[1]", "P", "P2", "H: LS1.no"), "P and P2", "TB:1"),
        (onto("W1[1]", "H", "J"), "H and J", "W1:1"),
        (onto("BK.A", "H") + onto("BK.B", "J"), "H and J", "BK:A and BK:B"),
    ],
)
def test_wires_alone_that_join_two_supplies_are_an_error(
    tmp_path: Path, rows: str, sources: str, place: str
) -> None:
    for built in build(tmp_path, rows):
        text = f"These lines come from {sources}, and {place} would connect them."
        assert said(built) == [("error", text)]


A_LOAD = "give each supply a load of its own"
AN_INPUT = "give each supply an input of its own"
A_TERMINAL = "give each supply a terminal of its own"
ONE_SUPPLY = "start the branches from one supply"
IN_OR = "The branches come from P and P2, and this Or can connect them."
K1_COIL = meet("K1:A1", "P", "P2")
FUSED = (", wire(FU1)", ", wire(FU2)")
POINTS = "with power(P), wire(LS1.no) as X: ...\nwith power(P2), wire(LS2.no) as Y: ...\n"

# The rows, and the message and the start of the hint of each warning. The rows meet at a load, in
# an `Or`, or at two places that a wire joins.
ANYWHERE: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "two switches": (
        "with power(P), wire(LS1.no): load(K1)\nwith power(P2), wire(LS2.no): load(K1)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "a switch and a wire": (
        "with power(P), wire(LS1.no): load(K1)\nwith power(P2): load(K1)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "a main breaker each": (
        "with power(L1, L2, L3), wire(CBU): load(M1)\nwith power(G1, G2, G3), wire(CBG): load(M1)\n",
        [(meet("M1:T1", "G1", "L1"), A_LOAD)],
    ),
    # K2 and K3 are on in AUTO only, but the rule doesn't look at what feeds their coils.
    "HAND, and AUTO with an Or": (
        "with power(P), wire(S1.auto) as A: ...\n"
        "with power(A), wire(LS1.no): load(K2)\nwith power(A), wire(LS2.no): load(K3)\n"
        "with power(P2), wire(S1.hand): load(K1)\n"
        "with power(P), wire(Or(K2.contact[1], K3.contact[1]), LS3.no): load(K1)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "HAND and AUTO": (
        "with power(P), wire(S1.hand): load(K1)\nwith power(P2), wire(S1.auto): load(K1)\n",
        [],
    ),
    "an Or": (f"{POINTS}with power(P), wire(Or(X, Y)): load(K1)\n", [(IN_OR, ONE_SUPPLY)]),
    "two Ors": (
        f"{POINTS}with power(P), wire(Or(X, Y)): load(K1)\n"
        "with power(P), wire(LS3.no) as V: ...\nwith power(P2), wire(LS4.no) as W: ...\n"
        "with power(P), wire(Or(V, W)): load(K2)\n",
        [(IN_OR, ONE_SUPPLY)] * 2,
    ),
    "an Or of three branches, one with a terminal": (
        f"{POINTS}with power(P), wire(Or(And(X, TB[1]), LS3.no, Y)): load(K1)\n",
        [(PP2, A_TERMINAL)],
    ),
    "a terminal and the coil that it feeds": (
        onto("TB[1]", "P: LS1.no", "P: LS2.no")
        + "with power(TB[1]): load(K1)\nwith power(P2), wire(LS3.no): load(K1)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "a terminal with the same supplies as the coil that it feeds": (
        onto("TB[1]", "P: LS1.no", "P2: LS2.no")
        + "with power(TB[1]): load(K1)\nwith power(P2), wire(LS3.no): load(K1)\n",
        # LS3 joins P2 to P without the row from P2 to the terminal.
        [(PP2, A_TERMINAL), (K1_COIL, A_LOAD)],
    ),
    **{
        f"two changeovers into {name}": (
            onto(one, "P: K1.contact[1]", "P2: K1.contact[2].nc")
            + onto(two, "P: K2.contact[1]", "P2: K2.contact[2].nc")
            + f"with power({one}){parts[0]}: {end}\nwith power({two}){parts[1]}: {end}\n",
            [(meet(at, "P", "P2"), hint)],
        )
        for name, one, two, parts, end, at, hint in (
            ("a coil", "TB[1]", "TB[2]", ("", ""), "load(R7)", "R7:A1", A_LOAD),
            ("an input", "W1[1]", "W1[2]", ("", ""), "sense(PLC1.x[1])", "PLC1:X1", AN_INPUT),
            ("a coil, a fuse each", "TB[1]", "TB[2]", FUSED, "load(R7)", "R7:A1", A_LOAD),
            ("a terminal", "TB[1]", "TB[2]", FUSED, "feed(TB[3])", "TB:3", A_TERMINAL),
        )
    },
    # P and P2 leave TB[1] by two ways, and no position of K1 brings both of them there.
    "one changeover, and two ways to a coil": (
        CHANGEOVER
        + "with power(TB[1]), wire(LS1.no): load(R7)\nwith power(TB[1]), wire(LS2.no): load(R7)\n",
        [],
    ),
    "a row that no supply reaches": (
        "with power(P), wire(LS1.no): load(K1)\nwith power(P2), wire(LS2.no): load(K1)\n"
        "with power(TB[7]), wire(LS3.no): load(K1)\nTB.spare(7)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "a .pin() and a row": (
        'LS1.pin("13", P).pin("14", TB[1])\n' + onto("TB[1]", "P2: LS2.no"),
        [(PP2, A_TERMINAL)],
    ),
    "two .pin()s": (
        'LS1.pin("13", P).pin("14", TB[1])\nLS2.pin("13", P2).pin("14", TB[1])\n'
        "with power(TB[1]): load(R7)\n",
        [(PP2, A_TERMINAL)],
    ),
    "a mistake behind two diodes": (
        onto("TB[1]", "P: D1", "P2: D2")
        + "with power(TB[1]): load(K1)\nwith power(P2), wire(LS3.no): load(K1)\n",
        [(PP2, A_TERMINAL), (K1_COIL, A_LOAD)],
    ),
    "an input": (
        "with power(P), wire(LS1.no): sense(PLC1.x[1])\nwith power(P2), wire(LS2.no): sense(PLC1.x[1])\n",
        [(meet("PLC1:X1", "P", "P2"), AN_INPUT)],
    ),
    # Both branches come from P. The names of the relays don't change the place.
    **{
        f"an Or of one supply, and another supply at {tag}": (
            f"with power(P), wire(Or(LS1.no, LS2.no)): load({tag})\n"
            f"with power(P2), wire(LS3.no): load({tag})\n",
            [(meet(f"{tag}:A1", "P", "P2"), A_LOAD)],
        )
        for tag in ("K1", "R7")
    },
    "an Or of one supply, and another supply at two loads": (
        "with power(P), wire(Or(LS1.no, LS2.no)):\n    load(K1)\n    load(R7)\n"
        "with power(P2), wire(LS3.no): load(K1)\nwith power(P2), wire(LS4.no): load(R7)\n",
        [(K1_COIL, A_LOAD), (meet("R7:A1", "P", "P2"), A_LOAD)],
    ),
    "an Or of one supply at a terminal, and another supply at the coil": (
        onto("TB[1]", "P: Or(LS1.no, LS2.no)")
        + "with power(TB[1]): load(K1)\nwith power(P2), wire(LS3.no): load(K1)\n",
        [(K1_COIL, A_LOAD)],
    ),
    "HAND and AUTO, and an Or after AUTO": (
        "with power(P), wire(S1.hand): load(K1)\n"
        "with power(P2), wire(S1.auto, Or(LS1.no, LS2.no)): load(K1)\n",
        [],
    ),
    "HAND and AUTO, and an Or before AUTO": (
        "with power(P), wire(S1.hand): load(K1)\n"
        "with power(P2), wire(Or(LS1.no, LS2.no), S1.auto): load(K1)\n",
        [],
    ),
    "a terminal, and a coil behind a switch": (
        onto("TB[1]", "P: LS1.no", "P2: LS2.no")
        + "with power(TB[1]), wire(LS4.no): load(K1)\nwith power(P2), wire(LS3.no): load(K1)\n",
        [(PP2, A_TERMINAL), (K1_COIL, A_LOAD)],
    ),
}


@pytest.mark.parametrize("name", ANYWHERE)
def test_two_supplies_that_meet_get_one_warning_at_any_place(tmp_path: Path, name: str) -> None:
    rows, expected = ANYWHERE[name]
    rest = ", or use contacts of one device that are never closed together"
    for built in build(tmp_path, rows):
        found = [f for f in built.findings if f.code == "supplies-meet"]
        assert sorted((f.message, f.hint) for f in found) == sorted(
            (message, first + rest) for message, first in expected
        )
        assert {f.level for f in found} <= {"warning"}
        for f in found:
            # An `Or` is one place in the file. Any other warning shows a row of each supply.
            assert len(f.frames) == (1 if f.message == IN_OR else 2)


def test_a_switch_from_one_supply_to_another_gets_the_warning(tmp_path: Path) -> None:
    dc = 'with TUBE: PS1 = PowerSupply("PS1")\n'
    for end, expected in (
        ("P2", [meet("LS1:14", "P", "P2")]),
        ('PS1.pos("24vdc")', [meet("LS1:14", "24vdc (PS1:+)", "P")]),
        ("N2", [meet("LS1:14", "N2", "P")]),
        ("PE", []),
    ):
        for built in build(tmp_path, f'{dc}LS1.pin("13", P).pin("14", {end})\n'):
            found = [f.message for f in built.findings if f.code == "supplies-meet"]
            assert found == expected


ON_PE, TO_PE = "with power(PE): feed(TB[1])\n", "with power(TB[1]): feed(PE)\n"
# Where the arresters land, and the rows that wire this place to the earth.
EARTHED = {
    "the rail": ("PE", ""),
    "the rail, and a bond": ("PE", "with power(N): feed(PE)\n"),
    "a terminal": ("TB[1]", ON_PE),
    "a terminal, and a bond": ("TB[1]", ON_PE + "with power(N): feed(PE)\n"),
    "a terminal, with the wire to the rail": ("TB[1]", TO_PE),
    "a terminal that a bond passes": ("TB[1]", "with power(N): feed(TB[1])\n" + TO_PE),
    "a terminal of 0V": ("TB[1]", "with power(N): feed(TB[1])\n"),
}


@pytest.mark.parametrize("name", EARTHED)
def test_arresters_to_earth_join_no_supplies(tmp_path: Path, name: str) -> None:
    arresters = 'with TUBE: MV1, MV2 = Arrester("MV1"), Arrester("MV2")\n'
    end, before = EARTHED[name]
    for one, two in (("L1", "L2"), ("H", "H"), ("H", "J")):
        rows = [f'MV{n}.pin("L", {a}).pin("PE", {end})\n' for n, a in ((1, one), (2, two))]
        if end == "PE":
            rows.append(f"with power({one}), wire(D1): feed(PE)\n")
        for built in build(tmp_path, arresters + before + "".join(rows)):
            assert "supplies-meet" not in {f.code for f in built.findings}, (one, two)


@pytest.mark.parametrize("to", ["PE", "TB[1]"])
@pytest.mark.parametrize("ahead", ["H", "TB[2]"])
def test_a_load_has_no_direction(tmp_path: Path, to: str, ahead: str) -> None:
    rows = ON_PE + "with power(H), wire(FU1): feed(TB[2])\n"
    rows += f'D1.pin("1", {to}).pin("2", {ahead})\nD2.pin("1", N2).pin("2", P)\n'
    for built in build(tmp_path, rows):
        assert "supplies-meet" not in {f.code for f in built.findings}


def test_a_shunt_in_the_0v_hides_no_supply(tmp_path: Path) -> None:
    rows = 'D1.pin("1", N).pin("2", TB[1])\nwith power(P2), wire(LS1.no): feed(TB[1])\n'
    for built in build(tmp_path, rows):
        found = [f.message for f in built.findings if f.code == "supplies-meet"]
        assert found == [meet("TB:1", "N", "P2")]


def test_a_minus_shorted_to_a_grounded_plus_is_an_error(tmp_path: Path) -> None:
    rows = (
        'with TUBE: PS1, PS2 = PowerSupply("PS1").pin("-", PE), PowerSupply("PS2").pin("+", PE)\n'
    )
    rows += ON_PE + "with power(PS2.neg), wire(FU1): feed(TB[1])\n"
    for built in build(tmp_path, rows):
        found = [f.message for f in built.errors if f.code == "earth-rail-circuit"]
        assert found == ["FU1:2 on the earth rail PE"]


@pytest.mark.parametrize("parts", ["CB1", "LS1.no", "FU1", ""])
@pytest.mark.parametrize("start", ["PE", "N"])
def test_a_power_meter_ahead_hides_no_supply_at_earth_or_0v(
    tmp_path: Path, start: str, parts: str
) -> None:
    ahead = "with power(L1, L2, L3), wire(PM1): feed(TB[4, 5, 6])\n"
    for built in build(tmp_path, ahead + onto("TB[1]", start, f"TB[4]: {parts}")):
        codes = {f.code for f in built.findings}
        assert codes & {"supplies-meet", "rows-joined", "earth-rail-circuit"}


def test_two_supplies_through_switches_meet_at_a_coil_that_0v_is_wired_to(tmp_path: Path) -> None:
    rows = "".join(
        f"with power({way}): load(K1)\n" for way in ("N", "H), wire(LS1.no", "J), wire(LS2.no")
    )
    for built in build(tmp_path, rows):
        found = [f.message for f in built.findings if f.code == "supplies-meet"]
        assert found == [meet("K1:A1", "H", "J", "N")]


def test_two_minus_outputs_that_are_tied_at_the_earth_are_one_point(tmp_path: Path) -> None:
    supplies = 'with TUBE: PS1, PS2 = PowerSupply("PS1").pin("-", PE), PowerSupply("PS2")\n'
    rows = (
        "with power(PS1.neg), wire(LS1.no): load(H1)\nwith power(PS2.neg), wire(LS2.no): load(H1)\n"
    )
    for bond, expected in (("with power(PS2.neg): feed(PE)\n", 0), ("", 1)):
        for built in build(tmp_path, supplies + bond + rows):
            assert [f.code for f in built.findings].count("supplies-meet") == expected


@pytest.mark.parametrize(("part", "pin"), [("LS1.no", "LS1:14"), ("FU1", "FU1:2")])
@pytest.mark.parametrize("place", ["TB[1]", "PE", "a terminal to PE"])
def test_a_supply_through_a_part_to_earth_has_one_error(
    tmp_path: Path, place: str, part: str, pin: str
) -> None:
    rows = {
        "TB[1]": onto("TB[1]", "PE", f"H: {part}"),
        "PE": onto("PE", f"H: {part}"),
        "a terminal to PE": onto("TB[1]", f"H: {part}") + TO_PE,
    }
    for built in build(tmp_path, rows[place]):
        found = [f for f in built.findings if f.code in ("supplies-meet", "earth-rail-circuit")]
        assert [(f.code, f.message) for f in found] == [
            ("earth-rail-circuit", f"{pin} on the earth rail PE")
        ]


@pytest.mark.parametrize("part", ["LS1.no", "FU1"])
def test_a_supply_through_a_part_to_a_terminal_of_0v(tmp_path: Path, part: str) -> None:
    for built in build(tmp_path, onto("TB[1]", "N", f"H: {part}")):
        found = [f.message for f in built.findings if f.code == "supplies-meet"]
        assert found == [meet("TB:1", "H", "N")]


MAINS, GENERATOR = "L1, L2, L3", "G1, G2, G3"
LOAD = "with power({0}), wire({1}): load(M1)\nwith power({2}), wire({3}): load(M1)\n"
BY_NC = (
    "with power(P), wire(LS5.no, C6.aux[2].nc): load(C5)\n"
    "with power(P), wire(LS6.no, C5.aux[2].nc): load(C6)\n"
)
G1_L1 = [meet("M1:T1", "G1", "L1")]
# The rows of two contactors, and the messages. MI1 is a mechanical interlock on C3 and C4.
INTERLOCKED: dict[str, tuple[str, list[str]]] = {
    "a transfer at a motor": (LOAD.format(MAINS, "C3, DS1", GENERATOR, "C4, DS2"), []),
    "a transfer at terminals": (onto(THREE, f"{MAINS}: C3, DS1", f"{GENERATOR}: C4, DS2"), []),
    "aux contacts at a coil": (
        "with power(P), wire(C3.aux[1], LS1.no): load(K1)\nwith power(P2), wire(C4.aux[1]): load(K1)\n",
        [],
    ),
    "aux contacts at a terminal": (onto("TB[1]", "P: C3.aux[1], LS1.no", "P2: C4.aux[1]"), []),
    # C4 is off when C3 is on, so its NC contact is closed.
    "an aux contact and an NC one": (onto("TB[1]", "P: C3.aux[1]", "P2: C4.aux[2].nc"), [PP2]),
    # The contact of the timer stays closed for 5 s after C3 drops out.
    "a contact with an off delay": (onto("TB[1]", "P: C3.timed", "P2: C4.aux[1]"), [PP2]),
    "a third supply": (
        onto("TB[1]", "P: C3.aux[1]", "P2: C4.aux[1]", "H: LS1.no"),
        [meet("TB:1", "H", "P", "P2")],
    ),
    "two contactors with no interlock": (
        LOAD.format(MAINS, "C1, DS1", GENERATOR, "C2, DS2"),
        G1_L1,
    ),
    "one of the two": (LOAD.format(MAINS, "C3, DS1", GENERATOR, "C2, DS2"), G1_L1),
    # The build doesn't look at the coils here.
    "two NC contacts": (BY_NC + LOAD.format(MAINS, "C5, DS1", GENERATOR, "C6, DS2"), G1_L1),
}


@pytest.mark.parametrize("name", INTERLOCKED)
def test_contactors_with_a_mechanical_interlock_never_join_two_supplies(
    tmp_path: Path, name: str
) -> None:
    rows, expected = INTERLOCKED[name]
    for built in build(tmp_path, rows):
        assert said(built) == [("warning", message) for message in expected]


# P2 comes through the other throw of S2 or K1, so it never meets P at TB:1. The two rows from P
# are two sensor outputs in parallel, and still get the warning that they have without P2.
BESIDE_A_THROW = {
    "two sensors in HAND": (
        onto("TB[1]", "P: PX1, S2.hand[1]", "P: PX2, S2.hand[2]"),
        "P2: S2.auto",
    ),
    "two sensors on one relay": (
        onto("TB[1]", "P: PX1, K1.contact[1]", "P: PX2, K1.contact[3]"),
        "P2: K1.contact[2].nc",
    ),
}


@pytest.mark.parametrize("name", BESIDE_A_THROW)
def test_a_supply_that_never_meets_the_others_hides_no_other_finding(
    tmp_path: Path, name: str
) -> None:
    rows, other = BESIDE_A_THROW[name]
    for text in (rows, rows + onto("TB[1]", other)):
        for built in build(tmp_path, text):
            assert said(built) == []
            assert [f.code for f in built.findings].count("outputs-both-on") == 1


REVERSING = onto(THREE, "L1, L2, L3: C1", "L3, L2, L1: C2")
TRANSFER = onto(THREE, "L1, L2, L3: C1", "G1, G2, G3: C2")
BY_HAND = "with power(L1, L2, L3), wire(DS1): load(M1)\n"

# Two starters bring the rows. `contactors-both-on` is the only finding about them.
STARTERS = {
    "a transfer": TRANSFER,
    # The two contacts of PB1 are never closed together, so the lamp leads no line to TB:1.
    "a push-to-test lamp behind a reversing pair": REVERSING + LAMP.format("L2", "L1"),
    "a push-to-test lamp behind a transfer": TRANSFER + LAMP.format("L2", "L1"),
    # DS1 bypasses the starters by hand, at the motor.
    "a bypass by hand behind an overload": (
        onto("OL1.poles", "L1, L2, L3: SS1.poles", "L1, L2, L3: C2")
        + "with power(OL1.poles), wire(DS2): load(M1)\n"
        + BY_HAND
    ),
    "a bypass by hand behind an overload, two contactors": (
        onto("OL1.poles", "L1, L2, L3: C1", "L1, L2, L3: C2")
        + "with power(OL1.poles): load(M1)\n"
        + BY_HAND
    ),
}


@pytest.mark.parametrize("name", STARTERS)
def test_starters_that_may_meet_get_no_finding_about_supplies(tmp_path: Path, name: str) -> None:
    for built in build(tmp_path, STARTERS[name]):
        assert said(built) == []


# A contact behind the terminal of two starters that can close by itself.
BEHIND = {
    "a line, on the terminal": LAMP.format("L2", "L1").replace("PB1.contact[2].nc", "LS1.no"),
    "a line, on the load side of a contactor": (
        "with power(C1['2T1'], ret=L2): load(H1)\nwith power(L1, ret=L2), wire(LS3.no): load(H1)\n"
    ),
}


@pytest.mark.parametrize("name", BEHIND)
def test_a_contact_that_can_feed_the_place_of_two_starters_stays_an_error(
    tmp_path: Path, name: str
) -> None:
    for built in build(tmp_path, REVERSING + BEHIND[name]):
        assert [level for level, _ in said(built)] == ["error"]
